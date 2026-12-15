"""Home chip (wide, pair): the next bus you can make each way, side by side.
Declared as ``prt.pair``. Ignores the preferred direction: it shows both."""

from screens.Bus.widgets.departures_widget import DeparturesWidget, context
from screens.Bus.widgets.payloads import pair_chip


class PairWidget(DeparturesWidget):
    def snapshot(self):
        return self.payload(context(all_directions=True))

    def payload(self, ctx):
        return pair_chip(ctx["rows_fn"](), ctx["now"], ctx["ts"], ctx["colors"])

    def sample(self):
        return {"key": "PRT", "value": "4 min / 11 min", "tone": "good",
                "halves": [{"key": "TO DOWNTOWN", "lead": {"text": "71A", "color": "#D8123A"},
                            "value": "4 min", "sub": "then 19"},
                           {"key": "TO SOUTH SIDE WORKS", "lead": {"text": "75", "color": "#5E9732"},
                            "value": "11 min", "sub": "then 26"}]}
