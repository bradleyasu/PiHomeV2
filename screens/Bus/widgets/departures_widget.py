"""Home widget: when to leave for the next PRT bus you can make.

Declared in ``screens/Bus/manifest.json`` (``"widgets"``). Countdowns are redrawn
every 30s from the shared prediction cache (free); while the chip is on screen it
refetches every ``REFRESH`` seconds outside quiet hours. The PRT screen writes the
same cache, so whichever fetched last is reused by the other.
"""

import threading
import time

from util.configuration import CONFIG
from util.homewidgets import HomeWidgetProvider, STATUS_NEEDS_SETUP, STATUS_OK
from util.phlog import PIHOME_LOGGER

REFRESH = 2 * 60             # seconds between fetches while the chip is visible
QUIET_HOURS = (1, 5)         # PRT runs very little overnight
LIVE_MAX_AGE = 5 * 60
TICK_SECONDS = 30
RING_WINDOW = 15.0           # the ring fills over the last 15 minutes before you leave
TIMELINE_MINUTES = 60

# One fetch at a time across both PRT widgets (they share the prediction cache).
_FETCH_LOCK = threading.Lock()


def _lead(row, colors):
    """The route as a coloured tag, in PRT's colour (darkened when too light for text)."""
    from screens.Bus import prtboard as board
    rgba = board.badge_color(board.hex_rgba((colors or {}).get(row["rt"]), (0.22, 0.36, 0.43, 1)))
    return {"text": row["name"], "color": "#%02X%02X%02X" % tuple(int(round(c * 255)) for c in rgba[:3])}


def _when(row, now):
    if row["catch"] is None:
        return "too soon"
    return "Leave now" if row["leave"] <= 0 else "%d min" % row["leave"]


def peek_rows(rows, now, colors):
    return [{"lead": _lead(r, colors), "label": r["headsign"], "value": _when(r, now)} for r in rows]


def timeline_chip(prd, stops, home_lat, home_lon, now, fetched_at, colors=None):
    """Map cached predictions to a ``timeline`` payload: every departure in the
    next hour at your stops, in its route colour, with the walk to your nearest
    stop shaded (a bus there is too soon to make). Pure, unit-tested."""
    from screens.Bus import prtboard as board

    key = "NEXT HOUR AT YOUR STOPS"
    if fetched_at is None:
        return {"key": key, "value": "--", "tone": "default"}
    rows = board.leave_rows(prd, stops, home_lat, home_lon, now)
    marks = []
    for r in rows:
        color = _lead(r, colors)["color"]
        for d in r["deps"]:
            mins = (d["t"] - now) / 60.0
            if 0 <= mins <= TIMELINE_MINUTES:
                marks.append({"at": round(mins, 1), "label": r["name"], "color": color})
    walks = [r["walk"] for r in rows if r["walk"] is not None]
    fresh = now - fetched_at <= LIVE_MAX_AGE
    out = {"key": key, "range": [0, TIMELINE_MINUTES], "ticks": 4, "marks": marks,
           "tone": "good" if fresh else "default", "empty": "No buses in the next hour",
           "rows": peek_rows(rows, now, colors)}
    if walks and marks:
        out["shade"], out["note"] = min(walks), "shaded: your walk"
    return out


def departures_chip(prd, stops, home_lat, home_lon, now, fetched_at, colors=None):
    """Map cached predictions to a ``stat`` payload. Pure, unit-tested.

    The chip says when to leave for the next bus you can make: the route as a
    lead tag, its destination as the value and the minutes in a ring that fills
    as leaving time nears. Its rows (the long-press peek) list every route.
    """
    from screens.Bus import prtboard as board

    if fetched_at is None:
        return {"key": "PRT", "value": "--", "tone": "default"}
    rows = board.leave_rows(prd, stops, home_lat, home_lon, now)
    peek = peek_rows(rows, now, colors)
    for row in rows:
        if row["catch"] is None:
            continue
        fresh = now - fetched_at <= LIVE_MAX_AGE
        tone = "warn" if row["catch"]["delayed"] else ("good" if fresh else "default")
        leave = max(0, row["leave"])
        frac = 1.0 if leave == 0 else max(0.04, min(1.0, 1 - leave / RING_WINDOW))
        return {"key": "LEAVE NOW" if leave == 0 else "LEAVE IN", "value": row["headsign"], "tone": tone,
                "lead": _lead(row, colors), "ring": {"frac": frac, "text": "Go" if leave == 0 else str(leave)},
                "rows": peek}
    return {"key": "PRT", "value": "No buses soon", "tone": "default", "rows": peek}


def should_fetch(cache_age, hour):
    """Whether the chip may fetch now. Pure, unit-tested."""
    if QUIET_HOURS[0] <= hour < QUIET_HOURS[1]:
        return False
    return cache_age >= REFRESH


class DeparturesWidget(HomeWidgetProvider):
    def __init__(self):
        self._tick = None

    @staticmethod
    def _settings():
        from screens.Bus.prtapi import settings
        return settings(CONFIG)

    def status(self):
        key, _routes, stops, _lat, _lon = self._settings()
        return STATUS_OK if key and stops else STATUS_NEEDS_SETUP

    chip_fn = staticmethod(departures_chip)

    def snapshot(self):
        from screens.Bus.prtapi import CLIENT, stop_index
        _key, routes, stops, lat, lon = self._settings()
        entry = CLIENT.cached_predictions(routes, stops) or {}
        static = CLIENT.cached_static()
        return self.chip_fn(entry.get("prd"), stop_index(static), lat, lon,
                            time.time(), entry.get("ts"), static.get("colors"))

    def sample(self):
        return {"key": "LEAVE IN", "value": "Lawrenceville", "tone": "good",
                "lead": {"text": "87", "color": "#FB67B1"}, "ring": {"frac": 0.73, "text": "4"}}

    def on_visible(self):
        if self._tick is None:
            from kivy.clock import Clock
            self._tick = Clock.schedule_interval(lambda dt: self._on_tick(), TICK_SECONDS)
        self._on_tick()

    def on_hidden(self):
        if self._tick is not None:
            self._tick.cancel()
            self._tick = None

    def _on_tick(self):
        self.publish()
        if _FETCH_LOCK.locked() or self.status() != STATUS_OK:
            return
        from screens.Bus.prtapi import CLIENT
        _key, routes, stops, _lat, _lon = self._settings()
        entry = CLIENT.cached_predictions(routes, stops) or {}
        if not should_fetch(time.time() - entry.get("ts", 0), time.localtime().tm_hour):
            return
        if _FETCH_LOCK.acquire(blocking=False):
            threading.Thread(target=self._fetch, daemon=True, name="prt-widget").start()

    def _fetch(self):
        from screens.Bus.prtapi import CLIENT
        key, routes, stops, _lat, _lon = self._settings()
        try:
            CLIENT.ensure_static(key, routes)
            CLIENT.fetch_predictions(key, routes, stops)
        except Exception as e:
            PIHOME_LOGGER.warn(f"PRT widget: refresh failed: {e}")
        finally:
            _FETCH_LOCK.release()
            self.publish()
