"""The Nanoleaf screen's widgets: the wall of panels, the brightness pill,
swatches, white tiles, effect rows, and the sheets (the colour wheel, adding
and pairing a controller). They draw what nlview gives them and call back;
none of them talks to a controller."""

from kivy.clock import Clock
from kivy.graphics import Color, Ellipse, Line, Mesh, Rectangle, RoundedRectangle
from kivy.metrics import dp, sp
from kivy.properties import BooleanProperty
from kivy.uix.anchorlayout import AnchorLayout
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.gridlayout import GridLayout
from kivy.uix.label import Label
from kivy.uix.scrollview import ScrollView
from kivy.uix.widget import Widget

from components.ColorWheel.colorwheel import ColorWheel
from components.Sheet.sheetkit import (
    KitButton, KitCircleButton, KitSheet, KitTap, glyph, label, paint, with_alpha,
)
from screens.Nanoleaf import nlview as v
from screens.Nanoleaf.panel_canvas import (
    PanelCanvas, _HEXAGON_SHAPES, _SHAPE_SIDE, _SQUARE_SHAPES, _TRIANGLE_SHAPES,
)

CLEAR = [0, 0, 0, 0]


def rgba(rgb, a=1.0):
    return [rgb[0] / 255.0, rgb[1] / 255.0, rgb[2] / 255.0, a]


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
    return label(text, c, size=size, color=color, extra=extra, bold=not extra, shorten=True,
                 shorten_from="right", **kw)


def pill(c, text, icon, cb, kind="quiet", height=dp(44)):
    if kind == "accent":
        fill, fg = c["accent"], c["on_accent"]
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


def segmented(c, labels, index, on_pick, height=dp(40), font=14, width=None):
    """A pill of options, the chosen one filled in the text colour. With a
    width, the options share it equally."""
    seg = BoxLayout(size_hint=(None, None), height=height, spacing=dp(3), padding=dp(3))
    paint(seg, with_alpha(c["text"], 0.08), height / 2.0)
    options = []

    def show(i):
        for j, (opt, bg) in enumerate(options):
            bg.rgba = c["text"] if j == i else CLEAR
            opt.color = c["sheet"] if j == i else c["muted"]

    for i, text in enumerate(labels):
        opt = SegOption(text=text, font_name="NunitoExtraBold", font_size=sp(font),
                        halign="center", valign="middle")
        if width is None:
            opt.size_hint_x = None
            opt.texture_update()
            opt.width = max(dp(70), opt.texture_size[0] + dp(30))
        opt.bind(size=lambda w, s: setattr(w, "text_size", s))
        with opt.canvas.before:
            bg = Color(*CLEAR)
            shape = RoundedRectangle(radius=[(height - dp(6)) / 2.0])
        opt.bind(pos=lambda w, val, r=shape: setattr(r, "pos", w.pos),
                 size=lambda w, val, r=shape: setattr(r, "size", w.size))
        opt.tap_callback = lambda i=i: (show(i), on_pick(i))
        options.append((opt, bg))
        seg.add_widget(opt)
    if width is None:
        seg.width = sum(o.width for o, _ in options) + dp(3) * (len(options) + 1)
    else:
        seg.width = width
    show(index)
    return seg, show


# ── The wall ────────────────────────────────────────────────────────────────

