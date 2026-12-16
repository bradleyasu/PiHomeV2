"""The LIFX screen's widgets: rail rows, light tiles, the brightness pill,
scene chips and cards, and the sheets (a light or room's colour and white,
saving a scene, a scene's options). They draw what lifxview gives them and
call back; none of them talks to the service."""

from kivy.clock import Clock
from kivy.graphics import Color, Ellipse, RoundedRectangle
from kivy.metrics import dp, sp
from kivy.properties import BooleanProperty
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.gridlayout import GridLayout
from kivy.uix.label import Label
from kivy.uix.widget import Widget

from components.ColorWheel.colorwheel import ColorWheel
from components.KelvinSlider.kelvinslider import KelvinSlider
from components.Sheet.sheetkit import (
    KitButton, KitCircleButton, KitSheet, KitTap, glyph, label, paint, with_alpha,
)
from components.Switch.switch import PiHomeSwitch
from screens.LIFX import lifxview as v
from screens.LIFX.protocol import kelvin_to_rgb

CLEAR = [0, 0, 0, 0]
INK = [0.12, 0.11, 0.10, 1]
HOLD_S = 0.6


def _rgb(k):
    r, g, b = kelvin_to_rgb(k)
    return [r / 255.0, g / 255.0, b / 255.0, 1]


def _text(text, c, size, color="text", extra=True, **kw):
    """A label that hugs its text (no text_size), for short single lines."""
    lbl = Label(text=text, color=c[color] if isinstance(color, str) else color,
                font_name="NunitoExtraBold" if extra else "Nunito", bold=not extra,
                font_size=sp(size), size_hint=(None, None), **kw)
    lbl.bind(texture_size=lambda w, ts: setattr(w, "size", ts))
    lbl.texture_update()
    lbl.size = lbl.texture_size
    return lbl


def _line(text, c, size, color="text", extra=True, **kw):
    """A one-line label that fills its width and shortens with '...'."""
    lbl = label(text, c, size=size, color=color, extra=extra, bold=not extra, shorten=True,
                shorten_from="right", **kw)
    return lbl


def pill(c, text, icon, cb, kind="quiet", height=dp(44)):
    if kind == "accent":
        fill, fg = c["accent"], c["on_accent"]
    elif kind == "danger":
        fill, fg = with_alpha(c["danger"], 0.16), c["danger"]
    else:
        fill, fg = with_alpha(c["text"], 0.10), c["text"]
    b = KitButton(text=text, glyph=glyph(icon) if icon else "", height=height, fill_color=fill,
                  label_color=fg)
    b.tap_callback = cb
    return b


def circle(c, icon, size, cb):
    b = KitCircleButton(size_hint=(None, None), size=(size, size), glyph=glyph(icon),
                        fill_color=with_alpha(c["text"], 0.10), label_color=c["text"])
    b.tap_callback = cb
    b.pos_hint = {"center_y": 0.5}
    return b


class SegOption(KitTap, Label):
    pass


def segmented(c, labels, index, on_pick, height=dp(40), font=14):
    """A pill of options; the chosen one filled in the text colour."""
    seg = BoxLayout(size_hint=(None, None), height=height, spacing=dp(3), padding=dp(3))
    paint(seg, with_alpha(c["text"], 0.08), height / 2.0)
    options = []

    def show(i):
        for j, (opt, bg) in enumerate(options):
            bg.rgba = c["text"] if j == i else CLEAR
            opt.color = c["sheet"] if j == i else c["muted"]

    for i, text in enumerate(labels):
        opt = SegOption(text=text, font_name="NunitoExtraBold", font_size=sp(font), size_hint_x=None,
                        halign="center", valign="middle")
        opt.texture_update()
        opt.width = max(dp(70), opt.texture_size[0] + dp(30))
        opt.bind(size=lambda w, s: setattr(w, "text_size", s))
        with opt.canvas.before:
            bg = Color(*CLEAR)
            shape = RoundedRectangle(radius=[(height - dp(6)) / 2.0])
        opt.bind(pos=lambda w, val, r=shape: setattr(r, "pos", w.pos),
                 size=lambda w, val, r=shape: setattr(r, "size", w.size))
        shape.pos, shape.size = opt.pos, opt.size
        opt.tap_callback = lambda i=i: (show(i), on_pick(i))
        options.append((opt, bg))
        seg.add_widget(opt)
    seg.width = sum(o.width for o, _ in options) + dp(3) * (len(options) + 1)
    show(index)
    return seg, show


