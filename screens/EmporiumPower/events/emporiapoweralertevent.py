from events.pihomeevent import PihomeEvent
from screens.EmporiumPower.services.emporia_service import EMPORIA_SERVICE


class EmporiaPowerAlertEvent(PihomeEvent):
    """Create or update a power-threshold alert rule.

    When the named device's live draw crosses ``limit`` watts (rising or falling
    edge per ``direction``), or with ``direction: "finishes"`` when it has been
    busy above ``limit`` and then quiet for ``quiet`` minutes, the nested
    ``event`` is fired (``$device``, ``$watts``/``$minutes``, ``$limit``). Resending the same
    ``id`` updates the rule; rules persist across restarts.
    """

    type = "emporia_power_alert"

    def __init__(self, id=None, device=None, limit=None, direction="above",
                 cooldown=300, event=None, quiet=None, **kwargs):
        super().__init__()
        self.id = id
        self.device = device
        self.limit = limit
        self.direction = direction
        self.cooldown = cooldown
        self.event = event
        self.quiet = quiet

    def execute(self):
        return EMPORIA_SERVICE.add_or_update_rule({
            "id": self.id,
            "device": self.device,
            "limit": self.limit,
            "direction": self.direction,
            "cooldown": self.cooldown,
            "event": self.event,
            "quiet": self.quiet,
        })

    def _device_field(self):
        """The circuits the service has seen, as choices; typed text before the
        first reading arrives."""
        try:
            names = [r["name"] for r in EMPORIA_SERVICE.get_snapshot().get("rows") or []]
        except Exception:
            names = []
        if not names:
            return self.type_def("string", True,
                                 "Circuit name as shown on the Power screen, or 'Whole Home'",
                                 label="Circuit")
        options = {"Whole Home": "Whole home"}
        options.update({n: n for n in sorted(names, key=str.lower)})
        return self.type_def("option", True, "Circuit to watch, or the whole home",
                             options, label="Circuit")

    def to_definition(self):
        return {
            "type": self.type,
            "id": self.type_def("string", True, "Unique id for this rule (resend the same id to update it)"),
            "device": self._device_field(),
            "direction": self.type_def("option", False,
                                       "Fire when it crosses the limit, or when it finishes running "
                                       "(busy above the limit, then quiet for a few minutes)",
                                       {"above": "Goes above", "below": "Goes below",
                                        "finishes": "Finishes running"},
                                       label="When it"),
            "limit": self.type_def("number", False,
                                   "Threshold in watts. For 'finishes running': busy above this "
                                   "(default 30)", label="Limit", unit="W"),
            "quiet": self.type_def("integer", False,
                                   "Finishes running only: minutes it must stay quiet (default 5)",
                                   label="Quiet for", unit="min"),
            "cooldown": self.type_def("integer", False, "Minimum seconds between fires (default 300)"),
            "event": self.type_def("event", True, "The PiHome event to fire when the threshold is crossed"),
        }
