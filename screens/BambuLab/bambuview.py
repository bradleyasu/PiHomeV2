"""What the BambuLab screen shows, worked out from a service snapshot.

Kivy-free (tests: ``tests/test_view.py``). The screen asks ``mode()`` which page
to draw, and the small formatters below for every piece of text, so the rules
for "what does the printer look like right now" live in one testable place.
Also builds the MQTT command payloads and the print-history entries.
"""

import datetime
import time

# ── Pages ───────────────────────────────────────────────────────────────────

MODE_SETUP = "setup"        # not enabled / missing settings
MODE_OFFLINE = "offline"    # configured but not reachable
MODE_PRINTING = "printing"  # preparing, printing or paused by the user
MODE_FAULT = "fault"        # an HMS / print error is raised
MODE_IDLE = "idle"          # ready, finished or failed

ACTIVE_STATES = ("PREPARE", "SLICING", "RUNNING", "PAUSE")


def mode(snap, configured=True):
    snap = snap or {}
    if not configured:
        return MODE_SETUP
    if not snap.get("connected"):
        return MODE_OFFLINE
    if snap.get("alert_active"):
        return MODE_FAULT
    if snap.get("gcode_state") in ACTIVE_STATES:
        return MODE_PRINTING
    return MODE_IDLE


# ── Header pill ─────────────────────────────────────────────────────────────

def pill(snap, current_mode):
    """(text, tone) for the state pill. tone: good | warn | danger | muted."""
    state = (snap or {}).get("gcode_state")
    if current_mode == MODE_SETUP:
        return "Not set up", "muted"
    if current_mode == MODE_OFFLINE:
        return "Offline", "danger" if (snap or {}).get("connection_state") == "error" else "muted"
    if current_mode == MODE_FAULT:
        return ("Paused - needs you" if state == "PAUSE" else "Needs attention"), "warn"
    if state == "PAUSE":
        return "Paused", "warn"
    if state in ("PREPARE", "SLICING"):
        return "Getting ready", "good"
    if state == "RUNNING":
        return "Printing", "good"
    if state == "FINISH":
        return "Finished", "good"
    if state == "FAILED":
        return "Print failed", "danger"
    return "Ready", "muted"


# ── Stages (stg_cur) ────────────────────────────────────────────────────────

STAGES = {
    0: "Printing",
    1: "Levelling the bed",
    2: "Heating the bed",
    3: "Sweeping the XY axes",
    4: "Changing filament",
    5: "Paused",
    6: "Paused, filament ran out",
    7: "Heating the nozzle",
    8: "Calibrating extrusion",
    9: "Scanning the bed",
    10: "Checking the first layer",
    11: "Identifying the build plate",
    12: "Calibrating the lidar",
    13: "Homing",
    14: "Cleaning the nozzle",
    15: "Checking extruder temperature",
    16: "Paused by you",
    17: "Paused, front cover fell",
    18: "Calibrating the lidar",
    19: "Calibrating flow",
    20: "Paused, nozzle temperature fault",
    21: "Paused, bed temperature fault",
    22: "Unloading filament",
    23: "Paused to skip a step",
    24: "Loading filament",
    25: "Calibrating motor noise",
    26: "Paused, AMS lost",
    27: "Paused, heatbreak fan slow",
    28: "Paused, chamber temperature fault",
    29: "Cooling the chamber",
    30: "Paused by the G-code",
    31: "Motor noise showoff",
    32: "Paused, nozzle covered in filament",
    33: "Paused, cutter error",
    34: "Paused, first layer error",
    35: "Paused, nozzle clog",
}


def stage_text(snap):
    stage = (snap or {}).get("stage", -1)
    if stage is None or stage < 0:
        return ""
    return STAGES.get(stage, "")


# ── Speed ───────────────────────────────────────────────────────────────────

SPEED_LEVELS = ((1, "Silent", "50%"), (2, "Standard", "100%"),
                (3, "Sport", "124%"), (4, "Ludicrous", "166%"))


def speed_name(level):
    for lvl, name, _pct in SPEED_LEVELS:
        if lvl == level:
            return name
    return "Standard"


# ── Text ────────────────────────────────────────────────────────────────────

def duration(minutes):
    """'1h 12m', '45m', '3h'."""
    m = int(minutes or 0)
    if m <= 0:
        return "-"
    h, m = divmod(m, 60)
    if not h:
        return f"{m}m"
    return f"{h}h {m}m" if m else f"{h}h"


