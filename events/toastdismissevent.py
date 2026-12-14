import json

from events.pihomeevent import PihomeEvent
from util.helpers import get_app


class ToastDismissEvent(PihomeEvent):
    """Dismiss a toast: the one shown with ``id``, the front one, or ``all``."""

    type = "toast_dismiss"

    def __init__(self, id=None, all=False, **kwargs):
        super().__init__()
        self.id = id
        self.all = all

    def execute(self):
        stack = get_app().toast
        if self.all and str(self.all).strip().lower() not in ("0", "false", "no"):
            count = len(stack.queue)
            stack.clear()
            return {"code": 200, "body": {"status": "success", "message": "Dismissed {} toasts".format(count)}}
        done = stack.dismiss_id(self.id) if self.id not in (None, "") else stack.dismiss()
        if not done:
            what = "with id {}".format(self.id) if self.id not in (None, "") else "showing"
            return {"code": 404, "body": {"status": "error", "message": "No toast {}".format(what)}}
        return {"code": 200, "body": {"status": "success", "message": "Toast dismissed"}}

    def to_json(self):
        return json.dumps({"type": self.type, "id": self.id, "all": self.all})

    def to_definition(self):
        return {
            "type": self.type,
            "id": self.type_def("string", required=False, description="Id the toast was shown with (default: the front toast)"),
            "all": self.type_def("boolean", required=False, description="Dismiss every toast"),
        }
