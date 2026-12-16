"""prt_bus_alert / prt_bus_alerts_list / prt_bus_alert_remove: run an event when
a bus on a route is within some stops of your stop."""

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
        "stops": td("integer", True, "Run when the bus is this many stops from your stop (0 = at it)",
                    label="Stops away", unit="stops"),
    }


PrtBusAlert, PrtBusAlertsList, PrtBusAlertRemove = rule_events(
    "prt_bus", lambda: br.RULES, _fields, validate=br.validate,
    doc="Run an event when a bus on a route (direction optional) is within N stops of your stop. "
        "Once per bus. $route, $stops, $minutes, $headsign, $stop.")
