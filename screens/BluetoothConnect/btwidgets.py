"""Widgets for the Bluetooth screen: buttons, device cards, feed rows, and the
bind and add-device sheets. Layout rules are in btmodel.py."""

from kivy.animation import Animation
from kivy.clock import Clock
from kivy.lang import Builder
from kivy.metrics import dp, sp
from kivy.properties import (
    BooleanProperty, ColorProperty, NumericProperty, ObjectProperty, StringProperty,
)
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.floatlayout import FloatLayout
from kivy.uix.gridlayout import GridLayout
from kivy.uix.label import Label
from kivy.uix.scrollview import ScrollView
from kivy.uix.widget import Widget

from screens.BluetoothConnect import btmodel as bm

Builder.load_file("./screens/BluetoothConnect/btwidgets.kv")

_CLEAR = (0, 0, 0, 0)


def with_alpha(rgba, a):
    return [rgba[0], rgba[1], rgba[2], a]


class BtTap:
    """Mixin: ``tap_callback`` on a tap inside the widget (grab-based)."""

    pressed = BooleanProperty(False)
    focused = BooleanProperty(False)
    tap_callback = ObjectProperty(None, allownone=True)

    def on_touch_down(self, touch):
        if not self.collide_point(*touch.pos):
            return super().on_touch_down(touch)
        # Children (a Bind button inside a row) get the first chance.
        if super().on_touch_down(touch):
            return True
        if self.tap_callback is None:
            return False
        self.pressed = True
        touch.grab(self)
        return True

    def on_touch_move(self, touch):
        if touch.grab_current is self:
            return True
        return super().on_touch_move(touch)

    def on_touch_up(self, touch):
        if touch.grab_current is not self:
            return super().on_touch_up(touch)
        touch.ungrab(self)
        was, self.pressed = self.pressed, False
        if was and self.collide_point(*touch.pos) and self.tap_callback is not None:
            cb = self.tap_callback
            Clock.schedule_once(lambda dt: cb(), 0)
        return True


class BtButton(BtTap, BoxLayout):
    text = StringProperty("")
    glyph = StringProperty("")
    font_size = NumericProperty(sp(14.5))
    fill_color = ColorProperty([1, 1, 1, 0.08])
    label_color = ColorProperty([1, 1, 1, 1])
    ring_color = ColorProperty([1, 1, 1, 1])


class BtCircleButton(BtTap, Widget):
    glyph = StringProperty("")
    fill_color = ColorProperty([1, 1, 1, 0.08])
    label_color = ColorProperty([1, 1, 1, 1])


class BtTokenPill(Label):
    fill_color = ColorProperty([1, 1, 1, 0.1])


class BtGlyphTile(Widget):
    glyph = StringProperty("")
    fill_color = ColorProperty([1, 1, 1, 0.1])
    glyph_color = ColorProperty([1, 1, 1, 1])


class BtDeviceCard(Widget):
    name = StringProperty("")
    state = StringProperty("")
    sub = StringProperty("")
    glyph = StringProperty("")
    card_color = ColorProperty([1, 1, 1, 0.06])
    tile_color = ColorProperty([1, 1, 1, 0.1])
    hue_color = ColorProperty([1, 1, 1, 1])
    state_color = ColorProperty([1, 1, 1, 1])
    text_color = ColorProperty([1, 1, 1, 1])
    muted_color = ColorProperty([0.6, 0.6, 0.6, 1])
    button_color = ColorProperty([1, 1, 1, 0.06])


class BtFeedRow(BtTap, Widget):
    token = StringProperty("")
    action = StringProperty("")
    meta = StringProperty("")
    row_color = ColorProperty(_CLEAR)
    pill_color = ColorProperty([1, 1, 1, 0.1])
    text_color = ColorProperty([1, 1, 1, 1])
    action_color = ColorProperty([1, 1, 1, 1])
    muted_color = ColorProperty([0.6, 0.6, 0.6, 1])
    trail_width = NumericProperty(0)

    def add_trailing(self, widget):
        """A button at the right edge (Bind), kept in place as the row moves."""
        self.trail_width = dp(80)
        self._trailing = widget
        self.add_widget(widget)
        widget.bind(size=self._place_trailing)
        self._place_trailing()

    def _place_trailing(self, *_):
        widget = getattr(self, "_trailing", None)
        if widget is not None:
            # x + width, not self.right: inside on_size the right alias is still stale.
            widget.x = self.x + self.width - dp(10) - widget.width
            widget.y = self.y + (self.height - widget.height) / 2.0

    def on_size(self, *_):
        self._place_trailing()

    def on_pos(self, *_):
        self._place_trailing()