# ── Glow: a light's colour as a lit disc ────────────────────────────────────

class Glow(Widget):
    """A disc in the light's colour with a soft halo, or a dim one when off."""

    def __init__(self, c, size=dp(40), **kw):
        super().__init__(size_hint=(None, None), size=(size, size), **kw)
        self.c = c
        with self.canvas:
            self._halo = []
            for _ in range(3):
                col = Color(0, 0, 0, 0)
                self._halo.append((col, Ellipse()))
            self._disc_color = Color(1, 1, 1, 1)
            self._disc = Ellipse()
        self._glyph = Label(text=glyph("lightbulb"), font_name="MaterialIcons",
                            font_size=size * 0.5, size_hint=(None, None), size=(size, size))
        self.add_widget(self._glyph)
        self.bind(pos=self._draw, size=self._draw)
        self.set(c["muted"], False)

    def set(self, rgb, on):
        self._rgb, self._on = list(rgb), on
        self._draw()

    def _draw(self, *_):
        x, y, s = self.x, self.y, self.width
        rgb = self._rgb
        for i, (col, ell) in enumerate(self._halo):
            grow = dp(4) + i * dp(4)
            col.rgba = with_alpha(rgb, 0.16 - i * 0.045) if self._on else CLEAR
            ell.pos, ell.size = (x - grow, y - grow), (s + 2 * grow, s + 2 * grow)
        self._disc_color.rgba = rgb if self._on else with_alpha(self.c["text"], 0.07)
        self._disc.pos, self._disc.size = self.pos, self.size
        self._glyph.pos = self.pos
        self._glyph.color = [0.12, 0.11, 0.10, 0.7] if self._on else with_alpha(self.c["muted"], 0.6)


# ── Rail ────────────────────────────────────────────────────────────────────

class RailItem(KitTap, Widget):
    """A room in the left column: name, how many are on, a dot when lit."""

    def __init__(self, c, **kw):
        super().__init__(size_hint_y=None, height=dp(58), **kw)
        self.c = c
        with self.canvas.before:
            self._fill = Color(*c["card"])
            self._bg = RoundedRectangle(radius=[dp(16)])
            self._dot_color = Color(*CLEAR)
            self._dot = Ellipse(size=(dp(8), dp(8)))
        self.name = _line("", c, 15)
        self.sub = _line("", c, 12, color="muted", extra=False)
        self.add_widget(self.name)
        self.add_widget(self.sub)
        self.bind(pos=self._layout, size=self._layout)

    def update(self, item, selected):
        c = self.c
        self.name.text, self.sub.text = item["name"], item["sub"]
        self._fill.rgba = c["text"] if selected else c["card"]
        self.name.color = c["sheet"] if selected else c["text"]
        self.sub.color = with_alpha(c["sheet"], 0.7) if selected else c["muted"]
        self._dot_color.rgba = c["accent"] if item["on"] else with_alpha(c["text"], 0.18)

    def _layout(self, *_):
        self._bg.pos, self._bg.size = self.pos, self.size
        self._dot.pos = ((self.x + self.width) - dp(14) - dp(8), (self.y + self.height / 2.0) - dp(4))
        w = self.width - dp(14) - dp(36)
        self.name.size = (w, dp(20))
        self.sub.size = (w, dp(17))
        self.name.pos = (self.x + dp(14), (self.y + self.height / 2.0))
        self.sub.pos = (self.x + dp(14), (self.y + self.height / 2.0) - dp(18))


# ── Light tile ──────────────────────────────────────────────────────────────

