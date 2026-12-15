"""The "Then" half of any automation: what PiHome can do, as pickable choices.

Shared by every screen that binds a trigger to an action (the Bluetooth bind
sheet, the Automations create flow), so the two always offer the same list.
Kivy-free: the choices are plain dicts, tested in tests/test_actionmodel.py.
Gathering live data (HA favourites, apps, sounds) is in actioncatalog.py.
Screens add kinds of their own from their manifest (util/screenactions.py);
``all_kinds()`` lists both.

A choice is ``{"label", "verb", "glyph", "event", "description"}``: ``event``
is the PiHome event it fires, ``glyph`` a MaterialIcons name and
``description`` the sentence shown once it is picked ("Toggle Office lamp").
"""

KIND_HA = "ha"
KIND_APP = "app"
KIND_TIMER = "timer"
KIND_SCREEN = "screen"
KIND_SOUND = "sound"
KIND_MESSAGE = "message"

# (kind, label, MaterialIcons name, category hue name). Hue names match
# composites/AppMenu/appmodel.CATEGORY_HUES keys.
KINDS = [
    (KIND_HA, "Home Assistant", "home", "devices"),
    (KIND_APP, "Open an app", "apps", "system"),
    (KIND_TIMER, "Timer", "timer", "plan"),
    (KIND_SCREEN, "Screen", "brightness_6", "fun"),
    (KIND_SOUND, "Play a sound", "volume_up", "media"),
    (KIND_MESSAGE, "Show a message", "chat_bubble", "media"),
]

_HA_SERVICES = {
    # domain -> (service, verb shown)
    "light": ("toggle", "Toggle"),
    "switch": ("toggle", "Toggle"),
    "fan": ("toggle", "Toggle"),
    "input_boolean": ("toggle", "Toggle"),
    "cover": ("toggle", "Open or close"),
    "lock": ("toggle", "Lock or unlock"),
    "media_player": ("media_play_pause", "Play or pause"),
    "scene": ("turn_on", "Run scene"),
    "script": ("turn_on", "Run script"),
    "automation": ("trigger", "Run automation"),
    "button": ("press", "Press"),
}

_HA_GLYPHS = {
    "light": "lightbulb", "switch": "toggle_on", "fan": "toys", "cover": "blinds",
    "lock": "lock", "media_player": "speaker", "scene": "palette",
    "script": "description", "automation": "autorenew", "button": "radio_button_checked",
    "input_boolean": "toggle_on",
}

TIMER_MINUTES = (1, 3, 5, 10, 15, 30)
BRIGHTNESS_LEVELS = (100, 60, 30, 0)


def ascii_text(text):
    """Nunito has no glyphs past ASCII; anything else would draw as a box."""
    return "".join(ch if 32 <= ord(ch) < 127 else "?" for ch in str(text or ""))


def choice(label, verb, glyph, event, description=None, ask=None):
    out = {"label": ascii_text(label), "verb": ascii_text(verb), "glyph": glyph,
           "event": event, "description": ascii_text(description or label)}
    ask = clean_ask(ask, event)
    if ask:
        out["ask"] = ask
    return out


def all_kinds():
    """The built-in kinds, then any a screen declares (util/screenactions.py)."""
    try:
        from util import screenactions
        return KINDS + screenactions.kinds()
    except Exception:
        return list(KINDS)


def kind_label(kind):
    return next((t for k, t, _g, _h in all_kinds() if k == kind), kind)


def kind_hue(kind):
    return next((h for k, _t, _g, h in all_kinds() if k == kind), "devices")


def kind_glyph(kind):
    return next((g for k, _t, g, _h in all_kinds() if k == kind), "bolt")


