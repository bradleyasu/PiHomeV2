"""Widgets for the BambuLab screen, built in Python from the sheet kit.

Every page builder returns ``(widget, update)``: the widget is built once per
"shape" of the printer state (which page, which spools, which fault), and
``update(snap)`` refreshes the fast-changing numbers (temperatures, progress,
layers, fans) in place, so a report every second never rebuilds widgets.
"""

from kivy.graphics import Color, Line, RoundedRectangle
from kivy.metrics import dp, sp
from kivy.properties import ColorProperty, NumericProperty, ObjectProperty, StringProperty
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.floatlayout import FloatLayout
from kivy.uix.label import Label
from kivy.uix.widget import Widget

from components.Sheet.sheetkit import (
    CLEAR, KitButton, KitCircleButton, KitGlyphTile, KitSheet, KitTap, glyph, hex_rgba,
    hue, kicker, label, paint, with_alpha,
)
from screens.BambuLab import bambuview as bv

TEMP_HUES = {"nozzle": "#F0A57F", "bed": "#F0D98A", "chamber": "#9FD0F0"}
FAN_STEPS = (0, 25, 50, 75, 100)


def blend(a, b, t):
    return [a[i] + (b[i] - a[i]) * t for i in range(3)] + [1.0]


def tone_color(colors, tone):
    return {"good": colors["good"], "warn": colors["warn"],
            "danger": colors["danger"]}.get(tone, colors["muted"])


def hug(text, colors, size=14, color="text", extra=True):
    lbl = Label(text=text, font_name="NunitoExtraBold" if extra else "Nunito",
                bold=not extra, font_size=sp(size),
                color=colors[color] if isinstance(color, str) else color,
                size_hint_x=None)
    lbl.bind(texture_size=lambda w, t: setattr(w, "width", t[0]))
    return lbl


def fill(widget, rgba, radius=0):
    """Like sheetkit.paint, but returns the Color so the fill can change later."""
    with widget.canvas.before:
        color = Color(*rgba)
        shape = RoundedRectangle(radius=[radius])

    def follow(*_):
        shape.pos, shape.size = widget.pos, widget.size
    widget.bind(pos=follow, size=follow)
    follow()
    return color


def frame(sheet, header, body):
    """Header over body inside a KitSheet's card, with a hairline between."""
    card_box = sheet.ids.card
    for w in (header, body):
        w.size_hint = (None, None)
        card_box.add_widget(w)
    with card_box.canvas.after:
        Color(*sheet.colors["line"])
        rule = Line(points=[], width=1)

    def place(*_):
        header.width = body.width = card_box.width
        header.pos = (card_box.x, card_box.top - header.height)
        body.pos = (card_box.x, card_box.y)
        body.height = header.y - card_box.y
        rule.points = [card_box.x, header.y, card_box.right, header.y]
    card_box.bind(pos=place, size=place)
    place()


def card(colors, orientation="vertical", padding=(dp(14), dp(10)), spacing=dp(8),
         fill=None, radius=dp(16), **kw):
    box = BoxLayout(orientation=orientation, padding=padding, spacing=spacing, **kw)
    paint(box, fill or colors["card"], radius)
    return box


class KitTapBox(KitTap, BoxLayout):
    pass


def pill_button(colors, text, icon, fill, fg, height=dp(52)):
    btn = KitTapBox(orientation="horizontal", size_hint_y=None, height=height, spacing=dp(8))
    paint(btn, fill, height / 2.0)
    btn.add_widget(Widget())
    if icon:
        btn.add_widget(Label(text=icon, font_name="MaterialIcons", font_size=sp(19), color=fg,
                             size_hint_x=None, width=dp(22)))
    btn.add_widget(hug(text, colors, size=15, color=fg))
    btn.add_widget(Widget())
    return btn


# ── Camera tile ─────────────────────────────────────────────────────────────

