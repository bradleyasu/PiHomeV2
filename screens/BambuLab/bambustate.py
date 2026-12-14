"""Pure-Python state logic for the BambuLab screen and its background service.

Deliberately free of Kivy imports so it can be unit-tested headlessly (see
``screens/BambuLab/tests/test_core.py``) — the same split used by
``screens/BluetoothConnect/protocol.py`` and ``screens/Calendar/calstore.py``.

Holds three things:

  * The MQTT payload parser (``parse_print``) that turns a printer report into a
    plain snapshot dict, plus the alert/filament formatters it uses.
  * The trigger vocabulary and edge detection (``triggers_fired``) that the
    service uses to decide when a state-alert rule should fire.
  * ``substitute``, which injects snapshot values into a rule's nested event.
"""

# Placeholder substitution is shared with every other rule store; re-exported
# here so this module stays the single import for BambuLab's state logic.
from util.rulestore import substitute  # noqa: F401

# Code -> English sentence lookups for HMS / print-error codes. Also Kivy-free.
from screens.BambuLab.hmsdb import HMS_DB

# ── Colors ─────────────────────────────────────────────────────────────────────

# BambuLab brand green
ACCENT = (0.0, 0.68, 0.26, 1.0)

# Pre-allocated color lists — avoids creating new list objects on every MQTT message
COLOR_ACCENT = list(ACCENT)
COLOR_IDLE   = [0.45, 0.45, 0.45, 1]
COLOR_PAUSE  = [0.95, 0.65, 0.10, 1]
COLOR_FAILED = [0.85, 0.25, 0.25, 1]
COLOR_FINISH = [0.20, 0.60, 0.95, 1]
COLOR_ERROR  = [0.85, 0.25, 0.25, 1]

STATE_LABELS = {
    "IDLE":    "IDLE",
    "PREPARE": "PREPARING",
    "SLICING": "SLICING",
    "RUNNING": "PRINTING",
    "PAUSE":   "PAUSED",
    "FINISH":  "COMPLETE",
    "FAILED":  "FAILED",
    "OFFLINE": "OFFLINE",
}

STATE_COLORS = {
    "RUNNING": COLOR_ACCENT,
    "PAUSE":   COLOR_PAUSE,
    "FAILED":  COLOR_FAILED,
    "FINISH":  COLOR_FINISH,
    "PREPARE": COLOR_PAUSE,
    "SLICING": COLOR_PAUSE,
}


def resolve_state_color(state):
    return STATE_COLORS.get(state, COLOR_IDLE)


def state_label(state):
    return STATE_LABELS.get(state, state or "IDLE")


# ── Triggers ───────────────────────────────────────────────────────────────────

# gcode_state values a rule may bind to.
GCODE_TRIGGERS = ("IDLE", "PREPARE", "SLICING", "RUNNING", "PAUSE", "FINISH", "FAILED")

# Pseudo-states derived from something other than gcode_state.
PSEUDO_TRIGGERS = ("ERROR", "ONLINE", "OFFLINE")

TRIGGERS = GCODE_TRIGGERS + PSEUDO_TRIGGERS

# Human phrasings accepted in place of the canonical token, so a rule can be
# written as "printing" or "complete" rather than the printer's raw vocabulary.
TRIGGER_ALIASES = {
    "PRINTING":  "RUNNING",
    "RUN":       "RUNNING",
    "PAUSED":    "PAUSE",
    "COMPLETE":  "FINISH",
    "COMPLETED": "FINISH",
    "DONE":      "FINISH",
    "FINISHED":  "FINISH",
    "FAIL":      "FAILED",
    "FAILURE":   "FAILED",
    "PREPARING": "PREPARE",
    "SLICE":     "SLICING",
    "ERR":       "ERROR",
    "CONNECTED":    "ONLINE",
    "DISCONNECTED": "OFFLINE",
}

# Descriptions surfaced in the event-builder dropdown (to_definition options).
TRIGGER_LABELS = {
    "IDLE":    "IDLE (printer idle)",
    "PREPARE": "PREPARE (preparing to print)",
    "SLICING": "SLICING",
    "RUNNING": "RUNNING (printing)",
    "PAUSE":   "PAUSE (print paused)",
    "FINISH":  "FINISH (print complete)",
    "FAILED":  "FAILED (print failed)",
    "ERROR":   "ERROR (print error or HMS alert raised)",
    "ONLINE":  "ONLINE (printer reachable)",
    "OFFLINE": "OFFLINE (printer unreachable)",
}