def ha_choices(favorites, states):
    """Toggles and scenes for the user's starred Home Assistant entities.

    ``favorites`` are entity ids; ``states`` the HA states, a list or a dict by
    entity id (for names). Entities whose domain has no single obvious action
    are left out.
    """
    names = {}
    if isinstance(states, dict):
        states = list(states.values())
    for state in states or []:
        try:
            names[state["entity_id"]] = (state.get("attributes") or {}).get("friendly_name")
        except (KeyError, TypeError, AttributeError):
            continue
    out = []
    for entity_id in sorted(favorites or []):
        domain = entity_id.split(".", 1)[0]
        if domain not in _HA_SERVICES:
            continue
        service, verb = _HA_SERVICES[domain]
        name = names.get(entity_id) or entity_id.split(".", 1)[-1].replace("_", " ").title()
        event = {"type": "homeassistant", "entity_id": entity_id,
                 "state": service, "data": "{}"}
        out.append(choice(name, verb, _HA_GLYPHS.get(domain, "home"), event,
                          f"{verb} {name}"))
    return out


def app_choices(apps):
    """``apps``: (id, label, glyph) for the screens the menu lists."""
    return [choice(label, "Open", glyph or "apps", {"type": "app", "app": sid},
                   f"Open {label}")
            for sid, label, glyph in apps]


TIMER_ASK = {"field": "duration", "title": "Timer length", "unit": "min", "scale": 60,
             "min": 1, "max": 1440, "label": "{n} min", "description": "Start a {n} min timer",
             "set": {"label": "{n} min timer"}}


def timer_choices():
    out = []
    for minutes in TIMER_MINUTES:
        label = f"{minutes} min timer"
        out.append(choice(label, "Start", "timer",
                          {"type": "timer", "label": label, "duration": minutes * 60},
                          f"Start a {label}"))
    out.append(choice("Custom", "Pick a length", "edit",
                      {"type": "timer", "label": "", "duration": 0}, "Start a timer",
                      ask=TIMER_ASK))
    return out


def screen_choices(with_value=True):
    """Brightness levels; ``with_value`` adds 'use the number the trigger sends'."""
    out = []
    if with_value:
        out.append(choice("Brightness from the device", "Uses the number it sends", "tune",
                          {"type": "brightness", "level": "$1"},
                          "Set brightness to the value"))
    for level in BRIGHTNESS_LEVELS:
        label = "Screen off" if level == 0 else f"Brightness {level}%"
        glyph = "brightness_low" if level <= 30 else "brightness_high"
        out.append(choice(label, "Set", glyph, {"type": "brightness", "level": level}))
    return out


def sound_choices(names):
    return [choice(name.replace("_", " ").capitalize(), "Play", "volume_up",
                   {"type": "sfx", "name": name}, f"Play the {name} sound")
            for name in sorted(names or []) if "." not in name]


def message_choices(messages):
    """Toasts. ``messages``: (text, verb) pairs; the text is what the toast says."""
    out = []
    for text, verb in messages or []:
        text = ascii_text(text)
        out.append(choice(text, verb, "chat_bubble",
                          {"type": "toast", "message": text, "level": "info", "timeout": 5},
                          f"Show '{text}'"))
    return out


def empty_hint(kind):
    """What to say when a kind has nothing to offer."""
    if kind == KIND_HA:
        return ("Star lights, switches or scenes in Home Assistant\n"
                "and they show up here.")
    if kind == KIND_SOUND:
        return "No sounds found."
    return "Nothing to choose here yet."


# ── Custom values ────────────────────────────────────────────────────────────
# A choice may carry ``ask``: one number the user types on a keypad (a timer's
# length). ``field`` is the event key it sets, stored as the typed number x
# ``scale``; ``set`` fills other keys from "{n}" templates; ``label`` and
# ``description`` word the tile and the sentence once a number is chosen.

def clean_ask(ask, event=None):
    if not isinstance(ask, dict) or not isinstance(ask.get("field"), str):
        return None
    try:
        scale = float(ask.get("scale", 1)) or 1
        low = float(ask.get("min", 0))
        high = float(ask.get("max", 1e9))
    except (TypeError, ValueError):
        return None
    out = {"field": ask["field"], "scale": scale, "min": low, "max": high,
           "title": ascii_text(ask.get("title") or "Value"), "unit": ascii_text(ask.get("unit") or ""),
           "label": ascii_text(ask.get("label") or "{n}"),
           "description": ascii_text(ask.get("description") or ""),
           "set": {k: str(v) for k, v in (ask.get("set") or {}).items() if isinstance(k, str)}}
    return out