class CameraView(Widget):
    """The live picture with rounded corners, a LIVE chip and a progress line.

    The texture is blitted top row first, which is how RoundedRectangle draws
    it, so no flip is needed (unlike a plain Rectangle).
    """

    texture = ObjectProperty(None, allownone=True)
    message = StringProperty("")
    progress = NumericProperty(-1)   # 0..1 draws the line; -1 hides it
    accent = ColorProperty([1, 1, 1, 1])
    badge = StringProperty("")       # right-hand chip, e.g. "Spaghetti check on"

    def __init__(self, colors, **kw):
        super().__init__(**kw)
        self.accent = colors["accent"]
        with self.canvas:
            Color(0.055, 0.05, 0.047, 1)
            self._bg = RoundedRectangle(radius=[dp(16)])
            self._pic_color = Color(1, 1, 1, 0)
            self._pic = RoundedRectangle(radius=[dp(16)])
            self._bar_color = Color(*self.accent)
            self._bar = RoundedRectangle(radius=[0, 0, 0, dp(2)])
        self._msg = Label(font_name="NunitoExtraBold", font_size=sp(14),
                          color=(0.85, 0.82, 0.78, 1), halign="center", valign="middle")
        self.add_widget(self._msg)
        self._live = self._chip("LIVE", dot=True)
        self._right = self._chip("")
        self.bind(pos=self._layout, size=self._layout, texture=self._layout,
                  message=self._layout, progress=self._layout, badge=self._layout)
        self._layout()

    def _chip(self, text, dot=False):
        chip = BoxLayout(orientation="horizontal", size_hint=(None, None), height=dp(24),
                         padding=(dp(9), 0), spacing=dp(6))
        paint(chip, (0, 0, 0, 0.55), dp(12))
        if dot:
            d = Widget(size_hint=(None, None), size=(dp(7), dp(7)), pos_hint={"center_y": 0.5})
            paint(d, hex_rgba("#F08A7F"), dp(3.5))
            chip.add_widget(d)
        lbl = Label(text=text, font_name="NunitoExtraBold", font_size=sp(11.5),
                    color=(0.92, 0.89, 0.85, 1), size_hint_x=None)
        lbl.bind(texture_size=lambda w, t: setattr(w, "width", t[0]))
        chip.add_widget(lbl)
        chip.text_label = lbl
        chip.bind(minimum_width=chip.setter("width"))
        self.add_widget(chip)
        return chip

    def _layout(self, *_):
        x, y, w, h = self.x, self.y, self.width, self.height
        self._bg.pos, self._bg.size = (x, y), (w, h)
        has_pic = self.texture is not None
        self._pic_color.a = 1 if has_pic else 0
        self._pic.texture = self.texture
        self._pic.pos, self._pic.size = (x, y), (w, h)
        self._msg.text = "" if has_pic else (self.message or "Camera off")
        self._msg.pos, self._msg.size = (x, y), (w, h)
        self._msg.text_size = (w - dp(40), None)
        self._live.opacity = 1 if has_pic else 0
        self._live.pos = (x + dp(10), y + h - dp(34))
        self._right.text_label.text = self.badge
        self._right.opacity = 1 if self.badge else 0
        self._right.pos = (x + w - self._right.width - dp(10), y + h - dp(34))
        frac = self.progress
        self._bar_color.rgba = self.accent if frac >= 0 else CLEAR
        self._bar.pos = (x, y)
        self._bar.size = (w * max(0.0, min(1.0, frac)), dp(4))


# ── Ring, bars, segments ────────────────────────────────────────────────────

class Ring(Widget):
    """A percent ring with the number in the middle."""

    def __init__(self, colors, **kw):
        super().__init__(**kw)
        self.frac = 0.0
        track = blend(colors["card"], colors["text"], 0.12)
        with self.canvas:
            Color(*track)
            self._track = Line(width=dp(4.5))
            self._arc_color = Color(*colors["accent"])
            self._arc = Line(width=dp(4.5), cap="round")
        self._lbl = Label(font_name="NunitoExtraBold", font_size=sp(24), color=colors["text"])
        self.add_widget(self._lbl)
        self.bind(pos=self._draw, size=self._draw)

    def set(self, frac, text):
        self.frac = max(0.0, min(1.0, frac))
        self._lbl.text = text
        self._draw()

    def _draw(self, *_):
        r = min(self.width, self.height) / 2.0 - dp(6)
        cx, cy = self.center
        self._track.circle = (cx, cy, r)
        self._arc.circle = (cx, cy, r, 0, max(0.5, 360 * self.frac))
        self._lbl.center = (cx, cy)
        self._lbl.size = (self.width, self.height)


class Bar(Widget):
    """A thin rounded track filled from the left."""

    def __init__(self, colors, fill, height=dp(6), **kw):
        kw.setdefault("size_hint_y", None)
        super().__init__(height=height, **kw)
        self.frac = 0.0
        with self.canvas:
            Color(*with_alpha(colors["text"], 0.09))
            self._track = RoundedRectangle(radius=[height / 2.0])
            self._fill_color = Color(*fill)
            self._fill = RoundedRectangle(radius=[height / 2.0])
        self.bind(pos=self._draw, size=self._draw)

    def set(self, frac):
        self.frac = max(0.0, min(1.0, frac))
        self._draw()

    def _draw(self, *_):
        y = self.center_y - self.height / 2.0
        self._track.pos, self._track.size = (self.x, y), (self.width, self.height)
        self._fill.pos = (self.x, y)
        self._fill.size = (self.width * self.frac, self.height)


class Segments(BoxLayout):
    """12 small blocks for the layer count: lit, half lit, unlit."""

    def __init__(self, colors, count=12, **kw):
        super().__init__(orientation="horizontal", spacing=dp(3), size_hint=(None, None),
                         height=dp(16), **kw)
        self.width = count * dp(9) + (count - 1) * dp(3)
        self.colors = colors
        self._colors = []
        for _ in range(count):
            w = Widget(size_hint=(None, None), size=(dp(9), dp(16)))
            self._colors.append(fill(w, CLEAR, dp(3)))
            self.add_widget(w)

    def set(self, done, half):
        c = self.colors
        for i, color in enumerate(self._colors):
            color.rgba = c["accent"] if i < done else (
                with_alpha(c["accent"], 0.45) if (i == done and half) else
                with_alpha(c["text"], 0.10))