# How each trigger reads after "The printer ..." in forms (Automations, web).
TRIGGER_PHRASES = {
    "IDLE":    "Goes idle",
    "PREPARE": "Starts preparing",
    "SLICING": "Starts slicing",
    "RUNNING": "Starts printing",
    "PAUSE":   "Pauses",
    "FINISH":  "Finishes a print",
    "FAILED":  "Fails a print",
    "ERROR":   "Reports an error",
    "ONLINE":  "Comes online",
    "OFFLINE": "Goes offline",
}


def normalize_trigger(value):
    """Map user input onto a canonical trigger token, or None if unrecognized."""
    token = str(value or "").strip().upper().replace("-", "_").replace(" ", "_")
    if not token:
        return None
    token = TRIGGER_ALIASES.get(token, token)
    return token if token in TRIGGERS else None


def new_snapshot():
    """A blank snapshot — the shape every consumer can rely on."""
    return {
        "connected": False,
        "connection_state": "disconnected",   # disconnected | connected | error
        "connection_label": "DISCONNECTED",
        "gcode_state": "IDLE",
        "state_label": "IDLE",
        "job_name": "No Active Print",
        "progress": 0,
        "layer_current": 0,
        "layer_total": 0,
        "eta_minutes": 0,
        "nozzle": 0.0,
        "nozzle_target": 0.0,
        "bed": 0.0,
        "bed_target": 0.0,
        "chamber": 0.0,
        "speed": -1,
        "filament_type": "—",
        "filament_color": None,
        "alert_active": False,
        "alert_text": "",       # human sentence (falls back to the code)
        "alert_code": "",       # primary code, XXXX_XXXX_XXXX_XXXX or 0xNNNNNNNN
        "alert_more": "",       # "+2" when several codes are raised at once
        "alert_detail": "",     # every code + description, for the tap-through
        "alert_severe": True,
        # Redesign extras (all optional to consumers).
        "stage": -1,             # stg_cur: what the printer is doing right now
        "speed_level": 2,        # spd_lvl 1..4 (Silent, Standard, Sport, Ludicrous)
        "light_on": None,        # chamber light, None until reported
        "fans": {"part": 0, "aux": 0, "chamber": 0},   # percent
        "spools": [],            # AMS trays, see parse_spools()
        "active_slot": None,     # index into spools, or None
        "ams_humidity": None,    # percent
        "ams_temp": None,
        "timelapse": None,
        "xcam": {},              # AI checks: spaghetti_detector, first_layer_inspector, ...
        "wifi": "",
        "nozzle_info": "",
        # True once a real report has been applied. The service uses this to
        # establish a baseline without firing rules on the first message.
        "seeded": False,
    }


def triggers_fired(prev, new):
    """Return the trigger tokens that this snapshot transition satisfies.

    Edge-triggered: a trigger fires only on *entering* its condition, so a rule
    never re-fires while the printer sits in the same state.

    ONLINE/OFFLINE ride on the connection flags and always fire on their edge.
    The printer-state triggers additionally require both snapshots to be
    ``seeded`` — the first report after a connect is a baseline, not an event, so
    a restart or a brief network blip cannot replay a stale completion.
    """
    if not prev:
        return []

    fired = []

    if prev.get("seeded") and new.get("seeded"):
        state = new.get("gcode_state")
        if state != prev.get("gcode_state") and state in GCODE_TRIGGERS:
            fired.append(state)

        # ERROR is separate from FAILED: it covers print_error / HMS health
        # alerts (filament runout, door open, ...) which the printer raises
        # without necessarily failing the job.
        if new.get("alert_active") and not prev.get("alert_active"):
            fired.append("ERROR")

    if new.get("connected") and not prev.get("connected"):
        fired.append("ONLINE")
    elif prev.get("connected") and not new.get("connected"):
        fired.append("OFFLINE")

    return fired


# ── Placeholder substitution ───────────────────────────────────────────────────

def placeholder_values(snapshot):
    """Build the ``$name`` -> string map a rule's event can interpolate."""
    snap = snapshot or {}
    layer_total = snap.get("layer_total", 0)
    eta = int(snap.get("eta_minutes", 0) or 0)
    return {
        "state":       str(snap.get("gcode_state", "")),
        "state_label": str(snap.get("state_label", "")),
        "job":         str(snap.get("job_name", "")),
        "progress":    str(int(snap.get("progress", 0) or 0)),
        "layer":       str(int(snap.get("layer_current", 0) or 0)),
        "layer_total": str(int(layer_total or 0)),
        "eta":         str(eta),
        "eta_text":    format_eta(eta),
        "finish":      format_finish(eta, snap.get("gcode_state")),
        # $error is the human blurb; $error_code keeps the raw HMS code so a
        # rule's notification can still carry something searchable.
        "error":       str(snap.get("alert_text", "")),
        "error_code":  str(snap.get("alert_code", "")),
        "nozzle":      "{:.0f}".format(snap.get("nozzle", 0.0) or 0.0),
        "bed":         "{:.0f}".format(snap.get("bed", 0.0) or 0.0),
    }