class PanelWall(Widget):
    """The panels as they hang, in the colours they show. A tap on a panel
    calls on_panel(panel_id). Picked panels get a ring in the text colour."""

    def __init__(self, c, **kw):
        super().__init__(**kw)
        self.c = c
        self.on_panel = None
        self.panels, self.colors, self.selected, self.dim = [], {}, [], False
        self._verts = {}
        self.bind(pos=self._draw, size=self._draw)

    def set(self, panels, colors, selected, dim=False):
        self.panels, self.colors, self.selected, self.dim = panels, colors, list(selected), dim
        self._draw()

    @staticmethod
    def _shape_verts(p):
        shape = p.get("shapeType", 8)
        side = _SHAPE_SIDE.get(shape, 134)
        x, y, o = p["x"], p["y"], p.get("o", 0)
        if shape in _TRIANGLE_SHAPES:
            return PanelCanvas._tri_vertices(x, y, side, o)
        if shape in _HEXAGON_SHAPES:
            return PanelCanvas._hex_vertices(x, y, side, o)
        if shape in _SQUARE_SHAPES:
            return PanelCanvas._square_vertices(x, y, side, o)
        return PanelCanvas._hex_vertices(x, y, side * 0.5, o)

    def _draw(self, *_):
        self.canvas.clear()
        self._verts = {}
        if not self.panels or self.width < 10 or self.height < 10:
            return
        raw = {p.get("panelId"): self._shape_verts(p) for p in self.panels}
        xs = [x for vs in raw.values() for x, _ in vs]
        ys = [y for vs in raw.values() for _, y in vs]
        pad = dp(14)
        lw, lh = max(1.0, max(xs) - min(xs)), max(1.0, max(ys) - min(ys))
        scale = min((self.width - 2 * pad) / lw, (self.height - 2 * pad) / lh)
        ox = self.x + (self.width - lw * scale) / 2.0 - min(xs) * scale
        oy = self.y + (self.height - lh * scale) / 2.0 - min(ys) * scale
        c = self.c
        unlit = with_alpha(c["text"], 0.12)
        gap = c["bg"]
        with self.canvas:
            for pid, vs in raw.items():
                pts = [(ox + x * scale, oy + y * scale) for x, y in vs]
                self._verts[pid] = pts
                rgb = self.colors.get(pid)
                if self.dim or rgb is None:
                    Color(*unlit)
                else:
                    Color(*rgba(rgb))
                mesh = []
                for x, y in pts:
                    mesh.extend([x, y, 0, 0])
                Mesh(vertices=mesh, indices=list(range(len(pts))), mode="triangle_fan")
                Color(*gap)
                Line(points=[q for pt in pts for q in pt], close=True, width=dp(1.6),
                     joint="miter")
            Color(*c["text"])
            for pid in self.selected:
                pts = self._verts.get(pid)
                if pts:
                    Line(points=[q for pt in pts for q in pt], close=True, width=dp(1.8),
                         joint="miter")

    def on_touch_down(self, touch):
        if self.dim or not self.collide_point(*touch.pos):
            return False
        for pid, pts in self._verts.items():
            if PanelCanvas._point_in_polygon(touch.x, touch.y, pts):
                touch.ud["ph_control_touch"] = True
                if self.on_panel:
                    self.on_panel(pid)
                return True
        return False


# ── Brightness ──────────────────────────────────────────────────────────────

class BrightnessPill(Widget):
    """A wide pill filled to the level. Drag along it: on_change(level) while
    dragging, on_done(level) when let go. Only a finger moves it, never a poll,
    so showing the controller's value never sends it back."""

    dragging = BooleanProperty(False)

    def __init__(self, c, height=dp(54), **kw):
        super().__init__(size_hint_y=None, height=height, **kw)
        self.c = c
        self.level = 50.0
        self._off = False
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
        off = self._off
        self._fill_color.rgba = with_alpha(self.c["text"], 0.16) if off else self.c["accent"]
        self._fill.pos, self._fill.size, self._fill.radius = self.pos, (fill, h), r
        self._thumb.size = (dp(6), h - dp(24))
        self._thumb.pos = (self.x + fill - dp(18), self.y + dp(12))
        self._sun.pos = (self.x + dp(2), self.y)
        self._sun.color = self.c["text"] if off else self.c["on_accent"]
        self._pct.text = "Off" if off else "%d%%" % round(self.level)
        self._pct.texture_update()
        self._pct.size = self._pct.texture_size
        self._pct.pos = (self.x + self.width - dp(20) - self._pct.width,
                         self.y + self.height / 2.0 - self._pct.height / 2.0)

    def _from(self, touch):
        level = (touch.x - self.x) / float(max(1, self.width)) * 100.0
        self.level = max(1.0, min(100.0, level))
        self._off = False
        self._draw()

    def on_touch_down(self, touch):
        if not self.collide_point(*touch.pos):
            return False
        touch.grab(self)
        touch.ud["ph_control_touch"] = True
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


# ── Colour choices ──────────────────────────────────────────────────────────