class LightTile(KitTap, Widget):
    """A light: tap to switch it, the sliders button for colour and white."""

    def __init__(self, c, on_tune, **kw):
        super().__init__(size_hint_y=None, height=dp(120), **kw)
        self.c = c
        with self.canvas.before:
            Color(*c["card"])
            self._bg = RoundedRectangle(radius=[dp(18)])
            self._press = Color(*CLEAR)
            self._press_bg = RoundedRectangle(radius=[dp(18)])
        self.glow = Glow(c)
        self.tune = KitCircleButton(size_hint=(None, None), size=(dp(36), dp(36)),
                                    glyph=glyph("tune"), fill_color=with_alpha(c["text"], 0.08),
                                    label_color=c["text"])
        self.tune.tap_callback = on_tune
        self.name = _line("", c, 16)
        self.sub = _line("", c, 13, color="muted", extra=False)
        for w in (self.glow, self.tune, self.name, self.sub):
            self.add_widget(w)
        self.bind(pos=self._layout, size=self._layout, pressed=self._show_press)

    def update(self, t):
        c = self.c
        self.glow.set(t["rgb"], t["on"])
        self.name.text = t["name"]
        self.sub.text = t["sub"]
        self.sub.color = c["warn"] if t["warn"] else c["muted"]
        self.opacity = 0.6 if t["warn"] else 1
        self.tune.opacity = 0 if t["warn"] else 1
        self.tune.disabled = t["warn"]
        self._layout()

    def _show_press(self, *_):
        self._press.rgba = with_alpha(self.c["text"], 0.06) if self.pressed else CLEAR

    def _layout(self, *_):
        self._bg.pos = self._press_bg.pos = self.pos
        self._bg.size = self._press_bg.size = self.size
        x, top = self.x + dp(14), (self.y + self.height) - dp(14)
        self.glow.pos = (x, top - self.glow.height)
        self.tune.pos = ((self.x + self.width) - dp(12) - self.tune.width, top - self.tune.height + dp(2))
        w = self.width - dp(28)
        self.sub.size = (w, dp(18))
        self.sub.pos = (x, self.y + dp(12))
        self.name.size = (w, dp(22))
        self.name.pos = (x, (self.sub.y + self.sub.height))


# ── Brightness pill ─────────────────────────────────────────────────────────

class BrightnessPill(Widget):
    """A wide pill filled to the level. Drag along it; calls on_change(level)
    while dragging and on_done(level) when let go."""

    dragging = BooleanProperty(False)

    def __init__(self, c, height=dp(56), **kw):
        super().__init__(size_hint_y=None, height=height, **kw)
        self.c = c
        self.level = 50.0
        self.on_change = self.on_done = None
        with self.canvas:
            Color(*with_alpha(c["text"], 0.08))
            self._track = RoundedRectangle()
            self._fill_color = Color(*c["accent"])
            self._fill = RoundedRectangle()
            Color(*with_alpha(c["on_accent"], 0.45))
            self._thumb = RoundedRectangle(radius=[dp(3)])
        self._sun = Label(text=glyph("light_mode"), font_name="MaterialIcons", font_size=sp(22),
                          color=c["on_accent"], size_hint=(None, None), size=(height, height))
        self._pct = _text("50%", c, 17)
        self.add_widget(self._sun)
        self.add_widget(self._pct)
        self.bind(pos=self._draw, size=self._draw)

    def set_level(self, level, off=False):
        if self.dragging:
            return
        self.level = max(0.0, min(100.0, level))
        self._off = off
        self._draw()

    def _draw(self, *_):
        h = self.height
        r = [h / 2.0]
        self._track.pos, self._track.size, self._track.radius = self.pos, self.size, r
        fill = max(h, self.width * self.level / 100.0)
        off = getattr(self, "_off", False)
        self._fill_color.rgba = with_alpha(self.c["text"], 0.16) if off else self.c["accent"]
        self._fill.pos, self._fill.size, self._fill.radius = self.pos, (fill, h), r
        self._thumb.size = (dp(6), h - dp(24))
        self._thumb.pos = (self.x + fill - dp(18), self.y + dp(12))
        self._sun.pos = (self.x + dp(2), self.y)
        self._sun.color = self.c["text"] if off else self.c["on_accent"]
        self._pct.text = "Off" if off else "%d%%" % round(self.level)
        self._pct.texture_update()
        self._pct.size = self._pct.texture_size
        self._pct.pos = ((self.x + self.width) - dp(20) - self._pct.width, (self.y + self.height / 2.0) - self._pct.height / 2.0)

    def _from(self, touch):
        level = (touch.x - self.x) / float(max(1, self.width)) * 100.0
        self.level = max(1.0, min(100.0, level))
        self._off = False
        self._draw()

    def on_touch_down(self, touch):
        if not self.collide_point(*touch.pos):
            return False
        touch.grab(self)
        touch.ud["ph_control_touch"] = True     # not a page swipe
        self.dragging = True
        self._from(touch)
        if self.on_change:
            self.on_change(self.level)
        return True

    def on_touch_move(self, touch):
        if touch.grab_current is not self:
            return False
        self._from(touch)
        if self.on_change:
            self.on_change(self.level)
        return True

    def on_touch_up(self, touch):
        if touch.grab_current is not self:
            return False
        touch.ungrab(self)
        self.dragging = False
        if self.on_done:
            self.on_done(self.level)
        return True


