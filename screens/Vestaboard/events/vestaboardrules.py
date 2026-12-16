"""Vestaboard automations: run a PiHome event when the board is changed from its app.

The service reads the board every minute (with "Notice changes from the app"
on in Settings); a message PiHome didn't send counts. ``$text`` in the nested
event is what the board now says.

- ``vestaboard_change_alert``: create or update one (``event``, optional ``id``
  and ``cooldown`` seconds).
- ``vestaboard_change_alerts_list`` / ``vestaboard_change_alert_remove``.
- ``vestaboard_change_test``: run them now, as if the board had just changed.

    {"type": "vestaboard_change_alert",
     "event": {"type": "toast", "message": "New on the board: $text"}}
"""

from events.pihomeevent import PihomeEvent


def _svc():
    from screens.Vestaboard.services import vb_service
    return vb_service


class VestaboardChangeAlertEvent(PihomeEvent):
    type = "vestaboard_change_alert"

    def __init__(self, id=None, change="elsewhere", event=None, cooldown=0, **kwargs):
        super().__init__()
        self.id = id
        self.change = change
        self.event = event
        self.cooldown = cooldown

    def execute(self):
        rule = {"change": "elsewhere", "event": self.event, "cooldown": self.cooldown}
        if self.id:
            rule["id"] = self.id
        return _svc().RULES.upsert(rule)

    def to_definition(self):
        from screens.Vestaboard import vbmodel as m
        return {
            "type": self.type,
            "id": self.type_def("string", False, "Optional id: resend it to update this rule"),
            "change": self.type_def("option", True, "When the board changes",
                                    dict(m.CHANGE_TRIGGERS), label="The Vestaboard"),
            "event": self.type_def("event", True, "The PiHome event to run ($text: the board's words)"),
            "cooldown": self.type_def("integer", False, "Minimum seconds between runs (0 = no limit)"),
        }


class VestaboardChangeAlertsListEvent(PihomeEvent):
    type = "vestaboard_change_alerts_list"

    def __init__(self, **kwargs):
        super().__init__()

    def execute(self):
        return _svc().RULES.list()

    def to_definition(self):
        return {"type": self.type}


class VestaboardChangeAlertRemoveEvent(PihomeEvent):
    type = "vestaboard_change_alert_remove"

    def __init__(self, id=None, **kwargs):
        super().__init__()
        self.id = id

    def execute(self):
        if not self.id:
            return {"code": 400, "body": {"status": "error", "message": "'id' is required"}}
        return _svc().RULES.remove(self.id)

    def to_definition(self):
        try:
            rules = _svc().RULES.list()["body"].get("rules", [])
            options = {r["id"]: r["id"] for r in rules}
        except Exception:
            options = {}
        return {"type": self.type, "id": self.type_def("option", True, "The rule to delete", options)}


class VestaboardChangeTestEvent(PihomeEvent):
    type = "vestaboard_change_test"

    def __init__(self, **kwargs):
        super().__init__()

    def execute(self):
        count = _svc().VESTABOARD.test_change()
        if not count:
            return {"code": 404, "body": {"status": "error",
                                          "message": "No rules for the board changing from its app"}}
        return {"code": 200, "body": {"status": "success", "count": count,
                                      "message": "Ran %d rule(s)" % count}}

    def to_definition(self):
        return {"type": self.type}
