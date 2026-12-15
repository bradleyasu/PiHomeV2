"""Home chip (stat): when to leave for the next three buses on the route you'd
catch. Declared as ``prt.next3``."""

from screens.Bus.widgets.departures_widget import DeparturesWidget
from screens.Bus.widgets.payloads import next_route_chip


class NextRouteWidget(DeparturesWidget):
    def payload(self, ctx):
        return next_route_chip(ctx["rows_fn"](), ctx["now"], ctx["ts"], ctx["colors"])

    def sample(self):
        return {"key": "LEAVE FOR THE 71A", "value": "4, 19, 34 min", "tone": "good"}
