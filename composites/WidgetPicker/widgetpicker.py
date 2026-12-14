"""Widget picker: a bottom sheet over Home listing every registered widget.

Opened from Home's edit mode, either to add a widget to an empty slot or to
replace a chip that was tapped. Left rail: All plus one row per screen that has
widgets. Right: cards in a three-column grid, each showing the chip with the
widget's ``sample()`` data, its name, its screen and what tapping does.

The picker never changes the layout itself: it calls ``on_pick(widget_id)`` and
Home applies it through ``HOME_LAYOUT``. Added to Home only while open, so it
can't swallow touches when closed. Knob: turn moves the focus, press picks,
long-press closes.
"""

from kivy.clock import Clock
from kivy.lang import Builder
from kivy.metrics import dp
from kivy.properties import (BooleanProperty, ColorProperty, ListProperty,
                             StringProperty)
from kivy.uix.behaviors import ButtonBehavior
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.floatlayout import FloatLayout
from kivy.uix.label import Label
from kivy.uix.widget import Widget

from composites.ContextStrip.contextstrip import HomeChip, apply_content
from services.homelayout.homelayout import HOME_LAYOUT, MODE_LABELS
from theme.theme import Theme
from util.homewidgets import HOME_WIDGETS, STATUS_NEEDS_SETUP, STATUS_OK, chip_content, panel_content

Builder.load_file("./composites/WidgetPicker/widgetpicker.kv")

STATE_TEXT = {"add": "+ Add", "replace": "Swap in", "placed": "On home",
              "setup": "Needs setup", "nofit": "Needs 2 slots",
              "full": "No room"}


def picker_cards(entries, placed, statuses, replace=None, free=None, kind="strip"):
    """Cards for the picker, in registry order. Pure, unit-tested.

    *entries*: WidgetEntry-like objects; *placed*: ids on the layout being edited;
    *statuses*: id -> status; *replace*: the chip being swapped out, if any;
    *free*: slots free for the new widget (counting the one being replaced), so a
    wide widget that doesn't fit is shown but can't be picked; *kind*: "strip"
    lists strip widgets, "panel" only panels (they go in their own spot).
    """
    cards = []
    for e in entries:
        if e.id == replace or bool(getattr(e, "is_panel", False)) != (kind == "panel"):
            continue
        if e.id in placed:
            state = "placed"
        elif statuses.get(e.id) == STATUS_NEEDS_SETUP:
            state = "setup"
        elif free is not None and getattr(e, "units", 1) > free:
            state = "nofit" if getattr(e, "units", 1) > 1 else "full"
        else:
            state = "replace" if replace else "add"
        screen = e.screen_label or e.screen_dir
        cards.append({"id": e.id, "label": e.label, "screen": screen,
                      "detail": screen + (" - Wide" if getattr(e, "units", 1) > 1 else
                                          " - Panel" if getattr(e, "is_panel", False) else ""),
                      "state": state, "pickable": state not in ("placed", "nofit", "full")})
    return cards


class ChipPreview(HomeChip):
    """A chip drawn for display only: it never takes a touch."""

    def on_touch_down(self, touch):
        return False

    def on_touch_up(self, touch):
        return False


class PickerCard(ButtonBehavior, BoxLayout):
    widget_id = StringProperty("")
    name = StringProperty("")
    screen = StringProperty("")
    state_text = StringProperty("")
    pickable = BooleanProperty(True)
    focused = BooleanProperty(False)
    accent_color = ColorProperty([1, 1, 1, 1])


class RailItem(ButtonBehavior, Label):
    key = StringProperty("")
    active = BooleanProperty(False)
    accent_color = ColorProperty([1, 1, 1, 1])