class Swatch(KitTap, Widget):
    def __init__(self, c, rgb, height=dp(44), **kw):
        super().__init__(size_hint_y=None, height=height, **kw)
        with self.canvas:
            self._ring = Color(*CLEAR)
            self._ring_r = RoundedRectangle(radius=[dp(15)])
            Color(*c["bg"])
            self._gap = RoundedRectangle(radius=[dp(14)])
            self._fill_color = Color(*rgba(rgb))
            self._fill = RoundedRectangle(radius=[dp(13)])
        self._text = c["text"]
        self.bind(pos=self._draw, size=self._draw)

    def set_selected(self, on):
        self._ring.rgba = self._text if on else CLEAR

    def set_rgb(self, rgb):
        self._fill_color.rgba = rgba(rgb)

    def _draw(self, *_):
        self._ring_r.pos = (self.x - dp(4), self.y - dp(4))
        self._ring_r.size = (self.width + dp(8), self.height + dp(8))
        self._gap.pos = (self.x - dp(2), self.y - dp(2))
        self._gap.size = (self.width + dp(4), self.height + dp(4))
        self._fill.pos, self._fill.size = self.pos, self.size


class WhiteTile(KitTap, Widget):
    def __init__(self, c, name, kelvin, **kw):
        super().__init__(size_hint_y=None, height=dp(44), **kw)
        self.c, self.kelvin = c, kelvin
        with self.canvas.before:
            self._fill = Color(*c["card"])
            self._bg = RoundedRectangle(radius=[dp(13)])
            Color(*rgba(v.kelvin_rgb(kelvin)))
            self._dot = Ellipse(size=(dp(14), dp(14)))
        self.name = _text(name, c, 13)
        self.add_widget(self.name)
        self.bind(pos=self._layout, size=self._layout)

    def set_selected(self, on):
        self._fill.rgba = self.c["text"] if on else self.c["card"]
        self.name.color = self.c["sheet"] if on else self.c["text"]

    def _layout(self, *_):
        self._bg.pos, self._bg.size = self.pos, self.size
        total = dp(14) + dp(6) + self.name.width
        x = self.x + (self.width - total) / 2.0
        cy = self.y + self.height / 2.0
        self._dot.pos = (x, cy - dp(7))
        self.name.pos = (x + dp(20), cy - self.name.height / 2.0)


class ColourPanel(BoxLayout):
    """The Colour tab: swatches, whites, and a button for the wheel.
    on_color(hue, sat), on_white(kelvin), on_wheel()."""

    def __init__(self, c, **kw):
        super().__init__(orientation="vertical", spacing=dp(14), **kw)
        self.c = c
        self.on_color = self.on_white = self.on_wheel = None
        grid = GridLayout(cols=6, spacing=dp(9), size_hint_y=None, height=dp(44 * 2 + 9))
        self.swatches = []
        for hue_, sat in v.SWATCHES:
            sw = Swatch(c, v.hsv_rgb(hue_, sat))
            sw.hs = (hue_, sat)
            sw.tap_callback = lambda h=hue_, s=sat: self.on_color and self.on_color(h, s)
            grid.add_widget(sw)
            self.swatches.append(sw)
        self.add_widget(grid)
        whites = GridLayout(cols=4, spacing=dp(8), size_hint_y=None, height=dp(44))
        self.whites = []
        for name, k in v.WHITES:
            tile = WhiteTile(c, name, k)
            tile.tap_callback = lambda k=k: self.on_white and self.on_white(k)
            whites.add_widget(tile)
            self.whites.append(tile)
        self.add_widget(whites)
        row = BoxLayout(size_hint_y=None, height=dp(42))
        row.add_widget(pill(c, "Colour wheel", "palette", lambda: self.on_wheel and self.on_wheel(),
                            height=dp(42)))
        row.add_widget(Widget())
        self.add_widget(row)
        self.add_widget(Widget())

    def mark(self, hs=None, kelvin=None):
        """Ring the swatch or white that matches what was last chosen."""
        for sw in self.swatches:
            on = False
            if hs is not None:
                d = abs(sw.hs[0] - hs[0]) % 360
                on = min(d, 360 - d) < 4 and abs(sw.hs[1] - hs[1]) < 4
            sw.set_selected(on)
        for tile in self.whites:
            tile.set_selected(kelvin is not None and abs(tile.kelvin - kelvin) < 60)


