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
