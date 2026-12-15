"""Home widget (wide): every PRT departure in the next hour, on a timeline.

Declared in ``screens/Bus/manifest.json`` as ``prt.timeline``. Shares the
prediction cache, refresh budget and fetch lock with the "Leave for the bus"
chip (``departures_widget``); only the payload differs.
"""

from screens.Bus.widgets.departures_widget import DeparturesWidget, timeline_chip


class TimelineWidget(DeparturesWidget):
    def payload(self, ctx):
        return timeline_chip(ctx["prd"], ctx["stops"], ctx["lat"], ctx["lon"], ctx["now"], ctx["ts"],
                             ctx["colors"], **ctx["opts"])

    def sample(self):
        return {"key": "NEXT HOUR AT YOUR STOPS", "note": "shaded: your walk", "shade": 6, "ticks": 4,
                "range": [0, 60], "tone": "good",
                "marks": [{"at": 4, "label": "75", "color": "#5E9732"},
                          {"at": 18, "label": "75", "color": "#5E9732"},
                          {"at": 26, "label": "87", "color": "#FB67B1"},
                          {"at": 39, "label": "71A", "color": "#D8123A"},
                          {"at": 52, "label": "87", "color": "#FB67B1"}]}
