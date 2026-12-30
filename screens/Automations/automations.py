"""AutomationsScreen: every "when this happens, do that" rule in PiHome.

Automations live in rule stores that each screen creates for itself
(util/rulestore.py), plus adapters for the older AirPlay and Home Assistant
listeners (util/rule_adapters.py). This screen lists them all as When / Then
cards and lets you switch one off, run it now, change it, delete it, or make a
new one on the Pi.

Nothing here knows about any particular screen. A store names its
``create_event``; that event's ``to_definition()`` describes the fields a rule
needs, and the create sheet is drawn from it (screens/Automations/automodel.py).
So a new screen gets a working create flow by declaring its store and
describing its event. The "Then" step is the shared ActionPicker
(components/ActionPicker), the same one the Bluetooth screen uses.
"""

import json
import os
import threading
from types import SimpleNamespace

from kivy.clock import Clock
from kivy.lang import Builder
from kivy.metrics import dp, sp
from kivy.properties import BooleanProperty, ColorProperty, StringProperty
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.gridlayout import GridLayout
from kivy.uix.scrollview import ScrollView
from kivy.uix.widget import Widget

from components.ActionPicker import actioncatalog
from components.ActionPicker.actionmodel import describe_action
from components.Msgbox.msgbox import MSGBOX_BUTTONS, MSGBOX_FACTORY, MSGBOX_TYPES
from components.Sheet.sheetkit import (
    KitButton, KitGlyphTile, glyph, hue, kicker, label, paint, sheet_colors, with_alpha,
)
from components.Switch.switch import PiHomeSwitch
from interface.pihomescreen import PiHomeScreen
from screens.Automations import automodel as am
from screens.Automations.autowidgets import (
    AutoCard, CreateSheet, DetailSheet, KitTapBox, LongPicker, STEP_THEN, STEP_WHEN,
)
from theme.theme import Theme
from util.configuration import CONFIG
from util.helpers import toast
from util.phlog import PIHOME_LOGGER
from util.rulestore import RULE_STORES

Builder.load_file("./screens/Automations/automations.kv")

_TH = Theme()
_SELF_ID = "_automations"


def _escape(text):
    """Make text safe inside Kivy markup."""
    return text.replace("&", "&amp;").replace("[", "&bl;").replace("]", "&br;")


