"""weather_alert / weather_alerts_list / weather_alert_remove: run an event
when rain is coming, or the temperature, wind or UV crosses a limit."""

from services.weather import weatherrules as wr
from util.ruleevents import rule_events


def _fields(td):
    return {
        "when": td("option", True, "What to watch", wr.WHEN, label="When"),
        "limit": td("number", False, "The limit: degrees F, mph, UV index, or for rain the chance in % "
                                     "(default 50)", label="Limit"),
        "hours": td("option", False, "Rain only: how far ahead to look", wr.HOURS, label="Rain"),
    }


WeatherAlert, WeatherAlertsList, WeatherAlertRemove = rule_events(
    "weather", lambda: wr.RULES, _fields, validate=wr.validate, wait_default=3600,
    doc="Run an event when rain or snow is likely soon (when: rain, limit: chance %, hours) or when the "
        "temperature, wind or UV index crosses a limit. Fires once per crossing. $chance, $when, $value, $temp.")
