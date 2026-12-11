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
"""

from kivy.clock import Clock
from kivy.lang import Builder
from kivy.metrics import dp
from kivy.properties import ColorProperty, NumericProperty, StringProperty
from kivy.uix.behaviors import ButtonBehavior
from kivy.uix.boxlayout import BoxLayout

from services.homelayout.homelayout import HOME_LAYOUT, MAX_SLOTS
from theme.theme import Theme
from util.homewidgets import HOME_WIDGETS, STATUS_NEEDS_SETUP, chip_content
from util.phlog import PIHOME_LOGGER

Builder.load_file("./composites/ContextStrip/contextstrip.kv")

# Seconds between re-reads of visible widgets, for time-dependent text
# ("in 12 min", "Now: ..."). Unchanged values cause no redraw.
_TICK_SECONDS = 30


def _tone_colors():
    th = Theme()
    return {
        "default": th.get_color(th.TEXT_SECONDARY),
        "accent": th.get_color(th.ACCENT_PRIMARY),
        "good": th.get_color(th.ALERT_SUCCESS),
        "warn": th.get_color(th.ALERT_WARNING),
        "danger": th.get_color(th.ALERT_DANGER),
    }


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


class ContextStrip(BoxLayout):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._chips = []
        for _ in range(MAX_SLOTS):
            chip = HomeChip()
            chip.bind(on_release=self._on_chip_release)
            self._chips.append(chip)
        self._placed = []
        self._mode = None          # set while edit mode shows a specific tab
        self._visible = False
        self._tick = None
        self._tones = _tone_colors()
        self._layout_trigger = Clock.create_trigger(lambda _dt: self.refresh_layout(), 0)
        self.bind(size=self._resize)
        HOME_WIDGETS.add_listener(self._on_registry)
        HOME_LAYOUT.add_listener(self._layout_trigger)

    # ── Layout ──

    def _resize(self, *_):
        """Chips share the strip's width, but none grows past two slots.

        Four chips get a quarter each; one chip is two slots wide instead of a
        lone quarter-width chip in the corner; two or three fill the strip.
        """
        slot = (self.width - self.spacing * (MAX_SLOTS - 1)) / MAX_SLOTS
        count = max(1, len(self._placed))
        share = (self.width - self.spacing * (count - 1)) / count
        width = max(0, min(share, slot * 2 + self.spacing))
        for chip in self._chips:
            chip.width = width

    def refresh_layout(self):
        """Re-read which widgets are placed; rebind chips only if that changed."""
        try:
            ids = HOME_LAYOUT.placed_ids(self._mode)
        except Exception as e:
            PIHOME_LOGGER.error(f"ContextStrip: layout read failed: {e}")
            ids = []
        if ids != self._placed:
            self.clear_widgets()
            for chip, wid in zip(self._chips, ids):
                chip.widget_id = wid
                self.add_widget(chip)
            self._placed = ids
            self._resize()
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
        self.refresh_layout()
        HOME_WIDGETS.refresh_visible()

    def show_mode(self, mode):
        """Show *mode*'s layout (edit mode tabs), or None for the current mode."""
        self._mode = mode
        self.refresh_layout()

    @property
    def placed(self):
        return list(self._placed)

    def on_home_hidden(self):
        self._visible = False
        HOME_WIDGETS.set_visible([])
        if self._tick is not None:
            self._tick.cancel()
            self._tick = None

    # ── Taps ──

    def on_touch_down(self, touch):
        # Hidden (e.g. while Now Playing covers the bottom edge): let touches through.
        if self.opacity < 0.05:
            return False
        return super().on_touch_down(touch)

    def _on_chip_release(self, chip):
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
        for wid in self._placed:
            self._draw(wid)
