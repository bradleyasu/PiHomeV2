"""What the Automations screen shows and sends, worked out without Kivy.

Nothing here knows about any particular screen. Each source of automations is
a rule store (util/rulestore.py) that names its ``create_event``; that event's
``to_definition()`` lists the fields a rule needs. This module turns those
definitions into the on-screen form and the form back into the event to send,
so a new screen gets a working create flow just by declaring its store and
describing its create event. Tests: tests/test_automodel.py.
"""

import time
import uuid

from components.ActionPicker.actionmodel import ascii_text, describe_action

# Field kinds the form knows how to draw.
FIELD_OPTION = "option"
FIELD_NUMBER = "number"
FIELD_TEXT = "text"
FIELD_EVENT = "event"
FIELD_WAIT = "wait"

# Above this many options a field opens a scrolling list instead of tiles.
TILE_LIMIT = 12

# "Wait between runs": (seconds, label).
WAITS = [(0, "No wait"), (60, "1 min"), (600, "10 min"), (3600, "1 hour"), (86400, "1 day")]

# A rule that ran this recently is highlighted on the overview.
FRESH_SECONDS = 15 * 60

_NUMBER_TYPES = ("number", "integer", "int", "float", "numeric")
_BOOL_TYPES = ("bool", "boolean")


# ── Sources ─────────────────────────────────────────────────────────────────

def owner_dir(module_name):
    """'screens.BambuLab.services.bambu_service' -> 'BambuLab'; else None."""
    parts = str(module_name or "").split(".")
    if len(parts) >= 2 and parts[0] == "screens":
        return parts[1]
    return None


def source_info(store, manifests):
    """How one rule store appears: name, icon and tint.

    The icon and tint come from the store's own ``icon`` / ``category`` when it
    sets them, else from the manifest of the screen that created it (found from
    the store's ``owner`` module), so a screen's automations look like its app.
    ``manifests``: screen directory name -> manifest dict.
    """
    manifest = manifests.get(owner_dir(getattr(store, "owner", None))) or {}
    return {
        "key": store.key,
        "label": ascii_text(getattr(store, "label", store.key)),
        "icon": getattr(store, "icon", None) or manifest.get("glyph") or "autorenew",
        "category": getattr(store, "category", None) or manifest.get("category") or "devices",
        "screen_id": manifest.get("id"),
        "create_event": getattr(store, "create_event", None),
        "can_toggle": bool(getattr(store, "supports_enable", True)),
        "can_window": bool(getattr(store, "supports_window", False)),
    }


# ── The form ────────────────────────────────────────────────────────────────

def _options(raw):
    """[(value, label)] from a list or a {value: label} dict."""
    if isinstance(raw, dict):
        return [(str(k), ascii_text(v)) for k, v in raw.items()]
    if isinstance(raw, (list, tuple)):
        return [(str(v), ascii_text(v)) for v in raw]
    return []


def _heading(name, spec):
    if spec.get("label"):
        return ascii_text(spec["label"])
    return name.replace("_", " ").capitalize()


def form_fields(definition):
    """The fields to ask for, in the order the event declares them.

    ``type``, ``id`` and ``hidden`` fields are left out. A field named
    ``cooldown`` becomes the "wait between runs" choice; an ``event`` field is
    the Then step. Booleans become a yes/no option.
    """
    out = []
    for name, spec in (definition or {}).items():
        if name in ("type", "id") or not isinstance(spec, dict) or spec.get("hidden"):
            continue
        ftype = str(spec.get("type") or "string").lower()
        field = {
            "name": name,
            "label": _heading(name, spec),
            "help": ascii_text(spec.get("description") or ""),
            "required": bool(spec.get("required")),
            "unit": ascii_text(spec.get("unit") or ""),
            "options": [],
        }
        if spec.get("default") is not None:
            field["default"] = spec["default"]
        if isinstance(spec.get("show_if"), dict):
            field["show_if"] = {str(k): [str(v) for v in (vs if isinstance(vs, (list, tuple)) else [vs])]
                                for k, vs in spec["show_if"].items()}
        if name == "cooldown":
            field["kind"] = FIELD_WAIT
        elif ftype == "event":
            field["kind"] = FIELD_EVENT
        elif ftype == "option":
            field["kind"] = FIELD_OPTION
            field["options"] = _options(spec.get("options"))
        elif ftype in _BOOL_TYPES:
            field["kind"] = FIELD_OPTION
            field["options"] = [("true", "Yes"), ("false", "No")]
        elif ftype in _NUMBER_TYPES:
            field["kind"] = FIELD_NUMBER
        else:
            field["kind"] = FIELD_TEXT
        out.append(field)
    return out


