"""Widgets for the Vestaboard screen: the board drawn tile by tile, and the
Write sheet. Words come from the Kivy-free ``vbmodel``.
"""

from kivy.clock import Clock
from kivy.core.text import Label as CoreLabel
from kivy.graphics import Color, Rectangle, RoundedRectangle
from kivy.metrics import dp, sp
from kivy.properties import BooleanProperty, ListProperty, NumericProperty
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.label import Label
from kivy.uix.scrollview import ScrollView
from kivy.uix.widget import Widget

from components.Sheet.sheetkit import (
    CLEAR, KitButton, KitCircleButton, KitSheet, KitTap, glyph, hex_rgba, hue, label, paint,
    with_alpha,
)
from screens.Vestaboard import vbmodel as m

HOLD_S = 0.6
ON_ACCENT = [0.12, 0.10, 0.09, 1]
BLACK_BOARD = {"frame": "#141210", "tile": "#25221F", "ink": "#F2EFEA", "split": (0, 0, 0, 0.55)}
WHITE_BOARD = {"frame": "#E4DFD7", "tile": "#F8F6F2", "ink": "#1E1C1A", "split": (0, 0, 0, 0.10)}


def device(c, fg=False):
    return hue("devices", c, fg=fg)


# ── The board ───────────────────────────────────────────────────────────────

class BoardView(Widget):
    """A board, drawn to fit its box. ``grid``: rows of character codes."""

    grid = ListProperty([])
    white = BooleanProperty(False)
    aspect = NumericProperty(1.38)     # tile height / width

    _textures = {}

    def __init__(self, **kw):
        super().__init__(**kw)
        self._ev = None
        self.bind(grid=self._later, white=self._later, size=self._later, pos=self._later)

    def _later(self, *_):
        if self._ev is None:
            self._ev = Clock.schedule_once(self._draw, 0)

    @classmethod
    def _char(cls, ch, size, ink):
        key = (ch, size, ink)
        tex = cls._textures.get(key)
        if tex is None:
            lbl = CoreLabel(text=ch, font_name="NunitoExtraBold", font_size=size,
                            color=hex_rgba(ink))
            lbl.refresh()
            tex = lbl.texture
            cls._textures[key] = tex
        return tex

    def board_size(self):
        """(width, height) the board takes in this box."""
        rows, cols = m.size_of(self.grid)
        gap = max(1.0, self.width / 220.0)
        pad = gap * 3.2
        tw = (self.width - 2 * pad - (cols - 1) * gap) / cols
        th = tw * self.aspect
        h = 2 * pad + rows * th + (rows - 1) * gap
        if h > self.height > 0:
            scale = self.height / h
            tw, th, gap, pad = tw * scale, th * scale, gap * scale, pad * scale
        return tw, th, gap, pad

    def _draw(self, *_):
        self._ev = None
        self.canvas.clear()
        if self.width < 10 or self.height < 10:
            return
        grid = self.grid or m.blank()
        rows, cols = m.size_of(grid)
        look = WHITE_BOARD if self.white else BLACK_BOARD
        tw, th, gap, pad = self.board_size()
        bw = 2 * pad + cols * tw + (cols - 1) * gap
        bh = 2 * pad + rows * th + (rows - 1) * gap
        x0 = self.x + (self.width - bw) / 2.0
        y0 = self.y + (self.height - bh) / 2.0
        font = max(6, int(th * 0.62))
        with self.canvas:
            Color(0, 0, 0, 0.30)
            RoundedRectangle(pos=(x0, y0 - dp(3)), size=(bw, bh), radius=[pad * 1.4])
            Color(*hex_rgba(look["frame"]))
            RoundedRectangle(pos=(x0, y0), size=(bw, bh), radius=[pad * 1.4])
            for r, row in enumerate(grid):
                y = y0 + bh - pad - (r + 1) * th - r * gap
                for col, code in enumerate(row):
                    x = x0 + pad + col * (tw + gap)
                    if code in m.TILE_HEX:
                        shown = code
                        if self.white and code in (69, 70):
                            shown = 70 if code == 69 else 69     # the local API swaps them
                        Color(*hex_rgba(m.TILE_HEX[shown]))
                    else:
                        Color(*hex_rgba(look["tile"]))
                    RoundedRectangle(pos=(x, y), size=(tw, th), radius=[max(1.0, tw / 10.0)])
                    ch = m.CODE_CHAR.get(code, "")
                    if code == m.DEGREE:
                        ch = "*"
                    if ch and ch != " ":
                        tex = self._char(ch, font, look["ink"])
                        Color(1, 1, 1, 1)
                        Rectangle(texture=tex, size=tex.size,
                                  pos=(x + (tw - tex.width) / 2.0, y + (th - tex.height) / 2.0))
                    Color(*look["split"])
                    Rectangle(pos=(x, y + th / 2.0 - 0.5), size=(tw, 1))
            Color(1, 1, 1, 1)


