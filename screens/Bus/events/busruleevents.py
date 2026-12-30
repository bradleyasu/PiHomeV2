"""prt_bus_alert / prt_bus_alerts_list / prt_bus_alert_remove: run an event when
a bus on a route is within some stops, or minutes, of your stop."""

from screens.Bus import busrules as br
from util.ruleevents import rule_events


def _route_field(td):
    routes = br.route_options()
    if routes:
        return td("option", True, "The route to watch", routes, label="Route")
    return td("string", True, "The route to watch, as in PRT settings (e.g. 71A)", label="Route")


def _fields(td):
    return {
        "route": _route_field(td),
        "direction": td("option", False, "Which way it is going", br.DIRECTIONS, label="Direction"),
        "by": td("option", False, "Count how far the bus is in stops or in minutes", br.MEASURES,
                 label="When it is", default="stops"),
        "stops": td("integer", True, "Run when the bus is this many stops from your stop (0 = at it)",
                    label="Stops away", unit="stops", show_if={"by": ["stops"]}),
        "minutes": td("integer", True, "Run when the bus is due at your stop in this many minutes "
                      "(0 = due now), up to %d" % br.MAX_MINUTES,
                      label="Minutes away", unit="min", show_if={"by": ["minutes"]}),
        "hours": td("option", False, "Run at any time, or only between two times of day", br.HOURS,
                    label="Only between times", default=""),
        "start": td("string", True, "From this time, like 7:00 am or 16:30", label="From",
                    show_if={"hours": ["between"]}),
        "end": td("string", True, "Until this time, like 9:00 am (may be after midnight)", label="Until",
                  show_if={"hours": ["between"]}),
    }


PrtBusAlert, PrtBusAlertsList, PrtBusAlertRemove = rule_events(
    "prt_bus", lambda: br.RULES, _fields, validate=br.validate,
    doc="Run an event when a bus on a route (direction optional) is within N stops (by: stops) or "
        "N minutes (by: minutes) of your stop. Once per bus trip, and late (0 stops, 0 minutes) if "
        "it went past your stop between checks. Optional hours: between, with start and end "
        "times (7:00 am, 17:30), to run only then. $route, $stops, $minutes, $headsign, $stop.")