# ── Small blocks ────────────────────────────────────────────────────────────

def stat_tile(colors, key, value=""):
    box = card(colors, padding=(dp(12), dp(7)), spacing=0, radius=dp(12),
               size_hint_y=None, height=dp(58))
    box.add_widget(label(key, colors, size=11.5, color="muted", extra=True,
                         size_hint_y=None, height=dp(16)))
    val = label(value, colors, size=19, extra=True, shorten=True)
    box.add_widget(val)
    box.value_label = val
    return box


def temp_rows(colors):
    """The Nozzle / Bed / Chamber card. Returns (card, update)."""
    box = card(colors, padding=(dp(14), dp(10)), spacing=dp(8), size_hint_y=None,
               height=dp(10) * 2 + dp(22) * 3 + dp(8) * 2)
    rows = {}
    for key, name in (("nozzle", "Nozzle"), ("bed", "Bed"), ("chamber", "Chamber")):
        row = BoxLayout(orientation="horizontal", size_hint_y=None, height=dp(22),
                        spacing=dp(10))
        row.add_widget(label(name, colors, size=13, color="muted", extra=True,
                             size_hint_x=None, width=dp(64)))
        bar = Bar(colors, hex_rgba(TEMP_HUES[key]), pos_hint={"center_y": 0.5})
        row.add_widget(bar)
        val = Label(markup=True, font_name="NunitoExtraBold", font_size=sp(14),
                    color=colors["text"], halign="right", valign="middle",
                    size_hint_x=None, width=dp(84))
        val.bind(size=lambda w, s: setattr(w, "text_size", s))
        row.add_widget(val)
        rows[key] = (bar, val)
        box.add_widget(row)
    muted = "".join("{:02x}".format(int(v * 255)) for v in colors["muted"][:3])

    def update(snap):
        for key, ceiling in (("nozzle", 300), ("bed", 110), ("chamber", 60)):
            cur = snap.get(key) or 0
            target = snap.get(key + "_target") or 0
            bar, val = rows[key]
            bar.set(bv.temp_fill(cur, target, ceiling))
            now, goal = bv.temp_row(cur, target)
            val.text = now + ("[color=#{}]{}[/color]".format(muted, goal) if goal else "")
    return box, update


def spool_dot(colors, spool, size=dp(18)):
    dot = Widget(size_hint=(None, None), size=(size, size), pos_hint={"center_y": 0.5})
    rgba = spool.get("color")
    with dot.canvas:
        if rgba:
            Color(*rgba)
        else:
            Color(0, 0, 0, 0)
        fill = RoundedRectangle(radius=[size / 2.0])
        Color(*with_alpha(colors["text"], 0.30))
        outline = Line(width=1.2)

    def follow(*_):
        fill.pos, fill.size = dot.pos, dot.size
        outline.ellipse = (dot.x + 0.5, dot.y + 0.5, dot.width - 1, dot.height - 1)
    dot.bind(pos=follow, size=follow)
    follow()
    return dot


def ams_tiles(colors, snap):
    """Printing page: one tile per spool, the active one outlined."""
    box = card(colors, padding=(dp(14), dp(10), dp(14), dp(12)), spacing=dp(8),
               size_hint_y=None, height=dp(10) + dp(16) + dp(8) + dp(52) + dp(12))
    head = BoxLayout(orientation="horizontal", size_hint_y=None, height=dp(16))
    head.add_widget(label("AMS", colors, size=12, color="muted", extra=True))
    head.add_widget(label(bv.humidity_text(snap), colors, size=12, color="muted",
                          bold=True, halign="right"))
    box.add_widget(head)
    grid = BoxLayout(orientation="horizontal", spacing=dp(8), size_hint_y=None, height=dp(52))
    spools = snap.get("spools") or []
    for i, spool in enumerate(spools[:4]):
        active = i == snap.get("active_slot")
        tile = BoxLayout(orientation="vertical", padding=(dp(2), dp(7)), spacing=dp(2))
        with tile.canvas.before:
            Color(*(colors["accent"] if active else with_alpha(colors["text"], 0.10)))
            outline = Line(width=dp(1.2) if active else 1)
        tile.bind(pos=lambda w, *_ , o=outline: setattr(
            o, "rounded_rectangle", (w.x + 1, w.y + 1, w.width - 2, w.height - 2, dp(9))),
            size=lambda w, *_, o=outline: setattr(
            o, "rounded_rectangle", (w.x + 1, w.y + 1, w.width - 2, w.height - 2, dp(9))))
        dot_row = BoxLayout(size_hint_y=None, height=dp(18))
        dot_row.add_widget(Widget())
        dot_row.add_widget(spool_dot(colors, spool))
        dot_row.add_widget(Widget())
        tile.add_widget(dot_row)
        tile.add_widget(label(bv.spool_short(spool), colors, size=11.5,
                              color="text" if active else "muted", extra=True,
                              halign="center", shorten=True))
        grid.add_widget(tile)
    if not spools:
        grid.add_widget(label("No AMS reported", colors, size=13, color="muted", bold=True))
    box.add_widget(grid)
    return box