# ── Scenes ──────────────────────────────────────────────────────────────────

class Dots(Widget):
    """Overlapping colour dots, a scene's lights."""

    def __init__(self, c, colors, size=dp(14), overlap=dp(4), ring=None, **kw):
        n = max(1, len(colors))
        super().__init__(size_hint=(None, None), size=(n * size - (n - 1) * overlap, size), **kw)
        self.c, self.colors, self.d, self.overlap = c, colors, size, overlap
        self.ring = ring or c["card"]
        self.bind(pos=self._draw)
        self._draw()

    def _draw(self, *_):
        self.canvas.clear()
        with self.canvas:
            for i, col in enumerate(self.colors or [with_alpha(self.c["text"], 0.2)]):
                x = self.x + i * (self.d - self.overlap)
                Color(*self.ring)
                Ellipse(pos=(x - dp(2), self.y - dp(2)), size=(self.d + dp(4), self.d + dp(4)))
                Color(*col)
                Ellipse(pos=(x, self.y), size=(self.d, self.d))


class SceneChip(KitTap, BoxLayout):
    def __init__(self, c, card, **kw):
        super().__init__(size_hint=(None, None), height=dp(44), padding=(dp(18), 0, dp(16), 0),
                         spacing=dp(10), **kw)
        paint(self, c["card"], dp(22))
        dots = Dots(c, card["colors"])
        dots.pos_hint = {"center_y": 0.5}
        self.add_widget(dots)
        name = _text(card["name"], c, 14)
        name.pos_hint = {"center_y": 0.5}
        self.add_widget(name)
        self.width = dp(34) + dots.width + name.width + dp(10)


class SceneCard(KitTap, Widget):
    """A scene: its colours, name and where; tap sets it, hold for options."""

    def __init__(self, c, card, **kw):
        super().__init__(size_hint_y=None, height=dp(124), **kw)
        self.c = c
        self.hold_callback = None
        self._hold_ev = None
        with self.canvas.before:
            Color(*c["card"])
            self._bg = RoundedRectangle(radius=[dp(18)])
            self._press = Color(*CLEAR)
            self._press_bg = RoundedRectangle(radius=[dp(18)])
        self.dots = Dots(c, card["colors"], size=dp(30), overlap=dp(8))
        self.name = _line(card["name"], c, 17)
        self.sub = _line(card["sub"], c, 13, color="muted", extra=False)
        self.badge = None
        for w in (self.dots, self.name, self.sub):
            self.add_widget(w)
        if card["live"]:
            self.badge = KitButton(text="On now", height=dp(26), font_size=sp(12),
                                   fill_color=with_alpha(c["good"], 0.16), label_color=c["good"])
            self.add_widget(self.badge)
        self.bind(pos=self._layout, size=self._layout, pressed=self._show_press)

    def _show_press(self, *_):
        self._press.rgba = with_alpha(self.c["text"], 0.06) if self.pressed else CLEAR

    def _layout(self, *_):
        self._bg.pos = self._press_bg.pos = self.pos
        self._bg.size = self._press_bg.size = self.size
        x, top = self.x + dp(16), (self.y + self.height) - dp(16)
        self.dots.pos = (x + dp(2), top - self.dots.height)
        if self.badge is not None:
            self.badge.pos = ((self.x + self.width) - dp(14) - self.badge.width, top - self.badge.height - dp(2))
        w = self.width - dp(32)
        self.sub.size, self.name.size = (w, dp(18)), (w, dp(24))
        self.sub.pos = (x, self.y + dp(14))
        self.name.pos = (x, (self.sub.y + self.sub.height))

    # Hold for options: a tap still sets the scene.
    def on_touch_down(self, touch):
        hit = self.collide_point(*touch.pos)
        result = super().on_touch_down(touch)
        if hit and result and self.hold_callback is not None:
            self._held = False
            self._hold_ev = Clock.schedule_once(lambda dt: self._fire_hold(), HOLD_S)
        return result

    def _fire_hold(self):
        self._held = True
        self.pressed = False
        if self.hold_callback:
            self.hold_callback()

    def on_touch_move(self, touch):
        if touch.grab_current is self and self._hold_ev is not None:
            ox, oy = touch.opos
            if abs(touch.x - ox) > dp(12) or abs(touch.y - oy) > dp(12):
                self._hold_ev.cancel()
                self._hold_ev = None
                self.pressed = False     # a scroll, not a tap
        return super().on_touch_move(touch)

    def on_touch_up(self, touch):
        if touch.grab_current is self:
            if self._hold_ev is not None:
                self._hold_ev.cancel()
                self._hold_ev = None
            if getattr(self, "_held", False):
                touch.ungrab(self)
                self._held = False
                return True
        return super().on_touch_up(touch)


