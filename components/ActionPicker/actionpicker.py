"""ActionPicker: the "Then" half of an automation, as a widget.

A column of kinds (Home Assistant, Open an app, Timer, ...) beside a grid of
choices for the picked kind. Used by the Bluetooth bind sheet and the
Automations create flow, so both offer the same actions the same way.

    picker = ActionPicker(colors, catalogue, select_event=rule.get("event"))
    picker.on_pick = lambda choice: ...      # assigned, never a kwarg (gotcha #11)
    picker.selected()                        # the picked choice dict, or None

``catalogue(kind)`` returns that kind's choices (actioncatalog.build is the
usual one). ``colors`` comes from components.Sheet.sheetkit.sheet_colors().
"""

from kivy.clock import Clock
from kivy.metrics import dp
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.gridlayout import GridLayout
from kivy.uix.scrollview import ScrollView
from kivy.uix.widget import Widget

from components.ActionPicker import actionmodel as am
from components.Sheet.sheetkit import (
    KitChoiceTile, KitKindRow, glyph, hue, kicker, label, paint, with_alpha,
)


class ActionPicker(BoxLayout):

    def __init__(self, colors, catalogue, select_event=None, title="DO THIS", **kw):
        kw.setdefault("orientation", "horizontal")
        super().__init__(**kw)
        self.colors = colors
        self._catalogue = catalogue
        self.on_pick = None
        self._choices = []
        self._choice = -1
        self._kind_rows = []
        self._choice_tiles = []
        self._focus = -1   # index into kinds + choices

        if select_event:
            self.kind = am.kind_of_event(select_event)
        else:
            self.kind = next((k for k, *_ in am.KINDS if catalogue(k)), am.KINDS[0][0])

        self._build(title)
        self.show_kind(self.kind, select_event=select_event)

    def _build(self, title):
        c = self.colors
        kinds = BoxLayout(orientation="vertical", size_hint_x=None, width=dp(232),
                          padding=(dp(10), dp(8)), spacing=dp(2))
        kinds.add_widget(kicker("   " + title, c))
        # Seven kinds fill the column; screens may add more (util/screenactions.py).
        self._kind_scroll = ScrollView(do_scroll_x=False, bar_width=dp(3),
                                       bar_color=with_alpha(c["accent"], 0.6),
                                       scroll_type=["bars", "content"])
        kind_list = BoxLayout(orientation="vertical", size_hint_y=None, spacing=dp(2))
        kind_list.bind(minimum_height=kind_list.setter("height"))
        self._kind_scroll.add_widget(kind_list)
        for kind, text, icon, hue_name in am.all_kinds():
            row = KitKindRow(label=text, glyph=glyph(icon),
                             accent_color=c["accent"], sel_fill=with_alpha(c["accent"], 0.16),
                             tile_color=with_alpha(hue(hue_name), 0.17),
                             hue_color=hue(hue_name, c, fg=True), text_color=c["text"])
            row.tap_callback = lambda k=kind: self.show_kind(k)
            row.kind = kind
            self._kind_rows.append(row)
            kind_list.add_widget(row)
        kinds.add_widget(self._kind_scroll)

        right = BoxLayout(orientation="vertical", padding=(dp(14), dp(8), dp(14), dp(8)),
                          spacing=dp(6))
        self._choice_title = kicker("", c)
        right.add_widget(self._choice_title)
        self._scroll = ScrollView(do_scroll_x=False, bar_width=dp(3),
                                  bar_color=with_alpha(c["accent"], 0.6),
                                  scroll_type=["bars", "content"])
        self._grid = GridLayout(cols=2, spacing=dp(8), size_hint_y=None)
        self._grid.bind(minimum_height=self._grid.setter("height"))
        self._scroll.add_widget(self._grid)
        right.add_widget(self._scroll)
        self._empty = label("", c, size=13.5, color="muted", halign="center",
                            size_hint_y=None, height=0, opacity=0)
        right.add_widget(self._empty)

        divider = Widget(size_hint_x=None, width=1)
        paint(divider, c["line"])
        self.add_widget(kinds)
        self.add_widget(divider)
        self.add_widget(right)

    # Choices

    def show_kind(self, kind, select_event=None):
        c = self.colors
        self.kind = kind
        for row in self._kind_rows:
            row.selected = row.kind == kind
        self._choice_title.text = "   " + am.kind_label(kind).upper()
        self._choices = self._catalogue(kind)
        self._choice = am.index_of_event(self._choices, select_event) if select_event else -1

        self._grid.clear_widgets()
        self._choice_tiles = []
        hue_name = am.kind_hue(kind)
        for i, item in enumerate(self._choices):
            tile = KitChoiceTile(label=item["label"], verb=item["verb"],
                                 glyph=glyph(item["glyph"]),
                                 selected=(i == self._choice),
                                 card_color=c["card"], sel_fill=with_alpha(c["accent"], 0.14),
                                 accent_color=c["accent"],
                                 tile_color=with_alpha(hue(hue_name), 0.17),
                                 hue_color=hue(hue_name, c, fg=True),
                                 text_color=c["text"], muted_color=c["muted"])
            tile.tap_callback = lambda i=i: self.pick(i)
            self._choice_tiles.append(tile)
            self._grid.add_widget(tile)

        empty = not self._choices
        self._empty.text = am.empty_hint(kind) if empty else ""
        self._empty.size_hint_y = 1 if empty else None
        self._empty.height = 0
        self._empty.opacity = 1 if empty else 0
        self._scroll.size_hint_y = None if empty else 1
        self._scroll.height = 0
        self._scroll.opacity = 0 if empty else 1
        self._scroll.scroll_y = 1
        if 0 <= self._choice < len(self._choice_tiles):
            tile = self._choice_tiles[self._choice]
            Clock.schedule_once(
                lambda dt: tile.parent and self._scroll.scroll_to(tile, padding=dp(8),
                                                                  animate=False), 0.1)
        row = next((r for r in self._kind_rows if r.kind == kind), None)
        if row is not None and row.parent:
            Clock.schedule_once(lambda dt: self._kind_scroll.scroll_to(
                row, padding=dp(4), animate=False), 0.1)
        self._changed()

    def pick(self, index):
        self._choice = index
        for i, tile in enumerate(self._choice_tiles):
            tile.selected = i == index
        self._changed()

    def _changed(self):
        if self.on_pick is not None:
            self.on_pick(self.selected())

    def selected(self):
        if 0 <= self._choice < len(self._choices):
            return self._choices[self._choice]
        return None

    # Knob: focus walks the kinds, then the choices.

    def _focusables(self):
        return self._kind_rows + self._choice_tiles

    def knob_turn(self, direction):
        items = self._focusables()
        if not items:
            return
        self._focus = max(0, min(len(items) - 1, self._focus + direction)) \
            if self._focus >= 0 else 0
        for i, item in enumerate(items):
            item.focused = i == self._focus
        target = items[self._focus]
        if target in self._choice_tiles:
            self._scroll.scroll_to(target, padding=dp(8), animate=False)
        else:
            self._kind_scroll.scroll_to(target, padding=dp(4), animate=False)

    def knob_press(self):
        """Open the focused kind or pick the focused choice. Returns True when
        the focused choice was already picked (a second press: confirm)."""
        items = self._focusables()
        if not (0 <= self._focus < len(items)):
            return False
        target = items[self._focus]
        if target in self._kind_rows:
            self.show_kind(target.kind)
            items = self._focusables()
            for i, item in enumerate(items):
                item.focused = i == self._focus
            return False
        index = self._choice_tiles.index(target)
        if index == self._choice:
            return True
        self.pick(index)
        return False
