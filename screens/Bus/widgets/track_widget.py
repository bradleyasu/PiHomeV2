"""Home chip (track, two slots): the last stops before yours as dots, with the
bus you'd catch among them. Declared as ``prt.track``. Live: refreshes the
shared bus positions each minute. Hold it for every route, the bell and Later bus."""

from screens.Bus.widgets.departures_widget import DeparturesWidget, leave_actions
from screens.Bus.widgets.payloads import track_chip


class TrackWidget(DeparturesWidget):
    live = True

    def payload(self, ctx):
        from screens.Bus.leave import LEAVE
        rows = ctx["rows_fn"]()
        out = track_chip(rows, ctx["now"], ctx["ts"], ctx["colors"], ctx["vehicles"], ctx["patterns"])
        first = next((r for r in rows if r["catch"] is not None), None)
        if first is not None:
            out["actions"] = leave_actions(LEAVE.is_armed_for(first))
        return out

    def sample(self):
        return {"key": "3 STOPS AWAY", "value": "3 stops away", "tone": "good", "note": "Leave in 4 min",
                "lead": {"text": "71A", "color": "#D8123A"}, "track": {"stops": 7, "at": 3.5}}
