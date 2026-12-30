"""Runs the PRT automations (screens/Bus/busrules.py).

Asleep (no API calls) unless at least one PRT automation is on. Then, outside
quiet hours, every 30 seconds it reads the shared bus caches the Home widgets
use, refreshing predictions when they are over 2 minutes old and bus positions
(once a minute) only while a stops-away rule watches a bus due within 30
minutes. Minutes-away rules need predictions only. busrules.Tracker keeps
each bus's last reading between checks, so a skipped limit still runs.
"""

import threading
import time

from screens.Bus import busrules
from util.phlog import PIHOME_LOGGER

TICK = 30
IDLE = 60
VEHICLE_EVERY = 60
PREDICT_EVERY = 120


class BusRulesService:
    def __init__(self):
        self._stop = threading.Event()
        self._tracker = busrules.Tracker()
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
        lt = time.localtime()
        rules = [r for r in busrules.RULES.list()["body"]["rules"]
                 if r.get("enabled", True) and busrules.in_hours(r, lt.tm_hour * 60 + lt.tm_min)]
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
        watched = [r for r in rules if busrules.watching(r, rows, now)]
        if any(busrules.needs_positions(r) for r in watched) \
                and CLIENT.vehicles_age(ctx["routes"]) > VEHICLE_EVERY:
            dw.refresh_vehicles()
            ctx = dw.context(all_directions=True)
            rows = ctx["rows_fn"]()
        vehicles, patterns = ctx["vehicles"], ctx["patterns"] or {}

        def away(row, dep):
            probe = dict(row, catch=dep)
            return dw.stops_away_for(probe, vehicles, patterns.get(row["rt"]), passed=busrules.PASSED)

        now = time.time()
        self._tracker.keep({str(r.get("id") or "") for r in rules})
        for rule in rules:
            for _row, _dep, vals in self._tracker.step(rule, rows, now, away):
                busrules.RULES.fire(rule, vals)
        return TICK

    def shutdown(self):
        self._stop.set()


BUS_RULES_SERVICE = BusRulesService()
