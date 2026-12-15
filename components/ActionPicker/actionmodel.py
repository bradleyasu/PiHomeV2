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


def choice(label, verb, glyph, event, description=None):
    return {"label": ascii_text(label), "verb": ascii_text(verb), "glyph": glyph,
            "event": event, "description": ascii_text(description or label)}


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


def timer_choices():
    out = []
    for minutes in TIMER_MINUTES:
        label = f"{minutes} min timer"
        out.append(choice(label, "Start", "timer",
                          {"type": "timer", "label": label, "duration": minutes * 60},
                          f"Start a {label}"))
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
