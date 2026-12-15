import json
from composites.TimerDrawer.timerdrawer import TIMER_DRAWER
from events.pihomeevent import PihomeEvent


class TimerEvent(PihomeEvent):
    type = "timer"
    def __init__(self, label, duration, on_complete = None, alert = False, **kwargs):
        super().__init__()
        self.label = label
        self.duration = duration
        self.on_complete = on_complete
        # With an event, the timer only rings and shows the Done screen when asked.
        self.alert = str(alert).strip().lower() in ("1", "true", "yes")

    def execute(self):
        TIMER_DRAWER.create_timer(self.duration, self.label, self.on_complete, alert=self.alert)
        return {
            "code": 200,
            "body": {"status": "success", "message": "Timer started"}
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
            "label": self.type_def("string"),
            "duration": self.type_def("integer"),
            "on_complete": self.type_def("event", False, label="When it ends"),
            "alert": self.type_def("boolean", False, "With on_complete: also ring and show the Done screen (default: just run the event)",
                                   label="Ring too")
        }