# ── Small pieces ────────────────────────────────────────────────────────────

class TapBox(KitTap, BoxLayout):
    pass


class HoldButton(KitButton):
    """A pill that taps, or holds (``hold_callback``) without also tapping."""

    def on_touch_down(self, touch):
        handled = super().on_touch_down(touch)
        if handled and self.pressed and getattr(self, "hold_callback", None) is not None:
            self._held = False
            self._hold_touch = touch
            self._hold_ev = Clock.schedule_once(lambda dt: self._hold(touch), HOLD_S)
        return handled

    def _hold(self, touch):
        self._hold_ev = None
        if self.pressed and getattr(self, "_hold_touch", None) is touch and touch.time_end < 0:
            self._held = True
            self.pressed = False
            self.hold_callback()

    def on_touch_up(self, touch):
        ev = getattr(self, "_hold_ev", None)
        if ev is not None:
            ev.cancel()
            self._hold_ev = None
        if touch.grab_current is self and getattr(self, "_held", False):
            touch.ungrab(self)
            self._held = False
            return True
        return super().on_touch_up(touch)


def pill(c, text, icon, cb, kind="quiet", height=dp(44), hold=None):
    if kind == "accent":
        fill, fg = c["accent"], c["on_accent"]
    elif kind == "device":
        fill, fg = with_alpha(device(c), 0.18), device(c, fg=True)
    else:
        fill, fg = with_alpha(c["text"], 0.10), c["text"]
    cls = HoldButton if hold else KitButton
    b = cls(text=text, glyph=glyph(icon) if icon else "", height=height, fill_color=fill,
            label_color=fg)
    b.tap_callback = cb
    if hold:
        b.hold_callback = hold
    return b


def middle(w):
    w.pos_hint = {"center_y": 0.5}
    return w


def circle(c, icon, size, cb):
    b = KitCircleButton(size_hint=(None, None), size=(size, size), glyph=glyph(icon),
                        fill_color=with_alpha(c["text"], 0.10), label_color=c["text"])
    b.tap_callback = cb
    return middle(b)


class SegOption(KitTap, Label):
    pass


def segmented(c, labels, index, on_pick, height=dp(40), font=13.5):
    seg = BoxLayout(size_hint=(None, None), height=height, spacing=dp(3), padding=dp(3))
    paint(seg, with_alpha(c["text"], 0.07), height / 2.0)
    options = []

    def show(i):
        for j, (opt, bg) in enumerate(options):
            bg.rgba = with_alpha(c["text"], 0.14) if j == i else CLEAR
            opt.color = c["text"] if j == i else c["muted"]

    for i, text in enumerate(labels):
        opt = SegOption(text=text, font_name="NunitoExtraBold", font_size=sp(font), size_hint_x=None,
                        halign="center", valign="middle")
        opt.texture_update()
        opt.width = opt.texture_size[0] + dp(26)
        opt.bind(size=lambda w, s: setattr(w, "text_size", s))
        with opt.canvas.before:
            bg = Color(*CLEAR)
            shape = RoundedRectangle(radius=[(height - dp(6)) / 2.0])
        opt.bind(pos=lambda w, v, r=shape: setattr(r, "pos", w.pos),
                 size=lambda w, v, r=shape: setattr(r, "size", w.size))
        opt.tap_callback = lambda i=i: (show(i), on_pick(i))
        options.append((opt, bg))
        seg.add_widget(opt)
    seg.width = sum(o.width for o, _ in options) + dp(3) * (len(options) + 1)
    show(index)
    return seg, show


