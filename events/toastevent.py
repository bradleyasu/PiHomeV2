import json

from events.pihomeevent import PihomeEvent
from util.helpers import get_app

_EXTRAS = ("title", "icon", "id", "progress", "action", "event", "keep")


class ToastEvent(PihomeEvent):
    """Show a short-lived toast. Only ``message`` is required.

    Optional: ``title`` (small key line), ``icon`` (MaterialIcons name),
    ``id`` (the same id updates that toast in place), ``progress`` (0-100 or
    "spin"), ``action`` + ``event`` (a button that fires the event), ``keep``
    (also file it in the Notification Center). ``timeout`` is seconds (0 =
    until tapped); it defaults to 5, or to staying put while there is progress.
    """

    type = "toast"

    def __init__(self, message, level="info", timeout=None, title=None, icon=None, id=None,
                 progress=None, action=None, event=None, keep=False, **kwargs):
        super().__init__()
        self.message = message
        self.level = level
        self.timeout = timeout
        self.title = title
        self.icon = icon
        self.id = id
        self.progress = progress
        self.action = action
        self.event = event
        self.keep = keep

    def _extras(self):
        return {k: getattr(self, k) for k in _EXTRAS if getattr(self, k) not in (None, "", False)}

    def execute(self):
        if not self.message:
            return {"code": 400, "body": {"status": "error", "message": "message is required"}}
        success = get_app().show_toast(self.message, self.level, self.timeout, **self._extras())
        if not success:
            return {
                "code": 400,
                "body": {"status": "error", "message": "Failed to display toast"}
            }
        body = {"status": "success", "message": "Toast displayed"}
        if self.id:
            body["id"] = self.id
        return {"code": 200, "body": body}

    def to_json(self):
        data = {"type": self.type, "message": self.message, "level": self.level, "timeout": self.timeout}
        data.update(self._extras())
        return json.dumps(data)

    def to_definition(self):
        return {
            "type": self.type,
            "message": self.type_def("string", required=True, description="The toast message text"),
            "level": self.type_def("option", required=False, description="Toast tone (warn, danger and done are accepted as aliases)", options=["info", "success", "warning", "error"]),
            "timeout": self.type_def("number", required=False, description="Seconds to show it; 0 keeps it until tapped (default 5, or until replaced while there is progress)"),
            "title": self.type_def("string", required=False, description="Small key line above the message"),
            "icon": self.type_def("string", required=False, description="MaterialIcons name, e.g. print (defaults to the tone's icon)"),
            "id": self.type_def("string", required=False, description="Sending the same id again updates that toast in place"),
            "progress": self.type_def("string", required=False, description="0-100 for a progress bar, or spin"),
            "action": self.type_def("string", required=False, description="Button label for event (default Open)"),
            "event": self.type_def("object", required=False, description="PiHome event fired when the button is tapped"),
            "keep": self.type_def("boolean", required=False, description="Also file it in the Notification Center"),
        }
