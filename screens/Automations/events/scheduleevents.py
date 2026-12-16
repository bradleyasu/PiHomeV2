"""schedule_alert / schedule_alerts_list / schedule_alert_remove: run an event
at a time of day or at sunrise/sunset, on chosen days."""

from screens.Automations import schedulemodel as sm
from util.ruleevents import rule_events


def _store():
    from screens.Automations.services.schedule_service import RULES
    return RULES


def _fields(td):
    return {
        "at": td("option", True, "A set time, or the sun", sm.AT, label="At"),
        "time": td("string", False, "For a set time: like 22:00 or 7:30 am", label="Time"),
        "offset": td("option", False, "For sunrise or sunset: how long before or after", sm.OFFSETS,
                     label="Sunrise or sunset"),
        "days": td("option", True, "Which days it runs", sm.DAYS, label="Days"),
    }


def _next_runs():
    from screens.Automations.services.schedule_service import SCHEDULE_SERVICE
    return {"next": SCHEDULE_SERVICE.next_runs()}


ScheduleAlert, ScheduleAlertsList, ScheduleAlertRemove = rule_events(
    "schedule", _store, _fields, validate=sm.validate, list_extra=_next_runs,
    doc="Run an event at a time of day (at: time + time) or at sunrise/sunset "
        "(at: sunrise|sunset + offset minutes), on days: daily, weekdays, weekends or mon..sun.")