# ── Formatting helpers (shared by the screen and by placeholders) ──────────────

def format_temp(current, target):
    """Show 'current / target' when actively heating to a setpoint, else just current."""
    if target and target > 0:
        return f"{current:.0f}° / {target:.0f}°C"
    return f"{current:.1f}°C"


def format_eta(minutes):
    """Format remaining minutes as 'ETA  Xh Ym' for long prints, 'ETA  N min' otherwise."""
    m = int(minutes or 0)
    if m <= 0:
        return "—"
    if m < 60:
        return f"ETA  {m} min"
    hours, mins = divmod(m, 60)
    if mins == 0:
        return f"ETA  {hours}h"
    return f"ETA  {hours}h {mins}m"


def format_finish(minutes, state, now=None):
    """Estimated wall-clock finish time, e.g. 'Done 3:42 PM'. Empty unless RUNNING."""
    import datetime

    m = int(minutes or 0)
    if m <= 0 or state != "RUNNING":
        return ""
    base = now or datetime.datetime.now()
    finish = base + datetime.timedelta(minutes=m)
    # %-I strips the leading zero from the hour (Linux/macOS). Pi runs Linux.
    return "Done " + finish.strftime("%-I:%M %p")


# ── Payload parsing ────────────────────────────────────────────────────────────

def safe_int(value, fallback):
    """Convert value to int, returning fallback on None or error."""
    if value is None:
        return fallback
    try:
        return int(value)
    except (TypeError, ValueError):
        return fallback


def safe_float(value, fallback):
    """Convert value to float, returning fallback on None or error."""
    if value is None:
        return fallback
    try:
        return float(value)
    except (TypeError, ValueError):
        return fallback


def parse_print(p, snapshot):
    """Apply one printer report (payload["print"]) onto a snapshot dict.

    Returns a NEW dict — callers compare it against the previous snapshot to
    detect transitions. Absent keys keep their previous value because the P1
    series sends deltas rather than full state.
    """
    snap = dict(snapshot or new_snapshot())

    state = p.get("gcode_state")
    if state is not None:
        snap["gcode_state"] = state
        snap["state_label"] = state_label(state)

    snap["progress"]      = safe_int(p.get("mc_percent"), snap["progress"])
    snap["layer_current"] = safe_int(p.get("layer_num"), snap["layer_current"])
    snap["layer_total"]   = safe_int(p.get("total_layer_num"), snap["layer_total"])
    snap["eta_minutes"]   = safe_int(p.get("mc_remaining_time"), snap["eta_minutes"])
    snap["nozzle"]        = safe_float(p.get("nozzle_temper"), snap["nozzle"])
    snap["bed"]           = safe_float(p.get("bed_temper"), snap["bed"])
    snap["nozzle_target"] = safe_float(p.get("nozzle_target_temper"), snap["nozzle_target"])
    snap["bed_target"]    = safe_float(p.get("bed_target_temper"), snap["bed_target"])

    # chamber_temper was removed in recent firmware; fall back to the nested
    # device -> ctc -> info -> temp path used by X1C.
    chamber = p.get("chamber_temper")
    if chamber is None:
        try:
            chamber = p["device"]["ctc"]["info"]["temp"]
        except (KeyError, TypeError):
            pass
    snap["chamber"] = safe_float(chamber, snap["chamber"])
    snap["speed"]   = safe_int(p.get("spd_mag"), snap["speed"])

    job = p.get("subtask_name") or p.get("gcode_file")
    if job:
        snap["job_name"] = job

    ams_data = p.get("ams")
    if isinstance(ams_data, dict):
        name, rgba = resolve_filament(ams_data, p.get("vt_tray"))
        if name:
            snap["filament_type"] = name
        snap["filament_color"] = rgba

    snap["stage"] = safe_int(p.get("stg_cur"), snap.get("stage", -1))
    snap["speed_level"] = safe_int(p.get("spd_lvl"), snap.get("speed_level", 2))
    lights = p.get("lights_report")
    if isinstance(lights, list):
        for node in lights:
            if isinstance(node, dict) and node.get("node") == "chamber_light":
                snap["light_on"] = node.get("mode") == "on"
    fans = dict(snap.get("fans") or {})
    for key, field in (("part", "cooling_fan_speed"), ("aux", "big_fan1_speed"),
                       ("chamber", "big_fan2_speed")):
        if field in p:
            fans[key] = fan_percent(p.get(field))
    snap["fans"] = fans
    if isinstance(ams_data, dict) and isinstance(ams_data.get("ams"), list):
        spools, active, humidity, temp = parse_spools(ams_data)
        snap["spools"], snap["active_slot"] = spools, active
        snap["ams_humidity"], snap["ams_temp"] = humidity, temp
    ipcam = p.get("ipcam")
    if isinstance(ipcam, dict) and "timelapse" in ipcam:
        snap["timelapse"] = ipcam.get("timelapse") == "enable"
    xcam = p.get("xcam")
    if isinstance(xcam, dict):
        merged = dict(snap.get("xcam") or {})
        merged.update({k: v for k, v in xcam.items() if isinstance(v, bool)})
        snap["xcam"] = merged
    if p.get("wifi_signal"):
        snap["wifi"] = str(p.get("wifi_signal"))
    if p.get("nozzle_diameter"):
        snap["nozzle_info"] = nozzle_text(p.get("nozzle_diameter"), p.get("nozzle_type"))

    # Health-management (HMS) alerts + print errors. Only update when the printer
    # included these keys in this report (P1 sends deltas).
    if "hms" in p or "print_error" in p:
        alerts = format_alerts(p.get("hms"), p.get("print_error", 0))
        snap["alert_active"] = alerts["active"]
        snap["alert_text"]   = alerts["text"]
        snap["alert_code"]   = alerts["code"]
        snap["alert_more"]   = alerts["more"]
        snap["alert_detail"] = alerts["detail"]
        snap["alert_severe"] = alerts["severe"]

    snap["seeded"] = True
    return snap


