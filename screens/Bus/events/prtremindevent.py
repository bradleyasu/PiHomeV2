import json

from events.pihomeevent import PihomeEvent


class PrtRemindEvent(PihomeEvent):
    """Tell me when to leave for a PRT bus.

    ``action``: ``arm`` (the next bus you can make, on ``route`` if given),
    ``next`` (the bus after the reminder that just went off: the toast's Next
    bus button) or ``cancel``.
    """

    type = "prt_remind"

    def __init__(self, action="arm", route=None, **kwargs):
        super().__init__()
        self.action = str(action or "arm").lower()
        self.route = str(route).strip().upper() if route else ""

    @staticmethod
    def _ok(message):
        return {"code": 200, "body": {"status": "success", "message": message}}

    @staticmethod
    def _err(code, message):
        return {"code": code, "body": {"status": "error", "message": message}}

    def execute(self):
        from screens.Bus.leave import LEAVE
        from screens.Bus.widgets.departures_widget import context
        if self.action == "cancel":
            LEAVE.cancel()
            return self._ok("Reminder off")
        if self.action not in ("arm", "next"):
            return self._err(400, "action must be arm, next or cancel")
        ctx = context(all_directions=self.action == "next")
        rows = [r for r in ctx["rows_fn"]() if r["catch"] is not None]
        if self.action == "next":
            fired = LEAVE.fired
            if not fired:
                return self._err(404, "No reminder went off yet")
            rows = [r for r in rows if r["rt"] == fired["rt"] and r["dir"].upper() == fired["dir"].upper()]
            for r in rows:                      # the bus after the one we just left for
                later = [d for d in r["deps"] if d["t"] > fired["t"] + 60 and d["t"] >= r["catch"]["t"]]
                if later:
                    r = dict(r, catch=later[0])
                    LEAVE.arm(r)
                    return self._ok("Reminder set for the %s" % (later[0].get("tag") or r["name"]))
            return self._err(404, "No later bus on the %s" % fired["name"])
        if self.route:
            rows = [r for r in rows if r["rt"].upper() == self.route or r["name"].upper() == self.route]
        if not rows:
            return self._err(404, "No bus you can make soon" + (" on the " + self.route if self.route else ""))
        LEAVE.arm(rows[0])
        return self._ok("Reminder set for the %s" % rows[0]["name"])

    def to_json(self):
        return json.dumps({"type": self.type, "action": self.action, "route": self.route})

    def to_definition(self):
        return {
            "type": self.type,
            "action": self.type_def("option", False, "arm, next or cancel",
                                    options=["arm", "next", "cancel"], label="Reminder"),
            "route": self.type_def("string", False, "Only this route (e.g. 71A or 87S)", label="Route"),
        }
