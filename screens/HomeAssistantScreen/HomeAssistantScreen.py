"""Home Assistant screen (board D): a room rail and a knob-first device list.

Fast by construction:
- The list is a RecycleView, so only the rows on screen exist (about seven),
  whatever the number of entities. Switching rooms just swaps its data.
- A row is one widget with four labels; switches, sliders and tiles are drawn
  on its canvas. Full controls (the old device cards) are built only when a row
  is held.
- Rooms come from Home Assistant areas, fetched once in the background and
  cached in ``cache/ha_entity_meta.json``; until then rows group by kind.
- Taps update the row at once (optimistic) and call HA on a thread.

Knob: turn moves the focus, hold + turn changes the focused row's level
(brightness, temperature, volume), press toggles it. Rows and rooms are built
by ``hamodel.py`` (unit-tested headlessly).
"""

import json
import os
import time
from collections import ChainMap
from threading import Thread

from kivy.clock import Clock
from kivy.graphics import Color, Rectangle
from kivy.lang import Builder
from kivy.metrics import dp
from kivy.properties import (AliasProperty, BooleanProperty, ColorProperty, NumericProperty,
                             ObjectProperty, StringProperty)
from kivy.uix.behaviors import ButtonBehavior
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.floatlayout import FloatLayout
from kivy.uix.label import Label
from kivy.uix.recycleview.views import RecycleDataViewBehavior
from kivy.uix.widget import Widget

from composites.HomeAssistant import quicktiles as qt
from composites.HomeAssistant.hadevicecard import (  # noqa: F401 - registers kv rules
    HAClimateCard, HACoverCard, HALightCard, HAMediaCard, HAToggleCard, HATriggerCard,
    load_ha_favorites, make_ha_card,
)
from interface.pihomescreen import PiHomeScreen
from screens.HomeAssistantScreen import hamodel as hm
from services.homeassistant.homeassistant import HOME_ASSISTANT, HomeAssistantListener
from theme.theme import Theme
from util.configuration import CONFIG
from util.phlog import PIHOME_LOGGER

META_FILE = "cache/ha_entity_meta.json"
META_MAX_AGE = 6 * 3600          # refetch areas in the background after this
_HOLD_SECONDS = 0.55
_SEND_DELAY = 0.35               # knob/slider: send the final value this long after the last change
_SWITCH_W = dp(76)               # right-hand tap zone of a row (switch or Run pill)
_GOOD = (0.561, 0.82, 0.62, 1)
_WARN = (0.941, 0.753, 0.376, 1)

_ROW_H = dp(56)
_ROW_H_EXPANDED = dp(96)
_ROW_H_SETTINGS = dp(48)
_ROW_SPACING = dp(6)

_CARD_H = {HALightCard: dp(108), HAToggleCard: dp(72), HACoverCard: dp(72),
           HATriggerCard: dp(72), HAClimateCard: dp(120), HAMediaCard: dp(130)}

GLYPH_STAR = ""
GLYPH_ROOM = ""            # home
GLYPH_KIND = ""            # apps
GLYPH_TUNE = ""            # tune
GLYPH_MORE = ""            # expand_more
GLYPH_LESS = ""            # expand_less

Builder.load_file("./screens/HomeAssistantScreen/HomeAssistantScreen.kv")


def _mix(c, a):
    return [c[0], c[1], c[2], a]


def _load_meta():
    try:
        with open(META_FILE) as f:
            data = json.load(f)
        return data.get("meta") or {}, float(data.get("ts") or 0)
    except Exception:
        return {}, 0.0


def _save_meta(meta):
    try:
        os.makedirs(os.path.dirname(META_FILE), exist_ok=True)
        tmp = META_FILE + ".tmp"
        with open(tmp, "w") as f:
            json.dump({"ts": time.time(), "meta": meta}, f)
        os.replace(tmp, META_FILE)
    except Exception as e:
        PIHOME_LOGGER.error(f"HomeAssistant: could not cache areas: {e}")


