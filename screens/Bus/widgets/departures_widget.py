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


def departures_chip(prd, stops, home_lat, home_lon, now, fetched_at):
    """Map cached predictions to a ``stat`` payload. Pure, unit-tested."""
    from screens.Bus import prtboard as board

    if fetched_at is None:
        return {"key": "PRT", "value": "--", "tone": "default"}
    for row in board.leave_rows(prd, stops, home_lat, home_lon, now):
        if row["catch"] is None:
            continue
        key = "%s to %s" % (row["name"], row["headsign"])
        value = "Leave now" if row["leave"] <= 0 else "Leave in %d min" % row["leave"]
        fresh = now - fetched_at <= LIVE_MAX_AGE
        tone = "warn" if row["catch"]["delayed"] else ("good" if fresh else "default")
        return {"key": key, "value": value, "tone": tone}
    return {"key": "PRT", "value": "No buses soon", "tone": "default"}


def should_fetch(cache_age, hour):
    """Whether the chip may fetch now. Pure, unit-tested."""
    if QUIET_HOURS[0] <= hour < QUIET_HOURS[1]:
        return False
    return cache_age >= REFRESH


class DeparturesWidget(HomeWidgetProvider):
    def __init__(self):
        self._tick = None
        self._fetching = False

    @staticmethod
    def _settings():
        from screens.Bus.prtapi import settings
        return settings(CONFIG)

    def status(self):
        key, _routes, stops, _lat, _lon = self._settings()
        return STATUS_OK if key and stops else STATUS_NEEDS_SETUP

    def snapshot(self):
        from screens.Bus.prtapi import CLIENT, stop_index
        _key, routes, stops, lat, lon = self._settings()
        entry = CLIENT.cached_predictions(routes, stops) or {}
        return departures_chip(entry.get("prd"), stop_index(CLIENT.cached_static()), lat, lon,
                               time.time(), entry.get("ts"))

    def sample(self):
        return {"key": "87 to Lawrenceville", "value": "Leave in 4 min", "tone": "good"}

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
        if self._fetching or self.status() != STATUS_OK:
            return
        from screens.Bus.prtapi import CLIENT
        _key, routes, stops, _lat, _lon = self._settings()
        entry = CLIENT.cached_predictions(routes, stops) or {}
        if not should_fetch(time.time() - entry.get("ts", 0), time.localtime().tm_hour):
            return
        self._fetching = True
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
            self._fetching = False
            self.publish()
