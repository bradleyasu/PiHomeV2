import json

from events.pihomeevent import PihomeEvent
from util.phlog import PIHOME_LOGGER

_ACTIONS = {"reboot": "reboot", "shutdown": "shutdown", "restart_pihome": "restart"}


class RebootEvent(PihomeEvent):
    """Reboot, shut down or restart PiHome, through the restart screen
    (util/power.py): it says what's happening and, with ``ask`` (the default
    for anything sent from elsewhere), counts down with a way out first."""

    type = "reboot"

    def __init__(self, action="reboot", reason="", ask=True, **kwargs):
        super().__init__()
        self.action = action
        self.reason = reason or ""
        self.ask = ask not in (False, "false", "0", 0)

    def execute(self):
        action = _ACTIONS.get(self.action)
        if action is None:
            return {
                "code": 400,
                "body": {"status": "error", "message": "Invalid action: {}".format(self.action)}
            }
        PIHOME_LOGGER.info("RebootEvent: {}".format(self.action))
        from util import power
        reason = (self.reason or "remote") if self.ask else self.reason
        power.request_async(action, reason=reason, ask=self.ask)
        return {
            "code": 200,
            "body": {"status": "success", "message": {"reboot": "System rebooting", "shutdown": "System shutting down",
                                                     "restart": "PiHome app restarting"}[action]}
        }

    def to_json(self):
        return json.dumps({
            "type": self.type,
            "action": self.action
        })

    def to_definition(self):
        return {
            "type": self.type,
            "action": self.type_def("option", required=False, description="System action to perform", options=["reboot", "shutdown", "restart_pihome"]),
        }