class WidgetPicker(FloatLayout):
    title = StringProperty("")
    subtitle = StringProperty("")
    accent_color = ColorProperty(Theme().get_color(Theme().ACCENT_PRIMARY))
    rail_keys = ListProperty([])
    close_focused = BooleanProperty(False)

    def __init__(self, mode, placed, on_pick, on_close, replace=None, kind="strip", **kwargs):
        super().__init__(**kwargs)
        th = Theme()
        self.accent_color = th.get_color(th.ACCENT_PRIMARY)
        self._mode, self._placed, self._replace = mode, list(placed), replace
        self._on_pick, self._on_close = on_pick, on_close
        self._filter = ""             # "" = All, else a screen label
        self._cards = []
        self._focus = 0
        layout_name = MODE_LABELS.get(mode, mode)
        if replace:
            entry = HOME_WIDGETS.get(replace)
            self.title = f"Swap {entry.label if entry else replace}"
            self.subtitle = f"on the {layout_name} layout"
        else:
            self.title = "Add a panel" if kind == "panel" else "Add a widget"
            self.subtitle = f"to the {layout_name} layout"
        free = HOME_LAYOUT.slots() - HOME_LAYOUT.used(self._placed)
        if replace:
            free += HOME_WIDGETS.units(replace)
        self._all = picker_cards(HOME_WIDGETS.list(), self._placed,
                                 {e.id: HOME_WIDGETS.status_of(e.id) for e in HOME_WIDGETS.list()},
                                 replace=replace, free=None if kind == "panel" else free, kind=kind)
        self._build_rail()
        Clock.schedule_once(lambda _dt: self._build_grid(), 0)

    # ── Build ──

    def _build_rail(self):
        rail = self.ids.rail
        rail.clear_widgets()
        screens = []
        for c in self._all:
            if c["screen"] not in screens:
                screens.append(c["screen"])
        for key, label in [("", "All")] + [(s, s) for s in screens]:
            item = RailItem(key=key, text=label, accent_color=self.accent_color)
            item.active = key == self._filter
            item.bind(on_release=lambda it: self._set_filter(it.key))
            rail.add_widget(item)

    def _set_filter(self, key):
        self._filter = key
        for item in self.ids.rail.children:
            item.active = item.key == key
        self._build_grid()

    def _build_grid(self):
        grid = self.ids.grid
        grid.clear_widgets()
        self._cards = []
        shown = [c for c in self._all if not self._filter or c["screen"] == self._filter]
        if not shown:
            grid.add_widget(Label(text="No widgets to add", font_name="Nunito",
                                  color=(1, 1, 1, 0.6), size_hint_y=None, height=dp(60)))
            return
        for c in shown:
            card = PickerCard(widget_id=c["id"], name=c["label"], screen=c["detail"],
                              state_text=STATE_TEXT[c["state"]], pickable=c["pickable"],
                              accent_color=self.accent_color)
            self._fill_preview(card.ids.preview, c["id"])
            card.bind(on_release=self._on_card)
            grid.add_widget(card)
            self._cards.append(card)
        for _ in range(-len(shown) % 3):     # fill the last row so cards keep their width
            grid.add_widget(Widget(size_hint_y=None, height=dp(132)))
        pickable = [i for i, c in enumerate(self._cards) if c.pickable]
        self._focus = pickable[0] if pickable else 0
        self._show_focus()

    def _fill_preview(self, chip, widget_id):
        entry = HOME_WIDGETS.get(widget_id)
        if entry is None:
            return
        sample = HOME_WIDGETS.sample(widget_id)
        if entry.is_panel:
            # A panel's card is too big for a picker tile: show its key, lead and title.
            pc = panel_content(STATUS_OK, sample, entry.label)
            sample = {"key": pc["key"], "value": pc["title"], "tone": pc["tone"],
                      "lead": (sample or {}).get("lead")}
            content = chip_content("stat", STATUS_OK, sample, entry.label)
        else:
            content = chip_content(entry.template, STATUS_OK, sample, entry.label)
        th = Theme()
        chip.units = entry.units
        apply_content(chip, content, th.get_color(th.ACCENT_PRIMARY))

    # ── Actions ──

    def _on_card(self, card):
        if card.pickable:
            self._on_pick(card.widget_id)

    def close(self):
        self._on_close()

    def on_touch_down(self, touch):
        # Tapping the dimmed area above the sheet closes the picker.
        if not self.ids.sheet.collide_point(*touch.pos):
            self.close()
            return True
        super().on_touch_down(touch)
        return True            # the sheet is modal: nothing below sees the touch

    def on_touch_move(self, touch):
        super().on_touch_move(touch)
        return True

    def on_touch_up(self, touch):
        super().on_touch_up(touch)
        return True

    # ── Knob ──

    def _show_focus(self):
        for i, card in enumerate(self._cards):
            card.focused = i == self._focus
        if self._cards:
            self.ids.scroll.scroll_to(self._cards[self._focus], padding=dp(8), animate=False)

    def knob_turn(self, direction):
        """Move focus over the cards; turning back past the first focuses Close."""
        if self.close_focused:
            if direction > 0 and self._cards:
                self.close_focused = False
                self._focus = 0
                self._show_focus()
            return
        if not self._cards or (direction < 0 and self._focus == 0):
            self.close_focused = True
            for card in self._cards:
                card.focused = False
            return
        self._focus = max(0, min(len(self._cards) - 1, self._focus + direction))
        self._show_focus()

    def knob_press(self):
        if self.close_focused or not self._cards:
            self.close()
        else:
            self._on_card(self._cards[self._focus])