class AutomationsScreen(PiHomeScreen):

    bg_color = ColorProperty(_TH.get_color(_TH.BACKGROUND_PRIMARY))
    header_color = ColorProperty(_TH.get_color(_TH.BACKGROUND_SECONDARY))
    text_color = ColorProperty(_TH.get_color(_TH.TEXT_PRIMARY))
    muted_color = ColorProperty(_TH.get_color(_TH.TEXT_SECONDARY))
    accent_color = ColorProperty(_TH.get_color(_TH.ACCENT_PRIMARY))
    status_color = ColorProperty(_TH.get_color(_TH.TEXT_SECONDARY))

    tile_color = ColorProperty([0.62, 0.82, 0.94, 0.17])
    hue_color = ColorProperty([0.62, 0.82, 0.94, 1])
    pill_fill = ColorProperty([1, 1, 1, 0.07])
    pill_color = ColorProperty([0.6, 0.6, 0.6, 1])
    pill_text = StringProperty("")
    header_glyph = StringProperty(glyph("autorenew"))
    show_new = BooleanProperty(True)

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._colors = None
        self._sheet = None
        self._entry = None          # keypad / long list over the create sheet
        self._filter = None
        self._cards = []
        self._card_widgets = []
        self._focus = -1
        self._manifests = None
        self._names = {}
        self._definitions = {}
        self._detail_key = None
        self._rule_index = {}
        Clock.schedule_once(self._wire, 0)

    def _wire(self, *_):
        btn = self.ids.get("new_btn")
        if btn is not None:
            btn.glyph = glyph("add")
            btn.tap_callback = lambda: self.open_create()

    # ── Lifecycle ────────────────────────────────────────────────────────────

    def on_enter(self, *args):
        super().on_enter(*args)
        # Legacy AirPlay / HA listeners register through adapters, late.
        try:
            from util.rule_adapters import register_adapters
            register_adapters()
        except Exception as e:
            PIHOME_LOGGER.error(f"Automations: adapter registration failed: {e}")
        # Theme first: cards are handed colours when they are built.
        super().on_config_update(CONFIG)
        self._apply_colors()
        self._names = self._load_names()
        self._definitions = {}
        self._render()

    def on_pre_leave(self, *args):
        self._close_sheet()
        return super().on_pre_leave(*args)

    def on_config_update(self, config):
        super().on_config_update(config)
        self._apply_colors()
        if self.is_open:
            self._close_sheet()
            self._render()

    def _apply_colors(self):
        self._colors = c = sheet_colors(self)
        self.tile_color = with_alpha(hue("devices"), 0.17)
        self.hue_color = hue("devices", c, fg=True)
        btn = self.ids.get("new_btn")
        if btn is not None:
            btn.fill_color = c["accent"]
            btn.label_color = c["on_accent"]

    # ── Sources and names ────────────────────────────────────────────────────

    def _load_manifests(self):
        if self._manifests is None:
            out = {}
            for name in sorted(os.listdir("./screens")):
                path = os.path.join("./screens", name, "manifest.json")
                try:
                    with open(path) as f:
                        out[name] = json.load(f)
                except Exception:
                    continue
            self._manifests = out
        return self._manifests

    def _sources(self):
        """(source info, store) for every registered store, in registry order."""
        manifests = self._load_manifests()
        out = []
        for store in RULE_STORES.values():
            try:
                info = am.source_info(store, manifests)
            except Exception as e:
                PIHOME_LOGGER.error(f"Automations: bad store {store!r}: {e}")
                continue
            if info["create_event"]:
                out.append((info, store))
        return out

    def _load_names(self):
        """Display names for ids an action may name: apps and HA entities."""
        names = {}
        for m in self._load_manifests().values():
            if m.get("id") and m.get("label"):
                names[m["id"]] = m["label"]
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

    def _rules(self, store):
        try:
            return store.list()["body"].get("rules", [])
        except Exception as e:
            PIHOME_LOGGER.error(f"Automations: store '{store.key}' failed to list: {e}")
            return []

    def _action_text(self, rule):
        return describe_action(rule.get("event"), self._names)

    # ── Overview ─────────────────────────────────────────────────────────────

    def _render(self):
        body = self.ids.get("body")
        if body is None or self._colors is None:
            return
        sources = self._sources()
        cards, self._rule_index = [], {}
        for info, store in sources:
            for rule in self._rules(store):
                card = am.card(info, rule, store.describe(rule), self._action_text(rule))
                if not card["id"]:
                    # Rules keyed by something else (Bluetooth: device|command) have no
                    # id; the store finds them by that key, so each card stays distinct.
                    key_fn = getattr(store, "_key_fn", None)
                    card["id"] = str(key_fn(rule)) if key_fn else ""
                cards.append(card)
                self._rule_index[(info["key"], card["id"])] = (info, store, rule)
        self._cards = am.sort_cards(cards)
        self.pill_text = am.header_pill(self._cards)
        on = any(c["enabled"] for c in self._cards)
        self.pill_color = self._colors["good"] if on else self._colors["muted"]
        self.pill_fill = with_alpha(self.pill_color, 0.12)
        # The first-run view has its own, bigger New button.
        self.show_new = bool(sources) and bool(self._cards)
        if self._filter and not any(c["source"] == self._filter for c in self._cards):
            self._filter = None

        self._render_chips([s for s, _ in sources])
        body.clear_widgets()
        self._grid, self._card_cache = None, {}
        self._card_widgets = []
        self._focus = -1
        if self._cards:
            body.add_widget(self._overview())
        else:
            body.add_widget(self._first_run(sources))

    def _render_chips(self, sources):
        row = self.ids.chip_row
        row.clear_widgets()
        chips = am.chips(sources, self._cards)
        if len(chips) <= 2:          # All + one source: nothing to filter
            self.ids.chip_scroll.height = 0
            return
        self.ids.chip_scroll.height = dp(48)
        c = self._colors
        for key, text, count in chips:
            on = key == self._filter
            btn = KitButton(text=f"{text}  {count}", height=dp(36), font_size=sp(13.5),
                            fill_color=c["accent"] if on else with_alpha(c["text"], 0.07),
                            label_color=c["on_accent"] if on else c["text"])
            btn.tap_callback = lambda k=key: self._set_filter(k)
            row.add_widget(btn)

    def _set_filter(self, key):
        """Show one source's cards, reusing the cards already built."""
        self._filter = key
        grid = getattr(self, "_grid", None)
        if grid is None or not self._cards:
            self._render()
            return
        self._render_chips([s for s, _ in self._sources()])
        grid.clear_widgets()
        self._card_widgets = []
        self._focus = -1
        for card in am.filter_cards(self._cards, self._filter):
            w = self._card_cache.get((card["source"], card["id"]))
            if w is None:
                w = self._card_widget(card)
            else:
                self._card_widgets.append(w)
            grid.add_widget(w)
        self._scroll.scroll_y = 1

    def _overview(self):
        c = self._colors
        scroll = ScrollView(do_scroll_x=False, bar_width=dp(3),
                            bar_color=with_alpha(c["accent"], 0.6),
                            scroll_type=["bars", "content"])
        grid = GridLayout(cols=2, spacing=dp(10), size_hint_y=None,
                          padding=(dp(16), 0, dp(16), dp(16)))
        grid.bind(minimum_height=grid.setter("height"))
        self._card_cache = {}
        for card in am.filter_cards(self._cards, self._filter):
            grid.add_widget(self._card_widget(card))
        scroll.add_widget(grid)
        self._scroll, self._grid = scroll, grid
        return scroll

    def _card_widget(self, card):
        c = self._colors
        fresh = card["fresh"]
        w = AutoCard(when_text=card["when"], then_text=card["then"], meta=card["meta"],
                     glyph=glyph(card["icon"]), enabled=card["enabled"],
                     card_color=with_alpha(c["accent"], 0.10) if fresh else c["card"],
                     tile_color=with_alpha(hue(card["category"]), 0.17),
                     hue_color=hue(card["category"], c, fg=True),
                     text_color=c["text"], muted_color=c["muted"],
                     meta_color=c["accent"] if fresh else c["muted"],
                     accent_color=c["accent"])
        w.tap_callback = lambda k=(card["source"], card["id"]): self.open_detail(*k)
        self._card_cache[(card["source"], card["id"])] = w
        if card["can_toggle"]:
            w.add_switch(self._switch(card["enabled"],
                                      lambda v, k=(card["source"], card["id"]): self._toggle(*k, v)))
        self._card_widgets.append(w)
        return w

    @staticmethod
    def _switch(value, on_change):
        switch = PiHomeSwitch(size=(dp(46), dp(26)))
        # Snap without animating or firing: a rebuild must not re-enter _toggle.
        switch.set_state(value, animate=False)
        switch.on_change = on_change
        return switch

    def _first_run(self, sources):
        c = self._colors
        box = BoxLayout(orientation="vertical", padding=(dp(24), dp(8), dp(24), dp(12)),
                        spacing=dp(14))
        top = BoxLayout(orientation="horizontal", size_hint_y=None, height=dp(64),
                        spacing=dp(16))
        words = BoxLayout(orientation="vertical", spacing=dp(4))
        words.add_widget(label("Make PiHome react on its own", c, size=24, extra=True,
                               size_hint_y=None, height=dp(32)))
        if sources:
            sub = "Start from an idea below, or build one from scratch."
        else:
            sub = "None of your screens offers automations yet."
        words.add_widget(label(sub, c, size=14.5, color="muted", bold=True,
                               size_hint_y=None, height=dp(22)))
        top.add_widget(words)
        if sources:
            new = KitButton(text="New automation", glyph=glyph("add"), fill_color=c["accent"],
                            label_color=c["on_accent"], pos_hint={"center_y": 0.5})
            new.tap_callback = lambda: self.open_create()
            top.add_widget(new)
        box.add_widget(top)

        ideas = am.ideas([(info, getattr(store, "examples", []), self._rules(store),
                           store.describe) for info, store in sources])
        if ideas:
            box.add_widget(kicker("IDEAS FOR YOUR PIHOME", c))
            grid = GridLayout(cols=2, spacing=dp(10), size_hint_y=None)
            grid.bind(minimum_height=grid.setter("height"))
            for idea in ideas:
                grid.add_widget(self._idea_card(idea))
            box.add_widget(grid)
        elif sources:
            names = ", ".join(s["label"] for s, _ in sources)
            box.add_widget(label("Automations can start from: " + names + ".", c,
                                 size=14, color="muted", size_hint_y=None, height=dp(40)))
        box.add_widget(Widget())
        return box

    def _idea_card(self, idea):
        c = self._colors
        card = BoxLayout(orientation="horizontal", size_hint_y=None, height=dp(104),
                         padding=(dp(14), dp(12), dp(12), dp(12)), spacing=dp(12))
        paint(card, c["card"], dp(16))
        card.add_widget(KitGlyphTile(size=(dp(40), dp(40)), glyph=glyph(idea["icon"]),
                                     fill_color=with_alpha(hue(idea["category"]), 0.17),
                                     glyph_color=hue(idea["category"], c, fg=True),
                                     pos_hint={"center_y": 0.5}))
        muted = "".join("%02x" % int(v * 255) for v in c["muted"][:3])
        words = (f"[color={muted}]When[/color] {_escape(idea['when'])}\n"
                 f"[color={muted}]Then[/color] {_escape(idea['then'])}")
        card.add_widget(label(words, c, size=14, bold=True, markup=True,
                              line_height=1.1, max_lines=4))
        add = KitButton(text="Add", height=dp(38), font_size=sp(13.5),
                        fill_color=with_alpha(c["accent"], 0.16), label_color=c["accent"],
                        pos_hint={"center_y": 0.5})
        add.tap_callback = lambda p=idea["payload"], s=idea["source"]: self._add_idea(s, p)
        card.add_widget(add)
        return card

    def _add_idea(self, source_key, payload):
        def go(definition):
            sent = dict(payload)
            if am.has_id_field(definition) and not sent.get("id"):
                sent["id"] = am.build_payload("x", definition, [], {}, None)["id"]
            self._send(source_key, sent, None)
        self._definition(source_key, go)

    # ── Changing rules ───────────────────────────────────────────────────────

    def _lookup(self, source_key, rid):
        return self._rule_index.get((source_key, rid))

    def _toggle(self, source_key, rid, value):
        found = self._lookup(source_key, rid)
        if not found:
            return
        response = found[1].set_enabled(rid, value)
        if response.get("code") != 200:
            toast(response["body"].get("message", "Could not update"), "warning", 3)
            Clock.schedule_once(lambda dt: self._refresh(), 0.25)
            return
        if getattr(self, "_detail_key", None) or self._sheet is not None:
            Clock.schedule_once(lambda dt: self._refresh(), 0.25)
            return
        # From a card's own switch: update that card and the header, no rebuild.
        info, store, rule = found
        rule = store.get(rid) or dict(rule, enabled=value)
        self._rule_index[(source_key, rid)] = (info, store, rule)
        for i, card in enumerate(self._cards):
            if card["source"] == source_key and card["id"] == rid:
                fresh = am.card(info, rule, store.describe(rule), self._action_text(rule))
                fresh["id"] = card["id"]
                self._cards[i] = card = fresh
                w = getattr(self, "_card_cache", {}).get((source_key, rid))
                if w is not None:
                    c = self._colors
                    w.enabled = card["enabled"]
                    w.meta = card["meta"]
                    w.meta_color = c["accent"] if card["fresh"] else c["muted"]
                    w.card_color = with_alpha(c["accent"], 0.10) if card["fresh"] else c["card"]
        self.pill_text = am.header_pill(self._cards)
        on = any(c["enabled"] for c in self._cards)
        self.pill_color = self._colors["good"] if on else self._colors["muted"]
        self.pill_fill = with_alpha(self.pill_color, 0.12)

    def _refresh(self):
        """Re-render, reopening the detail sheet that was showing."""
        detail = getattr(self, "_detail_key", None)
        self._close_sheet()
        self._render()
        if detail and self._lookup(*detail):
            self.open_detail(*detail)

    def _run(self, source_key, rid):
        found = self._lookup(source_key, rid)
        if not found:
            return
        info, store, rule = found
        try:
            fired = store.fire(rule, force=True)
        except Exception as e:
            PIHOME_LOGGER.error(f"Automations: run failed: {e}")
            fired = False
        if fired:
            toast("Ran: " + self._action_text(rule), "success", 3)
            Clock.schedule_once(lambda dt: self._refresh(), 0.3)
        else:
            toast("That automation has nothing to run", "warning", 3)

    def _set_wait(self, source_key, rid, seconds):
        found = self._lookup(source_key, rid)
        if not found:
            return
        _info, store, rule = found
        response = store.upsert(dict(rule, cooldown=seconds))
        if response.get("code") != 200:
            toast(response["body"].get("message", "Could not update"), "warning", 3)
            return
        self._rule_index[(source_key, rid)] = (_info, store, store.get(rid) or rule)

    def _confirm_delete(self, source_key, rid):
        found = self._lookup(source_key, rid)
        if not found:
            return
        info, store, rule = found
        MSGBOX_FACTORY.show(
            title="Delete automation",
            message="When " + am.when_text(store.describe(rule)) + "\nThen "
                    + self._action_text(rule),
            type=MSGBOX_TYPES["WARNING"],
            buttons=MSGBOX_BUTTONS["YES_NO"],
            on_yes=lambda: self._delete(store, rid),
        )

    def _delete(self, store, rid):
        response = store.remove(rid)
        if response.get("code") != 200:
            toast(response["body"].get("message", "Could not delete"), "warning", 3)
        else:
            toast("Automation deleted", "success", 2)
        self._detail_key = None
        self._close_sheet()
        self._render()

    def _send(self, source_key, payload, existing, window=None):
        """Send a create event; on an edit, tidy up the rule it replaced. Then
        set the rule's days and times on the store (*window*), since some create
        events only copy their own fields."""
        store = next((s for i, s in self._sources() if i["key"] == source_key), None)
        if window is not None:
            from util import rulewindow
            error = rulewindow.normalize(dict(window))
            if error:
                toast("Check the times: " + error.replace("'", ""), "warning", 4)
                return False
        try:
            from events.pihomeevent import PihomeEventFactory
            response = PihomeEventFactory.create_event_from_dict(payload).execute() or {}
        except Exception as e:
            PIHOME_LOGGER.error(f"Automations: save failed: {e}")
            response = {"code": 500, "body": {"message": "That didn't save - check the log"}}
        body = response.get("body") or {}
        if response.get("code") != 200:
            toast(body.get("message") or "Could not save", "warning", 4)
            return False
        new_id = am.saved_id(body) or (existing or {}).get("id")
        if existing is not None and store is not None:
            old = am.replaced_rule_to_remove(existing.get("id"), body)
            if old:
                store.remove(old)
            if existing.get("enabled") is False and getattr(store, "supports_enable", True):
                store.set_enabled(new_id, False)
        saved = "Automation saved"
        if window is not None and store is not None and getattr(store, "supports_window", False):
            result = store.set_window(new_id, window) if new_id else {"code": 404, "body": {}}
            if result.get("code") != 200:
                saved = None
                toast("Saved, but not its days and times", "warning", 5)
                PIHOME_LOGGER.warn(f"Automations: window not saved for {source_key}/{new_id}: "
                                   f"{(result.get('body') or {}).get('message')}")
        if saved:
            toast(saved, "success", 2)
        self._detail_key = None
        self._close_sheet()
        self._render()
        return True

    # ── Sheets ───────────────────────────────────────────────────────────────

    def _show_sheet(self, sheet):
        self._close_sheet(keep_detail=True)
        self._sheet = sheet
        self.ids.root_layer.add_widget(sheet)
        self._nav_button(False)   # it sits on the sheet's top-left corner

    def _close_sheet(self, keep_detail=False):
        self._close_entry()
        if not keep_detail:
            self._detail_key = None
        sheet, self._sheet = self._sheet, None
        if sheet is None:
            return
        if sheet.parent is not None:
            sheet.parent.remove_widget(sheet)
        self._nav_button(True)

    @staticmethod
    def _nav_button(show):
        try:
            from util.helpers import get_app
            btn = get_app().menu_button
            btn.enable() if show else btn.disable()
        except Exception:
            pass

    def open_detail(self, source_key, rid):
        found = self._lookup(source_key, rid)
        if not found:
            return
        info, store, rule = found
        card = next((c for c in self._cards
                     if c["source"] == source_key and c["id"] == rid), None)
        if card is None:
            return
        can_wait = hasattr(store, "upsert") and getattr(store, "supports_enable", True)
        sheet = DetailSheet(self._colors, dict(card, source=info), rule, can_wait,
                            self._switch)
        sheet.on_close = self._close_sheet
        sheet.on_toggle = lambda v: self._toggle(source_key, rid, v)
        sheet.on_wait = lambda s: self._set_wait(source_key, rid, s)
        sheet.on_run = lambda: self._run(source_key, rid)
        sheet.on_delete = lambda: self._confirm_delete(source_key, rid)
        sheet.on_change = lambda step: self.open_create(source_key, rid, step)
        self._show_sheet(sheet)
        self._detail_key = (source_key, rid)

    def open_create(self, source_key=None, rid=None, step=STEP_WHEN):
        sources = [info for info, _ in self._sources()]
        if not sources:
            return
        rule = None
        if rid is not None:
            found = self._lookup(source_key, rid)
            if not found:
                return
            rule = found[2]
        sheet = CreateSheet(self._colors, sources, self._definition, self._describe,
                            self._catalogue, self._ask, rule=rule,
                            source_key=source_key, step=step)
        sheet.on_close = self._close_sheet
        sheet.on_test = self._test_event
        sheet.on_save = lambda key, payload, window=None, r=rule: self._send(key, payload, r, window)
        self._show_sheet(sheet)

    def _definition(self, source_key, done):
        """The create event's to_definition(), off the main thread (HA's may
        fetch states), cached for this visit."""
        if source_key in self._definitions:
            done(self._definitions[source_key])
            return
        store = RULE_STORES.get(source_key)
        event_type = getattr(store, "create_event", None)

        def work():
            definition = {}
            try:
                from events.pihomeevent import PihomeEventFactory
                cls = PihomeEventFactory._load_event_objects().get(event_type)
                if cls is not None:
                    definition = PihomeEventFactory._dumb_init(cls).to_definition() or {}
            except Exception as e:
                PIHOME_LOGGER.error(f"Automations: no definition for {event_type}: {e}")

            def apply(dt, d=definition):
                self._definitions[source_key] = d
                done(d)
            Clock.schedule_once(apply, 0)
        threading.Thread(target=work, daemon=True, name="automations-def").start()

    def _describe(self, source_key, values):
        store = RULE_STORES.get(source_key)
        return store.describe(dict(values)) if store is not None else ""

    def _catalogue(self, kind, source_key, values):
        trigger = self._describe(source_key, values) or "Automation ran"
        messages = [(trigger[:1].upper() + trigger[1:], "Says what happened")]
        return actioncatalog.build(kind, exclude_app=_SELF_ID, messages=messages,
                                   with_value=False)

    def _test_event(self, event):
        try:
            from events.pihomeevent import PihomeEventFactory
            PihomeEventFactory.create_event_from_dict(dict(event)).execute()
        except Exception as e:
            PIHOME_LOGGER.error(f"Automations: test failed: {e}")
            toast("That action failed - check the log", "warning", 3)

    # Field entry over the create sheet

    def _ask(self, field, current, set_value):
        self._close_entry()
        c = self._colors
        if field["kind"] == am.FIELD_OPTION:
            entry = LongPicker(c, field["label"], field["options"], current,
                               on_pick=lambda v: (self._close_entry(), set_value(v)),
                               on_close=self._close_entry)
        else:
            try:
                from screens.Settings.settings import SettingsSheet
            except Exception as e:
                PIHOME_LOGGER.error(f"Automations: no keypad: {e}")
                return
            section = SimpleNamespace(label="New automation")
            setting = SimpleNamespace(
                title=field["label"] + (f" ({field['unit']})" if field["unit"] else ""),
                desc=field["help"], secret=False,
                keypad="number" if field["kind"] == am.FIELD_NUMBER else "")

            def save(text, f=field):
                self._close_entry()
                if f["kind"] == am.FIELD_NUMBER:
                    number = am.parse_number(text)
                    if number is None and text:
                        toast("That isn't a number", "warning", 3)
                        return
                    set_value(number)
                else:
                    set_value(text)
            entry = SettingsSheet(section, setting,
                                  "" if current is None else am.format_number(current)
                                  if field["kind"] == am.FIELD_NUMBER else str(current),
                                  c, save, self._close_entry)
        self._entry = entry
        self.ids.root_layer.add_widget(entry)

    def _close_entry(self):
        entry, self._entry = self._entry, None
        if entry is not None and entry.parent is not None:
            entry.parent.remove_widget(entry)

    # ── Rotary encoder ───────────────────────────────────────────────────────

    def on_rotary_turn(self, direction, button_pressed):
        if self._entry is not None:
            return True
        if isinstance(self._sheet, CreateSheet):
            self._sheet.knob_turn(direction)
            return True
        if self._sheet is not None or not self._card_widgets:
            return True
        self._focus = max(0, min(len(self._card_widgets) - 1, self._focus + direction)) \
            if self._focus >= 0 else 0
        for i, w in enumerate(self._card_widgets):
            w.focused = i == self._focus
        scroll = getattr(self, "_scroll", None)
        if scroll is not None:
            scroll.scroll_to(self._card_widgets[self._focus], padding=dp(10), animate=False)
        return True

    def on_rotary_pressed(self):
        if self._entry is not None:
            return True
        if isinstance(self._sheet, CreateSheet):
            self._sheet.knob_press()
            return True
        if self._sheet is not None:
            return True
        if 0 <= self._focus < len(self._card_widgets):
            self._card_widgets[self._focus].tap_callback()
        elif self._sources():
            self.open_create()
        return True

    def on_rotary_long_pressed(self):
        if self._entry is not None:
            self._close_entry()
        elif self._sheet is not None:
            self._close_sheet()
        else:
            self.go_back()
        return True
