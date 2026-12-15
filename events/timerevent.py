import json
from composites.TimerDrawer.timerdrawer import TIMER_DRAWER
from events.pihomeevent import PihomeEvent


class TimerEvent(PihomeEvent):
    type = "timer"
    def __init__(self, label, duration, on_complete = None, alert = False, id = None, **kwargs):
        super().__init__()
        # Optional: a running timer with the same id is updated (restarted with
        # these settings) instead of a second one being added.
        self.id = id
        self.label = label
        self.duration = duration
        self.on_complete = on_complete
        # With an event, the timer only rings and shows the Done screen when asked.
        self.alert = str(alert).strip().lower() in ("1", "true", "yes")

    def execute(self):
        try:
            duration = int(float(self.duration))
        except (TypeError, ValueError):
            return {"code": 400, "body": {"status": "error", "message": "'duration' must be seconds"}}
        timer, updated = TIMER_DRAWER.start_or_update(duration, self.label, self.on_complete,
                                                      alert=self.alert, id=self.id)
        return {
            "code": 200,
            "body": {"status": "success", "message": "Timer updated" if updated else "Timer started",
                     "id": timer.id, "updated": updated}
        }


    def __str__(self) -> str:
        return "TimerEvent: {} - {}".format(self.label, self.duration)

    def to_json(self):
        return json.dumps({
            "type": self.type,
            "label": self.label,
            "duration": self.duration
        })

    def to_definition(self):
        return {
            "type": self.type,
            "id": self.type_def("string", False, "Optional id; sending the same id again updates that timer instead of adding one"),
            "label": self.type_def("string"),
            "duration": self.type_def("integer"),
            "on_complete": self.type_def("event", False, label="When it ends"),
            "alert": self.type_def("boolean", False, "With on_complete: also ring and show the Done screen (default: just run the event)",
                                   label="Ring too")
        }