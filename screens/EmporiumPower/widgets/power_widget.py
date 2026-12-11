"""Home widget: whole-home power draw from the Emporia monitor, as a strip chip.

Declared in ``screens/EmporiumPower/manifest.json`` (``"widgets"``). Reads the
snapshot the always-on ``emporia_service`` keeps and republishes on each poll, so
it never calls the Emporia API itself.
"""

from util.configuration import CONFIG
from util.homewidgets import HomeWidgetProvider, STATUS_NEEDS_SETUP, STATUS_OK


def power_chip(snap):
    """Map an emporia_service snapshot to a ``stat`` payload. Pure, unit-tested."""
    if not snap.get("ok"):
        return {"key": "POWER", "value": "--", "tone": "default"}
    try:
        watts = float(snap.get("home_watts") or 0.0)
    except (TypeError, ValueError):
        watts = 0.0
    if watts >= 1000:
        value, unit = f"{watts / 1000:.1f}", "kW now"
    else:
        value, unit = f"{int(round(watts))}", "W now"
    return {"key": "POWER", "value": value, "unit": unit, "tone": "accent"}


class PowerWidget(HomeWidgetProvider):
    def __init__(self):
        self._listening = False

    @staticmethod
    def _service():
        from screens.EmporiumPower.services.emporia_service import EMPORIA_SERVICE
        return EMPORIA_SERVICE

    def status(self):
        enabled = CONFIG.get("emporiumpower", "enabled", "0").strip().lower() in ("1", "true")
        creds = all(CONFIG.get("emporiumpower", k, "").strip() for k in ("email", "password"))
        if not (enabled and creds and self._service().available):
            return STATUS_NEEDS_SETUP
        return STATUS_OK

    def snapshot(self):
        return power_chip(self._service().get_snapshot() or {})

    def sample(self):
        return {"key": "POWER", "value": "1.2", "unit": "kW now"}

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
