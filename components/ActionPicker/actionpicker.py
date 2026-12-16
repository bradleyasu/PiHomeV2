"""ActionPicker: the "Then" half of an automation, as a widget.

A column of kinds (Home Assistant, Open an app, Timer, ..., then any a screen
adds) beside a grid of choices for the picked kind. Used by the Bluetooth bind
sheet and the Automations create flow, so both offer the same actions the same
way.

    picker = ActionPicker(colors, catalogue, select_event=rule.get("event"), ask=ask)
    picker.on_pick = lambda choice: ...      # assigned, never a kwarg (gotcha #11)
    picker.selected()                        # the picked choice dict, or None
    picker.back()                            # True if it closed a follow-up page

``catalogue(kind)`` returns that kind's choices (actioncatalog.build is the
usual one). ``colors`` comes from components.Sheet.sheetkit.sheet_colors().

Generic extras, all driven by data (actionmodel.py):

- **Custom values.** A choice with ``ask`` (the timer's "Custom") opens
  ``ask(spec, current, done)``, the host's number keypad; ``done(n)`` fills it
  in. Without an ``ask`` host those choices are left out.
- **Follow-ups.** Once a choice is picked, its event's definition is read and
  every optional ``event`` field (a timer's on_complete, an alert's on_yes)
  becomes a row under the grid; a labelled optional yes/no field becomes a
  switch. A row opens the same picker on a page of its own (one level deep).
"""

from kivy.clock import Clock
from kivy.metrics import dp
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.gridlayout import GridLayout
from kivy.uix.label import Label
from kivy.uix.scrollview import ScrollView
from kivy.uix.widget import Widget

from components.ActionPicker import actionmodel as am
from components.Switch.switch import PiHomeSwitch
from components.Sheet.sheetkit import (
    KitButton, KitChoiceTile, KitKindRow, KitTap, glyph, hue, kicker, label, paint,
    with_alpha,
)

MAX_DEPTH = 1          # a follow-up's own follow-ups are not offered
EXTRA_ROW_H = dp(44)


class ExtraRow(KitTap, BoxLayout):
    pass


class RowSwitch(PiHomeSwitch):
    """A switch that leaves touches to its row. PiHomeSwitch flips on
    touch-down without claiming the touch, so the row's tap flipped it straight
    back; the row does the flipping instead."""

    def on_touch_down(self, touch):
        return False