class SaveCard(KitTap, Widget):
    def __init__(self, c, **kw):
        super().__init__(size_hint_y=None, height=dp(124), **kw)
        paint(self, with_alpha(c["accent"], 0.12), dp(18))
        self.tile = Widget(size_hint=(None, None), size=(dp(34), dp(34)))
        paint(self.tile, with_alpha(c["accent"], 0.25), dp(11))
        self.icon = Label(text=glyph("add"), font_name="MaterialIcons", font_size=sp(20),
                          color=c["accent"], size_hint=(None, None), size=(dp(34), dp(34)))
        self.name = _line("Save as a scene", c, 17)
        self.sub = _line("The lights as they are now", c, 13, color="muted", extra=False)
        for w in (self.tile, self.icon, self.name, self.sub):
            self.add_widget(w)
        self.bind(pos=self._layout, size=self._layout)

    def _layout(self, *_):
        x, top = self.x + dp(16), (self.y + self.height) - dp(16)
        self.tile.pos = self.icon.pos = (x, top - dp(34))
        w = self.width - dp(32)
        self.sub.size, self.name.size = (w, dp(18)), (w, dp(24))
        self.sub.pos = (x, self.y + dp(14))
        self.name.pos = (x, (self.sub.y + self.sub.height))


# ── Sheets ──────────────────────────────────────────────────────────────────

def _frame(sheet, c, padding=(dp(22), dp(16), dp(22), dp(16)), spacing=dp(16)):
    sheet.sheet_color = c["sheet"]
    sheet.line_color = c["line"]
    card = sheet.ids.card
    body = BoxLayout(orientation="vertical", padding=padding, spacing=spacing,
                     size_hint=(None, None))
    card.add_widget(body)

    def place(*_):
        body.pos, body.size = card.pos, card.size
    card.bind(pos=place, size=place)
    place()
    return body


