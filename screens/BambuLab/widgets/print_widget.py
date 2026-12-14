"""Home widget: Bambu printer state and print progress, as a context-strip chip.

Declared in ``screens/BambuLab/manifest.json`` (``"widgets"``). Reads the snapshot
the always-on ``bambu_service`` keeps, and republishes whenever that service
reports a change, so it never talks to the printer itself.
"""

from util.configuration import CONFIG
from util.homewidgets import HomeWidgetProvider, STATUS_NEEDS_SETUP, STATUS_OK


def _remaining(minutes):
    m = int(minutes or 0)
    if m <= 0:
        return ""
    if m < 60:
        return f"{m} min left"
    hours, mins = divmod(m, 60)
    return f"{hours}h {mins}m left" if mins else f"{hours}h left"


def print_chip(snap):
    """Map a bambu_service snapshot to a ``progress`` payload. Pure, unit-tested."""
    if not snap.get("connected"):
        return {"key": "PRINTER", "percent": 0, "caption": "Printer offline", "tone": "default"}

    state = snap.get("gcode_state") or "IDLE"
    try:
        pct = max(0, min(100, int(snap.get("progress") or 0)))
    except (TypeError, ValueError):
        pct = 0

    if snap.get("alert_active"):
        text = snap.get("alert_text") or "Needs attention"
        return {"key": "PRINTER", "percent": pct, "caption": text, "tone": "danger"}
    if state == "RUNNING":
        # The ring shows the percent, so the text says what's left.
        left = _remaining(snap.get("eta_minutes"))
        return {"key": "PRINTING", "percent": pct, "caption": left or "Printing", "tone": "accent",
                "style": "ring"}
    if state == "PAUSE":
        return {"key": "PRINTER", "percent": pct, "caption": "Paused", "tone": "warn", "style": "ring"}
    if state == "FINISH":
        return {"key": "PRINTER", "percent": 100, "caption": "Print complete", "tone": "good"}
    if state == "FAILED":
        return {"key": "PRINTER", "percent": pct, "caption": "Print failed", "tone": "danger"}
    if state in ("PREPARE", "SLICING"):
        return {"key": "PRINTER", "percent": 0, "caption": "Preparing", "tone": "accent"}
    return {"key": "PRINTER", "percent": 0, "caption": "Idle", "tone": "default"}


LAYER_SEGMENTS = 10


def layers_chip(snap):
    """Map a snapshot to a ``segments`` payload: the layer count as the key, time
    left as the value and progress in tenths. Pure, unit-tested.

    Outside a running or paused print it says the same as the progress chip."""
    base = print_chip(snap)
    state = snap.get("gcode_state") if snap.get("connected") else None
    out = {"key": base["key"], "value": base["caption"], "tone": base["tone"]}
    if state in ("RUNNING", "PAUSE") and not snap.get("alert_active"):
        try:
            cur, total = int(snap.get("layer_current") or 0), int(snap.get("layer_total") or 0)
        except (TypeError, ValueError):
            cur = total = 0
        if total > 0:
            out["key"] = f"LAYER {min(cur, total)} / {total}"
        out.update(total=LAYER_SEGMENTS, done=base["percent"] * LAYER_SEGMENTS // 100,
                   active=state == "RUNNING")
    return out


class PrintWidget(HomeWidgetProvider):
    def __init__(self):
        self._listening = False

    @staticmethod
    def _service():
        from screens.BambuLab.services.bambu_service import BAMBU_SERVICE
        return BAMBU_SERVICE

    def status(self):
        enabled = CONFIG.get("bambulab", "enabled", "0").strip().lower() in ("1", "true")
        configured = all(CONFIG.get("bambulab", k, "").strip() for k in ("ip", "access_code", "serial"))
        if not (enabled and configured and self._service().available):
            return STATUS_NEEDS_SETUP
        return STATUS_OK

    chip_fn = staticmethod(print_chip)

    def snapshot(self):
        return self.chip_fn(self._service().get_snapshot() or {})

    def sample(self):
        return {"key": "PRINTING", "percent": 72, "caption": "38 min left", "style": "ring"}

    def _on_update(self, _snap=None):
        self.publish()

    def on_visible(self):
        if not self._listening:
            self._service().add_listener(self._on_update)
            self._listening = True
        self.publish()

    def on_hidden(self):
        if self._listening:
            self._service().remove_listener(self._on_update)
            self._listening = False