# ── Pages ───────────────────────────────────────────────────────────────────

def printing_page(colors, snap, camera):
    page = BoxLayout(orientation="horizontal", spacing=dp(12))
    left = BoxLayout(orientation="vertical", size_hint_x=None, width=dp(452), spacing=dp(10))
    camera.size_hint, camera.pos_hint = (None, None), {}
    camera.size = (dp(452), dp(254))
    left.add_widget(camera)
    title = BoxLayout(orientation="vertical", size_hint_y=None, height=dp(48), spacing=dp(2))
    name = label("", colors, size=18, extra=True, shorten=True, size_hint_y=None, height=dp(26))
    line = label("", colors, size=13, color="muted", bold=True, shorten=True,
                 size_hint_y=None, height=dp(20))
    title.add_widget(name)
    title.add_widget(line)
    left.add_widget(title)
    tiles = BoxLayout(orientation="horizontal", spacing=dp(8), size_hint_y=None, height=dp(58))
    t_left, t_done, t_speed = (stat_tile(colors, "LEFT"), stat_tile(colors, "DONE AT"),
                               stat_tile(colors, "SPEED"))
    for t in (t_left, t_done, t_speed):
        tiles.add_widget(t)
    left.add_widget(tiles)
    left.add_widget(Widget())

    right = BoxLayout(orientation="vertical", spacing=dp(10))
    ring_card = card(colors, orientation="horizontal", padding=(dp(12), dp(12)),
                     spacing=dp(14), size_hint_y=None, height=dp(128))
    ring = Ring(colors, size_hint=(None, None), size=(dp(104), dp(104)),
                pos_hint={"center_y": 0.5})
    ring_card.add_widget(ring)
    layers = BoxLayout(orientation="vertical", spacing=dp(8), padding=(0, dp(18)))
    layers.add_widget(label("LAYERS", colors, size=12, color="muted", extra=True,
                            size_hint_y=None, height=dp(16)))
    segs = Segments(colors)
    layers.add_widget(segs)
    layer_lbl = label("", colors, size=13, color="text", bold=True, size_hint_y=None,
                      height=dp(18))
    layers.add_widget(layer_lbl)
    ring_card.add_widget(layers)
    right.add_widget(ring_card)
    temps, temps_update = temp_rows(colors)
    right.add_widget(temps)
    right.add_widget(ams_tiles(colors, snap))
    right.add_widget(Widget())

    page.add_widget(left)
    page.add_widget(right)

    def update(s):
        name.text = s.get("job_name") or "Print"
        line.text = bv.job_line(s)
        eta = s.get("eta_minutes") or 0
        t_left.value_label.text = bv.duration(eta)
        t_done.value_label.text = bv.done_at(eta)
        t_speed.value_label.text = bv.speed_name(s.get("speed_level"))
        pct = int(s.get("progress") or 0)
        ring.set(pct / 100.0, f"{pct}%")
        segs.set(*bv.layer_segments(s))
        layer_lbl.text = bv.layer_text(s)
        camera.progress = pct / 100.0
        temps_update(s)
    update(snap)
    return page, update