def with_window(fields, source):
    """*fields* plus the days and times a rule may run (util/rulewindow.py), for
    a source whose store allows them and whose create event doesn't already ask.
    The screen saves them on the stored rule itself (RuleStore.set_window), so
    they work for create events that only copy their own fields."""
    if not (source or {}).get("can_window"):
        return fields
    have = {f["name"] for f in fields}
    from util import rulewindow
    extra = [f for f in form_fields(rulewindow.definition()) if f["name"] not in have]
    at = next((i for i, f in enumerate(fields) if f["kind"] in (FIELD_WAIT, FIELD_EVENT)), len(fields))
    return fields[:at] + extra + fields[at:]


def window_values(values):
    """The window part of a form's *values*, for RuleStore.set_window."""
    from util import rulewindow
    out = {k: values.get(k) or "" for k in rulewindow.KEYS}
    if out["hours"] != "between":
        out["start"] = out["end"] = ""
    return out


def has_id_field(definition):
    return isinstance((definition or {}).get("id"), dict)


def trigger_fields(fields):
    return [f for f in fields if f["kind"] in (FIELD_OPTION, FIELD_NUMBER, FIELD_TEXT)]


def event_field(fields):
    """Name of the field that carries the action, or None."""
    return next((f["name"] for f in fields if f["kind"] == FIELD_EVENT), None)


def has_wait(fields):
    return any(f["kind"] == FIELD_WAIT for f in fields)


def initial_values(fields, rule=None):
    """Field values to start from: an existing rule's, else the only option of
    a required field with one choice, else an option whose value is "" (a
    "none of these" choice). Option values are kept as strings."""
    values = {}
    for f in trigger_fields(fields):
        value = (rule or {}).get(f["name"])
        if value is None and rule is None:
            value = f.get("default")
        if value is None and f["kind"] == FIELD_OPTION and f["required"] \
                and len(f["options"]) == 1:
            value = f["options"][0][0]
        if value is None and f["kind"] == FIELD_OPTION and \
                any(v == "" for v, _l in f["options"]):
            value = ""       # an explicit "none of these" choice, e.g. Any device
        if value is not None and (value != "" or f["kind"] == FIELD_OPTION):
            values[f["name"]] = str(value) if f["kind"] == FIELD_OPTION else value
    return values


def shown(field, values):
    """Whether the form asks this field now: its ``show_if`` holds."""
    for name, allowed in (field.get("show_if") or {}).items():
        if str(values.get(name, "")) not in allowed:
            return False
    return True


def visible_fields(fields, values):
    """The trigger fields to draw for these values."""
    return [f for f in trigger_fields(fields) if shown(f, values)]


def missing(fields, values):
    """Labels of required trigger fields, asked now, still empty."""
    return [f["label"] for f in visible_fields(fields, values)
            if f["required"] and values.get(f["name"]) in (None, "")]


def value_label(field, value):
    """How a field's value reads on a tile: an option's label, a number + unit."""
    if value in (None, ""):
        return ""
    if field["kind"] == FIELD_OPTION:
        for v, label in field["options"]:
            if v == str(value):
                return label
        return ascii_text(value)
    if field["kind"] == FIELD_NUMBER:
        text = format_number(value)
        return f"{text} {field['unit']}".strip() if field["unit"] else text
    return ascii_text(value)


def format_number(value):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return ascii_text(value)
    return str(int(number)) if number == int(number) else f"{number:g}"


def parse_number(text):
    """'3000' -> 3000, '2.5' -> 2.5, '' or junk -> None."""
    try:
        number = float(str(text).strip())
    except (TypeError, ValueError):
        return None
    return int(number) if number == int(number) else number


def wait_index(seconds):
    """The WAITS entry nearest to ``seconds``."""
    try:
        seconds = float(seconds or 0)
    except (TypeError, ValueError):
        seconds = 0
    return min(range(len(WAITS)), key=lambda i: abs(WAITS[i][0] - seconds))


def wait_text(seconds):
    """'30 s', '10 min', '1 hour', '2 days': the exact wait, for any value."""
    try:
        seconds = int(float(seconds or 0))
    except (TypeError, ValueError):
        return ""
    for size, one, many in ((86400, "1 day", "days"), (3600, "1 hour", "hours"),
                            (60, "1 min", "min")):
        if seconds >= size and seconds % size == 0:
            n = seconds // size
            return one if n == 1 else f"{n} {many}"
    if seconds >= 60:
        return f"{round(seconds / 60.0)} min"
    return f"{seconds} s"


def build_payload(create_event, definition, fields, values, event, wait=None, rule_id=None):
    """The create event to send, exactly as the HTTP API would receive it."""
    payload = {"type": create_event}
    for f in visible_fields(fields, values):
        value = values.get(f["name"])
        if value in (None, ""):
            continue
        if f["kind"] == FIELD_NUMBER:
            value = parse_number(value)
        elif f["kind"] == FIELD_OPTION and f["options"] == [("true", "Yes"), ("false", "No")]:
            value = value == "true"
        payload[f["name"]] = value
    name = event_field(fields)
    if name:
        payload[name] = event
    if wait is not None and has_wait(fields):
        payload["cooldown"] = wait
    if has_id_field(definition):
        payload["id"] = rule_id or uuid.uuid4().hex[:12]
    return payload