class BtChoiceTile(BtTap, Widget):
    label = StringProperty("")
    verb = StringProperty("")
    glyph = StringProperty("")
    selected = BooleanProperty(False)
    card_color = ColorProperty([1, 1, 1, 0.05])
    sel_fill = ColorProperty([1, 1, 1, 0.1])
    accent_color = ColorProperty([1, 1, 1, 1])
    tile_color = ColorProperty([1, 1, 1, 0.1])
    hue_color = ColorProperty([1, 1, 1, 1])
    text_color = ColorProperty([1, 1, 1, 1])
    muted_color = ColorProperty([0.6, 0.6, 0.6, 1])


class BtKindRow(BtTap, Widget):
    label = StringProperty("")
    glyph = StringProperty("")
    selected = BooleanProperty(False)
    sel_fill = ColorProperty([1, 1, 1, 0.1])
    accent_color = ColorProperty([1, 1, 1, 1])
    tile_color = ColorProperty([1, 1, 1, 0.1])
    hue_color = ColorProperty([1, 1, 1, 1])
    text_color = ColorProperty([1, 1, 1, 1])


class BtFoundRow(Widget):
    name = StringProperty("")
    sub = StringProperty("")
    glyph = StringProperty("")
    card_color = ColorProperty([1, 1, 1, 0.06])
    tile_color = ColorProperty([1, 1, 1, 0.1])
    hue_color = ColorProperty([1, 1, 1, 1])
    text_color = ColorProperty([1, 1, 1, 1])
    muted_color = ColorProperty([0.6, 0.6, 0.6, 1])
    bar1 = ColorProperty(_CLEAR)
    bar2 = ColorProperty(_CLEAR)
    bar3 = ColorProperty(_CLEAR)
    trail_width = NumericProperty(dp(96))

    add_trailing = BtFeedRow.add_trailing
    _place_trailing = BtFeedRow._place_trailing
    on_size = BtFeedRow.on_size
    on_pos = BtFeedRow.on_pos


class BtRings(Widget):
    glyph = StringProperty("")
    ring_color = ColorProperty([1, 1, 1, 1])
    pulse = NumericProperty(0)

    def start(self):
        self.stop()
        self._anim = (Animation(pulse=1, duration=0.9, t="in_out_sine")
                      + Animation(pulse=0, duration=0.9, t="in_out_sine"))
        self._anim.repeat = True
        self._anim.start(self)

    def stop(self):
        anim = getattr(self, "_anim", None)
        if anim is not None:
            anim.cancel(self)
        self._anim = None
        self.pulse = 0


def paint(widget, rgba, radius=0, before=True):
    """A rounded fill that follows ``widget``. Set now and on every change:
    a size fixed before binding would otherwise never reach the shape."""
    from kivy.graphics import Color, RoundedRectangle
    canvas = widget.canvas.before if before else widget.canvas
    with canvas:
        Color(*rgba)
        shape = RoundedRectangle(radius=[radius])

    def follow(*_):
        shape.pos = widget.pos
        shape.size = widget.size
    widget.bind(pos=follow, size=follow)
    widget._paint_follow = follow
    follow()
    return shape


def label(text, colors, size=14, color="text", bold=False, extra=False, halign="left",
          valign="middle", **kw):
    """A text label that wraps to its own box."""
    lbl = Label(text=text, font_name="NunitoExtraBold" if extra else "Nunito",
                bold=bold and not extra, font_size=sp(size), color=colors[color],
                halign=halign, valign=valign, **kw)
    lbl.bind(size=lambda w, s: setattr(w, "text_size", s))
    return lbl


def kicker(text, colors):
    return label(text, colors, size=11, color="muted", extra=True,
                 size_hint_y=None, height=dp(18))


# ── Sheets ──────────────────────────────────────────────────────────────────

class BtSheet(FloatLayout):
    """A sheet that rises over the screen. Eats every touch while open."""

    sheet_color = ColorProperty([0.14, 0.13, 0.12, 1])
    line_color = ColorProperty([1, 1, 1, 0.1])

    def on_touch_down(self, touch):
        super().on_touch_down(touch)
        return True

    def on_touch_move(self, touch):
        super().on_touch_move(touch)
        return True

    def on_touch_up(self, touch):
        super().on_touch_up(touch)
        return True