def idle_page(colors, snap, history):
    page = BoxLayout(orientation="horizontal", spacing=dp(12))
    left = BoxLayout(orientation="vertical", size_hint_x=None, width=dp(360), spacing=dp(10))
    last = history[0] if history else None
    if last:
        ok = last.get("ok")
        tint = colors["good"] if ok else colors["danger"]
        hero = card(colors, fill=with_alpha(tint, 0.12), padding=(dp(16), dp(12)),
                    spacing=dp(4), size_hint_y=None, height=dp(104))
        when = bv.ago(last.get("ended")).upper()
        hero.add_widget(label(("LAST PRINT" if ok else "LAST PRINT FAILED") + " - " + when,
                              colors, size=12, color=tint, extra=True, size_hint_y=None,
                              height=dp(16)))
        hero.add_widget(label(last.get("name", "Print"), colors, size=20, extra=True,
                              shorten=True, size_hint_y=None, height=dp(30)))
        sub = ("Finished in " + bv.duration(last.get("minutes"))) if ok and last.get("minutes") \
            else ("Finished" if ok else "Stopped at {}%".format(last.get("progress", 0)))
        hero.add_widget(label(sub, colors, size=13.5, color="text", bold=True,
                              size_hint_y=None, height=dp(20)))
    else:
        hero = card(colors, padding=(dp(16), dp(12)), spacing=dp(4), size_hint_y=None,
                    height=dp(104))
        hero.add_widget(label("READY TO PRINT", colors, size=12, color="muted", extra=True,
                              size_hint_y=None, height=dp(16)))
        hero.add_widget(label("No prints yet", colors, size=20, extra=True,
                              size_hint_y=None, height=dp(30)))
        hero.add_widget(label("Finished prints show up here.", colors, size=13.5,
                              color="muted", bold=True, size_hint_y=None, height=dp(20)))
    left.add_widget(hero)

    recent = history[1:5] if last else []
    if recent:
        box = card(colors, padding=(dp(14), dp(8), dp(14), dp(4)), spacing=0,
                   size_hint_y=None, height=dp(12) + dp(22) + dp(40) * len(recent))
        box.add_widget(kicker("RECENT", colors))
        for entry in recent:
            row = BoxLayout(orientation="horizontal", size_hint_y=None, height=dp(40),
                            spacing=dp(10))
            ok = entry.get("ok")
            tint = colors["good"] if ok else colors["danger"]
            row.add_widget(KitGlyphTile(size=(dp(22), dp(22)), pos_hint={"center_y": 0.5},
                                        glyph=glyph("check" if ok else "close"),
                                        fill_color=with_alpha(tint, 0.16), glyph_color=tint))
            row.add_widget(label(entry.get("name", "Print"), colors, size=14, extra=True,
                                 shorten=True))
            meta = hug(bv.history_meta(entry), colors, size=12.5, color="muted", extra=False)
            row.add_widget(meta)
            box.add_widget(row)
        left.add_widget(box)
    facts = bv.printer_facts(snap)
    if len(recent) < 2 and facts:
        box = card(colors, padding=(dp(14), dp(8), dp(14), dp(4)), spacing=0,
                   size_hint_y=None, height=dp(12) + dp(22) + dp(38) * len(facts))
        box.add_widget(kicker("THIS PRINTER", colors))
        for i, (key, value) in enumerate(facts):
            row = BoxLayout(orientation="horizontal", size_hint_y=None, height=dp(38))
            row.add_widget(label(key, colors, size=13.5, color="muted", bold=True))
            row.add_widget(hug(value, colors, size=14))
            box.add_widget(row)
        left.add_widget(box)
    left.add_widget(Widget())

    right = BoxLayout(orientation="vertical", spacing=dp(10))
    spools = snap.get("spools") or []
    ams = card(colors, padding=(dp(14), dp(10), dp(14), dp(12)), spacing=dp(10),
               size_hint_y=None, height=dp(22) + dp(16) + max(1, len(spools)) * dp(48))
    head = BoxLayout(orientation="horizontal", size_hint_y=None, height=dp(16))
    head.add_widget(label("FILAMENT IN THE AMS", colors, size=12, color="muted", extra=True))
    head.add_widget(label(bv.humidity_text(snap), colors, size=12, color="text", bold=True,
                          halign="right"))
    ams.add_widget(head)
    for i, spool in enumerate(spools):
        row = BoxLayout(orientation="horizontal", size_hint_y=None, height=dp(38), spacing=dp(12))
        row.add_widget(spool_dot(colors, spool, size=dp(32)))
        names = BoxLayout(orientation="vertical")
        names.add_widget(label(spool.get("name") or "Empty", colors, size=14, extra=True,
                               shorten=True, color="text" if spool.get("name") else "muted"))
        names.add_widget(label(bv.spool_caption(spool), colors, size=12, color="muted",
                               bold=True, shorten=True))
        row.add_widget(names)
        if i == snap.get("active_slot"):
            row.add_widget(hug("Loaded", colors, size=12.5, color="accent"))
        row.add_widget(hug(bv.spool_right(spool), colors, size=13, color="muted", extra=False))
        ams.add_widget(row)
    if not spools:
        ams.add_widget(label("No AMS reported", colors, size=13, color="muted", bold=True))
    right.add_widget(ams)
    tiles = BoxLayout(orientation="horizontal", spacing=dp(8), size_hint_y=None, height=dp(58))
    t_noz, t_bed, t_ch = (stat_tile(colors, "NOZZLE"), stat_tile(colors, "BED"),
                          stat_tile(colors, "CHAMBER"))
    for t in (t_noz, t_bed, t_ch):
        tiles.add_widget(t)
    right.add_widget(tiles)
    right.add_widget(Widget())
    page.add_widget(left)
    page.add_widget(right)

    def update(s):
        t_noz.value_label.text = bv.temp_row(s.get("nozzle"), 0)[0]
        t_bed.value_label.text = bv.temp_row(s.get("bed"), 0)[0]
        t_ch.value_label.text = bv.temp_row(s.get("chamber"), 0)[0]
    update(snap)
    return page, update


