import json
from events.pihomeevent import PihomeEvent


class AirPlayReactEvent(PihomeEvent):
    """Create or update an AirPlay automation.

    When AirPlay playback starts or stops (depending on the trigger), the
    event runs. Resend the same ``id`` to update; rules persist across restarts
    (services/airplay/airplayrules.py).

    Webhook / task payload example
    ───────────────────────────────
    {
        "type": "airplay_react",
        "trigger": "on_start",
        "event": {
            "type": "toast",
            "message": "AirPlay started!",
            "level": "info",
            "timeout": 5
        }
    }
    """

    type = "airplay_react"

    def __init__(self, trigger=None, event=None, id=None, cooldown=0, enabled=True, action=None, **kwargs):
        super().__init__()
        self.trigger  = trigger  # "on_start" or "on_stop"
        self.event    = event if isinstance(event, dict) else action
        self.id       = id
        self.cooldown = cooldown
        self.enabled  = enabled

    def execute(self):
        from services.airplay.airplayrules import AIRPLAY_RULES, validate
        resp = AIRPLAY_RULES.upsert({"id": self.id, "trigger": self.trigger, "event": self.event,
                                     "cooldown": self.cooldown or 0, "enabled": self.enabled},
                                    validate=validate)
        if resp["code"] == 200:
            resp["body"]["listener_id"] = resp["body"]["id"]
        return resp

    def to_json(self):
        return json.dumps({
            "type":    self.type,
            "trigger": self.trigger,
            "event":   self.event,
        })

    def to_definition(self):
        return {
            "type":    self.type,
            "id":      self.type_def("string", False, "Rule id; resend the same id to update it"),
            "trigger": self.type_def("option", True, "When to fire: 'on_start' or 'on_stop'",
                                     {"on_start": "Starts playing", "on_stop": "Stops playing"},
                                     label="AirPlay"),
            "cooldown": self.type_def("integer", False, "Minimum seconds between runs", unit="s"),
            "event":   self.type_def("event",  True, "The PiHome event to run ($title, $artist, $album)",
                                     label="Then"),
        }
