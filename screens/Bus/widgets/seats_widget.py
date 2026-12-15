"""Home chip (progress): how full the bus you'd catch is. Declared as ``prt.seats``."""

from screens.Bus.widgets.departures_widget import DeparturesWidget
from screens.Bus.widgets.payloads import seats_chip


class SeatsWidget(DeparturesWidget):
    def payload(self, ctx):
        return seats_chip(ctx["rows_fn"](), ctx["now"], ctx["ts"], ctx["colors"])

    def sample(self):
        return {"key": "SEATS ON THE 71A", "percent": 20, "caption": "Plenty of seats", "tone": "good"}
