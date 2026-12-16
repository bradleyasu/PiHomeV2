import json

from components.Msgbox import alertmodel as am
from components.Msgbox.msgbox import MSGBOX_FACTORY
from events.pihomeevent import PihomeEvent


class AlertEvent(PihomeEvent):
    """An alert: a sheet for questions, errors and warnings; news that only says
    OK (info, success) drops in at the top. See components/Msgbox."""
    type = "alert"

    def __init__(self, title, message, timeout=0, level=am.INFO, buttons=am.OK, on_yes=None,
                 on_no=None, yes_label=None, no_label=None, source=None, timeout_answer=None,
                 **kwargs):
        super().__init__()
        self.timeout = timeout
        self.title = title
        self.message = message
        self.level = level
        self.buttons = buttons
        self.on_yes = on_yes
        self.on_no = on_no
        self.yes_label = yes_label
        self.no_label = no_label
        self.source = source
        self.timeout_answer = timeout_answer

    def execute(self):
        MSGBOX_FACTORY.show(self.title, self.message, self.timeout, self.level, self.buttons,
                            self.on_yes, self.on_no, yes_label=self.yes_label,
                            no_label=self.no_label, source=self.source,
                            timeout_answer=self.timeout_answer)
        return {
            "code": 200,
            "body": {"status": "success", "message": "Alert displayed"}
        }

    def to_json(self):
        out = {
            "type": self.type,
            "title": self.title,
            "message": self.message,
            "timeout": self.timeout,
            "level": self.level,
            "buttons": self.buttons,
            "on_yes": self.on_yes,
            "on_no": self.on_no,
        }
        for key in ("yes_label", "no_label", "source", "timeout_answer"):
            if getattr(self, key):
                out[key] = getattr(self, key)
        return json.dumps(out)

    def to_definition(self):
        return {
            "type": self.type,
            "title": self.type_def("string"),
            "message": self.type_def("string"),
            "timeout": self.type_def("integer"),
            "level": self.type_def("option", True, "0: Error, 1: Warning, 2: Info, 3: Success", {0: "Error", 1: "Warning", 2: "Info", 3: "Success"}),
            "buttons": self.type_def("option", True, "0: OK, 1: Yes/No", {0: "OK", 1: "Yes/No"}),
            "on_yes": self.type_def("event", False, label="If yes"),
            "on_no": self.type_def("event", False, label="If no"),
            "yes_label": self.type_def("string", False, "Words on the Yes (or OK) button", hidden=True),
            "no_label": self.type_def("string", False, "Words on the No button", hidden=True),
            "source": self.type_def("string", False, "A small line above the title: who sent it", hidden=True),
            "timeout_answer": self.type_def("option", False, "What a question's timeout counts as", {"": "Nothing", "yes": "Yes", "no": "No"}, hidden=True),
        }