class Swatch(KitTap, Widget):
    pass


def swatch_row(c, current, on_pick, size=dp(34)):
    row = BoxLayout(size_hint=(None, None), height=size, spacing=dp(6))
    rings = []

    def show(name):
        for n, ring in rings:
            ring.rgba = c["text"] if n == name else CLEAR

    for name in ("red", "orange", "yellow", "green", "blue", "violet", "white"):
        s = Swatch(size_hint=(None, None), size=(size, size))
        with s.canvas:
            ring = Color(*CLEAR)
            r1 = RoundedRectangle(radius=[dp(10)])
            Color(*hex_rgba(m.TILE_HEX[m.COLOR_CODES[name]]))
            r2 = RoundedRectangle(radius=[dp(8)])

        def follow(w, *_, r1=r1, r2=r2):
            r1.pos, r1.size = w.pos, w.size
            r2.pos, r2.size = (w.x + dp(3), w.y + dp(3)), (w.width - dp(6), w.height - dp(6))
        s.bind(pos=follow, size=follow)
        follow(s)
        s.tap_callback = lambda n=name: (show(n), on_pick(n))
        rings.append((name, ring))
        row.add_widget(s)
    row.width = 7 * size + 6 * dp(6)
    show(current)
    return row, show


def quick_row(c, quick, on_show, on_edit, on_clear, on_new):
    """Quick messages in a row that scrolls sideways, then Clear."""
    row = BoxLayout(size_hint=(None, None), height=dp(46), spacing=dp(8))
    row.bind(minimum_width=row.setter("width"))
    for q in quick:
        row.add_widget(pill(c, q["name"], "push_pin", lambda q=q: on_show(q), height=dp(46),
                            hold=lambda q=q: on_edit(q)))
    if not quick:
        row.add_widget(pill(c, "Save one from Write", "add", on_new, height=dp(46)))
    row.add_widget(pill(c, "Clear", "clear", on_clear, height=dp(46)))
    sv = ScrollView(do_scroll_y=False, size_hint_y=None, height=dp(46), bar_width=0)
    sv.add_widget(row)
    return sv


def empty_card(c, hint, on_settings):
    box = BoxLayout(orientation="vertical", spacing=dp(10), size_hint=(None, None),
                    size=(dp(440), dp(190)), pos_hint={"center_x": 0.5, "center_y": 0.55},
                    padding=(dp(24), dp(20)))
    paint(box, with_alpha(c["card"], 0.95), dp(22))
    box.add_widget(label("Set up your Vestaboard", c, size=20, extra=True, halign="center",
                         size_hint_y=None, height=dp(30)))
    box.add_widget(label(hint + ". Vestaboard emails the token once you ask for local API access.",
                         c, size=14, color="muted", bold=True, halign="center", valign="top"))
    btn = pill(c, "Open Settings", "settings", on_settings, kind="accent")
    btn.pos_hint = {"center_x": 0.5}
    box.add_widget(btn)
    return box


# ── The Write sheet ─────────────────────────────────────────────────────────

def _frame(sheet, c):
    sheet.sheet_color = c["sheet"]
    sheet.line_color = c["line"]
    card = sheet.ids.card
    body = BoxLayout(orientation="vertical", padding=(dp(22), dp(14), dp(22), dp(14)),
                     spacing=dp(10), size_hint=(None, None))
    card.add_widget(body)

    def place(*_):
        body.pos, body.size = card.pos, card.size
    card.bind(pos=place, size=place)
    place()
    return body


