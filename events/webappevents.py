"""Events behind the phone web app (pihomeweb3).

The web app shows the wall's own pieces rather than copies: Home's chips with
their live values, the app menu's groups, the Automations rules and their
"Then" choices, the Settings hub. Each event here reads the same Kivy-free
models the wall uses, so a new screen shows up on the phone with no web change.

Examples::

    {"type": "web_home"}
    {"type": "web_widget_action", "id": "spotify.now", "action": "toggle"}
    {"type": "apps_list"}
    {"type": "knob", "action": "turn", "direction": 1}
    {"type": "automation_set", "store": "bambulab", "id": "r1", "enabled": false}
    {"type": "automation_run", "store": "bambulab", "id": "r1"}
    {"type": "automation_remove", "store": "bambulab", "id": "r1"}
    {"type": "action_kinds"}
    {"type": "action_choices", "kind": "timer"}
    {"type": "settings_hub"}
    {"type": "timer_control", "index": 0, "action": "add", "seconds": 60}
"""

import glob
import json
import os

from events.pihomeevent import PihomeEvent
from util.phlog import PIHOME_LOGGER


def _ok(message, **body):
    return {"code": 200, "body": {"status": "success", "message": message, **body}}


def _err(message, code=400, **body):
    return {"code": code, "body": {"status": "error", "message": message, **body}}


def _apps_by_dir():
    from composites.AppMenu import appmodel
    return {e.screen_dir: e for e in appmodel.load_entries("./screens").values()}


def _jsonable(value):
    """Payloads are plain data, but a provider may hand back tuples or numbers
    Kivy likes; round-trip through json so the response always encodes."""
    return json.loads(json.dumps(value, default=str))


def widget_card(entry, status, payload, app=None):
    """One Home widget as the web app draws it (pure, so it is unit-tested)."""
    from composites.AppMenu import appmodel
    category = app.category if app is not None else appmodel.CATEGORY_MORE
    return {
        "id": entry.id,
        "label": entry.label,
        "template": entry.template,
        "size": entry.size,
        "screen": entry.screen_dir,
        "screen_label": entry.screen_label,
        "app": app.id if app is not None else None,
        "glyph": (app.glyph if app is not None else "") or appmodel.DEFAULT_GLYPH,
        "category": category,
        "hue": appmodel.CATEGORY_HUES.get(category, appmodel.CATEGORY_HUES[appmodel.CATEGORY_MORE]),
        "tap": entry.tap,
        "status": status,
        "payload": _jsonable(payload) if payload else None,
    }


class WebHomeEvent(PihomeEvent):
    """Home's chips and panel for the mode on screen, with their current values."""

    type = "web_home"

    def __init__(self, mode=None, **kwargs):
        super().__init__()
        self.mode = mode

    def execute(self):
        from services.homelayout.homelayout import HOME_LAYOUT
        from util.homewidgets import HOME_WIDGETS
        layout = HOME_LAYOUT.snapshot()
        mode = self.mode if self.mode in layout["layouts"] else layout["mode"]
        apps = _apps_by_dir()

        def card(wid):
            entry = HOME_WIDGETS.get(wid)
            if entry is None:
                return None
            status, payload = HOME_WIDGETS.read(wid)
            return widget_card(entry, status, payload, apps.get(entry.screen_dir))

        chips = [c for c in (card(w) for w in layout["layouts"].get(mode, [])) if c]
        panel_id = layout["panels"].get(mode)
        return _ok(f"{len(chips)} chip(s)", mode=mode, modes=layout["modes"],
                   chips=chips, panel=card(panel_id) if panel_id else None)

    def to_definition(self):
        return {"type": self.type,
                "mode": self.type_def("option", False, "Layout mode (default: the one on screen)",
                                      ["default", "morning", "evening", "night"])}


class WebWidgetActionEvent(PihomeEvent):
    """Press one of a widget's peek or panel buttons, as Home does."""

    type = "web_widget_action"

    def __init__(self, id=None, action=None, **kwargs):
        super().__init__()
        self.id = id
        self.action = action

    def execute(self):
        from util.homewidgets import HOME_WIDGETS
        if not self.id or not self.action:
            return _err("'id' and 'action' are required")
        if self.id not in HOME_WIDGETS:
            return _err(f"No home widget '{self.id}'", 404)
        if not HOME_WIDGETS.act(self.id, self.action):
            return _err(f"'{self.id}' did not handle '{self.action}'", 409)
        HOME_WIDGETS.mark_dirty(self.id)
        return _ok("Done")

    def to_definition(self):
        return {"type": self.type, "id": self.type_def("string"), "action": self.type_def("string")}


