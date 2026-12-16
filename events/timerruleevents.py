"""timer_alert / timer_alerts_list / timer_alert_remove: run an event when a
timer finishes (any timer, or ones whose name contains some words)."""

from services.timers import timerrules as tr
from util.ruleevents import rule_events


def _fields(td):
    return {"match": td("string", False, "Only timers whose name contains these words; empty for any timer",
                        label="Name contains")}


TimerAlert, TimerAlertsList, TimerAlertRemove = rule_events(
    "timer", lambda: tr.RULES, _fields, validate=tr.validate,
    doc="Run an event when a timer finishes. match: words in the timer's name (empty = any). $label, $minutes.")
