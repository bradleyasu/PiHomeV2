"""Home Assistant automations: when an entity changes, run a PiHome event.

These were "react listeners" kept in ha_listeners.pihome; they are now a
RuleStore (cache/ha_rules.json) like every other trigger, so they get on/off,
Wait between runs and a last-run time. The old file is read once into the store
and renamed ``.migrated``.

A rule: ``entity_id``, ``condition`` and its value, ``event``:
  becomes  -- the state turns into ``state`` (exact text, e.g. "on")
  changes  -- any real change of state
  above    -- a numeric state rises above ``limit``
  below    -- a numeric state falls below ``limit``
Only real transitions count: attribute-only updates and unavailable/unknown
blips never fire (see HomeAssistant._baseline_state). Kivy-free; tests in
services/homeassistant/test_harules.py.
"""

import json
import os

from util.phlog import PIHOME_LOGGER
from util.rulestore import RuleStore

TRANSIENT_STATES = ("unavailable", "unknown", "none", "")
CONDITIONS = {"becomes": "Becomes", "changes": "Changes", "above": "Goes above", "below": "Goes below"}
LEGACY_FILE = "ha_listeners.pihome"


def _num(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def condition(rule):
    """The rule's condition; old rules have only ``state`` (or none = changes)."""
    cond = str(rule.get("condition") or "").lower()
    if cond in CONDITIONS:
        return cond
    return "becomes" if rule.get("state") not in (None, "") else "changes"


def matches(rule, entity_id, new_state, previous_state=None):
    """Whether *rule* fires for this state change (an edge, never a level)."""
    if rule.get("entity_id") != entity_id:
        return False
    cond = condition(rule)
    wanted = rule.get("state")
    if new_state in TRANSIENT_STATES and not (cond == "becomes" and wanted == new_state):
        return False
    if previous_state is not None and previous_state == new_state:
        return False
    if cond == "changes":
        return True
    if cond == "becomes":
        return str(wanted) == str(new_state)
    limit, now, before = _num(rule.get("limit")), _num(new_state), _num(previous_state)
    if limit is None or now is None:
        return False
    if cond == "above":
        return now > limit and (before is None or before <= limit)
    return now < limit and (before is None or before >= limit)


def _names():
    try:
        from services.homeassistant.homeassistant import HOME_ASSISTANT
        return HOME_ASSISTANT.current_states or {}
    except Exception:
        return {}


def friendly(entity_id, states=None):
    st = (states if states is not None else _names()).get(entity_id) or {}
    return (st.get("attributes") or {}).get("friendly_name") or entity_id or "?"


def _fmt(value):
    n = _num(value)
    return ("%g" % n) if n is not None else str(value)


def describe(rule, states=None):
    name = friendly(rule.get("entity_id"), states)
    cond = condition(rule)
    if cond == "becomes":
        return f"{name} becomes {rule.get('state')}"
    if cond == "above":
        return f"{name} goes above {_fmt(rule.get('limit'))}"
    if cond == "below":
        return f"{name} goes below {_fmt(rule.get('limit'))}"
    return f"{name} changes"


def validate(rule):
    if not str(rule.get("entity_id") or "").strip():
        return "'entity_id' is required"
    # The old create event called the action "action".
    if not isinstance(rule.get("event"), dict) and isinstance(rule.get("action"), dict):
        rule["event"] = rule.pop("action")
    rule.pop("action", None)
    cond = condition(rule)
    rule["condition"] = cond
    if cond == "becomes" and rule.get("state") in (None, ""):
        return "'state' is required for 'becomes'"
    if cond in ("above", "below"):
        if _num(rule.get("limit")) is None:
            return "'limit' must be a number for 'goes above/below'"
        rule["limit"] = _num(rule.get("limit"))
    if cond != "becomes":
        rule.pop("state", None)
    return None


def migrate(store, legacy_path=LEGACY_FILE):
    """Move the old listener file's rules into *store* once. Returns the count."""
    if not os.path.exists(legacy_path):
        return 0
    try:
        with open(legacy_path) as f:
            old = json.load(f) or []
    except Exception as e:
        PIHOME_LOGGER.error(f"HA rules: could not read {legacy_path}: {e}")
        return 0
    moved = 0
    for item in old if isinstance(old, list) else []:
        if not isinstance(item, dict) or not isinstance(item.get("action"), dict):
            continue
        if store.get(str(item.get("id") or "")):
            continue
        rule = {"id": item.get("id"), "entity_id": item.get("entity_id"),
                "event": item["action"], "cooldown": 0}
        if item.get("state") not in (None, ""):
            rule.update(condition="becomes", state=item["state"])
        else:
            rule["condition"] = "changes"
        resp = store.upsert(rule, validate=validate)
        if resp["code"] == 200:
            moved += 1
        else:
            PIHOME_LOGGER.error(f"HA rules: could not move {item.get('id')}: {resp['body']['message']}")
    try:
        os.replace(legacy_path, legacy_path + ".migrated")
    except OSError as e:
        PIHOME_LOGGER.error(f"HA rules: could not rename {legacy_path}: {e}")
    PIHOME_LOGGER.info(f"HA rules: moved {moved} listener(s) from {legacy_path}")
    return moved


def make_store(path="cache/ha_rules.json", legacy_path=LEGACY_FILE, register=True):
    store = RuleStore(
        key="homeassistant",
        label="Home Assistant",
        path=path,
        describe=describe,
        create_event="hareact",
        owner="screens.HomeAssistantScreen.homeassistant",
        register=register,
        examples=[{"entity_id": "binary_sensor.front_door", "condition": "becomes", "state": "on",
                   "event": {"type": "toast", "message": "Front door opened", "level": "info", "timeout": 8}}],
    )
    migrate(store, legacy_path)
    return store


HA_RULES = make_store()


def fire_for(entity_id, new_state, previous_state):
    """Run every enabled rule this change matches. Returns how many fired."""
    fired = 0
    for rule in HA_RULES.list()["body"]["rules"]:
        if matches(rule, entity_id, new_state, previous_state):
            PIHOME_LOGGER.info(f"HA rule {rule.get('id')}: {entity_id}: {previous_state} -> {new_state}")
            if HA_RULES.fire(rule, {"state": new_state, "previous": previous_state, "entity": entity_id}):
                fired += 1
    return fired