# ── Effects ─────────────────────────────────────────────────────────────────

class EffectRow(KitTap, Widget):
    """An effect: a strip of its colours, its name, and Playing on the one on."""

    def __init__(self, c, row, **kw):
        super().__init__(size_hint_y=None, height=dp(50), **kw)
        self.c = c
        self.name = row["name"]
        self.colors = row["colors"]
        with self.canvas.before:
            self._fill = Color(*c["card"])
            self._bg = RoundedRectangle(radius=[dp(15)])
        self._strip = Widget(size_hint=(None, None), size=(dp(48), dp(30)))
        self.add_widget(self._strip)
        self.label = _line(row["label"], c, 15)
        self.add_widget(self.label)
        self.tag = _text(glyph("play_arrow"), c, 14, color="sheet", extra=False)
        self.tag.font_name = "MaterialIcons"
        self.tag_text = _text("Playing", c, 12, color="sheet")
        self.add_widget(self.tag)
        self.add_widget(self.tag_text)
        self.playing = None
        self.set_playing(row["playing"])
        self.bind(pos=self._layout, size=self._layout)

    def set_playing(self, on):
        if on == self.playing:
            return
        self.playing = on
        c = self.c
        self._fill.rgba = c["text"] if on else c["card"]
        self.label.color = c["sheet"] if on else c["text"]
        for w in (self.tag, self.tag_text):
            w.color = with_alpha(c["sheet"], 0.7)
            w.opacity = 1 if on else 0

    def _layout(self, *_):
        self._bg.pos, self._bg.size = self.pos, self.size
        cy = self.y + self.height / 2.0
        s = self._strip
        s.pos = (self.x + dp(10), cy - s.height / 2.0)
        s.canvas.clear()
        cols = self.colors or [(90, 90, 90)]
        n = min(6, len(cols))
        with s.canvas:
            step = s.width / float(n)
            for i in range(n):
                Color(*rgba(cols[i]))
                Rectangle(pos=(s.x + i * step, s.y), size=(step + 0.5, s.height))
        tag_w = (self.tag.width + dp(4) + self.tag_text.width + dp(14)) if self.playing else dp(14)
        self.tag_text.pos = (self.x + self.width - dp(14) - self.tag_text.width,
                             cy - self.tag_text.height / 2.0)
        self.tag.pos = (self.tag_text.x - dp(4) - self.tag.width, cy - self.tag.height / 2.0)
        self.label.pos = (s.x + s.width + dp(12), self.y)
        self.label.size = (max(dp(10), self.width - (s.width + dp(34)) - tag_w), self.height)
        self.label.text_size = self.label.size


class EffectsPanel(ScrollView):
    """The Effects tab: every saved effect. on_effect(name)."""

    def __init__(self, c, rows, **kw):
        super().__init__(do_scroll_x=False, bar_width=0, **kw)
        self.on_effect = None
        box = BoxLayout(orientation="vertical", spacing=dp(7), size_hint_y=None)
        box.bind(minimum_height=box.setter("height"))
        self.rows = {}
        for row in rows:
            item = EffectRow(c, row)
            item.tap_callback = lambda n=row["name"]: self.on_effect and self.on_effect(n)
            box.add_widget(item)
            self.rows[row["name"]] = item
        if not rows:
            box.add_widget(_line("Reading the effects...", c, 14, color="muted", extra=False,
                                 size_hint_y=None, height=dp(40)))
        self.add_widget(box)
        self._scrolled = False

    def set_playing(self, name):
        for n, item in self.rows.items():
            item.set_playing(n == name)
        if not self._scrolled and name in self.rows:
            self._scrolled = True
            Clock.schedule_once(lambda dt: self.scroll_to(self.rows[name], padding=dp(60),
                                                          animate=False), 0)


# ── Sheets ──────────────────────────────────────────────────────────────────