def saved_id(body):
    """The id a create event reports back, whatever it calls it."""
    body = body or {}
    for key in ("id", "listener_id"):
        if body.get(key):
            return str(body[key])
    rule = body.get("rule")
    if isinstance(rule, dict) and rule.get("id"):
        return str(rule["id"])
    return None


def replaced_rule_to_remove(old_id, body):
    """After saving an edit: the old rule's id if it was not updated in place.

    Stores that key rules by id update in place; others (Bluetooth keys by
    device and token, the AirPlay and HA listeners always add) leave the old
    rule behind, so it is removed once the new one is saved.
    """
    new_id = saved_id(body)
    if old_id and new_id and str(old_id) != new_id:
        return str(old_id)
    return None


# ── Overview ────────────────────────────────────────────────────────────────

def ago(ts, now=None):
    if not ts:
        return ""
    seconds = max(0, int((now if now is not None else time.time()) - ts))
    if seconds < 60:
        return "just now"
    if seconds < 3600:
        return f"{seconds // 60} min ago"
    if seconds < 86400:
        return f"{seconds // 3600} h ago"
    if seconds < 2 * 86400:
        return "yesterday"
    return f"{seconds // 86400} days ago"


_LOWER_STARTS = ("The ", "A ", "An ", "Any ", "It's ")


def when_text(trigger):
    """A trigger sentence to follow 'When ': 'The printer ...' -> 'the printer ...'.

    Only a leading article is lowered; names ('Whole Home', 'AirPlay') keep case.
    """
    text = ascii_text(trigger).strip()
    if text.startswith(_LOWER_STARTS):
        text = text[0].lower() + text[1:]
    return text


def card(source, rule, trigger, action, now=None):
    """One overview card. ``trigger``/``action``: the store's sentences."""
    now = now if now is not None else time.time()
    enabled = bool(rule.get("enabled", True))
    last = rule.get("last_fired")
    if not enabled:
        meta = "Paused"
    elif last:
        meta = "Ran " + ago(last, now)
    else:
        meta = "Never ran"
    cooldown = rule.get("cooldown") or 0
    if enabled and cooldown:
        meta += " - waits " + wait_text(cooldown)
    return {
        "source": source["key"],
        "id": str(rule.get("id") or ""),
        "when": when_text(trigger),
        "then": ascii_text(action),
        "meta": meta,
        "enabled": enabled,
        "fresh": bool(enabled and last and now - last < FRESH_SECONDS),
        "icon": source["icon"],
        "category": source["category"],
        "can_toggle": source["can_toggle"],
        "last_fired": last or 0,
    }


def sort_cards(cards):
    """Most recently run first, then the rest by source and sentence."""
    return sorted(cards, key=lambda c: (-c["last_fired"], c["source"], c["when"]))


def header_pill(cards):
    if not cards:
        return "None yet"
    paused = sum(1 for c in cards if not c["enabled"])
    on = len(cards) - paused
    return f"{on} on, {paused} paused" if paused else f"{on} on"


def chips(sources, cards):
    """[(key or None for All, label, count)] for sources that have rules."""
    counts = {}
    for c in cards:
        counts[c["source"]] = counts.get(c["source"], 0) + 1
    out = [(None, "All", len(cards))]
    for s in sources:
        if counts.get(s["key"]):
            out.append((s["key"], s["label"], counts[s["key"]]))
    return out


def filter_cards(cards, key):
    return cards if key is None else [c for c in cards if c["source"] == key]


# ── First run ───────────────────────────────────────────────────────────────

def _same_rule(example, rule):
    keys = [k for k in example if k not in ("id", "cooldown", "type")]
    return all(rule.get(k) == example.get(k) for k in keys)


def ideas(entries, limit=4):
    """Ready-made automations offered on the empty screen.

    ``entries``: (source, examples, existing rules, describe) per store, where
    ``examples`` are create payloads (without ``type``) the store offers and
    ``describe(rule)`` its trigger sentence. Examples already set up are left out.
    """
    out = []
    for source, examples, rules, describe in entries:
        for example in examples or []:
            if any(_same_rule(example, r) for r in rules or []):
                continue
            try:
                trigger = describe(example)
            except Exception:
                continue
            out.append({
                "source": source["key"],
                "icon": source["icon"],
                "category": source["category"],
                "when": when_text(trigger),
                "then": describe_action(example.get("event") or example.get("action")),
                "payload": dict(example, type=source["create_event"]),
            })
    return out[:limit]