def fault_page(colors, snap, camera, actions):
    """``actions``: resume(), stop(), details()."""
    page = BoxLayout(orientation="horizontal", spacing=dp(12))
    left = BoxLayout(orientation="vertical", size_hint_x=None, width=dp(360), spacing=dp(10))
    camera.size_hint, camera.pos_hint = (None, None), {}
    camera.size = (dp(360), dp(202))
    left.add_widget(camera)
    job = card(colors, padding=(dp(14), dp(10)), spacing=dp(3), size_hint_y=None,
               height=dp(66), radius=dp(14))
    name = label("", colors, size=16, extra=True, shorten=True, size_hint_y=None, height=dp(22))
    sub = label("", colors, size=13, color="muted", bold=True, shorten=True,
                size_hint_y=None, height=dp(20))
    job.add_widget(name)
    job.add_widget(sub)
    active = snap.get("gcode_state") in bv.ACTIVE_STATES
    if active:
        left.add_widget(job)
    left.add_widget(Widget())

    right = BoxLayout(orientation="vertical", spacing=dp(10))
    warn = colors["warn"]
    head, body = bv.fault_lines(snap)
    box = card(colors, fill=with_alpha(warn, 0.12), padding=(dp(16), dp(16), dp(16), dp(14)),
               spacing=dp(10), size_hint_y=None)
    top = BoxLayout(orientation="horizontal", size_hint_y=None, height=dp(34), spacing=dp(10))
    top.add_widget(KitGlyphTile(size=(dp(34), dp(34)), pos_hint={"center_y": 0.5},
                                glyph=glyph("warning"), fill_color=with_alpha(warn, 0.18),
                                glyph_color=warn))
    top.add_widget(label("THE PRINTER STOPPED" if snap.get("gcode_state") == "PAUSE"
                         else "THE PRINTER SAYS", colors, size=12, color=warn, extra=True))
    box.add_widget(top)
    parts = [top]
    for text, size, color, extra in ((head, 20, "text", True), (body, 14, "text", False),
                                     (bv.fault_meta(snap), 12, "muted", False)):
        if not text:
            continue
        lbl = Label(text=text, font_name="NunitoExtraBold" if extra else "Nunito",
                    bold=not extra, font_size=sp(size),
                    color=colors[color] if color != "text" or extra else
                    blend(colors["muted"], colors["text"], 0.6),
                    halign="left", valign="top", size_hint_y=None, line_height=1.15)
        lbl.bind(width=lambda w, v: setattr(w, "text_size", (v, None)),
                 texture_size=lambda w, t: setattr(w, "height", t[1]))
        box.add_widget(lbl)
        parts.append(lbl)

    def fit(*_):
        box.height = dp(30) + sum(p.height for p in parts) + dp(10) * (len(parts) - 1)
    for p in parts:
        p.bind(height=fit)
    fit()
    right.add_widget(box)
    right.add_widget(Widget())
    buttons = BoxLayout(orientation="horizontal", spacing=dp(10), size_hint_y=None, height=dp(52))
    if snap.get("gcode_state") == "PAUSE":
        resume = pill_button(colors, "Resume", glyph("play_arrow"), colors["good"],
                             colors["on_accent"])
        resume.tap_callback = actions["resume"]
        buttons.add_widget(resume)
    if active:
        stop = pill_button(colors, "Stop print...", glyph("stop"),
                           with_alpha(colors["danger"], 0.16), colors["danger"])
        stop.tap_callback = actions["stop"]
        buttons.add_widget(stop)
    if snap.get("alert_more") or not active:
        more = pill_button(colors, "Details", glyph("error_outline"),
                           with_alpha(colors["text"], 0.08), colors["text"])
        more.tap_callback = actions["details"]
        buttons.add_widget(more)
    right.add_widget(buttons)
    page.add_widget(left)
    page.add_widget(right)

    def update(s):
        name.text = s.get("job_name") or "Print"
        sub.text = "Stopped at {}%, {}".format(int(s.get("progress") or 0),
                                               ("layer " + bv.layer_text(s))
                                               if s.get("layer_total") else "getting ready")
        camera.progress = (s.get("progress") or 0) / 100.0
    update(snap)
    return page, update


def message_page(colors, icon, title, text, button=None, on_button=None):
    page = FloatLayout()
    box = BoxLayout(orientation="vertical", size_hint=(None, None), width=dp(460),
                    spacing=dp(10), pos_hint={"center_x": 0.5, "center_y": 0.55})
    tile_row = BoxLayout(size_hint_y=None, height=dp(56))
    tile_row.add_widget(Widget())
    tile_row.add_widget(KitGlyphTile(size=(dp(56), dp(56)), glyph=glyph(icon),
                                     fill_color=with_alpha(hue("devices"), 0.17),
                                     glyph_color=hue("devices", colors, fg=True)))
    tile_row.add_widget(Widget())
    box.add_widget(tile_row)
    box.add_widget(label(title, colors, size=20, extra=True, halign="center",
                         size_hint_y=None, height=dp(30)))
    msg = Label(text=text, font_name="Nunito", bold=True, font_size=sp(14),
                color=colors["muted"], halign="center", valign="top", size_hint_y=None)
    msg.bind(width=lambda w, v: setattr(w, "text_size", (v, None)),
             texture_size=lambda w, t: setattr(w, "height", t[1]))
    box.add_widget(msg)
    if button:
        row = BoxLayout(size_hint_y=None, height=dp(48), padding=(0, dp(4), 0, 0))
        row.add_widget(Widget())
        btn = KitButton(text=button, glyph=glyph("refresh"), fill_color=colors["accent"],
                        label_color=colors["on_accent"])
        btn.tap_callback = on_button
        row.add_widget(btn)
        row.add_widget(Widget())
        box.add_widget(row)

    def fit(*_):
        box.height = sum(c.height for c in box.children) + dp(10) * (len(box.children) - 1)
    msg.bind(height=fit)
    fit()
    page.add_widget(box)
    return page, lambda s: None


