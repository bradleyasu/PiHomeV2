"""Home Assistant quick controls (board H1): a sheet that drops from the top of
Home with up to eight favourite devices as tiles.

Tap a tile to toggle it (a tap locks but never unlocks), hold it for the full
device card, turn the knob to change the selected tile's level, press the knob
to toggle it. Swipe up, tap below the sheet, or "Done" closes it. Tile wording
and the service each action calls live in ``quicktiles.py`` (unit-tested).
"""

from threading import Thread

from kivy.animation import Animation
from kivy.clock import Clock
from kivy.lang import Builder
from kivy.metrics import dp
from kivy.properties import (
    BooleanProperty, ColorProperty, NumericProperty, StringProperty,
)
from kivy.uix.behaviors import ButtonBehavior
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.floatlayout import FloatLayout

from composites.HomeAssistant import quicktiles as qt
from composites.HomeAssistant.hadevicecard import load_ha_favorites, make_ha_card
from theme.theme import Theme
from util.phlog import PIHOME_LOGGER

Builder.load_file("./composites/HomeAssistant/quickcontrols.kv")

_HOLD_SECONDS = 0.55
_KNOB_SEND_DELAY = 0.35      # send the knob's final value this long after the last detent
_GOOD = (0.561, 0.82, 0.62, 1)   # #8FD19E
_WARN = (0.941, 0.753, 0.376, 1)


def _ha():
    from services.homeassistant.homeassistant import HOME_ASSISTANT
    return HOME_ASSISTANT


def _mix(c, alpha):
    return [c[0], c[1], c[2], alpha]


class QuickTile(ButtonBehavior, BoxLayout):
    glyph = StringProperty("")
    name = StringProperty("")
    sub = StringProperty("")
    state_text = StringProperty("")
    level = NumericProperty(-1)            # -1 = no level bar
    selected = BooleanProperty(False)
    tile_color = ColorProperty([1, 1, 1, 0.05])
    border_color = ColorProperty([1, 1, 1, 0.1])
    icon_color = ColorProperty([1, 1, 1, 0.6])
    state_color = ColorProperty([1, 1, 1, 0.6])
    text_color = ColorProperty([1, 1, 1, 1])
    muted_color = ColorProperty([1, 1, 1, 0.6])
    track_color = ColorProperty([1, 1, 1, 0.1])
    fill_color = ColorProperty([1, 1, 1, 1])
    accent_color = ColorProperty([1, 1, 1, 1])

    def __init__(self, entity_id, **kwargs):
        super().__init__(**kwargs)
        self.entity_id = entity_id
        self.on_tap = None        # callback(tile)
        self.on_hold = None       # callback(tile)
        self._hold_evt = None
        self._held = False

    def on_press(self):
        self._held = False
        self._hold_evt = Clock.schedule_once(self._fire_hold, _HOLD_SECONDS)

    def _fire_hold(self, _dt):
        self._hold_evt = None
        self._held = True
        if self.on_hold:
            self.on_hold(self)

    def on_release(self):
        if self._hold_evt is not None:
            self._hold_evt.cancel()
            self._hold_evt = None
        if not self._held and self.on_tap:
            self.on_tap(self)

    def on_touch_down(self, touch):
        if self.collide_point(*touch.pos):
            touch.ud["ph_control_touch"] = True
        return super().on_touch_down(touch)

    def on_touch_move(self, touch):
        # Sliding off (or swiping) cancels a pending hold.
        if touch.grab_current is self and self._hold_evt is not None:
            if abs(touch.x - touch.ox) > dp(12) or abs(touch.y - touch.oy) > dp(12):
                self._hold_evt.cancel()
                self._hold_evt = None
                self._held = True          # and the tap
        return super().on_touch_move(touch)


class DetailHolder(BoxLayout):
    """Solid backing for the (translucent) HA device card shown on hold."""
    sheet_color = ColorProperty([0, 0, 0, 1])
    border_color = ColorProperty([1, 1, 1, 0.1])


class SheetButton(ButtonBehavior, BoxLayout):
    text = StringProperty("")
    tile_color = ColorProperty([1, 1, 1, 0.08])
    text_color = ColorProperty([1, 1, 1, 1])