def format_alerts(hms, print_error):
    """Summarize printer health alerts for the banner.

    HMS entries are pairs of 32-bit ints (``attr``, ``code``). We format the
    canonical ``XXXX_XXXX_XXXX_XXXX`` code and resolve it against the bundled
    description dictionary (``hmsdb``), so the banner can show "AMS A Slot 1
    filament has run out." rather than a hex string the user has to look up.
    Severity still comes from the high word of ``code``.

    Returns the banner line (``text``), the primary ``code`` behind it, a
    ``more`` badge when several faults are raised at once, and a ``detail``
    block listing every code with its description for the tap-through dialog.
    Codes missing from the dictionary fall back to showing the raw code.
    """
    severity_rank = {1: 3, 2: 2, 3: 1, 4: 0}  # fatal > serious > common > info
    codes = []
    worst = -1
    if isinstance(hms, list):
        for item in hms:
            if not isinstance(item, dict):
                continue
            attr = safe_int(item.get("attr"), 0)
            code = safe_int(item.get("code"), 0)
            if attr == 0 and code == 0:
                continue
            sev = (code >> 16) & 0xFFFF
            worst = max(worst, severity_rank.get(sev, 1))
            codes.append(
                "{:04X}_{:04X}_{:04X}_{:04X}".format(
                    (attr >> 16) & 0xFFFF, attr & 0xFFFF,
                    (code >> 16) & 0xFFFF, code & 0xFFFF,
                )
            )

    perr = safe_int(print_error, 0)

    if not codes and perr == 0:
        return {"active": False, "text": "", "code": "", "more": "",
                "detail": "", "severe": True, "codes": []}

    # (display code, description) for everything currently raised. HMS entries
    # keep precedence over the print error, matching the banner's history.
    entries = [(c, HMS_DB.describe_hms(c)) for c in codes]
    if perr != 0:
        entries.append((f"0x{perr:08X}", HMS_DB.describe_error(perr)))

    primary_code, primary_desc = entries[0]
    label = "HMS" if codes else "Print Error"

    return {
        "active": True,
        # The blurb when we have one; otherwise the old code-only line.
        "text": primary_desc or f"{label}  {primary_code}",
        "code": primary_code,
        "more": f"+{len(entries) - 1}" if len(entries) > 1 else "",
        "detail": describe_alerts(entries),
        # Serious/fatal -> red, common/info -> amber. A print error on its own
        # has no severity word, so it stays red as before.
        "severe": worst >= 2 if codes else True,
        "codes": codes,
    }


def describe_alerts(entries):
    """Render ``(code, description)`` pairs as the tap-through detail block."""
    blocks = []
    for code, desc in entries:
        blocks.append(f"{code}\n{desc}" if desc else
                      f"{code}\n(No description available for this code.)")
    return "\n\n".join(blocks)


