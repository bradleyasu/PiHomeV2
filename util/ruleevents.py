"""The create / list / remove events for a RuleStore, made once.

Every trigger source answers the same three events (see CLAUDE.md, "Event
naming convention"): ``<prefix>_alert`` creates or updates a rule (resend the
same ``id`` to update), ``<prefix>_alerts_list`` lists them and
``<prefix>_alert_remove`` deletes one. Only the trigger's own fields differ, so a
source declares those and gets the three classes:

    ScheduleAlert, ScheduleAlertsList, ScheduleAlertRemove = rule_events(
        "schedule", store=lambda: RULES, fields=_fields, validate=_validate,
        doc="Run an event at a time of day")

Assign them to module-level names in an ``events/`` file: the event factory
finds classes by their ``type``.

``fields(td)`` returns the trigger's fields in form order, built with
``td`` (``PihomeEvent.type_def``); ``id``, the window (``days``, ``hours``,
``start``, ``end``: util/rulewindow.py, when the store allows one), ``cooldown``
and ``event`` are added around them. ``validate(rule)`` returns an error string or None, and may
normalise the rule in place (it receives the rule about to be stored).
"""

from events.pihomeevent import PihomeEvent
from util import rulewindow


def rule_events(prefix, store, fields, validate=None, doc="", wait_default=0,
                event_label="Then", list_extra=None):
    create_type = f"{prefix}_alert"

    class Create(PihomeEvent):
        type = create_type
        __doc__ = doc or f"Create or update a {prefix} automation."

        def __init__(self, **kwargs):
            super().__init__()
            kwargs.pop("type", None)
            self.rule = kwargs

        def execute(self):
            rule = dict(self.rule)
            if rule.get("cooldown") in (None, ""):
                rule["cooldown"] = wait_default
            return store().upsert(rule, validate=validate)

        def to_definition(self):
            td = self.type_def
            out = {"type": self.type,
                   "id": td("string", False, "Rule id; resend the same id to update the rule")}
            out.update(fields(td))
            try:
                windows = getattr(store(), "supports_window", False)
            except Exception:
                windows = False
            if windows:
                out.update({k: v for k, v in rulewindow.definition().items() if k not in out})
            out["cooldown"] = td("integer", False, "Minimum seconds between runs", unit="s")
            out["event"] = td("event", True, "The PiHome event to run", label=event_label)
            return out

    class List(PihomeEvent):
        type = f"{prefix}_alerts_list"
        __doc__ = f"List the {prefix} automations."

        def __init__(self, **kwargs):
            super().__init__()

        def execute(self):
            resp = store().list()
            if list_extra is not None:
                try:
                    resp["body"].update(list_extra())
                except Exception:
                    pass
            return resp

        def to_definition(self):
            return {"type": self.type}

    class Remove(PihomeEvent):
        type = f"{prefix}_alert_remove"
        __doc__ = f"Remove a {prefix} automation by id."

        def __init__(self, id=None, **kwargs):
            super().__init__()
            self.id = id

        def execute(self):
            return store().remove(self.id)

        def to_definition(self):
            return {"type": self.type,
                    "id": self.type_def("string", True, "Id of the rule to remove")}

    for cls, name in ((Create, "Alert"), (List, "AlertsList"), (Remove, "AlertRemove")):
        cls.__name__ = cls.__qualname__ = prefix.title().replace("_", "") + name
    return Create, List, Remove


def as_int(value, default=None):
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return default


def as_float(value, default=None):
    try:
        return float(value)
    except (TypeError, ValueError):
        return default