def format_number(n):
    return str(int(n)) if float(n) == int(n) else ("%.2f" % n).rstrip("0").rstrip(".")


def ask_ok(ask, n):
    return isinstance(n, (int, float)) and ask["min"] <= n <= ask["max"]


def ask_value(ask, event):
    """The typed number an event holds for this ask, or None."""
    try:
        n = float(event.get(ask["field"])) / ask["scale"]
    except (TypeError, ValueError, AttributeError):
        return None
    n = int(n) if n == int(n) else n
    return n if ask_ok(ask, n) else None


def apply_ask(item, n):
    """The choice with ``n`` filled in: its event, tile label and sentence."""
    ask = item["ask"]
    text = format_number(n)
    event = dict(item["event"])
    value = n * ask["scale"]
    event[ask["field"]] = int(value) if float(value) == int(value) else value
    for key, template in ask["set"].items():
        event[key] = template.replace("{n}", text)
    out = dict(item, event=event, label=ascii_text(ask["label"].replace("{n}", text)),
               verb="Custom", value=n)
    out["description"] = ascii_text(ask["description"].replace("{n}", text)) or describe_action(event)
    return out


# ── Follow-ups ───────────────────────────────────────────────────────────────
# An event whose definition has optional ``event`` fields (a timer's
# on_complete, an alert's on_yes) gets a row per field under the choices, each
# picked with the same picker. Optional yes/no fields show as a switch when the
# definition gives them a ``label`` (a timer's "Ring too").

FOLLOWUP_WORDS = {
    "on_complete": "When it ends", "on_error": "If it fails", "on_yes": "If yes",
    "on_no": "If no", "on_cancel": "If cancelled", "on_confirm": "When confirmed",
    "on_run": "When it runs", "on_trigger": "When it triggers",
}
MAX_EXTRAS = 3


def humanize(name):
    words = str(name or "").replace("_", " ").strip()
    return words[:1].upper() + words[1:]


def extras_of(definition):
    """[{"field", "label", "kind": "event" | "bool"}] from an event's definition."""
    out = []
    for name, spec in (definition or {}).items():
        if name in ("type", "id") or not isinstance(spec, dict):
            continue
        if spec.get("required") or spec.get("hidden"):
            continue
        kind = spec.get("type")
        if kind == "event":
            out.append({"field": name, "kind": "event",
                        "label": ascii_text(spec.get("label") or FOLLOWUP_WORDS.get(name)
                                            or humanize(name))})
        elif kind in ("boolean", "bool") and spec.get("label"):
            out.append({"field": name, "kind": "bool", "label": ascii_text(spec["label"])})
    return out[:MAX_EXTRAS]


def is_event(value):
    return isinstance(value, dict) and isinstance(value.get("type"), str)


def compose(item, values):
    """The picked choice with its follow-ups and switches set (``values``:
    field -> event dict, True/False, or None to leave it out)."""
    event = dict(item["event"])
    for field, value in (values or {}).items():
        if value is None or value is False:
            event.pop(field, None)
        else:
            event[field] = value
    if event == item["event"]:
        return item
    return dict(item, event=event, description=describe_action(event))


def match_event(choices, event):
    """(index, values, n) for a stored event: the choice it came from, the
    follow-ups / switches it adds, and the custom number (or None). (-1, {}, None)
    when no choice matches."""
    if not is_event(event):
        return -1, {}, None
    exact = index_of_event(choices, event)
    if exact >= 0:
        return exact, {}, None
    best = (-1, -1, None)
    for i, item in enumerate(choices):
        base, ask = item["event"], item.get("ask")
        if base.get("type") != event.get("type"):
            continue
        keys = [k for k in base if not (ask and (k == ask["field"] or k in ask["set"]))]
        if any(event.get(k) != base[k] for k in keys):
            continue
        n = None
        if ask:
            n = ask_value(ask, event)
            if n is None:
                continue
        score = len(keys) * 2 + (0 if ask else 1)
        if score > best[1]:
            best = (i, score, n)
    i, _score, n = best
    if i < 0:
        return -1, {}, None
    base = choices[i]["event"]
    ask = choices[i].get("ask")
    skip = set(base) | ({ask["field"]} | set(ask["set"]) if ask else set())
    values = {k: v for k, v in event.items() if k not in skip}
    return i, values, n


