"""Home panel: when to leave for the next PRT bus, where that bus is, and the
next other routes.

Declared in ``screens/Bus/manifest.json`` as ``prt.panel`` (``"size": "panel"``).
Shares the prediction cache, refresh budget and fetch lock with the PRT chips.
On top of those, while the panel is on screen it fetches live positions for the
one route you'd catch, at most once a minute, to say how many stops away it is.
"""

import threading
import time

from screens.Bus.widgets.departures_widget import (
    QUIET_HOURS, DeparturesWidget, panel_chip)
from util.homewidgets import STATUS_OK
from util.phlog import PIHOME_LOGGER

VEHICLE_REFRESH = 60         # seconds between live-position fetches while shown
VEHICLE_MAX_AGE = 150        # older positions aren't drawn


class PanelWidget(DeparturesWidget):
    def __init__(self):
        super().__init__()
        self._veh = None             # (route, fetched at, vehicles)
        self._veh_busy = False

    def _inputs(self):
        from screens.Bus.prtapi import CLIENT
        _key, routes, stops, lat, lon = self._settings()
        entry = CLIENT.cached_predictions(routes, stops) or {}
        return entry, CLIENT.cached_static(), lat, lon

    def _first_route(self, entry, static, lat, lon):
        from screens.Bus import prtboard as board
        from screens.Bus.prtapi import stop_index
        rows = board.leave_rows(entry.get("prd"), stop_index(static), lat, lon, time.time())
        return next((r["rt"] for r in rows if r["catch"] is not None), None)

    def snapshot(self):
        from screens.Bus.prtapi import patterns_for, stop_index
        entry, static, lat, lon = self._inputs()
        now = time.time()
        vehicles = patterns = None
        if self._veh and now - self._veh[1] <= VEHICLE_MAX_AGE:
            vehicles, patterns = self._veh[2], patterns_for(static, self._veh[0])
        return panel_chip(entry.get("prd"), stop_index(static), lat, lon, now, entry.get("ts"),
                          static.get("colors"), vehicles, patterns)

    def sample(self):
        return {"key": "PRT - LEAVE IN", "badge": {"text": "Live", "tone": "good"}, "tone": "good",
                "hero": "13", "hero_unit": "min", "lead": {"text": "75", "color": "#5E9732"},
                "title": "South Side Works", "subtitle": "7 min walk - bus empty",
                "track": {"stops": 5, "at": 0.5, "left": "Bus is 4 stops away", "right": "Your stop"},
                "rows": [{"lead": {"text": "87", "color": "#FB67B1"}, "label": "Downtown",
                          "value": "21 min", "sub": "leave in"},
                         {"lead": {"text": "71A", "color": "#D8123A"}, "label": "Oakland",
                          "value": "34 min", "sub": "leave in"}]}

    def on_hidden(self):
        super().on_hidden()
        self._veh = None

    def _on_tick(self):
        super()._on_tick()
        hour = time.localtime().tm_hour
        if self._veh_busy or self.status() != STATUS_OK or QUIET_HOURS[0] <= hour < QUIET_HOURS[1]:
            return
        if self._veh and time.time() - self._veh[1] < VEHICLE_REFRESH:
            return
        entry, static, lat, lon = self._inputs()
        rt = self._first_route(entry, static, lat, lon)
        if rt is None:
            return
        self._veh_busy = True
        threading.Thread(target=self._fetch_vehicles, args=(rt,), daemon=True, name="prt-panel").start()

    def _fetch_vehicles(self, rt):
        from screens.Bus.prtapi import CLIENT
        key = self._settings()[0]
        try:
            self._veh = (rt, time.time(), CLIENT.vehicles(key, rt))
        except Exception as e:
            PIHOME_LOGGER.warn(f"PRT panel: vehicles failed: {e}")
        finally:
            self._veh_busy = False
            self.publish()
