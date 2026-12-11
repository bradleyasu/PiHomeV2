"""Context strip: the row of widget chips along the bottom of the Home screen.

Shows up to four chips. Which widgets are placed comes from ``HOME_LAYOUT``
(``services/homelayout``); their values come from ``HOME_WIDGETS``
(``util/homewidgets.py``), drawn through the host-owned templates in
``chip_content()``. Home never imports another screen: a screen that isn't
installed simply never registers a widget.

Chips are created once and reused; a value change only rewrites a chip's
properties. Home calls :meth:`ContextStrip.on_home_visible` /
:meth:`ContextStrip.on_home_hidden` from its own enter/leave so providers only do
work while they are actually on screen.

Edit mode (:meth:`start_editing`): chips sit in fixed slot positions, show a
remove badge and can be dragged to reorder; empty slots become dashed "Add
widget" buttons; tapping a chip asks to replace it. The knob moves a selection,
press picks a chip up (turning then moves it) or opens the picker on an Add slot.
All changes go through ``HOME_LAYOUT`` for the mode being edited.
"""

from kivy.clock import Clock
from kivy.lang import Builder
from kivy.metrics import dp
from kivy.properties import (BooleanProperty, ColorProperty, NumericProperty,
                             StringProperty)
from kivy.uix.behaviors import ButtonBehavior
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.floatlayout import FloatLayout

from services.homelayout.homelayout import HOME_LAYOUT, MAX_SLOTS, LayoutError
from theme.theme import Theme
from util.homewidgets import HOME_WIDGETS, STATUS_NEEDS_SETUP, chip_content
from util.phlog import PIHOME_LOGGER

Builder.load_file("./composites/ContextStrip/contextstrip.kv")

# Seconds between re-reads of visible widgets, for time-dependent text
# ("in 12 min", "Now: ..."). Unchanged values cause no redraw.
_TICK_SECONDS = 30
_DRAG_START = dp(10)       # finger travel before a press on a chip becomes a drag
_REMOVE_HIT = dp(44)       # square hit area for the remove badge (top-right)


def _tone_colors():
    th = Theme()
    return {
        "default": th.get_color(th.TEXT_SECONDARY),
        "accent": th.get_color(th.ACCENT_PRIMARY),
        "good": th.get_color(th.ALERT_SUCCESS),
        "warn": th.get_color(th.ALERT_WARNING),
        "danger": th.get_color(th.ALERT_DANGER),
    }


def _accent():
    th = Theme()
    return th.get_color(th.ACCENT_PRIMARY)


def drop_index(centers, x):
    """Slot index for a dragged chip whose centre is at *x*. Pure, unit-tested."""
    if not centers:
        return 0
    return min(range(len(centers)), key=lambda i: abs(centers[i] - x))


class HomeChip(ButtonBehavior, BoxLayout):
    """One chip. Every template draws through these few properties."""

    widget_id = StringProperty("")
    key_text = StringProperty("")
    value_text = StringProperty("")
    progress = NumericProperty(-1)          # 0..1, or -1 for no bar
    key_color = ColorProperty([1, 1, 1, 1])

    # The strip sits on a photo, so the glass stays dark in both themes.
    fill_color = ColorProperty([0.08, 0.09, 0.10, 0.70])
    border_color = ColorProperty([1, 1, 1, 0.14])
    text_color = ColorProperty([1, 1, 1, 1])
    accent_color = ColorProperty(_accent())

    editing = BooleanProperty(False)
    selected = BooleanProperty(False)       # knob focus in edit mode
    lifted = BooleanProperty(False)         # picked up by the knob or a finger

    def remove_hit(self, x, y):
        return self.editing and x >= self.right - _REMOVE_HIT and y >= self.top - _REMOVE_HIT


class AddSlot(ButtonBehavior, FloatLayout):
    """A dashed empty slot shown in edit mode; opens the widget picker."""

    index = NumericProperty(0)
    selected = BooleanProperty(False)
    accent_color = ColorProperty(_accent())