class LightSheet(KitSheet):
    """Colour and white for one light or a room. Callbacks, assigned after
    construction: on_close(), on_power(on), on_color(hue, sat),
    on_kelvin(kelvin), on_brightness(level, final)."""

    def __init__(self, c, target, **kw):
        super().__init__(**kw)
        self.c = c
        self.target = target
        self.on_close = self.on_power = self.on_color = self.on_kelvin = None
        self.on_brightness = None
        self._programmatic = False
        body = _frame(self, c, spacing=dp(18))

        head = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(12))
        self.glow = Glow(c, dp(44))
        head.add_widget(self.glow)
        names = BoxLayout(orientation="vertical")
        self.title = _line(target["title"], c, 20)
        self.sub = _line(target["sub"], c, 13, color="muted", extra=False)
        names.add_widget(self.title)
        names.add_widget(self.sub)
        head.add_widget(names)
        self.switch = PiHomeSwitch(size=(dp(58), dp(32)))
        self.switch.pos_hint = {"center_y": 0.5}
        self.switch.on_change = lambda value: self.on_power and self.on_power(bool(value))
        head.add_widget(self.switch)
        head.add_widget(circle(c, "close", dp(44), lambda: self.on_close and self.on_close()))
        body.add_widget(head)

        row = BoxLayout(spacing=dp(24))
        self.left = Widget(size_hint=(None, 1), width=dp(262))
        row.add_widget(self.left)
        right = BoxLayout(orientation="vertical", spacing=dp(14))
        self.mode = target["mode"]
        if target["supports_color"]:
            seg, self._show_seg = segmented(c, ["Colour", "White"], 0 if self.mode == "color" else 1,
                                            self._pick_mode)
            right.add_widget(seg)
        else:
            right.add_widget(_line("This light only does white", c, 14, color="muted",
                                   size_hint_y=None, height=dp(40)))
        self.choices = BoxLayout(orientation="vertical", spacing=dp(14))
        right.add_widget(self.choices)
        self.pill = BrightnessPill(c, height=dp(54))
        self.pill.on_change = lambda level: self.on_brightness and self.on_brightness(level, False)
        self.pill.on_done = lambda level: self.on_brightness and self.on_brightness(level, True)
        right.add_widget(self.pill)
        row.add_widget(right)
        body.add_widget(row)

        self.wheel = ColorWheel(size_hint=(None, None), size=(dp(262), dp(262)))
        self.wheel.bind(on_color_pick=self._wheel_pick)
        self.preview = Widget(size_hint=(None, None), size=(dp(262), dp(262)))
        with self.preview.canvas:
            self._pv = [(Color(0, 0, 0, 0), Ellipse()) for _ in range(4)]
        self.pv_k = _text("", c, 40, color=INK)
        self.pv_name = _text("", c, 15, color=[0.32, 0.26, 0.2, 1])
        self.preview.add_widget(self.pv_k)
        self.preview.add_widget(self.pv_name)
        self.left.bind(pos=self._place_left, size=self._place_left)
        self._build_choices()
        self.update(target)

    # ── layout ──

    def _place_left(self, *_):
        for w in (self.wheel, self.preview):
            w.pos = (self.left.x, (self.left.y + self.left.height) - w.height)
        self._draw_preview()

    def _draw_preview(self):
        p = self.preview
        rgb = _rgb(self.target["kelvin"])
        for i, (col, ell) in enumerate(self._pv):
            inset = i * dp(26)
            col.rgba = with_alpha(rgb, [0.18, 0.35, 0.65, 1.0][i])
            ell.pos = (p.x + inset, p.y + inset)
            ell.size = (p.width - 2 * inset, p.height - 2 * inset)
        self.pv_k.text = "%dK" % self.target["kelvin"]
        self.pv_name.text = v.kelvin_name(self.target["kelvin"])
        for lbl in (self.pv_k, self.pv_name):
            lbl.texture_update()
            lbl.size = lbl.texture_size
        self.pv_k.pos = ((p.x + p.width / 2.0) - self.pv_k.width / 2.0, (p.y + p.height / 2.0) - dp(6))
        self.pv_name.pos = ((p.x + p.width / 2.0) - self.pv_name.width / 2.0, self.pv_k.y - self.pv_name.height)

    def _pick_mode(self, i):
        self.mode = "color" if i == 0 else "white"
        self._build_choices()

    def _build_choices(self):
        c = self.c
        self.choices.clear_widgets()
        self.left.clear_widgets()
        self._swatches, self._presets = [], []
        if self.mode == "color":
            self.left.add_widget(self.wheel)
            grid = GridLayout(cols=6, spacing=dp(10), size_hint_y=None, height=dp(52 * 2 + 10))
            for hue, sat in v.SWATCHES:
                sw = _Swatch(c, v.state_rgb({"hue": hue, "saturation": sat}))
                sw.tap_callback = lambda h=hue, s=sat: self._color(h, s)
                sw.hs = (hue, sat)
                grid.add_widget(sw)
                self._swatches.append(sw)
            self.choices.add_widget(grid)
        else:
            self.left.add_widget(self.preview)
            low, high = self.target["kelvin_range"]
            self.slider = KelvinSlider(size_hint_y=None, height=dp(44), min_kelvin=low,
                                       max_kelvin=high, track_height=dp(40))
            self.slider.bind(on_kelvin_pick=lambda w, k: self._kelvin(k))
            self.choices.add_widget(self.slider)
            grid = GridLayout(cols=3, spacing=dp(10), size_hint_y=None, height=dp(60 * 2 + 10))
            for name, k in v.KELVIN_PRESETS:
                tile = _Preset(c, name, k)
                tile.tap_callback = lambda k=k: self._kelvin(k)
                grid.add_widget(tile)
                self._presets.append(tile)
            self.choices.add_widget(grid)
        self.choices.add_widget(Widget())
        self._place_left()
        self._mark()

    # ── values ──

    def update(self, target):
        """New values from a snapshot (skipped mid-drag by the pill itself)."""
        self.target = target
        self.sub.text = target["sub"]
        self.glow.set(target["rgb"], target["any_on"])
        self.switch.set_state(target["any_on"], animate=False)
        self.pill.set_level(target["brightness"], off=not target["any_on"])
        self._programmatic = True
        try:
            self.wheel.hue = target["hue"]
            self.wheel.saturation = target["saturation"]
            self.wheel.brightness = 100
            if self.mode == "white" and hasattr(self, "slider"):
                self.slider.kelvin = target["kelvin"]
        finally:
            self._programmatic = False
        self._draw_preview()
        self._mark()

    def _mark(self):
        t = self.target
        white = t["saturation"] < v.WHITE_SATURATION
        for sw in self._swatches:
            hue, sat = sw.hs
            d = abs(hue - t["hue"]) % 360
            sw.set_selected(not white and min(d, 360 - d) < 4 and abs(sat - t["saturation"]) < 4)
        for tile in self._presets:
            tile.set_selected(white and abs(tile.kelvin - t["kelvin"]) < 60)

    def _wheel_pick(self, _w, hue, sat):
        if not self._programmatic:
            self._color(hue, sat)

    def _color(self, hue, sat):
        self.target = dict(self.target, hue=hue, saturation=sat)
        self._mark()
        if self.on_color:
            self.on_color(hue, sat)

    def _kelvin(self, k):
        self.target = dict(self.target, kelvin=int(k), saturation=0.0)
        self._draw_preview()
        self._mark()
        if self.on_kelvin:
            self.on_kelvin(int(k))


