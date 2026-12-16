"""calendar_alert / calendar_alerts_list / calendar_alert_remove: run an event
before a calendar event starts, when it starts, or when it ends."""

from screens.Calendar import calrules as cr
from util.ruleevents import rule_events


def _fields(td):
    return {
        "when": td("option", True, "When to run it", cr.WHEN, label="When"),
        "minutes": td("integer", False, "Before it starts: how many minutes before (default 10)",
                      label="Minutes before", unit="min"),
        "match": td("string", False, "Only events whose title contains these words; empty for any event",
                    label="Title contains"),
        "calendar": td("option", False, "Only events on this calendar", cr.calendar_options(),
                       label="Calendar"),
    }


CalendarAlert, CalendarAlertsList, CalendarAlertRemove = rule_events(
    "calendar", lambda: cr.RULES, _fields, validate=cr.validate,
    doc="Run an event N minutes before a calendar event starts (when: before, minutes), when it starts or "
        "when it ends. match: words in the title; calendar: a calendar id. $title, $start, $location, "
        "$calendar, $minutes.")
