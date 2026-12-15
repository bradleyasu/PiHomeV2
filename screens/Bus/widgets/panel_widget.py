"""Home panel: when to leave for the next PRT bus, where that bus is, and the
next other routes.

Declared in ``screens/Bus/manifest.json`` as ``prt.panel`` (``"size": "panel"``).
Shares the prediction cache, refresh budget and fetch lock with the PRT chips.
While the panel is on screen it refreshes the shared bus positions once a
minute, to say how many stops away your bus is.
"""

from screens.Bus.widgets.departures_widget import DeparturesWidget, panel_chip


class PanelWidget(DeparturesWidget):
    live = True              # bus positions each minute, for the stop track

    def payload(self, ctx):
        return panel_chip(ctx["prd"], ctx["stops"], ctx["lat"], ctx["lon"], ctx["now"], ctx["ts"],
                          ctx["colors"], ctx["vehicles"], ctx["patterns"], **ctx["opts"])

    def sample(self):
        return {"key": "PRT - LEAVE IN", "badge": {"text": "Live", "tone": "good"}, "tone": "good",
                "hero": "13", "hero_unit": "min", "lead": {"text": "75", "color": "#5E9732"},
                "title": "South Side Works", "subtitle": "7 min walk - bus empty",
                "track": {"stops": 5, "at": 0.5, "left": "Bus is 4 stops away", "right": "Your stop"},
                "rows": [{"lead": {"text": "87", "color": "#FB67B1"}, "label": "Downtown",
                          "value": "21 min", "sub": "leave in"},
                         {"lead": {"text": "71A", "color": "#D8123A"}, "label": "Oakland",
                          "value": "34 min", "sub": "leave in"}]}
