"""Schedule automations: run an event at a time of day, or at sunrise/sunset.

An always-on service (manifest ``services``) that checks its rules every 20
seconds. The rules and their timing live in ``schedulemodel.py``; sunrise and
sunset are worked out on the Pi from the home location (util/suntimes.py).
"""

import threading
import time
from datetime import datetime

from screens.Automations import schedulemodel as sm
from util.homeplace import home_location
from util.phlog import PIHOME_LOGGER
from util.rulestore import RuleStore

TICK = 20

RULES = RuleStore(
    key="schedule",
    label="Schedule",
    path="cache/schedule_rules.json",
    describe=sm.describe,
    create_event="schedule_alert",
    icon="schedule",
    category="plan",
    windows=False,          # its rules run at a set time, and "days" is its own field
    examples=[
        {"at": "time", "time": "22:00", "days": "daily",
         "event": {"type": "toast", "message": "Time to wind down", "level": "info", "timeout": 10}},
        {"at": "sunset", "offset": -15, "days": "daily",
         "event": {"type": "brightness", "level": 60}},
    ],
)


class ScheduleService:
    def __init__(self):
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True, name="schedule-rules")
        self._thread.start()

    def _run(self):
        self._stop.wait(10)                 # let the app finish booting
        while not self._stop.is_set():
            try:
                self.check()
            except Exception as e:
                PIHOME_LOGGER.error(f"Schedule: check failed: {e}")
            self._stop.wait(TICK)

    def check(self, now=None):
        now = now or datetime.now().astimezone()
        rules = RULES.list()["body"]["rules"]
        if not rules:
            return 0
        lat, lon = home_location()
        fired = 0
        for rule in rules:
            if not rule.get("enabled", True):
                continue
            due = sm.is_due(rule, now, lat, lon)
            if due is not None and RULES.fire(rule, {"time": sm.clock_text(due.hour, due.minute)}):
                fired += 1
        return fired

    def next_runs(self):
        """{rule id: next run (epoch)} for the list event."""
        now = datetime.now().astimezone()
        lat, lon = home_location()
        out = {}
        for rule in RULES.list()["body"]["rules"]:
            nxt = sm.next_due(rule, now, lat, lon)
            out[rule["id"]] = nxt.timestamp() if nxt else None
        return out

    def shutdown(self):
        self._stop.set()


SCHEDULE_SERVICE = ScheduleService()
