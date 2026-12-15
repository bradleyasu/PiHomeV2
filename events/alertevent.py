
import json
from components.Msgbox.msgbox import MSGBOX_BUTTONS, MSGBOX_FACTORY, MSGBOX_TYPES
from composites.TimerDrawer.timerdrawer import TIMER_DRAWER
from events.pihomeevent import PihomeEvent
from interface.pihomescreenmanager import PIHOME_SCREEN_MANAGER


class AlertEvent(PihomeEvent):
    type = "alert"
    def __init__(self, title, message, timeout = 0, level = MSGBOX_TYPES["INFO"], buttons = MSGBOX_BUTTONS["OK"], on_yes = None, on_no = None, **kwargs):
        super().__init__()
        self.timeout = timeout
        self.title = title
        self.message = message
        self.level = level
        self.buttons = buttons
        self.on_yes = on_yes
        self.on_no = on_no


    def execute(self):
        MSGBOX_FACTORY.show(self.title, self.message, self.timeout, self.level, self.buttons, self.on_yes, self.on_no)
        return {
            "code": 200,
            "body": {"status": "success", "message": "Alert displayed"}
        }


    def to_json(self):
        return json.dumps({
            "type": self.type,
            "title": self.title,
            "message": self.message,
            "timeout": self.timeout,
            "type": self.type,
            "buttons": self.buttons,
            "on_yes": self.on_yes,
            "on_no": self.on_no
        })

    def to_definition(self):
        return {
            "type": self.type,
            "title": self.type_def("string"),
            "message": self.type_def("string"),
            "timeout": self.type_def("integer"),
            "level": self.type_def("option", True, "0: Error, 1: Warning, 2: Info, 3: Success", {0: "Error", 1: "Warning", 2: "Info", 3: "Success"}),
            "buttons": self.type_def("option", True, "0: OK, 1: Yes/No", {0: "OK", 1: "Yes/No"}),
            "on_yes": self.type_def("event", False, label="If yes"),
            "on_no": self.type_def("event", False, label="If no")
        }