class AppsListEvent(PihomeEvent):
    """The app menu: every listed app in menu order, with its group and glyph."""

    type = "apps_list"

    def __init__(self, **kwargs):
        super().__init__()

    def execute(self):
        from composites.AppMenu import appmodel
        from interface.pihomescreenmanager import PIHOME_SCREEN_MANAGER
        loaded = getattr(PIHOME_SCREEN_MANAGER, "loaded_screens", {}) or {}
        entries = appmodel.menu_entries(list(appmodel.load_entries("./screens").values()))
        apps = [{
            "id": e.id, "label": e.label, "glyph": e.glyph or appmodel.DEFAULT_GLYPH,
            "category": e.category, "hue": e.hue, "requires_pin": e.requires_pin,
        } for e in entries if not loaded or e.id in loaded]
        groups = [{"id": c, "label": appmodel.CATEGORY_LABELS[c], "hue": appmodel.CATEGORY_HUES[c]}
                  for c in appmodel.CATEGORIES + (appmodel.CATEGORY_MORE,)]
        current = getattr(getattr(PIHOME_SCREEN_MANAGER, "current_screen", None), "name", None)
        return _ok(f"{len(apps)} app(s)", apps=apps, groups=groups, current=current)

    def to_definition(self):
        return {"type": self.type}


class KnobEvent(PihomeEvent):
    """Use the wall's knob, or its Back and Home, from somewhere else."""

    type = "knob"
    ACTIONS = ("turn", "press", "long_press", "back", "home")

    def __init__(self, action="press", direction=1, **kwargs):
        super().__init__()
        self.action = str(action or "").strip().lower()
        try:
            self.direction = 1 if int(direction) >= 0 else -1
        except (TypeError, ValueError):
            self.direction = 1

    def execute(self):
        from interface.pihomescreenmanager import PIHOME_SCREEN_MANAGER as sm
        if self.action not in self.ACTIONS:
            return _err(f"'action' must be one of {', '.join(self.ACTIONS)}")
        if self.action == "turn":
            sm._rotary_handler(self.direction, False)
        elif self.action == "press":
            sm._rotary_on_down()
            sm._rotary_pressed(long_press=False)
        elif self.action == "long_press":
            sm._rotary_pressed(long_press=True)
        elif self.action == "back":
            sm.back()
        else:
            sm.goto("_home")
        return _ok("Done")

    def to_definition(self):
        return {"type": self.type,
                "action": self.type_def("option", True, "What to do", list(self.ACTIONS)),
                "direction": self.type_def("integer", False, "For turn: 1 clockwise, -1 back")}


def _store(key):
    from util.rulestore import RULE_STORES
    return RULE_STORES.get(str(key or "").strip())


def _store_missing(key):
    from util.rulestore import RULE_STORES
    return _err(f"No automation store '{key}'", 404, stores=sorted(RULE_STORES))


class AutomationSetEvent(PihomeEvent):
    """Turn one automation on or off, as the Automations screen's switch does, and/or
    set the days and times it may run: send any of days, hours, start, end
    (util/rulewindow.py; missing ones mean every day / any time). With only those,
    it is left on or off as it was."""

    type = "automation_set"

    def __init__(self, store=None, id=None, enabled=None, **kwargs):
        super().__init__()
        from util import rulewindow
        self.store, self.id, self.enabled = store, id, enabled
        self.window = {k: kwargs[k] for k in rulewindow.KEYS if k in kwargs}

    def execute(self):
        store = _store(self.store)
        if store is None:
            return _store_missing(self.store)
        enabled = self.enabled
        if enabled is None and not self.window:
            enabled = True                       # the old meaning: turn it on
        result = None
        if self.window:
            if not getattr(store, "supports_window", False):
                return _err(f"{store.label} rules can't be limited to days or times", 409)
            result = store.set_window(str(self.id or ""), self.window)
            if result.get("code") != 200:
                return result
        if enabled is not None:
            if not getattr(store, "supports_enable", True):
                return _err(f"{store.label} rules can't be turned off", 409)
            result = store.set_enabled(self.id, enabled)
        _refresh_automations()
        return result

    def to_definition(self):
        from util import rulewindow
        out = {"type": self.type, "store": self.type_def("string"), "id": self.type_def("string"),
               "enabled": self.type_def("boolean")}
        out.update(rulewindow.definition())
        for k in ("start", "end"):
            out[k] = dict(out[k], required=False)
        return out


