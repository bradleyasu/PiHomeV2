"""Runs the PRT automations (screens/Bus/busrules.py).

Asleep (no API calls) unless at least one PRT automation is on. Then, outside
quiet hours, every 30 seconds it reads the shared bus caches the Home widgets
use, refreshing predictions when they are over 2 minutes old and bus positions
(once a minute) only while a watched bus is due within 30 minutes.
"""

import threading
import time

from screens.Bus import busrules
from util.phlog import PIHOME_LOGGER

TICK = 30
IDLE = 60
VEHICLE_EVERY = 60
PREDICT_EVERY = 120
FORGET = 2 * 3600


class BusRulesService:
    def __init__(self):
        self._stop = threading.Event()
        self._fired = {}                 # (rule id, vid) -> when
        self._thread = threading.Thread(target=self._run, daemon=True, name="prt-rules")
        self._thread.start()

    def _run(self):
        self._stop.wait(20)
        while not self._stop.is_set():
            wait = IDLE
            try:
                wait = self.check()
            except Exception as e:
                PIHOME_LOGGER.warn(f"PRT automations: {e}")
            self._stop.wait(wait)

    def check(self):
        rules = [r for r in busrules.RULES.list()["body"]["rules"] if r.get("enabled", True)]
        if not rules:
            return IDLE
        from screens.Bus.widgets import departures_widget as dw
        if dw.QUIET_HOURS[0] <= time.localtime().tm_hour < dw.QUIET_HOURS[1]:
            return 300
        from screens.Bus.prtapi import CLIENT

        ctx = dw.context(all_directions=True)
        if time.time() - (ctx["ts"] or 0) > PREDICT_EVERY:
            dw.refresh_predictions(vehicles=False)
            ctx = dw.context(all_directions=True)
        rows = ctx["rows_fn"]()
        now = time.time()
        if not any(busrules.watching(r, rows, now) for r in rules):
            return TICK
        if CLIENT.vehicles_age(ctx["routes"]) > VEHICLE_EVERY:
            dw.refresh_vehicles()
            ctx = dw.context(all_directions=True)
            rows = ctx["rows_fn"]()
        vehicles, patterns = ctx["vehicles"], ctx["patterns"] or {}

        def away(row, dep):
            probe = dict(row, catch=dep)
            return dw.stops_away_for(probe, vehicles, patterns.get(row["rt"]))

        now = time.time()
        for rid_vid in [k for k, t in self._fired.items() if now - t > FORGET]:
            self._fired.pop(rid_vid)
        for rule in rules:
            for row, dep, n in busrules.approaching(rule, rows, now, away):
                key = (rule.get("id"), str(dep["vid"]))
                if key in self._fired:
                    continue
                self._fired[key] = now
                busrules.RULES.fire(rule, busrules.values(row, dep, n, now))
        return TICK

    def shutdown(self):
        self._stop.set()


BUS_RULES_SERVICE = BusRulesService()