def resolve_filament(ams_data, vt_tray):
    """Resolve the active spool to a (name, rgba) pair.

    The printer reports the loaded slot in ``tray_now`` (0-3 for AMS slots,
    254/255 for the external spool). We select that tray rather than the first
    non-empty one so the display matches what is actually printing. ``rgba`` is
    None when the slot has no usable color.
    """
    tray_now = str(ams_data.get("tray_now", "255"))
    active = None

    if tray_now in ("254", "255"):
        # External (vt_tray) spool
        if isinstance(vt_tray, dict) and vt_tray.get("tray_type"):
            active = vt_tray
    else:
        for ams_unit in ams_data.get("ams", []):
            for tray in ams_unit.get("tray", []):
                if str(tray.get("id")) == tray_now and tray.get("tray_type"):
                    active = tray
                    break
            if active:
                break

    # Fallback: first loaded tray if the active slot couldn't be resolved
    if active is None:
        for ams_unit in ams_data.get("ams", []):
            for tray in ams_unit.get("tray", []):
                if tray.get("tray_type"):
                    active = tray
                    break
            if active:
                break

    if active is None:
        return None, None

    # Prefer the descriptive sub-brand ("PLA Matte"), fall back to type ("PLA")
    name = (active.get("tray_sub_brands") or active.get("tray_type") or "").strip()
    return (name or None), hex_to_rgba(active.get("tray_color", ""))


def hex_to_rgba(hexstr):
    """Convert a Bambu 'RRGGBBAA' hex string to an opaque [r,g,b,1] list.

    Returns None for empty/transparent values (e.g. an unloaded slot) so the
    swatch can be hidden.
    """
    hexstr = (hexstr or "").strip()
    if len(hexstr) < 6:
        return None
    try:
        r = int(hexstr[0:2], 16) / 255.0
        g = int(hexstr[2:4], 16) / 255.0
        b = int(hexstr[4:6], 16) / 255.0
        a = int(hexstr[6:8], 16) / 255.0 if len(hexstr) >= 8 else 1.0
    except ValueError:
        return None
    if a == 0:
        return None  # fully transparent — treat as "no color"
    # Force opaque so the swatch is always visible regardless of source alpha
    return [r, g, b, 1.0]


# ── Redesign extras ────────────────────────────────────────────────────────────

def fan_percent(value):
    """Bambu reports fans as a 0..15 gear (as a string); return 0..100."""
    gear = safe_int(value, 0)
    return max(0, min(100, int(round(gear / 15.0 * 100))))


NOZZLE_TYPES = {"HX01": "hardened steel", "HS": "hardened steel",
                "stainless_steel": "stainless steel", "hardened_steel": "hardened steel"}


def nozzle_text(diameter, kind):
    d = safe_float(diameter, 0.0)
    if d <= 0:
        return ""
    name = NOZZLE_TYPES.get(str(kind or ""), "")
    return ("{:g} mm {}".format(d, name)).strip()


def tray_name(tray):
    """'PLA Matte', or 'Support for PLA'; empty for an unloaded slot."""
    return (tray.get("tray_sub_brands") or tray.get("tray_type") or "").strip()


def parse_spools(ams_data):
    """AMS trays as plain dicts, plus the active index, humidity and temperature.

    ``remain`` is -1 when the printer is not estimating what is left (it reports
    0 or a negative value for every spool then).
    """
    spools = []
    humidity = temp = None
    tray_now = str(ams_data.get("tray_now", "255"))
    active = None
    for unit in ams_data.get("ams") or []:
        if not isinstance(unit, dict):
            continue
        uid = safe_int(unit.get("id"), 0)
        if humidity is None:
            raw = safe_int(unit.get("humidity_raw"), -1)
            humidity = raw if raw >= 0 else None
            t = safe_float(unit.get("temp"), -1000.0)
            temp = t if t > -1000 else None
        for tray in unit.get("tray") or []:
            if not isinstance(tray, dict):
                continue
            tid = safe_int(tray.get("id"), 0)
            name = tray_name(tray)
            lo, hi = safe_int(tray.get("nozzle_temp_min"), 0), safe_int(tray.get("nozzle_temp_max"), 0)
            spools.append({
                "slot": uid * 4 + tid + 1,
                "name": name,
                "type": (tray.get("tray_type") or "").strip(),
                "color": hex_to_rgba(tray.get("tray_color", "")) if name else None,
                "remain": safe_int(tray.get("remain"), -1),
                "temps": "{}-{}\u00b0".format(lo, hi) if lo and hi else "",
            })
            if str(uid * 4 + tid) == tray_now and name:
                active = len(spools) - 1
    if spools and all(s["remain"] <= 0 for s in spools):
        for s in spools:
            s["remain"] = -1
    return spools, active, humidity, temp
