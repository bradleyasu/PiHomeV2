"""schedule_alert / schedule_alerts_list / schedule_alert_remove: run an event
at a time of day or at sunrise/sunset, on chosen days."""

from screens.Automations import schedulemodel as sm
from util.ruleevents import rule_events


def _store():
    from screens.Automations.services.schedule_service import RULES
    return RULES


def _fields(td):
    return {
        "at": td("option", True, "A set time, or the sun", sm.AT, label="At", default="time"),
        "time": td("string", True, "Like 22:00 or 7:30 am", label="Time", show_if={"at": ["time"]}),
        "offset": td("option", True, "How long before or after", sm.OFFSETS,
                     label="Before or after", default="0", show_if={"at": ["sunrise", "sunset"]}),
        "days": td("option", True, "Which days it runs", sm.DAYS, label="Days", default="daily"),
    }


def _next_runs():
    from screens.Automations.services.schedule_service import SCHEDULE_SERVICE
    return {"next": SCHEDULE_SERVICE.next_runs()}


ScheduleAlert, ScheduleAlertsList, ScheduleAlertRemove = rule_events(
    "schedule", _store, _fields, validate=sm.validate, list_extra=_next_runs,
    doc="Run an event at a time of day (at: time + time) or at sunrise/sunset "
        "(at: sunrise|sunset + offset minutes), on days: daily, weekdays, weekends or mon..sun.")