class WriteSheet(KitSheet):
    """Write a message, or change a quick message (``quick`` given).
    Callbacks assigned after construction: on_close(), on_send(spec),
    on_save(spec, qid), on_delete(qid)."""

    def __init__(self, c, rows, cols, white, quick=None, **kw):
        super().__init__(**kw)
        from components.Keyboard.keyboard import PiTextInput
        self.c, self.rows, self.cols = c, rows, cols
        self.on_close = self.on_send = self.on_save = self.on_delete = None
        self.quick = quick
        self.spec = dict(quick) if quick else {"text": "", "align": "center", "border": "none",
                                                "color": "violet"}
        self.spec["color"] = self.spec.get("color") or "violet"
        body = _frame(self, c)

        head = BoxLayout(size_hint_y=None, height=dp(40), spacing=dp(12))
        head.add_widget(label("Change quick message" if quick else "Write to the board", c, size=19,
                              extra=True))
        self.count = label("", c, size=13, color="muted", bold=True, halign="right",
                           size_hint_x=None, width=dp(170))
        head.add_widget(self.count)
        head.add_widget(circle(c, "close", dp(40), lambda: self.on_close and self.on_close()))
        body.add_widget(head)

        self.preview = BoardView(size_hint_y=None, height=dp(118), white=white)
        body.add_widget(self.preview)

        ti = PiTextInput(text=self.spec["text"], multiline=False, size_hint_y=None, height=dp(44),
                         font_size=sp(18), font_name="NunitoExtraBold",
                         hint_text="Words wrap by themselves. | starts a new line")
        ti.background_normal = ""
        ti.background_active = ""
        ti.background_color = with_alpha(c["text"], 0.08)
        ti.padding = [dp(12), dp(11), dp(12), 0]
        ti.bind(text=lambda w, t: self._set("text", t))
        ti.kb_label = "Message"
        if not quick:
            ti.kb_action = "Send"
            ti.bind(on_text_validate=lambda *_: self._send())
        self.input = ti
        body.add_widget(ti)

        opts = BoxLayout(size_hint_y=None, height=dp(40), spacing=dp(12))
        seg, _ = segmented(c, ["Centre", "Left"], m.ALIGNS.index(self.spec["align"]),
                           lambda i: self._set("align", m.ALIGNS[i]))
        opts.add_widget(seg)
        seg, _ = segmented(c, ["No border", "Edge", "Rainbow"], m.BORDERS.index(self.spec["border"]),
                           lambda i: self._set("border", m.BORDERS[i]))
        opts.add_widget(seg)
        self.swatches, _ = swatch_row(c, self.spec["color"], lambda n: self._set("color", n))
        opts.add_widget(middle(self.swatches))
        opts.add_widget(Widget())
        body.add_widget(opts)
        body.add_widget(Widget())

        foot = BoxLayout(size_hint_y=None, height=dp(46), spacing=dp(10))
        self.note = label("", c, size=12.5, color="muted", bold=True)
        foot.add_widget(self.note)
        if quick:
            foot.add_widget(pill(c, "Delete", "delete", lambda: self.on_delete and
                                 self.on_delete(quick["id"])))
            foot.add_widget(pill(c, "Save", "check", self._save))
        else:
            foot.add_widget(pill(c, "Save as quick message", "push_pin", self._save))
        foot.add_widget(pill(c, "Send", "send", self._send, kind="accent"))
        body.add_widget(foot)
        self._refresh()

    def _set(self, key, value):
        self.spec[key] = value
        self._refresh()

    def _refresh(self):
        s = self.spec
        self.swatches.opacity = 1 if s["border"] == "edge" else 0.35
        grid, info = m.layout(s["text"], self.rows, self.cols, s["align"], s["border"], s["color"])
        self.preview.grid = grid
        self.count.text = "%d of %d tiles" % (info["used"], info["total"])
        self.count.color = self.c["text"] if info["fits"] else self.c["warn"]
        if not s["text"].strip():
            self.note.text = "{red} makes a red tile. Colours: red orange yellow green blue violet"
        elif not info["fits"]:
            self.note.text = "Too long: the end won't fit on the board"
        else:
            self.note.text = ""

    def _ready(self):
        spec = m.clean_spec(self.spec)
        if spec is None:
            self.note.text = "Type something first"
        return spec

    def _send(self):
        spec = self._ready()
        if spec and self.on_send:
            self.on_send(spec)

    def _save(self):
        spec = self._ready()
        if spec and self.on_save:
            self.on_save(spec, self.quick["id"] if self.quick else None)