class _Swatch(KitTap, Widget):
    def __init__(self, c, rgb, **kw):
        super().__init__(size_hint_y=None, height=dp(52), **kw)
        with self.canvas:
            self._ring = Color(*CLEAR)
            self._ring_r = RoundedRectangle(radius=[dp(16)])
            Color(*c["sheet"])
            self._gap = RoundedRectangle(radius=[dp(15)])
            Color(*rgb)
            self._fill = RoundedRectangle(radius=[dp(14)])
        self._text = c["text"]
        self.bind(pos=self._draw, size=self._draw)

    def set_selected(self, on):
        self._ring.rgba = self._text if on else CLEAR

    def _draw(self, *_):
        self._ring_r.pos, self._ring_r.size = (self.x - dp(4), self.y - dp(4)), (self.width + dp(8), self.height + dp(8))
        self._gap.pos, self._gap.size = (self.x - dp(2), self.y - dp(2)), (self.width + dp(4), self.height + dp(4))
        self._fill.pos, self._fill.size = self.pos, self.size


class _Preset(KitTap, Widget):
    def __init__(self, c, name, kelvin, **kw):
        super().__init__(size_hint_y=None, height=dp(60), **kw)
        self.c, self.kelvin = c, kelvin
        with self.canvas.before:
            self._fill = Color(*c["card"])
            self._bg = RoundedRectangle(radius=[dp(14)])
            Color(*_rgb(kelvin))
            self._dot = Ellipse(size=(dp(22), dp(22)))
        self.name = _text(name, c, 14)
        self.k = _text("%dK" % kelvin, c, 12, color="muted", extra=False)
        self.add_widget(self.name)
        self.add_widget(self.k)
        self.bind(pos=self._layout, size=self._layout)

    def set_selected(self, on):
        c = self.c
        self._fill.rgba = c["text"] if on else c["card"]
        self.name.color = c["sheet"] if on else c["text"]
        self.k.color = with_alpha(c["sheet"], 0.7) if on else c["muted"]

    def _layout(self, *_):
        self._bg.pos, self._bg.size = self.pos, self.size
        self._dot.pos = (self.x + dp(12), (self.y + self.height / 2.0) - dp(11))
        self.name.pos = (self.x + dp(44), (self.y + self.height / 2.0))
        self.k.pos = (self.x + dp(44), (self.y + self.height / 2.0) - self.k.height)