# ── Sheets ──────────────────────────────────────────────────────────────────

def sheet_header(colors, title, subtitle, on_close):
    head = BoxLayout(orientation="horizontal", size_hint_y=None, height=dp(64),
                     padding=(dp(20), 0, dp(12), 0), spacing=dp(12))
    head.add_widget(hug(title, colors, size=19))
    sub = label(subtitle, colors, size=13, color="muted", bold=True, shorten=True)
    head.add_widget(sub)
    close = KitCircleButton(glyph=glyph("close"), fill_color=with_alpha(colors["text"], 0.08),
                            label_color=colors["text"], pos_hint={"center_y": 0.5})
    close.tap_callback = on_close
    head.add_widget(close)
    head.subtitle = sub
    return head


class SegOption(KitTap, Label):
    """One option of a segmented control: centred text on its own fill."""


def segmented(colors, labels, index, on_pick, height=dp(38)):
    seg = BoxLayout(orientation="horizontal", size_hint_y=None, height=height + dp(6),
                    spacing=dp(2), padding=dp(3))
    paint(seg, with_alpha(colors["text"], 0.07), (height + dp(6)) / 2.0)
    options = []

    def show(i):
        for j, (opt, bg) in enumerate(options):
            bg.rgba = with_alpha(colors["text"], 0.16) if j == i else CLEAR
            opt.color = colors["text"] if j == i else colors["muted"]

    for i, text in enumerate(labels):
        opt = SegOption(text=text, font_name="NunitoExtraBold", font_size=sp(13),
                        halign="center", valign="middle")
        opt.bind(size=lambda w, sz: setattr(w, "text_size", sz))
        bg = fill(opt, CLEAR, height / 2.0)
        opt.tap_callback = lambda i=i: (show(i), on_pick(i))
        options.append((opt, bg))
        seg.add_widget(opt)
    show(index)
    return seg, show


