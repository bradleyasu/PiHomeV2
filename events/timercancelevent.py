from events.pihomeevent import PihomeEvent


class TimerCancelEvent(PihomeEvent):
    """Cancel the running timer with this id (set by the timer event's ``id``).

        {"type": "timer_cancel", "id": "laundry"}
    """

    type = "timer_cancel"

    def __init__(self, id=None, **kwargs):
        super().__init__()
        self.id = id

    def execute(self):
        from composites.TimerDrawer.timerdrawer import TIMER_DRAWER
        if not self.id:
            return {"code": 400, "body": {"status": "error", "message": "'id' is required"}}
        timer = TIMER_DRAWER.find(self.id)
        if timer is None:
            return {"code": 404, "body": {"status": "error",
                                          "message": "No running timer with id '%s'" % self.id}}
        TIMER_DRAWER.cancel(timer)
        return {"code": 200, "body": {"status": "success", "message": "Timer cancelled", "id": timer.id}}

    def to_definition(self):
        return {"type": self.type,
                "id": self.type_def("string", True, "The id the timer was started with")}