class BtBindSheet(BtSheet):
    """'When <token> arrives from <device>, do this.'

    ``catalogue(kind)`` returns the choices for a kind; ``on_save(event,
    description, device_or_None)``, ``on_test(event)``, ``on_remove()`` and
    ``on_close()`` are assigned after construction.
    """

    def __init__(self, colors, glyph_for, hue_for, row, existing, catalogue, **kw):
        super().__init__(**kw)
        self.colors = colors
        self._glyph_for = glyph_for
        self._hue_for = hue_for
        self._row = row
        self._existing = existing
        self._catalogue = catalogue
        self.on_save = self.on_test = self.on_remove = self.on_close = None
        self.sheet_color = colors["sheet"]
        self.line_color = colors["line"]

        event = (existing or {}).get("event")
        if existing:
            self.kind = bm.kind_of_event(event)
        else:
            self.kind = next((k for k, *_ in bm.KINDS if catalogue(k)), bm.KINDS[0][0])
        self._any_device = bool(existing) and not existing.get("device")
        self._choices = []
        self._choice = -1
        self._kind_rows = []
        self._choice_tiles = []
        self._focus = -1   # index into kinds + choices

        self._build()
        self._show_kind(self.kind, select_event=event)

    # Layout

    def _build(self):
        c = self.colors
        card = self.ids.card

        header = BoxLayout(orientation="horizontal", size_hint=(None, None),
                           height=dp(64), spacing=dp(10), padding=(dp(20), 0, dp(12), 0))
        def hug(text):
            lbl = Label(text=text, font_name="NunitoExtraBold", font_size=sp(17),
                        color=c["text"], size_hint_x=None)
            lbl.bind(texture_size=lambda w, t: setattr(w, "width", t[0]))
            return lbl
        when = hug("When")
        pill_box = BtTokenPill(text=self._row["token"], color=c["text"],
                               fill_color=with_alpha(c["accent"], 0.18), font_size=sp(14),
                               pos_hint={"center_y": 0.5})
        frm = hug("arrives from")

        seg = BoxLayout(size_hint=(None, None), height=dp(40), spacing=dp(2),
                        padding=dp(3), pos_hint={"center_y": 0.5})
        seg.bind(minimum_width=seg.setter("width"))
        self._seg_device = BtButton(text=self._short(self._row["device"]), height=dp(34),
                                    font_size=sp(13.5))
        self._seg_any = BtButton(text="Any device", height=dp(34), font_size=sp(13.5))
        self._seg_device.tap_callback = lambda: self._set_any(False)
        self._seg_any.tap_callback = lambda: self._set_any(True)
        seg.add_widget(self._seg_device)
        seg.add_widget(self._seg_any)
        paint(seg, with_alpha(c["text"], 0.07), dp(20))
        self._paint_seg()

        close = BtCircleButton(glyph="", fill_color=with_alpha(c["text"], 0.08),
                               label_color=c["text"], pos_hint={"center_y": 0.5})
        close.tap_callback = self._close
        for w in (when, pill_box, frm, seg, Widget(), close):
            header.add_widget(w)

        body = BoxLayout(orientation="horizontal", size_hint=(None, None))
        kinds = BoxLayout(orientation="vertical", size_hint_x=None, width=dp(232),
                          padding=(dp(10), dp(8)), spacing=dp(2))
        kinds.add_widget(kicker("   DO THIS", c))
        for kind, text, glyph, hue in bm.KINDS:
            row = BtKindRow(label=text, glyph=self._glyph_for(glyph),
                            accent_color=c["accent"], sel_fill=with_alpha(c["accent"], 0.16),
                            tile_color=with_alpha(self._hue_for(hue), 0.17),
                            hue_color=self._hue_for(hue, fg=True), text_color=c["text"])
            row.tap_callback = lambda k=kind: self._show_kind(k)
            row.kind = kind
            self._kind_rows.append(row)
            kinds.add_widget(row)
        kinds.add_widget(Widget())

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
        body.add_widget(kinds)
        body.add_widget(divider)
        body.add_widget(right)

        footer = BoxLayout(orientation="horizontal", size_hint=(None, None), height=dp(66),
                           spacing=dp(10), padding=(dp(20), 0, dp(12), 0))
        hint = label("Knob: turn to move, press to pick, press again to save", c,
                     size=12.5, color="muted", shorten=True, shorten_from="right")
        footer.add_widget(hint)
        btn_fill = with_alpha(c["text"], 0.08)
        if self._existing:
            remove = BtButton(text="Remove", fill_color=btn_fill, label_color=c["warn"],
                              pos_hint={"center_y": 0.5})
            remove.tap_callback = lambda: self.on_remove and self.on_remove()
            footer.add_widget(remove)
        test = BtButton(text="Test", fill_color=btn_fill, label_color=c["text"],
                        pos_hint={"center_y": 0.5})
        test.tap_callback = self._test
        self._save_btn = BtButton(text="Save", fill_color=c["accent"],
                                  label_color=c["on_accent"], pos_hint={"center_y": 0.5})
        self._save_btn.tap_callback = self._save
        footer.add_widget(test)
        footer.add_widget(self._save_btn)

        for w in (header, body, footer):
            card.add_widget(w)

        def place(*_):
            header.width = body.width = footer.width = card.width
            header.pos = (card.x, card.top - header.height)
            footer.pos = (card.x, card.y)
            body.height = card.height - header.height - footer.height
            body.pos = (card.x, footer.top)
        card.bind(pos=place, size=place)
        place()

        from kivy.graphics import Color, Line
        with card.canvas.after:
            Color(*c["line"])
            self._hline_top = Line(points=[], width=1)
            self._hline_bot = Line(points=[], width=1)

        def lines(*_):
            y1 = header.y
            y2 = footer.top
            self._hline_top.points = [card.x, y1, card.right, y1]
            self._hline_bot.points = [card.x, y2, card.right, y2]
        header.bind(pos=lines)
        footer.bind(pos=lines, size=lines)
        lines()

    @staticmethod
    def _short(name):
        name = name or "This device"
        return name if len(name) <= 16 else name[:15] + "..."

    def _set_any(self, any_device):
        self._any_device = any_device
        self._paint_seg()

    def _paint_seg(self):
        c = self.colors
        on = with_alpha(c["text"], 0.16)
        for btn, active in ((self._seg_device, not self._any_device),
                            (self._seg_any, self._any_device)):
            btn.fill_color = on if active else _CLEAR
            btn.label_color = c["text"] if active else c["muted"]

    # Choices

    def _show_kind(self, kind, select_event=None):
        c = self.colors
        self.kind = kind
        for row in self._kind_rows:
            row.selected = row.kind == kind
        title = next(t for k, t, _g, _h in bm.KINDS if k == kind)
        self._choice_title.text = "   " + title.upper()
        self._choices = self._catalogue(kind)
        self._choice = bm.index_of_event(self._choices, select_event) if select_event else -1

        self._grid.clear_widgets()
        self._choice_tiles = []
        hue_name = next(h for k, _t, _g, h in bm.KINDS if k == kind)
        for i, choice in enumerate(self._choices):
            tile = BtChoiceTile(label=choice["label"], verb=choice["verb"],
                                glyph=self._glyph_for(choice["glyph"]),
                                selected=(i == self._choice),
                                card_color=c["card"], sel_fill=with_alpha(c["accent"], 0.14),
                                accent_color=c["accent"],
                                tile_color=with_alpha(self._hue_for(hue_name), 0.17),
                                hue_color=self._hue_for(hue_name, fg=True),
                                text_color=c["text"], muted_color=c["muted"])
            tile.tap_callback = lambda i=i: self._pick(i)
            self._choice_tiles.append(tile)
            self._grid.add_widget(tile)

        empty = not self._choices
        self._empty.text = bm.empty_hint(kind) if empty else ""
        self._empty.size_hint_y = 1 if empty else None
        self._empty.height = 0
        self._empty.opacity = 1 if empty else 0
        self._scroll.size_hint_y = None if empty else 1
        self._scroll.height = 0
        self._scroll.opacity = 0 if empty else 1
        self._scroll.scroll_y = 1
        self._refresh_save()

    def _pick(self, index):
        self._choice = index
        for i, tile in enumerate(self._choice_tiles):
            tile.selected = i == index
        self._refresh_save()

    def _refresh_save(self):
        self._save_btn.opacity = 1 if self._choice >= 0 else 0.4

    def _selected(self):
        if 0 <= self._choice < len(self._choices):
            return self._choices[self._choice]
        return None

    # Actions

    def _save(self):
        choice = self._selected()
        if choice is None or self.on_save is None:
            return
        self.on_save(choice["event"], choice["description"],
                     None if self._any_device else self._row.get("address"))

    def _test(self):
        choice = self._selected()
        if choice is not None and self.on_test is not None:
            self.on_test(choice["event"])

    def _close(self):
        if self.on_close is not None:
            self.on_close()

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

    def knob_press(self):
        items = self._focusables()
        if not (0 <= self._focus < len(items)):
            return
        target = items[self._focus]
        if target in self._kind_rows:
            self._show_kind(target.kind)
            # Keep the focus on the kind just opened.
            items = self._focusables()
            for i, item in enumerate(items):
                item.focused = i == self._focus
        else:
            index = self._choice_tiles.index(target)
            if index == self._choice:
                self._save()
            else:
                self._pick(index)


