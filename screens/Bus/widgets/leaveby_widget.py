"""Home panel: the clock time to leave for your bus, two backups, and Remind me
/ Later bus buttons. Declared as ``prt.leaveby`` (made for the Morning layout)."""

from screens.Bus.widgets.departures_widget import DeparturesWidget
from screens.Bus.widgets.payloads import leaveby_panel


class LeaveByWidget(DeparturesWidget):
    def payload(self, ctx):
        from screens.Bus.leave import LEAVE
        rows = ctx["rows_fn"]()
        first = next((r for r in rows if r["catch"] is not None), None)
        return leaveby_panel(rows, ctx["now"], ctx["ts"], ctx["colors"], LEAVE.is_armed_for(first))

    def sample(self):
        return {"key": "PRT - LEAVE BY", "badge": {"text": "Live", "tone": "good"}, "tone": "good",
                "hero": "8:12", "lead": {"text": "71A", "color": "#D8123A"}, "title": "Downtown",
                "subtitle": "Bus 8:21, 6 min walk",
                "rows": [{"lead": {"text": "75", "color": "#5E9732"}, "label": "South Side Works",
                          "value": "Leave 8:19"},
                         {"lead": {"text": "71A", "color": "#D8123A"}, "label": "Downtown, next",
                          "value": "Leave 8:27"}],
                "actions": [{"id": "remind", "icon": "notifications", "label": "Remind me", "primary": True},
                            {"id": "skip", "icon": "arrow_forward", "label": "Later bus"}]}