class AutomationRunEvent(PihomeEvent):
    """Run an automation's action now (it runs even when off or waiting)."""

    type = "automation_run"

    def __init__(self, store=None, id=None, **kwargs):
        super().__init__()
        self.store, self.id = store, id

    def execute(self):
        store = _store(self.store)
        if store is None:
            return _store_missing(self.store)
        rule = store.get(str(self.id or ""))
        if rule is None:
            return _err(f"{store.label} rule '{self.id}' not found", 404)
        if not store.fire(rule, force=True):
            return _err("It could not run", 500)
        return _ok("Ran it")

    def to_definition(self):
        return {"type": self.type, "store": self.type_def("string"), "id": self.type_def("string")}


class AutomationRemoveEvent(PihomeEvent):
    """Delete an automation from any store."""

    type = "automation_remove"

    def __init__(self, store=None, id=None, **kwargs):
        super().__init__()
        self.store, self.id = store, id

    def execute(self):
        store = _store(self.store)
        if store is None:
            return _store_missing(self.store)
        result = store.remove(self.id)
        _refresh_automations()
        return result

    def to_definition(self):
        return {"type": self.type, "store": self.type_def("string"), "id": self.type_def("string")}


def _refresh_automations():
    """Redraw the Automations screen if it is open, so the wall agrees."""
    try:
        from interface.pihomescreenmanager import PIHOME_SCREEN_MANAGER as sm
        screen = sm.loaded_screens.get("_automations")
        if screen is not None and getattr(screen, "is_open", False) and hasattr(screen, "_render"):
            screen._render()
    except Exception as e:
        PIHOME_LOGGER.error(f"web: could not refresh Automations: {e}")


class ActionKindsEvent(PihomeEvent):
    """The kinds the "Then" picker offers (built-in and screen ones)."""

    type = "action_kinds"

    def __init__(self, **kwargs):
        super().__init__()

    def execute(self):
        from components.ActionPicker import actionmodel as am
        from composites.AppMenu import appmodel
        hues = appmodel.CATEGORY_HUES

        def hue(h):
            return hues.get(h, h if str(h).startswith("#") else hues[appmodel.CATEGORY_MORE])
        # all_kinds() gives (id, label, glyph, category) tuples
        kinds = [{"id": k, "label": label, "glyph": glyph, "hue": hue(cat)}
                 for k, label, glyph, cat in am.all_kinds()]
        return _ok(f"{len(kinds)} kind(s)", kinds=kinds)

    def to_definition(self):
        return {"type": self.type}


class ActionChoicesEvent(PihomeEvent):
    """One kind's choices, each a ready event, as the wall's picker shows them."""

    type = "action_choices"

    def __init__(self, kind=None, **kwargs):
        super().__init__()
        self.kind = kind

    def execute(self):
        from components.ActionPicker import actioncatalog, actionmodel as am
        if not self.kind:
            return _err("'kind' is required")
        choices = _jsonable(actioncatalog.build(self.kind, with_value=False))
        for c in choices:
            if isinstance(c.get("event"), dict):
                c["sentence"] = am.describe_action(c["event"])
        return _ok(f"{len(choices)} choice(s)", kind=self.kind, choices=choices,
                   empty=am.empty_hint(self.kind) if not choices else None)

    def to_definition(self):
        return {"type": self.type, "kind": self.type_def("string")}


class DescribeActionEvent(PihomeEvent):
    """An event as the sentence Automations shows ("Start a 25 min timer")."""

    type = "describe_action"

    def __init__(self, event=None, **kwargs):
        super().__init__()
        self.event = event

    def execute(self):
        from components.ActionPicker import actionmodel as am
        if not isinstance(self.event, dict):
            return _err("'event' must be an event")
        return _ok("ok", sentence=am.describe_action(self.event))

    def to_definition(self):
        return {"type": self.type, "event": self.type_def("event")}