def _frame(sheet, c, padding=(dp(22), dp(16), dp(22), dp(16)), spacing=dp(14)):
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


def _head(c, title, sub, on_close):
    head = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(12))
    names = BoxLayout(orientation="vertical")
    t = _line(title, c, 20)
    s = _line(sub, c, 13, color="muted", extra=False)
    names.add_widget(t)
    names.add_widget(s)
    head.add_widget(names)
    head.add_widget(circle(c, "close", dp(44), on_close))
    return head, t, s


class WheelSheet(KitSheet):
    """Any colour from the wheel. on_color(hue, sat), on_close()."""

    def __init__(self, c, sub, hue, sat, **kw):
        super().__init__(**kw)
        self.c = c
        self.on_color = self.on_close = None
        self._programmatic = False
        body = _frame(self, c)
        head, _, self.sub = _head(c, "Colour wheel", sub, lambda: self.on_close and self.on_close())
        body.add_widget(head)
        row = BoxLayout(spacing=dp(28))
        left = AnchorLayout(size_hint_x=None, width=dp(300), anchor_y="center")
        self.wheel = ColorWheel(size_hint=(None, None), size=(dp(300), dp(300)))
        self.wheel.bind(on_color_pick=self._pick)
        left.add_widget(self.wheel)
        row.add_widget(left)
        right = BoxLayout(orientation="vertical", spacing=dp(12))
        right.add_widget(_line("Drag on the wheel. The panels follow as you go.", c, 15,
                               color="muted", extra=False, size_hint_y=None, height=dp(24)))
        self.preview = Swatch(c, v.hsv_rgb(hue, sat), height=dp(120))
        right.add_widget(self.preview)
        right.add_widget(Widget())
        done = BoxLayout(size_hint_y=None, height=dp(48))
        done.add_widget(Widget())
        done.add_widget(pill(c, "Done", "check", lambda: self.on_close and self.on_close(),
                             kind="accent", height=dp(48)))
        right.add_widget(done)
        row.add_widget(right)
        body.add_widget(row)
        self._programmatic = True
        try:
            self.wheel.hue, self.wheel.saturation, self.wheel.brightness = hue, sat, 100
        finally:
            self._programmatic = False

    def _pick(self, _w, hue, sat):
        if self._programmatic:
            return
        self.preview.set_rgb(v.hsv_rgb(hue, sat))
        if self.on_color:
            self.on_color(hue, sat)


class FoundRow(BoxLayout):
    def __init__(self, c, row, on_add, **kw):
        super().__init__(size_hint_y=None, height=dp(62), spacing=dp(12),
                         padding=(dp(16), 0, dp(12), 0), **kw)
        paint(self, c["card"], dp(16))
        names = BoxLayout(orientation="vertical", padding=(0, dp(10)))
        names.add_widget(_line(row["name"], c, 15))
        names.add_widget(_line("%s, %s" % (row["model"], row["ip"]), c, 12, color="muted",
                               extra=False))
        self.add_widget(names)
        if row["added"]:
            done = BoxLayout(size_hint_x=None, width=dp(90), spacing=dp(4))
            mark = _text(glyph("check"), c, 16, color="muted", extra=False)
            mark.font_name = "MaterialIcons"
            mark.pos_hint = {"center_y": 0.5}
            word = _text("Added", c, 14, color="muted")
            word.pos_hint = {"center_y": 0.5}
            done.add_widget(Widget())
            done.add_widget(mark)
            done.add_widget(word)
            self.add_widget(done)
        else:
            b = pill(c, "Add", "", on_add, kind="accent", height=dp(42))
            b.pos_hint = {"center_y": 0.5}
            self.add_widget(b)