# ── Home cards from the redesign: panel, finish timeline, filament ──────────

def _hex(rgba):
    if not rgba:
        return None
    return "#" + "".join("{:02X}".format(int(round(max(0.0, min(1.0, c)) * 255))) for c in rgba[:3])


def _clock(ts):
    import datetime
    from screens.BambuLab.bambuview import clock
    return clock(datetime.datetime.fromtimestamp(ts))


def print_window(snap, started, now):
    """(elapsed_min, total_min) for the running print, or None.

    Uses when the service saw the print start; joined mid-print, it estimates the
    start from progress and time left."""
    eta = int(snap.get("eta_minutes") or 0)
    if started:
        elapsed = max(0, int((now - started) / 60))
    else:
        pct = (snap.get("progress") or 0) / 100.0
        if not 0 < pct < 1 or not eta:
            return None
        elapsed = int(round(eta * pct / (1 - pct)))
    total = elapsed + eta
    return (elapsed, total) if total > 0 else None


def _spool_lead(spool):
    color = _hex(spool.get("color"))
    return {"text": str(spool.get("slot", "")), "color": color} if color else {
        "text": str(spool.get("slot", ""))}


def spool_rows(snap):
    """Peek / panel rows for the AMS: slot tag in the spool's colour, name, temps."""
    from screens.BambuLab.bambuview import spool_right
    rows = []
    for spool in snap.get("spools") or []:
        rows.append({"lead": _spool_lead(spool), "label": spool.get("name") or "Empty",
                     "value": spool_right(spool).replace("°", "C")})
    return rows


def _temp_row(name, cur, target):
    row = {"label": name, "value": "{:.0f}C".format(cur or 0)}
    if target and target > 0:
        row["sub"] = "of {:.0f}C".format(target)
    return row


def panel_chip(snap, history=None, model="", started=None, now=None):
    """The Home panel: the print while printing, else the last print and spools."""
    import time
    from screens.BambuLab import bambuview as bv
    now = now or time.time()
    key = (model or "Printer").upper()
    if not snap.get("connected"):
        # Off most of the day: keep the wallpaper bare until it powers on.
        return {"key": key, "tone": "default", "title": "Printer offline",
                "subtitle": "Shows here when the printer is on", "hide": True}
    state = snap.get("gcode_state")
    mode = bv.mode(snap)
    spools = snap.get("spools") or []
    active = snap.get("active_slot")
    if mode == bv.MODE_FAULT:
        head, body = bv.fault_lines(snap)
        rows = []
        if state in bv.ACTIVE_STATES:
            rows.append({"label": snap.get("job_name") or "Print",
                         "value": "{}%".format(int(snap.get("progress") or 0))})
        return {"key": key, "tone": "warn", "badge": {"text": "Needs you", "tone": "warn"},
                "title": head, "subtitle": body, "rows": rows}
    if mode == bv.MODE_PRINTING:
        pct = int(snap.get("progress") or 0)
        eta = snap.get("eta_minutes") or 0
        paused = state == "PAUSE"
        badge = {"text": "Paused", "tone": "warn"} if paused else (
            {"text": "Printing", "tone": "good"} if state == "RUNNING" else
            {"text": "Getting ready", "tone": "good"})
        subtitle = ("{} left, done {}".format(bv.duration(eta), bv.done_at(eta).split(" ")[0])
                    if eta and state == "RUNNING" else bv.job_line(snap))
        out = {"key": key, "tone": "good", "badge": badge, "hero": "{}%".format(pct),
               "title": snap.get("job_name") or "Print", "subtitle": subtitle}
        if snap.get("layer_total"):
            out["track"] = {"stops": 5, "at": 4 * pct / 100.0,
                            "left": "Layer " + bv.layer_text(snap), "right": "Done"}
        rows = []
        if active is not None and active < len(spools):
            spool = spools[active]
            rows.append({"lead": _spool_lead(spool), "label": spool.get("name") or "Spool",
                         "value": "Loaded"})
        rows.append(_temp_row("Nozzle", snap.get("nozzle"), snap.get("nozzle_target")))
        rows.append(_temp_row("Bed", snap.get("bed"), snap.get("bed_target")))
        out["rows"] = rows[:3]
        return out
    # Idle: the last print, then the spools.
    last = (history or [None])[0]
    rows = spool_rows(snap)
    if len(rows) > 3:
        humidity = snap.get("ams_humidity")
        more = {"label": "{} more spools".format(len(rows) - 2), "value": ""}
        if humidity is not None:
            more.update(value="{}%".format(humidity), sub="humidity")
        rows = rows[:2] + [more]
    out = {"key": key, "tone": "default", "badge": {"text": "Ready", "tone": "default"},
           "rows": rows}
    if last:
        out["key"] = key + " - LAST PRINT"
        out["title"] = last.get("name") or "Print"
        when = bv.ago(last.get("ended"), now)
        if last.get("ok"):
            took = bv.duration(last.get("minutes")) if last.get("minutes") else ""
            out["subtitle"] = "Finished {}{}".format(when, " in " + took if took else "")
        else:
            out["subtitle"] = "Failed at {}%, {}".format(last.get("progress", 0), when)
    else:
        out["title"] = "Ready to print"
        humidity = snap.get("ams_humidity")
        out["subtitle"] = ("AMS at {}% humidity".format(humidity) if humidity is not None
                           else "Nothing printing")
    return out


