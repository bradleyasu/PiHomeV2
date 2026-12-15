"""Widgets for the Bluetooth screen: device cards, feed rows, and the bind and
add-device sheets. Layout rules are in btmodel.py. Buttons, tiles and the
sheet come from components/Sheet; the action picker from components/ActionPicker."""

from kivy.animation import Animation
from kivy.clock import Clock
from kivy.lang import Builder
from kivy.metrics import dp, sp
from kivy.properties import ColorProperty, NumericProperty, StringProperty
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.floatlayout import FloatLayout
from kivy.uix.label import Label
from kivy.uix.scrollview import ScrollView
from kivy.uix.widget import Widget

from components.ActionPicker.actionpicker import ActionPicker
from components.Sheet.sheetkit import (
    CLEAR as _CLEAR, KitButton, KitCircleButton, KitGlyphTile, KitSheet, KitTap,
    KitTokenPill, kicker, label, paint, with_alpha,
)
from screens.BluetoothConnect import btmodel as bm

Builder.load_file("./screens/BluetoothConnect/btwidgets.kv")

BtTap = KitTap


class BtButton(KitButton):
    pass


class BtCircleButton(KitCircleButton):
    pass


class BtTokenPill(KitTokenPill):
    pass


class BtGlyphTile(KitGlyphTile):
    pass


class BtSheet(KitSheet):
    pass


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


class BtBindSheet(BtSheet):
    """'When <token> arrives from <device>, do this.'

    ``catalogue(kind)`` returns the choices for a kind; ``ask(spec, current,
    done)`` opens a keypad for a custom value; ``on_save(event,
    description, device_or_None)``, ``on_test(event)``, ``on_remove()`` and
    ``on_close()`` are assigned after construction.
    """

    def __init__(self, colors, glyph_for, hue_for, row, existing, catalogue, ask=None, **kw):
        super().__init__(**kw)
        self._ask = ask
        self.colors = colors
        self._glyph_for = glyph_for
        self._hue_for = hue_for
        self._row = row
        self._existing = existing
        self._catalogue = catalogue
        self.on_save = self.on_test = self.on_remove = self.on_close = None
        self.sheet_color = colors["sheet"]
        self.line_color = colors["line"]
        self._any_device = bool(existing) and not existing.get("device")
        self._build((existing or {}).get("event"))

    # Layout

    def _build(self, event):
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

        close = BtCircleButton(glyph="\ue5cd", fill_color=with_alpha(c["text"], 0.08),
                               label_color=c["text"], pos_hint={"center_y": 0.5})
        close.tap_callback = self._close
        for w in (when, pill_box, frm, seg, Widget(), close):
            header.add_widget(w)

        body = BoxLayout(orientation="horizontal", size_hint=(None, None))
        self._picker = ActionPicker(c, self._catalogue, select_event=event, ask=self._ask)
        body.add_widget(self._picker)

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
        self._picker.on_pick = lambda _choice: self._refresh_save()
        self._refresh_save()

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

    def _refresh_save(self):
        self._save_btn.opacity = 1 if self._picker.selected() else 0.4

    # Actions

    def _save(self):
        choice = self._picker.selected()
        if choice is None or self.on_save is None:
            return
        self.on_save(choice["event"], choice["description"],
                     None if self._any_device else self._row.get("address"))

    def _test(self):
        choice = self._picker.selected()
        if choice is not None and self.on_test is not None:
            self.on_test(choice["event"])

    def _close(self):
        if self.on_close is not None:
            self.on_close()

    # Knob: focus walks the kinds, then the choices; a second press saves.

    def knob_turn(self, direction):
        self._picker.knob_turn(direction)

    def knob_press(self):
        if self._picker.knob_press():
            self._save()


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