def index_of_event(choices, event):
    """Which choice matches a stored event, or -1."""
    if not isinstance(event, dict):
        return -1
    for i, item in enumerate(choices):
        if item["event"] == event:
            return i
    return -1


def kind_of_event(event):
    etype = (event or {}).get("type")
    builtin = {
        "homeassistant": KIND_HA, "app": KIND_APP, "timer": KIND_TIMER,
        "brightness": KIND_SCREEN, "sfx": KIND_SOUND, "toast": KIND_MESSAGE,
    }.get(etype)
    if builtin:
        return builtin
    try:
        from util import screenactions
        return screenactions.kind_for_event(event) or KIND_HA
    except Exception:
        return KIND_HA


_HA_VERBS = {
    "toggle": "Toggle", "turn_on": "Turn on", "turn_off": "Turn off", "press": "Press",
    "trigger": "Run", "media_play_pause": "Play or pause",
}


def describe_action(event, names=None):
    """A stored event as a short sentence: 'Show "Print done"', 'Toggle Office lamp'.

    ``names`` maps ids to display names (HA entity ids, app ids) when known.
    Anything unrecognised falls back to util.rulestore.describe_event().
    """
    names = names or {}
    if not isinstance(event, dict):
        return "Nothing"
    follow = [(k, v) for k, v in event.items() if k.startswith("on_") and is_event(v)]
    if follow:
        text = describe_action({k: v for k, v in event.items() if k not in dict(follow)}, names)
        for key, sub in follow:
            word = (FOLLOWUP_WORDS.get(key) or humanize(key)).lower()
            step = describe_action(sub, names)
            text += "; %s, %s%s" % (word, step[:1].lower(), step[1:])
        return ascii_text(text)
    etype = event.get("type")
    if etype == "toast":
        return ascii_text(f"Show \"{event.get('message', '')}\"")
    if etype == "sfx":
        return ascii_text(f"Play the {str(event.get('name', '')).replace('_', ' ')} sound")
    if etype == "app":
        app = event.get("app", "")
        return ascii_text(f"Open {names.get(app) or app.lstrip('_').capitalize()}")
    if etype == "timer":
        label = event.get("label") or "timer"
        return ascii_text(f"Start a {label}")
    if etype == "brightness":
        level = event.get("level")
        if isinstance(level, str) and level.startswith("$"):
            return "Set brightness to the value"
        if str(level) == "0":
            return "Turn the screen off"
        return ascii_text(f"Set brightness to {level}%")
    if etype == "homeassistant":
        entity = event.get("entity_id", "")
        verb = _HA_VERBS.get(event.get("state"), str(event.get("state") or "Set").capitalize())
        name = names.get(entity) or entity.split(".", 1)[-1].replace("_", " ").capitalize()
        return ascii_text(f"{verb} {name}")
    if etype == "multi":
        steps = [describe_action(e, names) for e in event.get("events") or []
                 if isinstance(e, dict)]
        if len(steps) == 2:
            return ascii_text(f"{steps[0]}, then {steps[1][:1].lower()}{steps[1][1:]}")
        return f"Run {len(steps)} actions" if steps else "Nothing"
    if etype == "favorite":
        return ascii_text(f"Run the {event.get('name', '')} favorite")
    if etype == "shell":
        command = str(event.get("command") or "").strip().split("/")[-1]
        return ascii_text(f"Run {command}" if command else "Run a command")
    if etype == "alert":
        return ascii_text(f"Show an alert: {event.get('title') or event.get('message', '')}")
    try:
        from util import screenactions
        text = screenactions.describe(event)
    except Exception:
        text = None
    if text:
        return ascii_text(text)
    from util.rulestore import describe_event
    return ascii_text(describe_event(event))
