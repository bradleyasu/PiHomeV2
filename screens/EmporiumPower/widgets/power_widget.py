"""Home widget: whole-home power draw from the Emporia monitor, as a strip chip.

Declared in ``screens/EmporiumPower/manifest.json`` (``"widgets"``). Reads the
snapshot the always-on ``emporia_service`` keeps and republishes on each poll, so
it never calls the Emporia API itself.
"""

import time

from util.configuration import CONFIG
from util.homewidgets import HomeWidgetProvider, STATUS_NEEDS_SETUP, STATUS_OK

SPARK_WINDOW = 3600          # the spark line shows the last hour
SPARK_BUCKETS = 12           # ... as 5-minute averages
PEEK_CIRCUITS = 5


def _watts_text(watts):
    return f"{watts / 1000:.1f} kW" if watts >= 1000 else f"{int(round(watts))} W"


def spark_points(history, now, window=SPARK_WINDOW, buckets=SPARK_BUCKETS):
    """(ts, watts) samples -> bucket averages over the last *window*, oldest first.
    Empty buckets are skipped. Pure, unit-tested."""
    size = window / float(buckets)
    sums = {}
    for ts, w in history or []:
        try:
            age, w = now - float(ts), float(w)
        except (TypeError, ValueError):
            continue
        if 0 <= age < window:
            b = buckets - 1 - int(age // size)
            tot, n = sums.get(b, (0.0, 0))
            sums[b] = (tot + w, n + 1)
    return [round(sums[b][0] / sums[b][1], 1) for b in sorted(sums)]


def power_chip(snap, now=None):
    """Map an emporia_service snapshot to a ``stat`` payload. Pure, unit-tested.

    Adds the last hour as a spark line once there are a few readings, and the
    busiest circuits as rows for the long-press peek.
    """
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
    out = {"key": "POWER", "value": value, "unit": unit, "tone": "accent"}
    spark = spark_points(snap.get("history"), time.time() if now is None else now)
    if len(spark) >= 3:
        out["spark"], out["spark_label"] = spark, "1 hr"
    rows = []
    for r in (snap.get("rows") or [])[:PEEK_CIRCUITS]:
        try:
            rows.append({"label": str(r.get("name", "")), "value": _watts_text(float(r.get("watts") or 0))})
        except (TypeError, ValueError, AttributeError):
            continue
    if rows:
        out["rows"] = rows
    return out


HISTORY_BARS = 20            # the wide chart: the last hour as 3-minute bars


def history_chip(snap, now=None):
    """Map a snapshot to a ``bars`` payload: the last hour of whole-home draw,
    newest bar on the right, with the current draw as its value. Pure, unit-tested."""
    base = power_chip(snap, now)
    out = {"key": "WHOLE HOME - LAST HOUR", "tone": base["tone"],
           "value": " ".join(x for x in (base.get("value"), base.get("unit", "").replace(" now", "")) if x)}
    if snap.get("ok"):
        out["bars"] = spark_points(snap.get("history"), time.time() if now is None else now,
                                   buckets=HISTORY_BARS)
        out["empty"] = out["value"]
    if base.get("rows"):
        out["rows"] = base["rows"]
    return out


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

    chip_fn = staticmethod(power_chip)

    def snapshot(self):
        return self.chip_fn(self._service().get_snapshot() or {})

    def sample(self):
        return {"key": "POWER", "value": "1.2", "unit": "kW now", "spark": [0.8, 0.9, 0.7, 1.1, 1.6, 1.4, 1.0, 1.2],
                "spark_label": "1 hr"}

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
