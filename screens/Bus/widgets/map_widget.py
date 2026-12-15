"""Home panel: your bus on a small map of its route, your stop, and when to
leave. Declared as ``prt.map``. Live: refreshes the shared bus positions each
minute while shown; the route shape comes from the weekly cache."""

from screens.Bus.widgets.departures_widget import DeparturesWidget
from screens.Bus.widgets.payloads import map_panel


class MapWidget(DeparturesWidget):
    live = True

    def payload(self, ctx):
        return map_panel(ctx["rows_fn"](), ctx["now"], ctx["ts"], ctx["colors"], ctx["vehicles"], ctx["patterns"])

    def sample(self):
        line = [[0, 0], [10, 2], [18, 9], [26, 11], [34, 18], [42, 19], [50, 21], [58, 27], [66, 28], [76, 32]]
        return {"key": "PRT - YOUR BUS", "badge": {"text": "Live", "tone": "good"}, "tone": "good",
                "hero": "4", "hero_unit": "min", "lead": {"text": "71A", "color": "#D8123A"},
                "title": "Downtown", "subtitle": "3 stops away, next in 15",
                "map": {"lines": [{"points": line, "color": "#D8123A"}],
                        "marks": [{"at": p, "kind": "stop"} for p in line[1:7]] +
                                 [{"at": line[7], "kind": "place", "label": "You"},
                                  {"at": [22, 10], "kind": "vehicle", "color": "#D8123A", "label": "71A"}]}}