# ─────────────────────────────────────────────────────────────────────────────
# Widgets
# ─────────────────────────────────────────────────────────────────────────────

class HaListenerRow(BoxLayout):
    """Single row in the Listeners view."""

    listener_id = StringProperty("")
    entity_label = StringProperty("")
    trigger_label = StringProperty("")
    action_label = StringProperty("")
    text_color = ColorProperty([1, 1, 1, 0.9])
    muted_color = ColorProperty([1, 1, 1, 0.4])
    accent_color = ColorProperty([0.737, 0.384, 0.251, 1.0])

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.delete_cb = None
        Clock.schedule_once(self._build_canvas)

    def _build_canvas(self, *_):
        strip = self.ids.accent_strip
        with strip.canvas:
            Color(*self.accent_color)
            rect = Rectangle(pos=strip.pos, size=strip.size)
        strip.bind(pos=lambda w, v: setattr(rect, "pos", v), size=lambda w, v: setattr(rect, "size", v))
        with self.canvas.after:
            tc = self.text_color
            Color(tc[0], tc[1], tc[2], 0.06)
            sep = Rectangle(pos=self.pos, size=(self.width, dp(1)))
        self.bind(pos=lambda *_: setattr(sep, "pos", self.pos),
                  size=lambda *_: setattr(sep, "size", (self.width, dp(1))))

    def on_touch_down(self, touch):
        if self.ids.delete_lbl.collide_point(*touch.pos):
            if self.delete_cb:
                self.delete_cb(self.listener_id)
            return True
        return super().on_touch_down(touch)


class HaRailButton(ButtonBehavior, BoxLayout):
    glyph = StringProperty(GLYPH_ROOM)
    text = StringProperty("")
    count = StringProperty("")
    room_id = StringProperty("")
    fill = ColorProperty([0, 0, 0, 0])
    fg = ColorProperty([1, 1, 1, 0.8])
    accent = ColorProperty([1, 1, 1, 1])


class HaDetailHolder(BoxLayout):
    sheet_color = ColorProperty([0, 0, 0, 1])
    border_color = ColorProperty([1, 1, 1, 0.1])