class ControlsSheet(KitSheet):
    """Speed, fans, light, AI check, pause/resume and stop.

    Callbacks assigned after construction: send(kind, value), on_stop(),
    on_close(). ``update(snap)`` follows the printer while it is open.
    """

    def __init__(self, colors, snap, make_switch, **kw):
        super().__init__(**kw)
        self.colors = c = colors
        self.sheet_color = c["sheet"]
        self.line_color = c["line"]
        self.send = self.on_stop = self.on_close = None
        self._snap = snap
        self.focus_level = snap.get("speed_level") or 2

        head = sheet_header(c, "Controls", "", lambda: self.on_close and self.on_close())
        self._head = head
        body = BoxLayout(orientation="vertical", padding=(dp(20), dp(14), dp(20), dp(18)),
                         spacing=dp(14))
        body.add_widget(kicker("SPEED", c))
        speeds = BoxLayout(orientation="horizontal", spacing=dp(8), size_hint_y=None,
                           height=dp(58))
        self._speed_tiles = []
        for level, name, pct in bv.SPEED_LEVELS:
            tile = KitTapBox(orientation="vertical", padding=(0, dp(9)))
            tile.fill_color = fill(tile, CLEAR, dp(14))
            tile.add_widget(label(name, c, size=15, extra=True, halign="center"))
            tile.add_widget(label(pct, c, size=12, bold=True, halign="center"))
            tile.tap_callback = lambda lv=level: self._pick_speed(lv)
            self._speed_tiles.append((level, tile))
            speeds.add_widget(tile)
        body.add_widget(speeds)

        cols = BoxLayout(orientation="horizontal", spacing=dp(10), size_hint_y=None,
                         height=dp(10) * 2 + dp(18) + 3 * dp(44) + 3 * dp(8))
        fans = card(c, padding=(dp(14), dp(10)), spacing=dp(8))
        fans.add_widget(kicker("FANS", c))
        self._fan_shows = {}
        for key, name in (("part", "Part"), ("aux", "Aux"), ("chamber", "Chamber")):
            row = BoxLayout(orientation="horizontal", size_hint_y=None, height=dp(44),
                            spacing=dp(8))
            row.add_widget(label(name, c, size=13.5, extra=True, size_hint_x=None,
                                 width=dp(66)))
            seg, show = segmented(c, ["Off", "25", "50", "75", "100"],
                                  self._fan_index(snap, key),
                                  lambda i, k=key: self.send and self.send(
                                      "fan", (k, FAN_STEPS[i])), height=dp(32))
            row.add_widget(seg)
            self._fan_shows[key] = show
            fans.add_widget(row)
        cols.add_widget(fans)

        right = BoxLayout(orientation="vertical", spacing=dp(10), size_hint_x=None,
                          width=dp(250))
        self._light_switch = make_switch(bool(snap.get("light_on")),
                                         lambda v: self.send and self.send("light", v))
        right.add_widget(self._switch_row("lightbulb", "#F0D98A", "Chamber light",
                                          self._light_switch))
        xcam = snap.get("xcam") or {}
        self._spaghetti = make_switch(bool(xcam.get("spaghetti_detector")),
                                      lambda v: self.send and self.send(
                                          "xcam", ("spaghetti_detector", v)))
        right.add_widget(self._switch_row("visibility", "#9FD0F0", "Spaghetti check",
                                          self._spaghetti))
        lapse = snap.get("timelapse")
        right.add_widget(self._fact_row("videocam", "#9FD0F0", "Timelapse",
                                        "Recording" if lapse else "Off"))
        right.add_widget(Widget())
        cols.add_widget(right)
        body.add_widget(cols)
        body.add_widget(Widget())

        footer = BoxLayout(orientation="horizontal", spacing=dp(10), size_hint_y=None,
                           height=dp(52))
        self._pause = pill_button(c, "Pause print", glyph("pause"), c["accent"], c["on_accent"])
        self._pause.tap_callback = self._toggle_pause
        stop = pill_button(c, "Stop print...", glyph("stop"), with_alpha(c["danger"], 0.16),
                           c["danger"])
        stop.tap_callback = lambda: self.on_stop and self.on_stop()
        footer.add_widget(self._pause)
        footer.add_widget(stop)
        body.add_widget(footer)

        frame(self, head, body)
        self.update(snap)

    def _switch_row(self, icon, tint, text, switch):
        row = card(self.colors, orientation="horizontal", padding=(dp(14), 0), spacing=dp(12),
                   size_hint_y=None, height=dp(56), radius=dp(14))
        row.add_widget(Label(text=glyph(icon), font_name="MaterialIcons", font_size=sp(20),
                             color=hex_rgba(tint), size_hint_x=None, width=dp(22)))
        row.add_widget(label(text, self.colors, size=14.5, extra=True))
        switch.pos_hint = {"center_y": 0.5}
        row.add_widget(switch)
        return row

    def _fact_row(self, icon, tint, text, value):
        row = card(self.colors, orientation="horizontal", padding=(dp(14), 0), spacing=dp(12),
                   size_hint_y=None, height=dp(56), radius=dp(14))
        row.add_widget(Label(text=glyph(icon), font_name="MaterialIcons", font_size=sp(20),
                             color=hex_rgba(tint), size_hint_x=None, width=dp(22)))
        row.add_widget(label(text, self.colors, size=14.5, extra=True))
        row.add_widget(hug(value, self.colors, size=13, color="muted", extra=False))
        return row

    @staticmethod
    def _fan_index(snap, key):
        pct = (snap.get("fans") or {}).get(key, 0)
        return min(range(len(FAN_STEPS)), key=lambda i: abs(FAN_STEPS[i] - pct))

    def _pick_speed(self, level):
        self.focus_level = level
        self._paint_speeds(level)
        if self.send:
            self.send("speed", level)

    def _paint_speeds(self, level):
        c = self.colors
        for lv, tile in self._speed_tiles:
            on = lv == level
            tile.fill_color.rgba = c["accent"] if on else with_alpha(c["text"], 0.07)
            for child in tile.children:
                child.color = c["on_accent"] if on else c["text"]

    def _toggle_pause(self):
        if not self.send:
            return
        paused = self._snap.get("gcode_state") == "PAUSE"
        self.send("resume" if paused else "pause")

    def knob_turn(self, direction):
        level = max(1, min(4, self.focus_level + direction))
        if level != self.focus_level:
            self._pick_speed(level)

    def update(self, snap):
        self._snap = snap
        self._head.subtitle.text = "{} - {}".format(snap.get("job_name") or "Print",
                                                    bv.job_line(snap))
        self.focus_level = snap.get("speed_level") or self.focus_level
        self._paint_speeds(self.focus_level)
        for key, show in self._fan_shows.items():
            show(self._fan_index(snap, key))
        for switch, on in ((self._light_switch, snap.get("light_on")),
                           (self._spaghetti, (snap.get("xcam") or {}).get("spaghetti_detector"))):
            if on is not None and bool(on) != switch.enabled:
                switch.set_state(bool(on), animate=True, notify=False)
        paused = snap.get("gcode_state") == "PAUSE"
        for child in self._pause.children:
            if isinstance(child, Label) and child.font_name != "MaterialIcons":
                child.text = "Resume" if paused else "Pause print"
            elif isinstance(child, Label):
                child.text = glyph("play_arrow" if paused else "pause")


class CameraSheet(KitSheet):
    def __init__(self, colors, camera, **kw):
        super().__init__(**kw)
        self.colors = colors
        self.sheet_color = colors["sheet"]
        self.line_color = colors["line"]
        self.on_close = None
        head = sheet_header(colors, "Camera", "", lambda: self.on_close and self.on_close())
        body = FloatLayout()
        camera.size_hint = (None, None)
        camera.pos_hint = {"center_x": 0.5, "center_y": 0.5}

        def fit(*_):
            w = min(body.width - dp(40), (body.height - dp(28)) * 16 / 9.0)
            camera.size = (w, w * 9 / 16.0)
        body.bind(size=fit)
        body.add_widget(camera)
        frame(self, head, body)
