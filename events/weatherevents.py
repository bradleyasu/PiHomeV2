"""weather_alert / weather_alerts_list / weather_alert_remove: run an event
when rain or snow is coming, when snow or rain adds up to some inches, or when
the temperature, wind or UV crosses a limit."""

from services.weather import weatherrules as wr
from util.ruleevents import rule_events


def _fields(td):
    return {
        "when": td("option", True, "What to watch", wr.WHEN, label="When", default="rain"),
        "chance": td("number", False, "The chance of it, in %% (default %d)" % wr.DEFAULT_CHANCE,
                     label="Chance", unit="%", default=str(wr.DEFAULT_CHANCE),
                     show_if={"when": list(wr.CHANCE)}),
        "within": td("option", False, "How far ahead to look", wr.HOURS, label="Coming",
                    default="1", show_if={"when": list(wr.CHANCE)}),
        "amount": td("number", False, "Inches forecast (default 3 for snow, 1 for rain)",
                     label="Amount", unit="in", show_if={"when": list(wr.TOTAL)}),
        "span": td("option", False, "Add it up over the next", wr.SPAN, label="Over",
                   default=wr.DEFAULT_SPAN, show_if={"when": list(wr.TOTAL)}),
        "limit": td("number", False, "Degrees F, mph or UV index", label="Limit",
                    show_if={"when": list(wr.READING)}),
    }


WeatherAlert, WeatherAlertsList, WeatherAlertRemove = rule_events(
    "weather", lambda: wr.RULES, _fields, validate=wr.validate, wait_default=3600,
    doc="Run an event when rain or snow is likely soon (when: rain or snow, chance: %, within: 1-24 hours), "
        "when snow or rain is forecast to add up to some inches (when: snow_total or rain_total, "
        "amount: inches, span: 6/12/24/48 hours), or when the temperature, wind or UV index crosses "
        "a limit (limit). Fires once per crossing. $chance, $when, $amount, $hours, $value, $temp.")