def clock(dt):
    hour = dt.hour % 12 or 12
    return f"{hour}:{dt.minute:02d} {'AM' if dt.hour < 12 else 'PM'}"


def done_at(minutes, now=None):
    m = int(minutes or 0)
    if m <= 0:
        return "-"
    base = now or datetime.datetime.now()
    return clock(base + datetime.timedelta(minutes=m))


def job_line(snap):
    """'Layer 142 of 310 - Standard speed', or the stage while preparing."""
    snap = snap or {}
    stage = stage_text(snap)
    total = int(snap.get("layer_total") or 0)
    if snap.get("gcode_state") == "RUNNING" and total and stage in ("", "Printing"):
        return "Layer {} of {} - {} speed".format(int(snap.get("layer_current") or 0), total,
                                                  speed_name(snap.get("speed_level")))
    return stage or ("Paused" if snap.get("gcode_state") == "PAUSE" else "Getting ready")


def layer_text(snap):
    total = int((snap or {}).get("layer_total") or 0)
    if not total:
        return "-"
    return "{} of {}".format(int(snap.get("layer_current") or 0), total)


def layer_segments(snap, count=12):
    """Lit segment count and whether the next one is half lit, for the layer bar."""
    total = int((snap or {}).get("layer_total") or 0)
    if not total:
        return 0, False
    frac = max(0.0, min(1.0, (snap.get("layer_current") or 0) / float(total)))
    done = int(frac * count)
    return done, done < count and frac > 0


def temp_row(current, target):
    """('220°', ' /220') - the goal only while heating to one."""
    cur = "{:.0f}°".format(current or 0)
    goal = " /{:.0f}".format(target) if target and target > 0 else ""
    return cur, goal


def temp_fill(current, target, ceiling):
    """0..1 bar fill: against the target when heating, else against a ceiling."""
    ref = target if target and target > 0 else ceiling
    return max(0.0, min(1.0, (current or 0) / float(ref or 1)))


def humidity_text(snap):
    h = (snap or {}).get("ams_humidity")
    t = (snap or {}).get("ams_temp")
    parts = []
    if h is not None:
        parts.append(f"{h}% humidity")
    if t is not None:
        parts.append("{:.0f}°C".format(t))
    return " - ".join(parts)


COLOR_WORDS = (
    ((0.95, 0.95, 0.95), "white"), ((0.05, 0.05, 0.05), "black"),
    ((0.55, 0.55, 0.55), "grey"), ((0.85, 0.2, 0.2), "red"),
    ((0.95, 0.55, 0.15), "orange"), ((0.95, 0.85, 0.2), "yellow"),
    ((0.25, 0.7, 0.3), "green"), ((0.2, 0.45, 0.9), "blue"),
    ((0.55, 0.3, 0.75), "purple"), ((0.95, 0.5, 0.7), "pink"),
    ((0.5, 0.33, 0.2), "brown"),
)


def color_word(rgba):
    if not rgba:
        return ""
    best, word = None, ""
    for ref, name in COLOR_WORDS:
        d = sum((rgba[i] - ref[i]) ** 2 for i in range(3))
        if best is None or d < best:
            best, word = d, name
    return word


def spool_caption(spool):
    """'Slot 2 - white' under the name; 'Empty' for an unloaded slot."""
    if not spool.get("name"):
        return "Slot {} - empty".format(spool.get("slot"))
    word = color_word(spool.get("color"))
    return "Slot {}{}".format(spool.get("slot"), " - " + word if word else "")


def spool_short(spool):
    """The tile label on the printing page: 'PLA 72%', 'Support', 'Empty'."""
    if not spool.get("name"):
        return "Empty"
    base = spool.get("type") or spool.get("name")
    if "support" in spool.get("name", "").lower():
        base = "Support"
    remain = spool.get("remain", -1)
    return f"{base} {remain}%" if remain is not None and remain > 0 else base


def spool_right(spool):
    """Right-hand text on the idle list: what's left, else the temperature range."""
    if not spool.get("name"):
        return ""
    remain = spool.get("remain", -1)
    if remain is not None and remain >= 0:
        return f"{remain}%"
    return spool.get("temps", "")


def fault_lines(snap):
    """(headline, body) from the HMS description: first sentence, then the rest."""
    text = ((snap or {}).get("alert_text") or "").strip()
    if not text:
        return "The printer needs attention", ""
    for mark in (". ", "! "):
        if mark in text:
            head, rest = text.split(mark, 1)
            return head.strip() + ("" if mark == ". " else "!"), rest.strip()
    return text.rstrip("."), ""