class ActionPicker(BoxLayout):

    def __init__(self, colors, catalogue, select_event=None, title="DO THIS", ask=None,
                 depth=0, **kw):
        kw.setdefault("orientation", "horizontal")
        super().__init__(**kw)
        self.colors = colors
        self._catalogue = catalogue
        self.ask = ask
        self.depth = depth
        self.on_pick = None
        self._base = []          # the kind's choices as the catalogue gave them
        self._choices = []       # with custom values filled in
        self._choice = -1
        self._values = {}        # follow-up / switch field -> value
        self._extras = []
        self._extras_token = None
        self._kind_rows = []
        self._choice_tiles = []
        self._extra_rows = []
        self._focus = -1         # index into kinds + choices + follow-up rows
        self._sub = None         # (page, nested picker) while a follow-up is open

        if select_event:
            self.kind = am.kind_of_event(select_event)
        else:
            self.kind = next((k for k, *_ in am.KINDS if catalogue(k)), am.KINDS[0][0])

        self._build(title)
        self.show_kind(self.kind, select_event=select_event)

    def _build(self, title):
        c = self.colors
        self._main = BoxLayout(orientation="horizontal")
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
        self._extras_box = BoxLayout(orientation="vertical", size_hint_y=None, height=0,
                                     spacing=dp(6), opacity=0)
        right.add_widget(self._extras_box)

        divider = Widget(size_hint_x=None, width=1)
        paint(divider, c["line"])
        self._main.add_widget(kinds)
        self._main.add_widget(divider)
        self._main.add_widget(right)
        self.add_widget(self._main)

    # Choices

    def show_kind(self, kind, select_event=None):
        c = self.colors
        self.kind = kind
        for row in self._kind_rows:
            row.selected = row.kind == kind
        self._choice_title.text = "   " + am.kind_label(kind).upper()
        self._base = [item for item in self._catalogue(kind)
                      if self.ask is not None or not item.get("ask")]
        self._choices = list(self._base)
        self._choice = -1
        values = {}
        if select_event:
            index, values, n = am.match_event(self._choices, select_event)
            if index >= 0 and n is not None:
                self._choices[index] = am.apply_ask(self._base[index], n)
            self._choice = index
        self._values = values if self._choice >= 0 else {}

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
        self._load_extras()
        self._changed()

    def pick(self, index):
        base = self._base[index]
        if base.get("ask") and self.ask is not None:
            current = self._choices[index].get("value")

            def done(n, i=index, item=base):
                if n is None or not am.ask_ok(item["ask"], n):
                    from util.helpers import toast
                    toast(am.ask_hint(item["ask"]), "warning", 3)
                    return
                filled = am.apply_ask(item, n)
                self._choices[i] = filled
                tile = self._choice_tiles[i]
                tile.label, tile.verb = filled["label"], filled["verb"]
                self._select(i)
            self.ask(base["ask"], current, done)
            return
        self._select(index)

    def _select(self, index):
        old = self.selected_base()
        self._choice = index
        for i, tile in enumerate(self._choice_tiles):
            tile.selected = i == index
        new = self.selected_base()
        # Another length of the same timer keeps its follow-ups.
        if old is None or new is None or old["event"].get("type") != new["event"].get("type"):
            self._values = {}
        self._load_extras()
        self._changed()

    def selected_base(self):
        if 0 <= self._choice < len(self._choices):
            return self._choices[self._choice]
        return None

    def _changed(self):
        if self.on_pick is not None:
            self.on_pick(self.selected())

    def selected(self):
        item = self.selected_base()
        if item is None:
            return None
        if item.get("ask") and "value" not in item:
            return None                 # "Custom" with no number yet
        return am.compose(item, self._values)

    # Follow-ups

    def _load_extras(self):
        item = self.selected_base()
        self._extras_token = None
        if self.depth >= MAX_DEPTH or item is None:
            self._show_extras([])
            return
        token = object()
        self._extras_token = token
        from components.ActionPicker import actioncatalog

        def done(extras, t=token):
            if self._extras_token is t:
                self._show_extras(extras)
        actioncatalog.extras_for(item["event"].get("type"), done)

    def _show_extras(self, extras):
        c = self.colors
        self._extras = extras
        self._extras_box.clear_widgets()
        self._extra_rows = []
        item = self.selected_base()
        rows = list(extras)
        if item is not None and item.get("name") and self.ask is not None:
            rows.insert(0, {"field": item["name"]["field"], "kind": "name", "label": "Name"})
        for extra in rows:
            row = ExtraRow(orientation="horizontal", size_hint_y=None, height=EXTRA_ROW_H,
                           padding=(dp(14), 0, dp(10), 0), spacing=dp(10))
            paint(row, c["card"], dp(12))
            row.add_widget(label(extra["label"], c, size=13, color="muted",
                                 size_hint_x=None, width=dp(116)))
            if extra["kind"] == "name":
                custom = self._values.get(extra["field"])
                shown = custom or am.default_name(item) or "Add a name"
                row.add_widget(label(shown, c, size=14, bold=bool(custom),
                                     shorten=True, shorten_from="right"))
                row.add_widget(Label(text=glyph("edit"), font_name="MaterialIcons",
                                     font_size=dp(18), color=c["muted"],
                                     size_hint_x=None, width=dp(22)))
                row.tap_callback = self.rename
            elif extra["kind"] == "bool":
                row.add_widget(Widget())
                switch = RowSwitch(size=(dp(46), dp(26)), size_hint=(None, None),
                                   pos_hint={"center_y": 0.5})
                switch.set_state(bool(self._values.get(extra["field"])), animate=False)
                switch.on_change = lambda value, f=extra["field"]: self._set_value(f, bool(value))
                row.add_widget(switch)
                row.tap_callback = lambda s=switch, f=extra["field"]: (
                    s.set_state(not self._values.get(f), notify=True))
            else:
                value = self._values.get(extra["field"])
                text = am.describe_action(value) if am.is_event(value) else "Nothing"
                row.add_widget(label(text, c, size=14, bold=am.is_event(value),
                                     shorten=True, shorten_from="right"))
                row.add_widget(Label(text=glyph("chevron_right"), font_name="MaterialIcons",
                                     font_size=dp(20), color=c["muted"],
                                     size_hint_x=None, width=dp(22)))
                row.tap_callback = lambda e=extra: self.open_followup(e)
            self._extra_rows.append(row)
            self._extras_box.add_widget(row)
        n = len(rows)
        self._extras_box.height = n * EXTRA_ROW_H + max(0, n - 1) * dp(6)
        self._extras_box.opacity = 1 if n else 0

    def _set_value(self, field, value):
        self._values[field] = value
        self._changed()

    def rename(self):
        """Name the picked choice (a timer) on the keyboard; blank puts the default back."""
        item = self.selected_base()
        if item is None or not item.get("name") or self.ask is None:
            return
        field = item["name"]["field"]

        def done(text, f=field):
            text = am.ascii_text(text or "").strip()[:am.NAME_MAX]
            if text and text != am.default_name(self.selected_base() or item):
                self._values[f] = text
            else:
                self._values.pop(f, None)
            self._show_extras(self._extras)
            self._changed()
        self.ask(am.name_ask(item["name"]), self._values.get(field) or "", done)

    def open_followup(self, extra):
        """Pick a follow-up on a page of its own: the same picker, one level down."""
        c = self.colors
        field = extra["field"]
        page = BoxLayout(orientation="vertical")
        head = BoxLayout(orientation="horizontal", size_hint_y=None, height=dp(56),
                         padding=(dp(12), dp(8)), spacing=dp(12))
        done = KitButton(text="Done", glyph=glyph("arrow_back"), height=dp(40),
                         fill_color=with_alpha(c["text"], 0.08), label_color=c["text"])
        done.tap_callback = self.back
        head.add_widget(done)
        head.add_widget(label(extra["label"].upper(), c, size=12, color="muted", extra=True))
        clear = KitButton(text="Nothing", glyph=glyph("close"), height=dp(40),
                          fill_color=with_alpha(c["text"], 0.08), label_color=c["text"])
        clear.tap_callback = lambda f=field: (self._values.pop(f, None), self.back())
        # (back() tells the host about the cleared value.)
        head.add_widget(clear)
        line = Widget(size_hint_y=None, height=1)
        paint(line, c["line"])
        nested = ActionPicker(c, self._catalogue, select_event=self._values.get(field),
                              title="THEN", ask=self.ask, depth=self.depth + 1)

        def picked(item, f=field):
            # Tell the host straight away: it may save (Next) without Done.
            if item is not None:
                self._values[f] = item["event"]
                self._changed()
        nested.on_pick = picked
        page.add_widget(head)
        page.add_widget(line)
        page.add_widget(nested)
        self.remove_widget(self._main)
        self.add_widget(page)
        self._sub = (page, nested)

    def back(self):
        """Close an open follow-up page. Returns True if one was open."""
        if self._sub is None:
            return False
        page, _nested = self._sub
        self._sub = None
        self.remove_widget(page)
        self.add_widget(self._main)
        self._show_extras(self._extras)
        self._changed()
        return True

    # Knob: focus walks the kinds, then the choices, then the follow-up rows.

    def _focusables(self):
        return self._kind_rows + self._choice_tiles + self._extra_rows

    def knob_turn(self, direction):
        if self._sub is not None:
            self._sub[1].knob_turn(direction)
            return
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
        elif target in self._kind_rows:
            self._kind_scroll.scroll_to(target, padding=dp(4), animate=False)

    def knob_press(self):
        """Open the focused kind, pick the focused choice or open the focused
        follow-up. Returns True when the focused choice was already picked (a
        second press: confirm). In a follow-up page that second press goes back."""
        if self._sub is not None:
            if self._sub[1].knob_press():
                self.back()
            return False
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
        if target in self._extra_rows:
            target.tap_callback()
            return False
        index = self._choice_tiles.index(target)
        if index == self._choice and not self._base[index].get("ask"):
            return True
        self.pick(index)
        return False
