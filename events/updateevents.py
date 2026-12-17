"""``update``: check for, install, or restart PiHome through the restart screen.

``{"type": "update", "action": "install"}`` (the default) shows the restart
screen and installs the newest version on this PiHome's channel;
``"action": "check"`` only checks and answers with what it found. ``restart``,
``reboot`` and ``shutdown`` go through the same screen. ``ask`` (default true)
counts down first with a way out; the notification's Install button sends
``false``. See util/updates.py and util/power.py.
"""

from events.pihomeevent import PihomeEvent

_POWER = {"install": "update", "update": "update", "restart": "restart", "reboot": "reboot",
          "shutdown": "shutdown"}


class UpdateEvent(PihomeEvent):
    type = "update"

    def __init__(self, action="install", reason="", ask=True, **kwargs):
        super().__init__()
        self.action = str(action or "install").lower()
        self.reason = reason or ""
        self.ask = ask not in (False, "false", "0", 0)

    def execute(self):
        from util import updates as up
        if self.action == "check":
            # Events run on the main thread: check on a thread, answer with the last result.
            import time
            up.UPDATES.check_now()
            info = up.UPDATES.info or {}
            return {"code": 200, "body": {"status": "success", "message": "Checking. Last: " + up.status_text(up.UPDATES.info, time.time()),
                                          "update": {k: info.get(k) for k in ("state", "label", "count", "titles", "error")}}}
        action = _POWER.get(self.action)
        if action is None:
            return {"code": 400, "body": {"status": "error", "message": "Unknown action: %s" % self.action}}
        from util import power
        reason = (self.reason or "remote") if self.ask else self.reason
        power.request_async(action, reason=reason, ask=self.ask)
        return {"code": 200, "body": {"status": "success", "message": "Restart screen opened: %s" % action}}

    def to_definition(self):
        return {
            "type": self.type,
            "action": self.type_def("option", required=False, label="Do",
                                    options={"install": "Install the update", "check": "Check for an update",
                                             "restart": "Restart PiHome", "reboot": "Reboot the Pi",
                                             "shutdown": "Shut down"}, default="install"),
            "ask": self.type_def("boolean", required=False, label="Count down first"),
        }