def _manifests():
    out = []
    for path in sorted(glob.glob("./screens/*/manifest.json")):
        try:
            with open(path) as f:
                m = json.load(f)
        except Exception:
            continue
        if not m.get("disabled"):
            out.append((os.path.basename(os.path.dirname(path)), m))
    return out


def setting_card(s, raw):
    """One setting for the web: never sends a secret's value, only whether it is set."""
    from screens.Settings import settingsmodel as sm
    raw = "" if raw is None else str(raw)
    secret = s.secret
    return {
        "section": s.section, "key": s.key, "type": s.type, "title": s.title, "desc": s.desc,
        "options": s.options, "secret": secret, "keypad": s.keypad,
        "segmented": s.segmented, "labels": s.bool_labels, "style": s.style,
        "swatches": s.swatch_colors if s.style else None,
        "value": "" if secret else raw,
        "is_set": bool(raw.strip()),
        "display": sm.display_value(s, raw),
    }


class SettingsHubEvent(PihomeEvent):
    """The Settings hub: sections in order, with status, groups and values.

    Secret values (tokens, passwords, codes) never leave the Pi: their ``value``
    is empty and ``is_set`` says whether one is stored. Save with
    ``PUT /settings/<section>`` as before.
    """

    type = "settings_hub"

    def __init__(self, **kwargs):
        super().__init__()

    def execute(self):
        from screens.Settings import settingsmodel as sm
        from util.configuration import CONFIG
        try:
            from util.homewidgets import HOME_WIDGETS
            widget_status = HOME_WIDGETS.status_of
        except Exception:
            widget_status = None
        apps = {e.screen_dir: e for e in _apps_by_dir().values()}

        def get(section, key):
            return CONFIG.get(section, key, "")

        out = []
        for sec in sm.sections_from_manifests(_manifests()):
            text, tone = sm.section_status(sec, get, widget_status)
            app = apps.get(sec.id.split(":")[0])
            enable = sec.enable_switch
            out.append({
                "id": sec.id, "label": sec.label, "glyph": sec.icon, "group": sec.group,
                "category": app.category if app else "system",
                "hue": app.hue if app else "#C9C0B5",
                "status": text, "tone": tone,
                "enable": setting_card(enable, get(enable.section, enable.key)) if enable else None,
                "groups": [{"title": g.title, "settings": [
                    setting_card(s, get(s.section, s.key)) for s in g.settings if not s.is_enable_switch]}
                    for g in sec.groups],
            })
        return _ok(f"{len(out)} section(s)", sections=out)

    def to_definition(self):
        return {"type": self.type}


class TimerControlEvent(PihomeEvent):
    """Pause, resume, lengthen or cancel a running timer, by its place in the status list."""

    type = "timer_control"
    ACTIONS = ("pause", "resume", "toggle", "add", "cancel")

    def __init__(self, index=None, id=None, action=None, seconds=60, **kwargs):
        super().__init__()
        self.index, self.id, self.action = index, id, str(action or "").strip().lower()
        try:
            self.seconds = max(1, int(seconds))
        except (TypeError, ValueError):
            self.seconds = 60

    def execute(self):
        from composites.TimerDrawer.timerdrawer import TIMER_DRAWER as td
        if self.action not in self.ACTIONS:
            return _err(f"'action' must be one of {', '.join(self.ACTIONS)}")
        timer = td.find(self.id) if self.id else None
        if timer is None and self.index is not None:
            try:
                timer = td.timers[int(self.index)]
            except (TypeError, ValueError, IndexError):
                timer = None
        if timer is None:
            return _err("No such timer", 404)
        if self.action == "cancel":
            td.cancel(timer)
        elif self.action == "add":
            td.add_time(timer, self.seconds)
        elif self.action == "pause":
            td.pause(timer)
        elif self.action == "resume":
            td.resume(timer)
        else:
            td.toggle(timer)
        return _ok("Done")

    def to_definition(self):
        return {"type": self.type,
                "index": self.type_def("integer", False, "Position in the status timers list"),
                "id": self.type_def("string", False, "The id the timer was started with"),
                "action": self.type_def("option", True, "What to do", list(self.ACTIONS)),
                "seconds": self.type_def("integer", False, "For add (default 60)")}


def _manifests_by_dir():
    return {d: m for d, m in _manifests()}