def fault_meta(snap):
    code = (snap or {}).get("alert_code") or ""
    more = (snap or {}).get("alert_more") or ""
    bits = []
    if code:
        bits.append("Code " + code)
    if more:
        bits.append(more + " more")
    return " - ".join(bits)


def wifi_text(signal):
    """'Strong (-57 dBm)' from '-57dBm'; '' when unknown."""
    try:
        dbm = int(str(signal).lower().replace("dbm", "").strip())
    except (TypeError, ValueError):
        return ""
    word = "Strong" if dbm >= -60 else ("Good" if dbm >= -70 else "Weak")
    return f"{word} ({dbm} dBm)"


def printer_facts(snap):
    """(label, value) rows for the idle page's 'This printer' card."""
    snap = snap or {}
    xcam = snap.get("xcam") or {}
    rows = []
    if snap.get("nozzle_info"):
        rows.append(("Nozzle", snap["nozzle_info"]))
    if wifi_text(snap.get("wifi")):
        rows.append(("Wi-Fi", wifi_text(snap.get("wifi"))))
    if "spaghetti_detector" in xcam:
        rows.append(("Spaghetti check", "On" if xcam["spaghetti_detector"] else "Off"))
    if snap.get("timelapse") is not None:
        rows.append(("Timelapse", "On" if snap["timelapse"] else "Off"))
    return rows


# ── History ─────────────────────────────────────────────────────────────────

HISTORY_LIMIT = 20


def history_entry(prev, snap, started_at, now=None):
    """A finished/failed job as a history entry, or None if this isn't one."""
    if not prev or not snap or not (prev.get("seeded") and snap.get("seeded")):
        return None
    state = snap.get("gcode_state")
    if state == prev.get("gcode_state") or state not in ("FINISH", "FAILED"):
        return None
    now = now or time.time()
    minutes = int((now - started_at) / 60) if started_at else 0
    return {
        "name": snap.get("job_name") or "Print",
        "ok": state == "FINISH",
        "ended": int(now),
        "minutes": max(0, minutes),
        "progress": int(snap.get("progress") or 0),
    }


def add_history(history, entry, limit=HISTORY_LIMIT):
    return ([entry] + list(history or []))[:limit]


def ago(ts, now=None):
    if not ts:
        return ""
    secs = max(0, int((now or time.time()) - ts))
    if secs < 90:
        return "just now"
    if secs < 3600:
        return f"{secs // 60} min ago"
    if secs < 86400:
        h = secs // 3600
        return "1 hour ago" if h == 1 else f"{h} hours ago"
    d = secs // 86400
    return "yesterday" if d == 1 else f"{d} days ago"


def history_meta(entry):
    if entry.get("ok"):
        return duration(entry.get("minutes")) if entry.get("minutes") else "Done"
    return "Failed at {}%".format(entry.get("progress", 0))


# ── Commands (MQTT request payloads) ────────────────────────────────────────

FANS = {"part": 1, "aux": 2, "chamber": 3}


def command(kind, value=None, seq="0"):
    """The JSON payload for one printer command, or None for an unknown kind."""
    if kind == "light":
        return {"system": {"sequence_id": seq, "command": "ledctrl",
                           "led_node": "chamber_light", "led_mode": "on" if value else "off",
                           "led_on_time": 500, "led_off_time": 500,
                           "loop_times": 0, "interval_time": 0}}
    if kind in ("pause", "resume", "stop"):
        return {"print": {"sequence_id": seq, "command": kind, "param": ""}}
    if kind == "speed":
        level = int(value)
        if level not in (1, 2, 3, 4):
            return None
        return {"print": {"sequence_id": seq, "command": "print_speed", "param": str(level)}}
    if kind == "fan":
        which, pct = value
        if which not in FANS:
            return None
        pwm = int(round(max(0, min(100, pct)) / 100.0 * 255))
        return {"print": {"sequence_id": seq, "command": "gcode_line",
                          "param": "M106 P{} S{}\n".format(FANS[which], pwm)}}
    if kind == "xcam":
        module, on = value
        return {"xcam": {"sequence_id": seq, "command": "xcam_control_set",
                         "module_name": module, "control": bool(on), "enable": bool(on),
                         "print_halt": True}}
    return None
