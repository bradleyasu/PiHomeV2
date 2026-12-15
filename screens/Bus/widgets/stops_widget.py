"""Home chip (segments): how many stops away the bus you'd catch is.
Declared as ``prt.stops``. Live: refreshes the shared bus positions each minute."""

from screens.Bus.widgets.departures_widget import DeparturesWidget
from screens.Bus.widgets.payloads import stops_chip


class StopsWidget(DeparturesWidget):
    live = True

    def payload(self, ctx):
        return stops_chip(ctx["rows_fn"](), ctx["now"], ctx["ts"], ctx["colors"], ctx["vehicles"], ctx["patterns"])

    def sample(self):
        return {"key": "STOPS AWAY", "value": "3 stops away", "tone": "good", "total": 6, "done": 3,
                "active": True, "lead": {"text": "71A", "color": "#D8123A"}}