def _source(store, manifests):
    from composites.AppMenu import appmodel
    from screens.Automations import automodel
    info = automodel.source_info(store, manifests)
    info["hue"] = appmodel.CATEGORY_HUES.get(info["category"], appmodel.CATEGORY_HUES[appmodel.CATEGORY_MORE])
    info["examples"] = list(getattr(store, "examples", None) or [])
    return info


def _names(manifests):
    """Display names an action may name (apps, HA entities), as Automations uses."""
    names = {m["id"]: m["label"] for m in manifests.values() if m.get("id") and m.get("label")}
    try:
        from services.homeassistant.homeassistant import HOME_ASSISTANT
        states = getattr(HOME_ASSISTANT, "current_states", None) or {}
        for entity_id, st in (states.items() if isinstance(states, dict) else []):
            name = ((st or {}).get("attributes") or {}).get("friendly_name")
            if name:
                names[entity_id] = name
    except Exception:
        pass
    return names


def rule_key(store, rule):
    """A rule's id, or the store's own key for it when rules have none (Bluetooth's device|command)."""
    rid = str(rule.get("id") or "")
    if rid:
        return rid
    key_fn = getattr(store, "_key_fn", None)
    return str(key_fn(rule)) if key_fn else ""


class WebAutomationsEvent(PihomeEvent):
    """The Automations overview: one card per rule, as the wall draws them."""

    type = "web_automations"

    def __init__(self, **kwargs):
        super().__init__()

    def execute(self):
        from components.ActionPicker.actionmodel import describe_action
        from screens.Automations import automodel
        from util.rulestore import RULE_STORES
        manifests = _manifests_by_dir()
        names = _names(manifests)
        sources, cards = [], []
        for store in RULE_STORES.values():
            try:
                source = _source(store, manifests)
                rules = store.list()["body"].get("rules", [])
            except Exception as e:
                PIHOME_LOGGER.error(f"web: bad automation store {store!r}: {e}")
                continue
            if not source["create_event"]:
                continue
            sources.append(source)
            for rule in rules:
                try:
                    action = describe_action(rule.get("event"), names) if isinstance(rule.get("event"), dict) \
                        else store.describe_action(rule)
                    c = automodel.card(source, rule, store.describe(rule), action)
                    c["id"] = rule_key(store, rule)
                except Exception as e:
                    PIHOME_LOGGER.error(f"web: could not describe a {store.key} rule: {e}")
                    continue
                c["hue"] = source["hue"]
                c["source_label"] = source["label"]
                c["rule"] = _jsonable(rule)
                cards.append(c)
        cards = automodel.sort_cards(cards)
        return _ok(f"{len(cards)} automation(s)", sources=sources, cards=cards,
                   on=sum(1 for c in cards if c["enabled"]))

    def to_definition(self):
        return {"type": self.type}


class AutomationFormEvent(PihomeEvent):
    """The create form for one store, filled from a rule when editing."""

    type = "automation_form"

    def __init__(self, store=None, id=None, **kwargs):
        super().__init__()
        self.store, self.id = store, id

    def execute(self):
        from components.ActionPicker import actioncatalog, actionmodel as am
        from screens.Automations import automodel
        store = _store(self.store)
        if store is None:
            return _store_missing(self.store)
        create = getattr(store, "create_event", None)
        if not create:
            return _err(f"{store.label} rules can't be made here", 409)
        rule = store.get(str(self.id)) if self.id else None
        if self.id and rule is None:
            return _err(f"{store.label} rule '{self.id}' not found", 404)
        definition = actioncatalog.definition(create)
        fields = automodel.form_fields(definition)
        event_name = automodel.event_field(fields)
        event = (rule or {}).get(event_name) if event_name else None
        return _ok("ok", source=_source(store, _manifests_by_dir()),
                   create_event=create, fields=_jsonable(fields),
                   values=_jsonable(automodel.initial_values(fields, rule)),
                   event_field=event_name,
                   event=_jsonable(event) if isinstance(event, dict) else None,
                   sentence=am.describe_action(event) if isinstance(event, dict) else None,
                   has_wait=automodel.has_wait(fields),
                   waits=[{"seconds": s, "label": t} for s, t in automodel.WAITS],
                   wait=(rule or {}).get("cooldown", 0) or 0,
                   has_id=automodel.has_id_field(definition),
                   rule=_jsonable(rule) if rule else None)

    def to_definition(self):
        return {"type": self.type, "store": self.type_def("string"), "id": self.type_def("string", False)}