class HaRow(RecycleDataViewBehavior, Widget):
    """One list row. All looks come in through RecycleView data."""

    index = NumericProperty(0)
    kind = StringProperty(hm.ROW_DEVICE)
    entity_id = StringProperty("")
    glyph = StringProperty("")
    name = StringProperty("")
    sub = StringProperty("")
    state_text = StringProperty("")
    indent = NumericProperty(0)
    right_w = NumericProperty(dp(150))
    focused = BooleanProperty(False)
    expanded = BooleanProperty(False)
    level = NumericProperty(0)
    show_switch = BooleanProperty(False)
    switch_on = BooleanProperty(False)
    show_pill = BooleanProperty(False)
    dim = NumericProperty(1)
    row_size = ObjectProperty(None, allownone=True)
    owner = ObjectProperty(None, allownone=True)
    row_bg = ColorProperty([1, 1, 1, 0.04])
    row_border = ColorProperty([1, 1, 1, 0.07])
    icon_bg = ColorProperty([1, 1, 1, 0.08])
    icon_fg = ColorProperty([1, 1, 1, 0.7])
    state_fg = ColorProperty([1, 1, 1, 0.6])
    pill_bg = ColorProperty([1, 1, 1, 0.1])
    track_on = ColorProperty([1, 1, 1, 1])
    track_off = ColorProperty([1, 1, 1, 0.18])
    text_color = ColorProperty([1, 1, 1, 1])
    muted_color = ColorProperty([1, 1, 1, 0.6])
    accent = ColorProperty([1, 1, 1, 1])

    def _get_head_y(self):
        # Centre line of the row's top band: the whole row when it is short,
        # the first 56dp when it is expanded with a slider beneath.
        return self.top - min(self.height, _ROW_H) / 2.0

    head_y = AliasProperty(_get_head_y, None, bind=("top", "height"), cache=True)

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._hold_evt = None
        self._held = False
        self._sliding = False
        self._key = None           # (kind, entity_id) captured at touch down

    def refresh_view_attrs(self, rv, index, data):
        self.index = index
        return super().refresh_view_attrs(rv, index, data)

    # ── Touch ──

    def _slider_frac(self, x):
        x0 = self.x + self.indent + dp(60)
        w = max(1.0, self.width - self.indent - dp(84))
        return max(0.0, min(1.0, (x - x0) / w))

    def _in_slider(self, touch):
        return self.expanded and touch.y < self.y + dp(48) and touch.x > self.x + self.indent + dp(40)

    def on_touch_down(self, touch):
        if not self.collide_point(*touch.pos) or self.owner is None:
            return False
        touch.grab(self)
        # The list redraws while a finger is down, and a recycled view can be
        # handed another row; remember which row this touch is about.
        self._key = (self.kind, self.entity_id)
        self._held = False
        self._sliding = self._in_slider(touch)
        if self._sliding:
            self.level = self._slider_frac(touch.x)
            self.owner.row_slide(self._key, self.level, final=False)
        else:
            self._hold_evt = Clock.schedule_once(self._fire_hold, _HOLD_SECONDS)
        return True

    def on_touch_move(self, touch):
        if touch.grab_current is not self:
            return False
        if self._sliding:
            self.level = self._slider_frac(touch.x)
            self.owner.row_slide(self._key, self.level, final=False)
        elif self._hold_evt is not None and (abs(touch.x - touch.ox) > dp(12) or abs(touch.y - touch.oy) > dp(12)):
            self._hold_evt.cancel()
            self._hold_evt = None
            self._held = True
        return True

    def on_touch_up(self, touch):
        if touch.grab_current is not self:
            return False
        touch.ungrab(self)
        if self._sliding:
            self._sliding = False
            self.owner.row_slide(self._key, self._slider_frac(touch.x), final=True)
            return True
        if self._hold_evt is not None:
            self._hold_evt.cancel()
            self._hold_evt = None
        if not self._held and self.owner is not None:
            in_switch = touch.x > self.right - _SWITCH_W and touch.y > self.top - _ROW_H
            self.owner.row_tap(self._key, on_switch=in_switch)
        return True

    def _fire_hold(self, _dt):
        self._hold_evt = None
        self._held = True
        if self.owner is not None:
            self.owner.row_hold(self._key)


# ─────────────────────────────────────────────────────────────────────────────
# Screen
# ─────────────────────────────────────────────────────────────────────────────