class SaveSheet(KitSheet):
    """Name a new scene. on_save(name), on_close()."""

    def __init__(self, c, what, name, **kw):
        super().__init__(**kw)
        from components.Keyboard.keyboard import PiTextInput
        self.on_save = self.on_close = None
        body = _frame(self, c, spacing=dp(14))
        head = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(12))
        names = BoxLayout(orientation="vertical")
        names.add_widget(_line("Save as a scene", c, 20))
        names.add_widget(_line(what, c, 13, color="muted", extra=False))
        head.add_widget(names)
        head.add_widget(circle(c, "close", dp(44), lambda: self.on_close and self.on_close()))
        body.add_widget(head)
        ti = PiTextInput(text=name, multiline=False, size_hint_y=None, height=dp(50),
                         font_size=sp(18), font_name="NunitoExtraBold", kb_label="Scene",
                         kb_action="Save", write_tab=False)
        ti.background_normal = ""
        ti.background_active = ""
        ti.background_color = with_alpha(c["text"], 0.08)
        ti.padding = [dp(16), dp(14), dp(16), 0]
        ti.bind(on_text_validate=lambda *_: self._save())
        self.input = ti
        body.add_widget(ti)
        buttons = BoxLayout(size_hint_y=None, height=dp(48), spacing=dp(10))
        buttons.add_widget(Widget())
        buttons.add_widget(pill(c, "Cancel", None, lambda: self.on_close and self.on_close(),
                                height=dp(48)))
        buttons.add_widget(pill(c, "Save", "check", self._save, kind="accent", height=dp(48)))
        body.add_widget(buttons)
        body.add_widget(Widget())
        Clock.schedule_once(lambda dt: setattr(ti, "focus", True), 0.25)

    def _save(self):
        if self.on_save:
            self.on_save((self.input.text or "").strip())


def _short(sheet, height):
    """A sheet only as tall as its content, along the bottom edge."""
    card = sheet.ids.card

    def fit(*_):
        card.height = min(height, sheet.height - dp(22))
        card.y = sheet.y
    sheet.bind(pos=fit, size=fit)
    fit()


class SceneMenu(KitSheet):
    """A scene's options. on_set(), on_update(), on_delete(), on_close()."""

    def __init__(self, c, card, **kw):
        super().__init__(**kw)
        _short(self, dp(184) if card["local"] else dp(214))
        self.on_set = self.on_update = self.on_delete = self.on_close = None
        body = _frame(self, c, spacing=dp(14))
        head = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(14))
        dots = Dots(c, card["colors"], size=dp(30), overlap=dp(8), ring=c["sheet"])
        dots.pos_hint = {"center_y": 0.5}
        head.add_widget(dots)
        names = BoxLayout(orientation="vertical")
        names.add_widget(_line(card["name"], c, 20))
        names.add_widget(_line(card["sub"], c, 13, color="muted", extra=False))
        head.add_widget(names)
        head.add_widget(circle(c, "close", dp(44), lambda: self.on_close and self.on_close()))
        body.add_widget(head)
        buttons = BoxLayout(size_hint_y=None, height=dp(48), spacing=dp(10))
        buttons.add_widget(pill(c, "Set it", "play_arrow", lambda: self.on_set and self.on_set(),
                                kind="accent", height=dp(48)))
        if card["local"]:
            buttons.add_widget(pill(c, "Update to now", "save",
                                    lambda: self.on_update and self.on_update(), height=dp(48)))
            buttons.add_widget(Widget())
            buttons.add_widget(pill(c, "Delete", "delete_outline",
                                    lambda: self.on_delete and self.on_delete(), kind="danger",
                                    height=dp(48)))
        else:
            buttons.add_widget(Widget())
        body.add_widget(buttons)
        if not card["local"]:
            body.add_widget(_line("This scene comes from the LIFX app. Change or delete it there.",
                                  c, 14, color="muted", extra=False, size_hint_y=None,
                                  height=dp(24)))
        body.add_widget(Widget())
