"""Home chip: PRT's service notices for your routes (detours first, amber); hold
it to read them all. Declared as ``prt.notices``. Notices are fetched at most
every 15 minutes while the chip is on screen (the screen shares the cache)."""

import threading
import time

from screens.Bus.widgets.departures_widget import QUIET_HOURS, DeparturesWidget
from screens.Bus.widgets.payloads import notice_chip
from util.homewidgets import STATUS_OK
from util.phlog import PIHOME_LOGGER

NOTICE_REFRESH = 15 * 60


class NoticeWidget(DeparturesWidget):
    def __init__(self):
        super().__init__()
        self._busy = False

    @staticmethod
    def _cached():
        from screens.Bus.prtapi import BULLETINS_CACHE, read_json
        return read_json(BULLETINS_CACHE) or {}

    def snapshot(self):
        from screens.Bus.prtapi import CLIENT
        _key, routes, _stops, _lat, _lon = self._settings()
        entry = self._cached()
        ok = entry.get("routes") == routes
        return notice_chip(entry.get("sb") if ok else None, routes,
                           CLIENT.cached_static().get("colors"), entry.get("ts") if ok else None)

    def sample(self):
        return {"key": "PRT NOTICE", "value": "Detour on Ellsworth Ave", "tone": "warn",
                "lead": {"text": "75", "color": "#5E9732"}}

    def on_action(self, action_id):
        return False

    def _on_tick(self):
        self.publish()
        if self._busy or self.status() != STATUS_OK:
            return
        if QUIET_HOURS[0] <= time.localtime().tm_hour < QUIET_HOURS[1]:
            return
        _key, routes, _stops, _lat, _lon = self._settings()
        entry = self._cached()
        if entry.get("routes") == routes and time.time() - entry.get("ts", 0) < NOTICE_REFRESH:
            return
        self._busy = True
        threading.Thread(target=self._fetch_notices, daemon=True, name="prt-notices").start()

    def _fetch_notices(self):
        from screens.Bus.prtapi import CLIENT
        key, routes, _stops, _lat, _lon = self._settings()
        try:
            if routes:
                CLIENT.bulletins(key, routes)
        except Exception as e:
            PIHOME_LOGGER.warn(f"PRT notices: refresh failed: {e}")
        finally:
            self._busy = False
            self.publish()