class QuickControls(FloatLayout):
    _th = Theme()
    sheet_color = ColorProperty(_th.get_color(_th.BACKGROUND_PRIMARY))
    tile_color = ColorProperty(_th.get_color(_th.BACKGROUND_SURFACE))
    border_color = ColorProperty(_th.get_color(_th.BACKGROUND_BORDER))
    text_color = ColorProperty(_th.get_color(_th.TEXT_PRIMARY))
    muted_color = ColorProperty(_th.get_color(_th.TEXT_SECONDARY))
    accent_color = ColorProperty(_th.get_color(_th.ACCENT_PRIMARY))
    sheet_offset = NumericProperty(0)      # slides the sheet up out of view
    empty_text = StringProperty("")
    hint = StringProperty("")
    detail_open = BooleanProperty(False)

    def __init__(self, on_close=None, on_edit=None, **kwargs):
        super().__init__(**kwargs)
        self._on_close = on_close
        self._on_edit = on_edit
        self._tiles = []
        self._sel = 0
        self._states = {}          # entity_id -> state dict (with optimistic edits)
        self._pending = {}         # entity_id -> (service, data) awaiting the knob debounce
        self._send_evt = None
        self._detail = None
        self._holder = None
        self._listener = None
        self._closing = False
        self._apply_theme()
        self._build()
        self._subscribe()
        self.sheet_offset = dp(380)
        self.opacity = 0
        Animation(sheet_offset=0, opacity=1, t="out_cubic", d=0.25).start(self)

    # ── Theme ──

    def _apply_theme(self):
        th = Theme()
        self.sheet_color = th.get_color(th.BACKGROUND_PRIMARY)
        self.tile_color = th.get_color(th.BACKGROUND_SURFACE)
        self.border_color = th.get_color(th.BACKGROUND_BORDER)
        self.text_color = th.get_color(th.TEXT_PRIMARY)
        self.muted_color = th.get_color(th.TEXT_SECONDARY)
        self.accent_color = th.get_color(th.ACCENT_PRIMARY)

    def on_config_update(self, config):
        self._apply_theme()
        for t in self._tiles:
            self._paint(t)

    # ── Tiles ──

    def _build(self):
        grid = self.ids.grid
        grid.clear_widgets()
        self._tiles = []
        ha = _ha()
        favs = sorted(load_ha_favorites())
        states = getattr(ha, "current_states", {}) or {}
        shown = [e for e in favs if e in states][: qt.MAX_TILES]
        missing = len(favs) - len(shown)
        if not favs:
            self.empty_text = ("No favourites yet. Star devices on the Home Assistant screen "
                               "and they appear here.")
        elif not shown:
            self.empty_text = ("Waiting for Home Assistant..." if not getattr(ha, "ha_is_available", False)
                               else "None of your favourites are available right now.")
        else:
            self.empty_text = ""
        for eid in shown:
            self._states[eid] = states.get(eid)
            tile = QuickTile(eid)
            tile.on_tap = self._tap
            tile.on_hold = self._hold
            grid.add_widget(tile)
            self._tiles.append(tile)
            self._paint(tile)
        more = (" · %d more on the Home Assistant screen" % (len(favs) - len(shown))) if len(favs) > qt.MAX_TILES else ""
        self.hint = ("Knob turns the selected tile's level · press toggles · swipe up to close" + more) if shown else ""
        self._sel = min(self._sel, max(0, len(self._tiles) - 1))
        self._apply_selection()
        if missing and shown:
            PIHOME_LOGGER.info(f"QuickControls: {missing} favourite(s) have no state yet")

    def _paint(self, tile):
        m = qt.tile(tile.entity_id, self._states.get(tile.entity_id))
        tile.glyph, tile.name, tile.sub, tile.state_text = m["glyph"], m["name"], m["sub"], m["state_text"]
        tile.level = m["level"] if m["level"] is not None else -1
        accent, text, muted = list(self.accent_color), list(self.text_color), list(self.muted_color)
        tile.text_color, tile.muted_color, tile.accent_color = text, muted, accent
        tile.track_color = _mix(text, 0.10)
        tile.tile_color = list(self.tile_color)
        tile.border_color = list(self.border_color)
        tile.icon_color = tile.state_color = muted
        tile.fill_color = accent
        tone = m["tone"]
        if tone == qt.TONE_ON:
            tile.tile_color = _mix(accent, 0.16)
            tile.icon_color = tile.state_color = accent
        elif tone == qt.TONE_GOOD:
            tile.icon_color = tile.state_color = list(_GOOD)
        elif tone == qt.TONE_WARN:
            tile.icon_color = tile.state_color = list(_WARN)
            tile.fill_color = list(_WARN)
        elif tone == qt.TONE_OFF_LINE:
            tile.icon_color = tile.state_color = _mix(muted, 0.5)

    def _apply_selection(self):
        for i, t in enumerate(self._tiles):
            t.selected = (i == self._sel)

    def _tile_for(self, entity_id):
        for t in self._tiles:
            if t.entity_id == entity_id:
                return t
        return None

    # ── Actions ──

    def _tap(self, tile):
        self._sel = self._tiles.index(tile)
        self._apply_selection()
        self._run(tile, qt.tap_action, toast_locked=True)

    def _run(self, tile, chooser, toast_locked=False):
        state = self._states.get(tile.entity_id)
        model = qt.tile(tile.entity_id, state)
        action = chooser(model)
        if action is None:
            if toast_locked and model["domain"] == "lock":
                from util.helpers import toast
                toast("Hold the tile to unlock", "info", 3)
            return
        self._send(tile, model, state, *action)

    def _send(self, tile, model, state, service, data, delay=0):
        self._states[tile.entity_id] = qt.apply_optimistic(model, state, service, data)
        self._paint(tile)
        if delay:
            self._pending[tile.entity_id] = (model["domain"], service, dict(data))
            if self._send_evt is not None:
                self._send_evt.cancel()
            self._send_evt = Clock.schedule_once(lambda _dt: self._flush(), delay)
        else:
            self._call(model["domain"], service, tile.entity_id, dict(data))

    def _flush(self):
        self._send_evt = None
        pending, self._pending = self._pending, {}
        for eid, (domain, service, data) in pending.items():
            self._call(domain, service, eid, data)

    @staticmethod
    def _call(domain, service, entity_id, data):
        ha = _ha()
        if not getattr(ha, "ha_is_available", False):
            PIHOME_LOGGER.warn("QuickControls: Home Assistant not available")
            return

        def work():
            try:
                ha.update_service(domain, service, entity_id, data)
            except Exception as e:
                PIHOME_LOGGER.error(f"QuickControls: {domain}.{service} failed: {e}")
        Thread(target=work, daemon=True, name="ha-quick").start()

    # ── Knob (routed by Home) ──

    def knob_turn(self, direction):
        if self._detail is not None:
            if hasattr(self._detail, "adjust_brightness"):
                self._detail.adjust_brightness(direction * 5.0)
            return
        if not self._tiles:
            return
        tile = self._tiles[self._sel]
        state = self._states.get(tile.entity_id)
        model = qt.tile(tile.entity_id, state)
        action = qt.knob_action(model, state, direction)
        if action is not None:
            self._send(tile, model, state, *action, delay=_KNOB_SEND_DELAY)

    def knob_press(self):
        if self._detail is not None:
            self._detail.do_toggle()
            return
        if self._tiles:
            self._run(self._tiles[self._sel], qt.tap_action, toast_locked=True)

    # ── Detail card (hold) ──

    def _hold(self, tile):
        self._sel = self._tiles.index(tile)
        self._apply_selection()
        card = make_ha_card(tile.entity_id, self._states.get(tile.entity_id) or {})
        if card is None:
            return
        holder = DetailHolder(sheet_color=list(self.sheet_color), border_color=list(self.border_color))
        holder.size_hint = (None, None)
        holder.width = min(dp(400), self.width - dp(32))
        holder.height = dp(150)
        holder.pos = (self.center_x - holder.width / 2, self.top - dp(362) / 2 - holder.height / 2)
        holder.add_widget(card)
        self._detail = card
        self._holder = holder
        self.detail_open = True
        self.add_widget(holder)

    def _close_detail(self):
        if self._detail is not None:
            self.remove_widget(self._holder)
            self._detail = self._holder = None
            self.detail_open = False

    # ── Live state ──

    def _subscribe(self):
        from services.homeassistant.homeassistant import HomeAssistantListener
        self._listener = HomeAssistantListener(
            lambda eid, _s, data: Clock.schedule_once(lambda _dt: self._on_state(eid, data), 0))
        _ha().add_listener(self._listener)

    def _on_state(self, entity_id, data):
        tile = self._tile_for(entity_id)
        if tile is None or entity_id in self._pending:
            return               # keep the optimistic value until our call goes out
        self._states[entity_id] = data
        self._paint(tile)
        if self._detail is not None and getattr(self._detail, "entity_id", None) == entity_id:
            try:
                self._detail.update_state(data.get("state"), data.get("attributes", {}))
            except Exception:
                pass

    # ── Open / close ──

    def edit_favorites(self):
        self.close(then=self._on_edit)

    def close(self, then=None):
        if self._closing:
            return
        self._closing = True
        if self._send_evt is not None:          # don't drop a pending knob change
            self._send_evt.cancel()
            self._flush()
        if self._listener is not None:
            _ha().remove_listener(self._listener)
            self._listener = None
        anim = Animation(sheet_offset=dp(380), opacity=0, t="in_cubic", d=0.18)

        def done(*_):
            if self._on_close:
                self._on_close()
            if then:
                then()
        anim.bind(on_complete=done)
        anim.start(self)

    # Modal. Below the sheet closes; an upward swipe that starts on the sheet closes.
    def on_touch_down(self, touch):
        touch.ud["ph_control_touch"] = True
        if self._detail is not None:
            if not self._holder.collide_point(*touch.pos):
                self._close_detail()
                return True
            self._holder.dispatch("on_touch_down", touch)
            return True
        if not self.ids.sheet.collide_point(*touch.pos):
            self.close()
            return True
        touch.ud["qc_swipe"] = touch.pos
        super().on_touch_down(touch)
        return True

    def on_touch_move(self, touch):
        super().on_touch_move(touch)
        return True

    def on_touch_up(self, touch):
        start = touch.ud.get("qc_swipe")
        super().on_touch_up(touch)
        if start and self._detail is None and touch.y - start[1] > dp(70) and abs(touch.x - start[0]) < dp(120):
            self.close()
        return True