def finish_chip(snap, started=None, now=None):
    """Wide timeline: start to finish, shaded up to now."""
    import time
    from screens.BambuLab import bambuview as bv
    now = now or time.time()
    base = print_chip(snap)
    if not snap.get("connected") or snap.get("gcode_state") not in ("RUNNING", "PAUSE") \
            or snap.get("alert_active"):
        return {"key": base["key"], "value": base["caption"], "tone": base["tone"]}
    window = print_window(snap, started, now)
    eta = int(snap.get("eta_minutes") or 0)
    paused = snap.get("gcode_state") == "PAUSE"
    out = {"key": ("PAUSED - " if paused else "PRINT - DONE ") + (
                "" if paused else bv.done_at(eta)),
           "value": "{} left".format(bv.duration(eta)), "tone": "warn" if paused else "good",
           "note": snap.get("job_name") or ""}
    if window:
        elapsed, total = window
        out.update(range=[0, total], shade=elapsed, ticks=4, marks=[
            {"at": 0, "label": _clock(now - elapsed * 60).split(" ")[0]},
            {"at": elapsed, "label": "{}%".format(int(snap.get("progress") or 0)),
             "tone": "warn" if paused else "good"},
            {"at": total, "label": _clock(now + eta * 60).split(" ")[0]}])
        if paused:
            out["key"] = "PAUSED - " + "{}% DONE".format(int(snap.get("progress") or 0))
    return out


def filament_chip(snap):
    """The loaded spool (or how many are in the AMS), with every spool in the peek."""
    from screens.BambuLab import bambuview as bv
    if not snap.get("connected"):
        return {"key": "FILAMENT", "value": "Printer offline", "tone": "default"}
    spools = [s for s in snap.get("spools") or [] if s.get("name")]
    active = snap.get("active_slot")
    rows = spool_rows(snap)
    humidity = snap.get("ams_humidity")
    if humidity is not None:
        rows.append({"label": "AMS humidity", "value": "{}%".format(humidity)})
    out = {"key": "FILAMENT", "tone": "accent", "rows": rows}
    all_spools = snap.get("spools") or []
    if active is not None and active < len(all_spools):
        spool = all_spools[active]
        out.update(value=spool.get("name") or "Spool", lead=_spool_lead(spool))
    elif spools:
        out["value"] = "{} spool{} loaded".format(len(spools), "" if len(spools) == 1 else "s")
    else:
        out["value"] = "No spools"
    if humidity is not None and humidity >= 60:
        out["tone"] = "warn"
        out["key"] = "FILAMENT - DAMP"
    return out