class BtPairSheet(BtSheet):
    """Scan, then list PiHome devices first and fold the rest away.

    ``on_pair(device)``, ``on_close()`` and ``on_rescan()`` are assigned after
    construction; the screen feeds ``found(device)`` and ``done()``.
    """

    def __init__(self, colors, glyph_for, hue_for, seconds, pair_key, **kw):
        super().__init__(**kw)
        self.colors = colors
        self._glyph_for = glyph_for
        self._hue_for = hue_for
        self.on_pair = self.on_close = self.on_rescan = None
        self.sheet_color = colors["sheet"]
        self.line_color = colors["line"]
        self._found = {}
        self._show_others = False
        self._seconds = seconds
        self._left = seconds
        self._scanning = False
        self._tick_ev = None
        self._pair_key = pair_key
        self._build()

    def _build(self):
        c = self.colors
        card = self.ids.card
        root = BoxLayout(orientation="horizontal")
        left = BoxLayout(orientation="vertical", size_hint_x=None, width=dp(290),
                         padding=dp(20), spacing=dp(12))
        left.add_widget(label("Add a device", c, size=19, extra=True,
                              size_hint_y=None, height=dp(26)))
        self._rings = BtRings(glyph=self._glyph_for("bluetooth_searching"),
                              ring_color=c["accent"], size_hint_y=None, height=dp(206))
        left.add_widget(self._rings)
        self._status = label("", c, size=15, extra=True, halign="center",
                             size_hint_y=None, height=dp(22))
        left.add_widget(self._status)
        left.add_widget(label("Power on your device and keep it within a few metres "
                              "of the Pi.", c, size=13, color="muted", bold=True,
                              halign="center", valign="top", size_hint_y=None,
                              height=dp(40)))
        left.add_widget(Widget())
        self._scan_btn = BtButton(text="Stop", fill_color=with_alpha(c["text"], 0.08),
                                  label_color=c["text"], pos_hint={"center_x": 0.5})
        self._scan_btn.tap_callback = self._scan_tapped
        left.add_widget(self._scan_btn)

        divider = Widget(size_hint_x=None, width=1)
        paint(divider, c["line"])

        right = BoxLayout(orientation="vertical", padding=(dp(16), dp(14), dp(14), dp(14)),
                          spacing=dp(8))
        top = BoxLayout(size_hint_y=None, height=dp(44))
        top.add_widget(kicker("FOUND - READY FOR PIHOME", c))
        close = BtCircleButton(glyph="", fill_color=with_alpha(c["text"], 0.08),
                               label_color=c["text"])
        close.tap_callback = lambda: self.on_close and self.on_close()
        top.add_widget(close)
        right.add_widget(top)
        scroll = ScrollView(do_scroll_x=False, bar_width=dp(3),
                            bar_color=with_alpha(c["accent"], 0.6),
                            scroll_type=["bars", "content"])
        self._list = BoxLayout(orientation="vertical", size_hint_y=None, spacing=dp(8))
        self._list.bind(minimum_height=self._list.setter("height"))
        scroll.add_widget(self._list)
        right.add_widget(scroll)
        note = ("After pairing, PiHome reconnects to it on its own."
                + (" Pair key is on, so it must answer AUTH ok first." if self._pair_key else ""))
        right.add_widget(label(note, c, size=12.5, color="muted", bold=True, valign="bottom",
                               size_hint_y=None, height=dp(36)))

        root.add_widget(left)
        root.add_widget(divider)
        root.add_widget(right)
        card.add_widget(root)
        card.bind(pos=lambda w, v: setattr(root, "pos", v),
                  size=lambda w, v: setattr(root, "size", v))
        root.pos, root.size = card.pos, card.size
        self._render()

    # Scan state

    def scanning(self, started):
        self._scanning = started
        self._left = self._seconds
        if started:
            self._rings.start()
            if self._tick_ev is None:
                self._tick_ev = Clock.schedule_interval(self._tick, 1)
        self._update_status()

    def _tick(self, dt):
        self._left = max(0, self._left - 1)
        self._update_status()

    def done(self):
        self._scanning = False
        self._rings.stop()
        if self._tick_ev is not None:
            self._tick_ev.cancel()
            self._tick_ev = None
        self._update_status()

    def _update_status(self):
        ours, others = bm.split_found(self._found)
        if self._scanning:
            self._status.text = f"Looking nearby - {self._left} s left"
            self._scan_btn.text = "Stop"
        else:
            if ours:
                self._status.text = f"Found {len(ours)} PiHome device" + ("s" if len(ours) > 1 else "")
            else:
                self._status.text = "Nothing new found"
            self._scan_btn.text = "Scan again"

    def _scan_tapped(self):
        if self._scanning:
            self.done()
            if self.on_rescan:
                self.on_rescan(stop=True)
        elif self.on_rescan:
            self._found = {}
            self._render()
            self.on_rescan(stop=False)

    def found(self, device):
        address = device.get("address")
        if not address:
            return
        self._found[address] = device
        self._render()
        self._update_status()

    def close(self):
        self.done()

    # List

    def _render(self):
        c = self.colors
        ours, others = bm.split_found(self._found)
        self._list.clear_widgets()
        for device in ours:
            self._list.add_widget(self._row(device, True))
        if not ours:
            msg = ("Looking for devices that advertise the PiHome service..."
                   if self._scanning or not self._found else
                   "No PiHome devices found. Check the sketch's service UUID matches Settings.")
            self._list.add_widget(label(msg, c, size=13.5, color="muted", bold=True,
                                        size_hint_y=None, height=dp(56)))
        if others:
            fold = BtFeedRow(token=str(len(others)), text_color=c["text"],
                             pill_color=with_alpha(c["text"], 0.08),
                             action=f"other Bluetooth device{'s' if len(others) > 1 else ''}",
                             meta="Phones, headphones and TVs don't speak the PiHome protocol",
                             action_color=c["text"], muted_color=c["muted"],
                             row_color=with_alpha(c["text"], 0.04))
            btn = BtButton(text="Hide" if self._show_others else "Show", height=dp(36),
                           font_size=sp(13), fill_color=with_alpha(c["text"], 0.08),
                           label_color=c["text"])
            btn.tap_callback = self._toggle_others
            fold.add_trailing(btn)
            self._list.add_widget(fold)
            if self._show_others:
                for device in others:
                    self._list.add_widget(self._row(device, False))

    def _toggle_others(self):
        self._show_others = not self._show_others
        self._render()

    def _row(self, device, compatible):
        c = self.colors
        bars = bm.signal_bars(device.get("rssi"))
        lit, dim = c["accent"], with_alpha(c["text"], 0.18)
        rssi = device.get("rssi")
        detail = ("PiHome device" if compatible else "Not advertising the PiHome service")
        if isinstance(rssi, int):
            detail = f"{rssi} dBm - {detail}"
        row = BtFoundRow(name=bm.ascii_text(device.get("name") or "Unknown"), sub=detail,
                         glyph=self._glyph_for("memory" if compatible else "bluetooth"),
                         card_color=with_alpha(c["text"], 0.06 if compatible else 0.03),
                         tile_color=with_alpha(self._hue_for("devices"), 0.17 if compatible else 0.06),
                         hue_color=self._hue_for("devices", fg=True) if compatible else c["muted"],
                         text_color=c["text"] if compatible else c["muted"],
                         muted_color=c["muted"],
                         bar1=lit if bars >= 1 else dim, bar2=lit if bars >= 2 else dim,
                         bar3=lit if bars >= 3 else dim)
        btn = BtButton(text="Pair", height=dp(40), font_size=sp(14),
                       fill_color=c["accent"] if compatible else with_alpha(c["text"], 0.08),
                       label_color=c["on_accent"] if compatible else c["text"])
        btn.tap_callback = lambda d=device: self.on_pair and self.on_pair(d)
        row.add_trailing(btn)
        return row