class AddSheet(KitSheet):
    """Find, add and pair a controller. The screen drives it with show_find,
    show_ip and show_pair. Callbacks: on_add(row), on_ip(text), on_retry(),
    on_typed(), on_close()."""

    def __init__(self, c, **kw):
        super().__init__(**kw)
        self.c = c
        self.on_add = self.on_ip = self.on_retry = self.on_typed = self.on_close = None
        self.body = _frame(self, c, spacing=dp(12))
        self.mode = None
        self._input = None

    def _close(self):
        if self.on_close:
            self.on_close()

    def show_find(self, sub, rows):
        c = self.c
        self.mode = "find"
        self.body.clear_widgets()
        head, _, _ = _head(c, "Add a controller", sub, self._close)
        self.body.add_widget(head)
        box = BoxLayout(orientation="vertical", spacing=dp(8), size_hint_y=None)
        box.bind(minimum_height=box.setter("height"))
        for row in rows:
            box.add_widget(FoundRow(c, row, lambda r=row: self.on_add and self.on_add(r)))
        sv = ScrollView(do_scroll_x=False, bar_width=0)
        sv.add_widget(box)
        self.body.add_widget(sv)
        note = BoxLayout(size_hint_y=None, height=dp(60), padding=(dp(16), dp(8)))
        paint(note, with_alpha(c["warn"], 0.14), dp(16))
        note.add_widget(label("After Add, hold the power button on the controller for 5 to 7 "
                              "seconds, until its lights flash. PiHome listens for 30 seconds.",
                              c, size=14, bold=True))
        self.body.add_widget(note)
        foot = BoxLayout(size_hint_y=None, height=dp(44))
        foot.add_widget(pill(c, "Type an IP address", "", lambda: self.on_typed and self.on_typed()))
        foot.add_widget(Widget())
        self.body.add_widget(foot)

    def show_ip(self):
        from components.Keyboard.keyboard import PiTextInput
        c = self.c
        self.mode = "ip"
        self.body.clear_widgets()
        head, _, _ = _head(c, "Type an IP address",
                           "The controller's address on this network, like 192.168.1.50",
                           self._close)
        self.body.add_widget(head)
        ti = PiTextInput(hint_text="192.168.1.50", kb_label="IP address", kb_action="Add",
                         multiline=False, font_size=sp(18), size_hint_y=None, height=dp(52),
                         padding=(dp(16), dp(14)))
        ti.background_normal = ti.background_active = ""
        ti.background_color = with_alpha(c["text"], 0.10)
        ti.bind(on_text_validate=lambda w: self.on_ip and self.on_ip(w.text))
        self._input = ti
        self.body.add_widget(ti)
        row = BoxLayout(size_hint_y=None, height=dp(48))
        row.add_widget(Widget())
        row.add_widget(pill(c, "Add", "add", lambda: self.on_ip and self.on_ip(ti.text),
                            kind="accent", height=dp(48)))
        self.body.add_widget(row)
        self.body.add_widget(Widget())

    def show_pair(self, name, seconds_left, failed=False):
        c = self.c
        if self.mode == "pair" and not failed and not getattr(self, "_failed", False):
            self._wait.text = "Listening... %d s" % seconds_left
            return
        self.mode = "pair"
        self._failed = failed
        self.body.clear_widgets()
        head, _, _ = _head(c, "Pairing with %s" % name, "One step on the controller", self._close)
        self.body.add_widget(head)
        box = BoxLayout(orientation="vertical", spacing=dp(14), padding=(0, dp(20), 0, 0))
        if failed:
            box.add_widget(label("Didn't hear back from %s." % name, c, size=20, extra=True,
                                 size_hint_y=None, height=dp(30)))
            box.add_widget(label("Hold its power button for 5 to 7 seconds, until the lights "
                                 "flash, then try again.", c, size=15, color="muted", bold=True,
                                 size_hint_y=None, height=dp(44), valign="top"))
            row = BoxLayout(size_hint_y=None, height=dp(48))
            row.add_widget(pill(c, "Try again", "refresh",
                                lambda: self.on_retry and self.on_retry(), kind="accent",
                                height=dp(48)))
            row.add_widget(Widget())
            box.add_widget(row)
        else:
            box.add_widget(label("Hold the power button on %s for 5 to 7 seconds, until its "
                                 "lights flash." % name, c, size=20, extra=True,
                                 size_hint_y=None, height=dp(60), valign="top"))
            self._wait = label("Listening... %d s" % seconds_left, c, size=15, color="muted",
                               bold=True, size_hint_y=None, height=dp(24))
            box.add_widget(self._wait)
        box.add_widget(Widget())
        self.body.add_widget(box)