class ContextStrip(BoxLayout):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._chips = []
        for _ in range(MAX_SLOTS):
            chip = HomeChip()
            chip.bind(on_release=self._on_chip_release)
            self._chips.append(chip)
        self._adds = []
        for i in range(MAX_SLOTS):
            slot = AddSlot(index=i)
            slot.bind(on_release=lambda s: self._request_add(s.index))
            self._adds.append(slot)
        self._placed = []
        self._mode = None          # set while edit mode shows a specific tab
        self._visible = False
        self._tick = None
        self._tones = _tone_colors()

        # Edit mode state
        self.editing = False
        self._on_add = None        # callback(index) -> open picker to add
        self._on_replace = None    # callback(widget_id) -> open picker to replace
        self._sel = -1             # knob selection: slot index, -1 = none
        self._lifted = None        # widget id picked up with the knob
        self._drag = None          # {"chip", "touch_x", "chip_x", "moved"}

        self._layout_trigger = Clock.create_trigger(lambda _dt: self.refresh_layout(), 0)
        self.bind(size=self._resize)
        HOME_WIDGETS.add_listener(self._on_registry)
        HOME_LAYOUT.add_listener(self._layout_trigger)

    # ── Layout ──

    def _slot_width(self):
        return max(0, (self.width - self.spacing * (MAX_SLOTS - 1)) / MAX_SLOTS)

    def _resize(self, *_):
        """Chips share the strip's width, but none grows past two slots.

        Four chips get a quarter each; one chip is two slots wide instead of a
        lone quarter-width chip in the corner; two or three fill the strip. In
        edit mode every slot is a quarter, so positions don't jump while editing.
        """
        slot = self._slot_width()
        if self.editing:
            width = slot
        else:
            count = max(1, len(self._placed))
            share = (self.width - self.spacing * (count - 1)) / count
            width = max(0, min(share, slot * 2 + self.spacing))
        for chip in self._chips:
            chip.width = width
        for add in self._adds:
            add.width = slot

    def refresh_layout(self, force=False):
        """Re-read which widgets are placed; rebind chips only if that changed."""
        try:
            ids = HOME_LAYOUT.placed_ids(self._mode)
            slots = HOME_LAYOUT.slots()
        except Exception as e:
            PIHOME_LOGGER.error(f"ContextStrip: layout read failed: {e}")
            ids, slots = [], MAX_SLOTS
        if force or ids != self._placed:
            self._drag = None
            self.clear_widgets()
            for chip, wid in zip(self._chips, ids):
                chip.widget_id = wid
                chip.editing = self.editing
                chip.lifted = (wid == self._lifted)
                self.add_widget(chip)
            if self.editing:
                for add in self._adds[: max(0, slots - len(ids))]:
                    add.index = len(ids) + self._adds.index(add)
                    self.add_widget(add)
            self._placed = ids
            self._resize()
            self._apply_selection()
            if self._visible:
                HOME_WIDGETS.set_visible(ids)
        for wid in self._placed:
            self._draw(wid)

    def _chip_for(self, widget_id):
        for chip in self._chips[: len(self._placed)]:
            if chip.widget_id == widget_id:
                return chip
        return None

    def _draw(self, widget_id):
        chip = self._chip_for(widget_id)
        entry = HOME_WIDGETS.get(widget_id)
        if chip is None or entry is None:
            return
        status, payload = HOME_WIDGETS.read(widget_id)
        HOME_WIDGETS.remember(widget_id, (status, payload))
        content = chip_content(entry.template, status, payload, entry.label)
        chip.key_text = content["key"]
        chip.value_text = content["value"]
        chip.progress = content["progress"] if content["progress"] is not None else -1
        chip.key_color = self._tones.get(content["tone"], self._tones["accent"])

    # ── Registry events (main thread) ──

    def _on_registry(self, kind, ids):
        if kind == "registered":
            self._layout_trigger()
            return
        for wid in ids:
            if wid in self._placed:
                self._draw(wid)
        # With no saved layout the default fill depends on status (a widget that
        # finishes setup should appear), so re-derive it.
        if not HOME_LAYOUT.has_saved_layout():
            self._layout_trigger()

    # ── Visibility (called by Home) ──

    def on_home_visible(self):
        self._visible = True
        self.refresh_layout()
        HOME_WIDGETS.set_visible(self._placed)
        if self._tick is None:
            self._tick = Clock.schedule_interval(self._on_tick, _TICK_SECONDS)

    def _on_tick(self, _dt):
        # Picks up a scheduled mode change (cheap: the layout file is cached).
        if not self.editing:
            self.refresh_layout()
        HOME_WIDGETS.refresh_visible()

    def show_mode(self, mode):
        """Show *mode*'s layout (edit mode tabs), or None for the current mode."""
        self._mode = mode
        self._lifted = None
        self.refresh_layout(force=True)

    @property
    def placed(self):
        return list(self._placed)

    def on_home_hidden(self):
        self._visible = False
        HOME_WIDGETS.set_visible([])
        if self._tick is not None:
            self._tick.cancel()
            self._tick = None

    # ── Edit mode (driven by Home) ──

    def start_editing(self, mode, on_add, on_replace):
        self.editing = True
        self._mode = mode
        self._on_add, self._on_replace = on_add, on_replace
        self._sel, self._lifted = 0, None
        self.refresh_layout(force=True)

    def stop_editing(self):
        self.editing = False
        self._mode = None
        self._sel, self._lifted, self._drag = -1, None, None
        self.refresh_layout(force=True)

    def _slots(self):
        """Children left to right (Kivy keeps them in reverse order)."""
        return list(reversed(self.children))

    def _apply_selection(self):
        slots = self._slots()
        if self.editing and slots and self._sel >= 0:
            self._sel = min(self._sel, len(slots) - 1)
        for i, w in enumerate(slots):
            w.selected = self.editing and i == self._sel

    def knob_turn(self, direction):
        """Move the selection, or the lifted chip, one slot.

        Returns False when turning past the last slot (Home then focuses Done).
        """
        if not self.editing:
            return True
        if self._lifted is not None:
            index = self._placed.index(self._lifted) + direction
            if 0 <= index < len(self._placed):
                self._sel = index
                self._layout_op(HOME_LAYOUT.move, self._lifted, index, mode=self._mode)
            return True
        if self._sel + direction >= len(self._slots()):
            self.select(-1)
            return False
        self.select(max(0, self._sel + direction))
        return True

    def select(self, index):
        """Set the knob selection; -1 clears it, a large number picks the last slot."""
        self._sel = index
        if index < 0:
            for w in self._slots():
                w.selected = False
            return
        self._apply_selection()

    def knob_press(self):
        """Pick up / drop the selected chip, or open the picker on an Add slot."""
        if not self.editing:
            return
        slots = self._slots()
        if not slots or not (0 <= self._sel < len(slots)):
            return
        target = slots[self._sel]
        if isinstance(target, AddSlot):
            self._request_add(target.index)
            return
        if self._lifted is None:
            self._lifted = target.widget_id
            target.lifted = True
        else:
            for chip in self._chips:
                chip.lifted = False
            self._lifted = None

    def _layout_op(self, fn, *args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except LayoutError as e:
            PIHOME_LOGGER.warn(f"ContextStrip: {e.message}")
        except Exception as e:
            PIHOME_LOGGER.error(f"ContextStrip: layout change failed: {e}")

    def _request_add(self, index):
        if self.editing and self._on_add:
            self._on_add(index)

    # ── Touch ──

    def on_touch_down(self, touch):
        # Hidden (e.g. while Now Playing covers the bottom edge): let touches through.
        if self.opacity < 0.05:
            return False
        if self.editing and self.collide_point(*touch.pos):
            for chip in self._chips[: len(self._placed)]:
                if chip.collide_point(*touch.pos):
                    if chip.remove_hit(*touch.pos):
                        self._layout_op(HOME_LAYOUT.remove, chip.widget_id, mode=self._mode)
                        return True
                    touch.grab(self)
                    touch.ud["ph_control_touch"] = True     # not a screen swipe
                    self._drag = {"chip": chip, "touch_x": touch.x,
                                  "chip_x": chip.x, "moved": False}
                    return True
        return super().on_touch_down(touch)

    def on_touch_move(self, touch):
        if touch.grab_current is self and self._drag:
            d = self._drag
            dx = touch.x - d["touch_x"]
            if not d["moved"] and abs(dx) < _DRAG_START:
                return True
            if not d["moved"]:
                d["moved"] = True
                d["chip"].lifted = True
            d["chip"].x = max(self.x, min(self.right - d["chip"].width, d["chip_x"] + dx))
            return True
        return super().on_touch_move(touch)

    def on_touch_up(self, touch):
        if touch.grab_current is self:
            touch.ungrab(self)
            d, self._drag = self._drag, None
            if not d:
                return True
            chip = d["chip"]
            chip.lifted = False
            if not d["moved"]:
                if self._on_replace:
                    self._on_replace(chip.widget_id)
                return True
            slot = self._slot_width()
            centers = [self.x + slot / 2 + i * (slot + self.spacing)
                       for i in range(len(self._placed))]
            index = drop_index(centers, chip.center_x)
            if index != self._placed.index(chip.widget_id):
                self._sel = index
                self._layout_op(HOME_LAYOUT.move, chip.widget_id, index, mode=self._mode)
            else:
                self._trigger_layout()      # snap back into its slot
            return True
        return super().on_touch_up(touch)

    # ── Taps ──

    def _on_chip_release(self, chip):
        if self.editing:
            return
        wid = chip.widget_id
        entry = HOME_WIDGETS.get(wid)
        if entry is None:
            return
        from interface.pihomescreenmanager import PIHOME_SCREEN_MANAGER
        from util.const import _SETTINGS_SCREEN
        try:
            if HOME_WIDGETS.status_of(wid) == STATUS_NEEDS_SETUP:
                PIHOME_SCREEN_MANAGER.goto(_SETTINGS_SCREEN)
                return
            tap = entry.tap or {}
            if "screen" in tap:
                PIHOME_SCREEN_MANAGER.goto(tap["screen"])
            elif isinstance(tap.get("event"), dict):
                from events.pihomeevent import PihomeEventFactory
                payload = dict(tap["event"])
                event_type = payload.pop("type", None)
                if event_type:
                    PihomeEventFactory.create_event(event_type, **payload).execute()
        except Exception as e:
            PIHOME_LOGGER.error(f"ContextStrip: tap on '{wid}' failed: {e}")

    # ── Theme (reached by the Home screen's on_config_update cascade) ──

    def on_config_update(self, config):
        self._tones = _tone_colors()
        accent = _accent()
        for w in self._chips + self._adds:
            w.accent_color = accent
        for wid in self._placed:
            self._draw(wid)