class HomeAssistantScreen(PiHomeScreen):

    _th = Theme()
    bg_color = ColorProperty(_th.get_color(_th.BACKGROUND_PRIMARY))
    header_color = ColorProperty(_th.get_color(_th.BACKGROUND_SECONDARY))
    text_color = ColorProperty(_th.get_color(_th.TEXT_PRIMARY))
    muted_color = ColorProperty(_th.get_color(_th.TEXT_SECONDARY))
    accent_color = ColorProperty(_th.get_color(_th.ACCENT_PRIMARY))

    view_mode = StringProperty("devices")      # 'devices' | 'listeners'
    room_title = StringProperty("")
    room_summary = StringProperty("")
    can_all_off = BooleanProperty(False)
    message = StringProperty("")

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._meta, self._meta_ts = _load_meta()
        self._meta_fetching = False
        self._rooms = []
        self._room_id = None
        self._rows = []
        self._focus = 0
        self._open_settings = set()
        self._override = {}        # entity_id -> optimistic state dict
        self._pending = {}         # entity_id -> (domain, service, data) awaiting the debounce
        self._send_evt = None
        self._detail = None        # (overlay, card) while a row is held
        self._rail_buttons = {}
        self._render_trigger = Clock.create_trigger(lambda _dt: self._render(), 0)
        self._listener = HomeAssistantListener(self._on_state_change)
        HOME_ASSISTANT.add_listener(self._listener)

    # ── State ──

    def _states(self):
        return ChainMap(self._override, HOME_ASSISTANT.current_states or {})

    def _room(self):
        for r in self._rooms:
            if r["id"] == self._room_id:
                return r
        return self._rooms[0] if self._rooms else None

    # ── Lifecycle ──

    def on_pre_enter(self, *args):
        super().on_config_update(CONFIG)       # theme first: rows are painted from these colors
        self.view_mode = "devices"
        if HOME_ASSISTANT.current_states:
            self._rebuild_rooms()
        else:
            self.message = "Loading..."
            self.refresh()
        self._maybe_fetch_meta()
        return super().on_pre_enter(*args)

    def on_pre_leave(self, *args):
        self._close_detail()
        self._flush()
        return super().on_pre_leave(*args)

    def on_config_update(self, config):
        old_url = getattr(HOME_ASSISTANT, "HA_URL", "")
        old_token = getattr(HOME_ASSISTANT, "HA_TOKEN", "")
        HOME_ASSISTANT.configure_connection()
        if HOME_ASSISTANT.HA_URL != old_url or HOME_ASSISTANT.HA_TOKEN != old_token:
            HOME_ASSISTANT.is_shutting_down = False
            HOME_ASSISTANT.shutdown()
            HOME_ASSISTANT.is_shutting_down = False
            HOME_ASSISTANT.connect()
        super().on_config_update(config)
        if self._rooms:
            self._paint_rail()
            self._render()

    # ── Fetching ──

    def refresh(self, force_meta=False):
        """Fetch all states (and, if asked or stale, areas) in the background."""
        def work():
            states = HOME_ASSISTANT.get_all_states()
            Clock.schedule_once(lambda _dt: self._on_fetch(states), 0)
        Thread(target=work, daemon=True, name="ha-states").start()
        self._maybe_fetch_meta(force=force_meta)

    def _on_fetch(self, states):
        if states is None:
            self.message = "[b]Home Assistant unreachable[/b]\nCheck the connection, then tap refresh."
        elif not HOME_ASSISTANT.ha_is_available:
            self.message = "[b]Home Assistant not configured[/b]\nAdd your host and token in Settings."
        else:
            HOME_ASSISTANT.current_states = states
            self._rebuild_rooms()

    def _maybe_fetch_meta(self, force=False):
        if self._meta_fetching or not HOME_ASSISTANT.ha_is_available:
            return
        if not force and self._meta and time.time() - self._meta_ts < META_MAX_AGE:
            return
        self._meta_fetching = True

        def work():
            meta = None
            try:
                resp = HOME_ASSISTANT.make_request("template", method="post",
                                                   data={"template": hm.META_TEMPLATE})
                if resp is not None and resp.status_code < 300:
                    meta = hm.parse_meta(json.loads(resp.text))
            except Exception as e:
                PIHOME_LOGGER.error(f"HomeAssistant: area fetch failed: {e}")
            Clock.schedule_once(lambda _dt: self._on_meta(meta), 0)
        Thread(target=work, daemon=True, name="ha-areas").start()

    def _on_meta(self, meta):
        self._meta_fetching = False
        if not meta:
            return
        changed = meta != self._meta
        self._meta, self._meta_ts = meta, time.time()
        Thread(target=_save_meta, args=(meta,), daemon=True).start()
        if changed and HOME_ASSISTANT.current_states:
            self._rebuild_rooms()

    # ── Rooms + rail ──

    def _rebuild_rooms(self):
        states = self._states()
        self._rooms = hm.build_rooms(states, self._meta, favorites=load_ha_favorites())
        if not self._rooms:
            self.message = "[b]No devices found[/b]\nNo supported Home Assistant entities to show."
            self._build_rail()
            self.ids.rv.data = []
            return
        self.message = ""
        if self._room_id not in [r["id"] for r in self._rooms]:
            self._room_id = self._rooms[0]["id"]
            self._focus = 0
        self._build_rail()
        self._render()

    def _build_rail(self):
        rail = self.ids.rail
        rail.clear_widgets()
        self._rail_buttons = {}
        for room in self._rooms:
            glyph = GLYPH_STAR if room["id"] == hm.FAVORITES else (
                GLYPH_ROOM if room["id"].startswith("area:") or room["id"] == hm.OTHER else GLYPH_KIND)
            btn = HaRailButton(text=room["name"], glyph=glyph, room_id=room["id"])
            btn.bind(on_release=lambda b: self.select_room(b.room_id))
            rail.add_widget(btn)
            self._rail_buttons[room["id"]] = btn
        self._paint_rail()

    def _paint_rail(self):
        states = self._states()
        text, muted, accent = list(self.text_color), list(self.muted_color), list(self.accent_color)
        for room in self._rooms:
            btn = self._rail_buttons.get(room["id"])
            if btn is None:
                continue
            active = self.view_mode == "devices" and room["id"] == self._room_id
            n = hm.on_count(room, states)
            btn.count = str(n) if n else ""
            btn.fill = _mix(text, 0.09) if active else [0, 0, 0, 0]
            btn.fg = text if active else muted
            btn.accent = accent
        lb = self.ids.listeners_btn
        lb.fill = _mix(text, 0.09) if self.view_mode == "listeners" else [0, 0, 0, 0]
        lb.fg = text if self.view_mode == "listeners" else muted
        n = len(HOME_ASSISTANT.ha_react_listeners or [])
        lb.count, lb.accent = (str(n) if n else ""), accent

    def select_room(self, room_id):
        self._close_detail()
        self.view_mode = "devices"
        if room_id != self._room_id:
            self._room_id = room_id
            self._focus = 0
            self.ids.rv.scroll_y = 1
        self._render()

    # ── Rows ──

    def _render(self):
        room = self._room()
        if room is None or self.view_mode != "devices":
            self._paint_rail()
            return
        states = self._states()
        self._rows = hm.rows(room, states, self._meta, self._open_settings)
        self._focus = max(0, min(self._focus, len(self._rows) - 1))
        self.room_title = room["name"]
        self.room_summary = hm.summary(room, states)
        self.can_all_off = bool(hm.all_off_targets(room, states))
        self.ids.rv.data = [self._row_data(i, r) for i, r in enumerate(self._rows)]
        self._paint_rail()

    def _row_data(self, i, row):
        text, muted, accent = list(self.text_color), list(self.muted_color), list(self.accent_color)
        focused = (i == self._focus)
        base = {"owner": self, "kind": row["kind"], "entity_id": row["entity_id"], "focused": focused,
                "text_color": text, "muted_color": muted, "accent": accent, "track_on": accent,
                "track_off": _mix(text, 0.18), "row_border": text if focused else _mix(text, 0.07),
                "indent": dp(28) if row.get("indent") else 0, "dim": 1, "level": 0}
        if row["kind"] == hm.ROW_SETTINGS:
            more = GLYPH_LESS if row["open"] else GLYPH_MORE
            on = ("%d of %d on" % (row["on"], row["count"])) if row["on"] else ("%d settings" % row["count"])
            base.update(glyph=GLYPH_TUNE, name=row["title"], sub="", expanded=False, show_switch=False,
                        show_pill=False, switch_on=False, right_w=dp(150),
                        state_text="%s  [font=MaterialIcons][size=20sp]%s[/size][/font]" % (on, more),
                        state_fg=muted, row_bg=_mix(text, 0.03), icon_bg=[0, 0, 0, 0], icon_fg=muted,
                        pill_bg=[0, 0, 0, 0], row_size=[None, _ROW_H_SETTINGS])
            return base
        m = row["model"]
        tone, d = m["tone"], m["domain"]
        on = m["on"]
        expanded = focused and m["has_level"]
        is_action = d in ("scene", "script")
        has_switch = d in ("light", "switch", "input_boolean", "fan", "climate") and tone != qt.TONE_OFF_LINE
        icon_bg, icon_fg, state_fg, row_bg = _mix(text, 0.08), muted, muted, _mix(text, 0.04)
        if tone == qt.TONE_ON and not is_action:
            icon_bg, icon_fg, state_fg, row_bg = accent, list(self.bg_color[:3]) + [1], accent, _mix(accent, 0.12)
        elif tone == qt.TONE_GOOD:
            icon_fg = state_fg = list(_GOOD)
        elif tone == qt.TONE_WARN:
            icon_fg = state_fg = list(_WARN)
        state = "" if is_action else m["state_text"]
        if d == "climate" and on:
            state = (m["sub"].split(" · ")[0] + " " + m["state_text"]).strip()
        base.update(glyph=m["glyph"], name=m["name"], sub=("" if d == "climate" else m["sub"]),
                    state_text=("Run" if is_action else state), expanded=expanded,
                    level=hm.level_of(m), show_switch=has_switch, switch_on=on and has_switch,
                    show_pill=is_action, pill_bg=_mix(accent, 0.22), right_w=dp(150) if has_switch else dp(110),
                    state_fg=(accent if is_action else state_fg), row_bg=row_bg, icon_bg=icon_bg, icon_fg=icon_fg,
                    dim=0.5 if tone == qt.TONE_OFF_LINE else 1,
                    row_size=[None, (_ROW_H_EXPANDED if expanded else _ROW_H) if not row.get("indent") else dp(52)])
        return base

    def _set_focus(self, i, scroll=True):
        if not self._rows:
            return
        self._focus = max(0, min(i, len(self._rows) - 1))
        self._render()
        if scroll:
            Clock.schedule_once(lambda _dt: self._ensure_visible(self._focus), 0)

    def _ensure_visible(self, i):
        rv = self.ids.rv
        data = rv.data
        if not data or i >= len(data):
            return
        heights = [(d.get("row_size") or [None, _ROW_H])[1] for d in data]
        content = sum(heights) + _ROW_SPACING * (len(heights) - 1) + dp(12)
        view = rv.height
        if content <= view:
            return
        top = sum(heights[:i]) + _ROW_SPACING * i
        bottom = top + heights[i]
        scroll_top = (1 - rv.scroll_y) * (content - view)
        if top < scroll_top:
            scroll_top = top
        elif bottom > scroll_top + view:
            scroll_top = bottom - view
        rv.scroll_y = max(0.0, min(1.0, 1 - scroll_top / (content - view)))

    # ── Row actions (called by HaRow) ──

    def _index_of(self, key):
        """Row index for a (kind, entity_id) key or a plain index; -1 if gone."""
        if isinstance(key, int):
            return key if 0 <= key < len(self._rows) else -1
        for i, r in enumerate(self._rows):
            if (r["kind"], r["entity_id"]) == tuple(key or ()):
                return i
        return -1

    def row_tap(self, key, on_switch=False):
        index = self._index_of(key)
        if index < 0:
            return
        row = self._rows[index]
        if row["kind"] == hm.ROW_SETTINGS:
            self._open_settings ^= {row["entity_id"]}
            self._focus = index
            self._render()
            return
        if on_switch or row["model"]["domain"] in ("scene", "script") or not row["model"]["has_level"]:
            self._focus = index
            self._act(row, qt.tap_action)
        else:
            self._set_focus(index, scroll=False)

    def row_slide(self, key, frac, final):
        index = self._index_of(key)
        if index < 0 or self._rows[index]["kind"] != hm.ROW_DEVICE:
            return
        row = self._rows[index]
        eid = row["entity_id"]
        state = self._states().get(eid)
        action = hm.level_action(row["model"], state, frac)
        if action is not None:
            self._send(eid, row["model"], state, *action, delay=0 if final else _SEND_DELAY)

    def row_hold(self, key):
        index = self._index_of(key)
        if index < 0 or self._rows[index]["kind"] != hm.ROW_DEVICE:
            return
        self._focus = index
        self._open_detail(self._rows[index]["entity_id"])

    def all_off(self):
        room = self._room()
        if room is None:
            return
        states = self._states()
        targets = hm.all_off_targets(room, states)
        for eid in targets:
            m = qt.tile(eid, states.get(eid))
            self._send(eid, m, states.get(eid), "turn_off", {})
        if targets:
            from util.helpers import toast
            toast("Turned off %d device%s" % (len(targets), "" if len(targets) == 1 else "s"), "info", 2)

    def _act(self, row, chooser):
        eid = row["entity_id"]
        state = self._states().get(eid)
        model = qt.tile(eid, state)
        action = chooser(model)
        if action is None:
            if model["domain"] == "lock":
                from util.helpers import toast
                toast("Hold the row to unlock", "info", 3)
            return
        self._send(eid, model, state, *action)

    def _send(self, eid, model, state, service, data, delay=0):
        self._override[eid] = qt.apply_optimistic(model, state, service, data)
        self._render_trigger()
        if delay:
            self._pending[eid] = (model["domain"], service, dict(data))
            if self._send_evt is not None:
                self._send_evt.cancel()
            self._send_evt = Clock.schedule_once(lambda _dt: self._flush(), delay)
        else:
            self._pending.pop(eid, None)
            self._call(model["domain"], service, eid, dict(data))

    def _flush(self):
        if self._send_evt is not None:
            self._send_evt.cancel()
            self._send_evt = None
        pending, self._pending = self._pending, {}
        for eid, (domain, service, data) in pending.items():
            self._call(domain, service, eid, data)

    @staticmethod
    def _call(domain, service, entity_id, data):
        if not HOME_ASSISTANT.ha_is_available:
            PIHOME_LOGGER.warn("HomeAssistant screen: Home Assistant not available")
            return

        def work():
            try:
                HOME_ASSISTANT.update_service(domain, service, entity_id, data)
            except Exception as e:
                PIHOME_LOGGER.error(f"HomeAssistant screen: {domain}.{service} failed: {e}")
        Thread(target=work, daemon=True, name="ha-call").start()

    # ── Live state ──

    def _on_state_change(self, entity_id, state_str, state_dict):
        """HA WebSocket listener (any thread)."""
        Clock.schedule_once(lambda _dt: self._apply_state(entity_id, state_dict), 0)

    def _apply_state(self, entity_id, state_dict):
        if entity_id in self._pending:
            return                       # keep the optimistic value until our call goes out
        self._override.pop(entity_id, None)
        if self._detail is not None and getattr(self._detail[1], "entity_id", None) == entity_id:
            try:
                self._detail[1].update_state(state_dict.get("state"), state_dict.get("attributes", {}))
            except Exception:
                pass
        if not self.is_open or hm.domain_of(entity_id) not in hm.SUPPORTED:
            return
        self._render_trigger()

    # ── Detail (hold) ──

    def _open_detail(self, entity_id):
        self._close_detail()
        card = make_ha_card(entity_id, self._states().get(entity_id) or {})
        if card is None:
            return
        th = Theme()
        overlay = FloatLayout(size=self.size, pos=(0, 0))      # Screen is a RelativeLayout
        holder = HaDetailHolder(sheet_color=th.get_color(th.BACKGROUND_PRIMARY),
                                border_color=th.get_color(th.BACKGROUND_BORDER),
                                size_hint=(None, None))
        holder.width = min(dp(440), self.width - dp(48))
        holder.height = _CARD_H.get(type(card), dp(110)) + dp(8)
        holder.pos = (self.width / 2 - holder.width / 2, self.height / 2 - holder.height / 2)
        holder.add_widget(card)
        card.bind(is_favorite=lambda *_: Clock.schedule_once(lambda _dt: self._rebuild_rooms(), 0))
        overlay.bind(on_touch_down=self._detail_touch)
        self.add_widget(overlay)
        overlay.add_widget(holder)
        self._detail = (overlay, card, holder)

    def _detail_touch(self, overlay, touch):
        if self._detail is None:
            return False
        holder = self._detail[2]
        if not holder.collide_point(*touch.pos):
            self._close_detail()
        else:
            holder.dispatch("on_touch_down", touch)
        return True

    def _close_detail(self):
        if self._detail is not None:
            overlay = self._detail[0]
            if overlay.parent is not None:
                overlay.parent.remove_widget(overlay)
            self._detail = None

    # ── Listeners view ──

    def show_listeners(self):
        self._close_detail()
        self.view_mode = "listeners"
        n = len(HOME_ASSISTANT.ha_react_listeners or [])
        self.room_title = "Listeners"
        self.room_summary = ("%d active" % n) if n else ""
        self.can_all_off = False
        self._build_listeners()
        self._paint_rail()

    def _build_listeners(self):
        box = self.ids.listeners_content
        box.clear_widgets()
        listeners = HOME_ASSISTANT.ha_react_listeners or []
        text = list(self.text_color)
        if not listeners:
            lbl = Label(text="[b]No listeners yet[/b]\nUse the hareact webhook event to add one.",
                        markup=True, font_name="Nunito", font_size="15sp", color=list(self.muted_color),
                        halign="center", valign="middle", size_hint_y=None, height=dp(300))
            lbl.bind(size=lambda w, s: setattr(w, "text_size", s))
            box.add_widget(lbl)
            return
        for listener in listeners:
            state_part = f"state = '{listener.state}'" if listener.state else "any change"
            action_type = listener.action.get("type", "event") if isinstance(listener.action, dict) else "event"
            row = HaListenerRow(listener_id=listener.id, entity_label=listener.entity_id,
                                trigger_label=f"When {state_part}", action_label=f"execute {action_type}",
                                text_color=text, muted_color=list(self.muted_color),
                                accent_color=list(self.accent_color))
            row.delete_cb = self._delete_listener
            box.add_widget(row)

    def _delete_listener(self, listener_id):
        HOME_ASSISTANT.remove_react_listener(listener_id)
        Clock.schedule_once(lambda _dt: self.show_listeners(), 0)

    # ── Rotary encoder ──

    def on_rotary_turn(self, direction, button_pressed):
        if self._detail is not None:
            card = self._detail[1]
            if hasattr(card, "adjust_brightness"):
                card.adjust_brightness(direction * 5.0)
            return True
        if self.view_mode != "devices" or not self._rows:
            return False
        if not button_pressed:
            self._set_focus(self._focus + direction)
            return True
        row = self._rows[self._focus]
        if row["kind"] != hm.ROW_DEVICE:
            return True
        eid = row["entity_id"]
        state = self._states().get(eid)
        model = qt.tile(eid, state)
        action = qt.knob_action(model, state, direction)
        if action is not None:
            self._send(eid, model, state, *action, delay=_SEND_DELAY)
        return True

    def on_rotary_pressed(self):
        if self._detail is not None:
            self._detail[1].do_toggle()
            return True
        if self.view_mode != "devices" or not self._rows:
            return False
        row = self._rows[self._focus]
        if row["kind"] == hm.ROW_SETTINGS:
            self.row_tap(self._focus)
        else:
            self._act(row, qt.tap_action)
        return True
