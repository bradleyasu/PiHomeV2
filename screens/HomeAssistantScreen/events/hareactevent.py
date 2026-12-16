import json
from events.pihomeevent import PihomeEvent


class HaReactEvent(PihomeEvent):
    """Create or update a Home Assistant automation.

    When the entity's state changes as ``condition`` says, ``event`` runs:
    ``becomes`` (``state``, exact text), ``changes`` (any real change), ``above``
    or ``below`` (a numeric state crossing ``limit``). ``$state``,
    ``$previous`` and ``$entity`` are filled in. Resend the same ``id`` to
    update; rules persist across restarts (services/homeassistant/harules.py).

    Webhook / task payload example
    ───────────────────────────────
    {
        "type": "hareact",
        "entity_id": "sensor.printer_black_ink",
        "condition": "below",
        "limit": 20,
        "event": {"type": "toast", "message": "Printer ink is low", "level": "warning"}
    }

    The older shape still works: ``state`` alone means "becomes", no state means
    "changes", and the action may be called ``action``.
    """

    type = "hareact"

    def __init__(self, entity_id=None, action=None, state=None, condition=None, limit=None,
                 event=None, id=None, cooldown=0, enabled=True, **kwargs):
        super().__init__()
        self.entity_id = entity_id
        self.state     = state
        self.condition = condition
        self.limit     = limit
        self.event     = event if isinstance(event, dict) else action
        self.id        = id
        self.cooldown  = cooldown
        self.enabled   = enabled

    def execute(self):
        from services.homeassistant.harules import HA_RULES, validate
        rule = {"id": self.id, "entity_id": self.entity_id, "event": self.event,
                "cooldown": self.cooldown or 0, "enabled": self.enabled}
        for key in ("condition", "state", "limit"):
            value = getattr(self, key)
            if value not in (None, ""):
                rule[key] = value
        resp = HA_RULES.upsert(rule, validate=validate)
        if resp["code"] == 200:
            resp["body"]["listener_id"] = resp["body"]["id"]
        return resp

    def to_json(self):
        return json.dumps({
            "type":      self.type,
            "id":        self.id,
            "entity_id": self.entity_id,
            "condition": self.condition,
            "state":     self.state,
            "limit":     self.limit,
            "event":     self.event,
        })

    def _entity_options(self):
        """Build an {entity_id: friendly_name} map from Home Assistant's cached
        states, sorted by the human-readable label.

        The event-builder UI renders a dict-valued `options` field as a Select
        where the dict key is the submitted value (entity_id) and the dict value
        is the displayed label (friendly name).  Returns an empty dict if HA has
        no states available (e.g. not configured / not yet connected)."""
        from services.homeassistant.homeassistant import HOME_ASSISTANT

        states = HOME_ASSISTANT.current_states or {}
        # If the cache is empty but HA is configured, try a one-off live fetch
        # so the dropdown is populated even right after startup.
        if not states and getattr(HOME_ASSISTANT, "ha_is_available", False):
            try:
                states = HOME_ASSISTANT.get_all_states() or {}
            except Exception:
                states = {}

        options = {}
        for entity_id, st in states.items():
            label = entity_id
            if isinstance(st, dict):
                label = st.get("attributes", {}).get("friendly_name") or entity_id
            options[entity_id] = label

        # Sort by label (case-insensitive) for a usable dropdown.
        return dict(sorted(options.items(), key=lambda kv: kv[1].lower()))

    def to_definition(self):
        entity_options = self._entity_options()
        if entity_options:
            entity_field = self.type_def(
                "option", True,
                "HA entity to watch", entity_options, label="Entity",
            )
        else:
            # Fall back to free-text entry when no entities are cached, so the
            # event can still be built while HA is offline.
            entity_field = self.type_def(
                "string", True,
                "HA entity to watch, e.g. binary_sensor.front_door", label="Entity",
            )

        from services.homeassistant.harules import CONDITIONS
        return {
            "type":      self.type,
            "id":        self.type_def("string", False, "Rule id; resend the same id to update it"),
            "entity_id": entity_field,
            "condition": self.type_def("option", True, "What change runs it", CONDITIONS, label="When it"),
            "state":     self.type_def("string", False, "For 'Becomes': the state, e.g. on, off, home",
                                       label="State"),
            "limit":     self.type_def("number", False, "For 'Goes above/below': the number to cross",
                                       label="Limit"),
            "cooldown":  self.type_def("integer", False, "Minimum seconds between runs", unit="s"),
            "event":     self.type_def("event",  True,  "The PiHome event to run", label="Then"),
        }
