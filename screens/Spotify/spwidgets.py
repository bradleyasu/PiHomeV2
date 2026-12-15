"""Widgets for the Spotify screen, built in Python from the sheet kit.

The Playing page is built once and updated in place (a progress tick must not
rebuild it); the other pages are rebuilt only when what they show changes, which
the screen decides by comparing a signature first. Words come from the
Kivy-free ``spview.py``; this module only draws them.
"""

from kivy.graphics import Color, Rectangle, RoundedRectangle
from kivy.graphics.texture import Texture
from kivy.metrics import dp, sp
from kivy.properties import (
    ColorProperty, NumericProperty, ObjectProperty, StringProperty,
)
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.floatlayout import FloatLayout
from kivy.uix.gridlayout import GridLayout
from kivy.uix.image import Image
from kivy.uix.label import Label
from kivy.uix.scrollview import ScrollView
from kivy.uix.widget import Widget

from components.Sheet.sheetkit import (
    CLEAR, KitButton, KitGlyphTile, KitSheet, KitTap, glyph, hex_rgba, hue, label, paint,
    with_alpha,
)
from screens.Spotify import spview as sv

GOOD_HUE = "#A8E0B4"


# ── Textures ────────────────────────────────────────────────────────────────

_TEXTURES = {}           # path -> texture, newest last
_TEXTURE_KEEP = 24


def load_texture(path):
    """A cover file as a texture, cached (pages are rebuilt; decoding is not free)."""
    if not path:
        return None
    tex = _TEXTURES.pop(path, None)
    if tex is None:
        try:
            from kivy.core.image import Image as CoreImage
            tex = CoreImage(path).texture
        except Exception:
            return None
    _TEXTURES[path] = tex
    while len(_TEXTURES) > _TEXTURE_KEEP:
        _TEXTURES.pop(next(iter(_TEXTURES)))
    return tex


_GLOW = None


def glow_texture():
    """A soft round falloff (white, alpha 1 at the centre to 0 at the edge)."""
    global _GLOW
    if _GLOW is None:
        n = 64
        buf = bytearray()
        for y in range(n):
            for x in range(n):
                d = (((x - n / 2.0 + 0.5) ** 2 + (y - n / 2.0 + 0.5) ** 2) ** 0.5) / (n / 2.0)
                a = max(0.0, 1.0 - d) ** 1.8
                buf += bytes((255, 255, 255, int(a * 255)))
        _GLOW = Texture.create(size=(n, n), colorfmt="rgba")
        _GLOW.blit_buffer(bytes(buf), colorfmt="rgba", bufferfmt="ubyte")
    return _GLOW


# ── Small pieces ────────────────────────────────────────────────────────────

class TapBox(KitTap, BoxLayout):
    pass


class SpCircle(KitTap, Widget):
    glyph = StringProperty("")
    glyph_size = NumericProperty(sp(21))
    fill_color = ColorProperty([1, 1, 1, 0.1])
    label_color = ColorProperty([1, 1, 1, 1])


class SpCover(Widget):
    """A rounded cover from a local file; a music note until it arrives."""

    source = StringProperty("")
    texture = ObjectProperty(None, allownone=True)
    radius = NumericProperty(dp(12))
    glyph = StringProperty(glyph("music_note"))
    fill_color = ColorProperty([1, 1, 1, 0.08])
    glyph_color = ColorProperty([1, 1, 1, 0.4])

    def on_source(self, _inst, path):
        self.texture = load_texture(path)


class SpVolumeCard(BoxLayout):
    title = StringProperty("VOLUME")
    glyph = StringProperty(glyph("volume_up"))
    value = NumericProperty(0)
    value_text = StringProperty("0")
    hint = StringProperty("Turn for volume. Press to pause.")
    card_color = ColorProperty([0.16, 0.15, 0.14, 1])
    text_color = ColorProperty([1, 1, 1, 1])
    muted_color = ColorProperty([0.7, 0.7, 0.7, 1])
    track_color = ColorProperty([1, 1, 1, 0.14])
    fill_color = ColorProperty([1, 1, 1, 1])

    def on_value(self, _inst, v):
        self.value_text = str(int(v))
        self.glyph = glyph("volume_mute" if v <= 0 else ("volume_down" if v < 50 else "volume_up"))


def media(colors, fg=False):
    return hue("media", colors, fg=fg)


def cover(colors, size, source="", radius=dp(12)):
    w = SpCover(size_hint=(None, None), size=(size, size), radius=radius,
                fill_color=with_alpha(colors["text"], 0.08),
                glyph_color=with_alpha(colors["text"], 0.35))
    w.source = source
    return w


def circle(colors, name, size, kind="plain", glyph_size=None):
    """kind: plain (a quiet button), primary (filled, the media hue), on / off
    (a toggle such as shuffle)."""
    b = SpCircle(size=(size, size), glyph=glyph(name), glyph_size=glyph_size or sp(size * 0.42))
    style_circle(b, colors, kind)
    return b


def style_circle(b, colors, kind):
    if kind == "primary":
        b.fill_color, b.label_color = media(colors), [0.12, 0.10, 0.09, 1]
    elif kind == "on":
        b.fill_color, b.label_color = with_alpha(media(colors), 0.18), media(colors, fg=True)
    elif kind == "off":
        b.fill_color, b.label_color = with_alpha(colors["text"], 0.07), colors["muted"]
    else:
        b.fill_color, b.label_color = with_alpha(colors["text"], 0.10), colors["text"]


def hug(text, colors, size=14, color="text", extra=True):
    lbl = Label(text=text, font_name="NunitoExtraBold" if extra else "Nunito", bold=not extra,
                font_size=sp(size), color=colors[color] if isinstance(color, str) else color,
                size_hint_x=None)
    lbl.bind(texture_size=lambda w, t: setattr(w, "width", t[0]))
    return lbl


def line(text, colors, size=13, color="muted", height=None, extra=False, halign="left"):
    return label(text, colors, size=size, color=color, bold=not extra, extra=extra, shorten=True,
                 shorten_from="right", halign=halign, size_hint_y=None,
                 height=height or dp(size * 1.5))


def wrap(text, colors, size=13.5, color="muted", max_lines=0, extra=False, halign="left"):
    """A label that wraps to its width and grows to its text."""
    lbl = Label(text=text, font_name="NunitoExtraBold" if extra else "Nunito", bold=not extra,
                font_size=sp(size), color=colors[color] if isinstance(color, str) else color,
                halign=halign, valign="top", size_hint_y=None, max_lines=max_lines)
    lbl.bind(width=lambda w, v: setattr(w, "text_size", (v, None)),
             texture_size=lambda w, t: setattr(w, "height", t[1]))
    return lbl


def card(colors, orientation="vertical", padding=(dp(16), dp(12)), spacing=dp(4), rgba=None,
         radius=dp(18), **kw):
    box = BoxLayout(orientation=orientation, padding=padding, spacing=spacing, **kw)
    paint(box, rgba or with_alpha(colors["card"], 0.92), radius)
    return box


def kicker(text, colors, color="muted", right=None):
    row = BoxLayout(size_hint_y=None, height=dp(18), spacing=dp(8))
    row.add_widget(label(text, colors, size=11.5, color=color, extra=True, shorten=True))
    if right:
        row.add_widget(hug(right, colors, size=12.5, color="muted", extra=False))
    return row


def middle(widget):
    widget.pos_hint = {"center_y": 0.5}
    return widget


def centered(widget, height=None):
    row = BoxLayout(size_hint_y=None, height=height or widget.height)
    row.add_widget(Widget())
    row.add_widget(widget)
    row.add_widget(Widget())
    return row


def scroller(content, horizontal=False):
    s = ScrollView(do_scroll_x=horizontal, do_scroll_y=not horizontal, bar_width=dp(3),
                   scroll_type=["bars", "content"])
    if horizontal:
        content.size_hint_x = None
        content.bind(minimum_width=content.setter("width"))
    else:
        content.size_hint_y = None
        content.bind(minimum_height=content.setter("height"))
    s.add_widget(content)
    return s


def fit_height(box, spacing=0):
    """Size a vertical box to its children (which may grow)."""
    def fit(*_):
        kids = box.children
        box.height = (sum(ch.height for ch in kids) + spacing * max(0, len(kids) - 1)
                      + box.padding[1] + box.padding[3])
    for ch in box.children:
        ch.bind(height=fit)
    fit()
    return box


class SegOption(KitTap, Label):
    pass


def segmented(colors, labels, index, on_pick, height=dp(34), font=14):
    seg = BoxLayout(size_hint_y=None, height=height + dp(6), spacing=dp(2), padding=dp(3))
    paint(seg, with_alpha(colors["text"], 0.07), (height + dp(6)) / 2.0)
    options = []

    def show(i):
        for j, (opt, bg) in enumerate(options):
            bg.rgba = colors["text"] if j == i else CLEAR
            opt.color = colors["sheet"] if j == i else colors["muted"]

    for i, text in enumerate(labels):
        opt = SegOption(text=text, font_name="NunitoExtraBold", font_size=sp(font),
                        halign="center", valign="middle")
        opt.bind(size=lambda w, s: setattr(w, "text_size", s))
        with opt.canvas.before:
            bg = Color(*CLEAR)
            shape = RoundedRectangle(radius=[height / 2.0])
        opt.bind(pos=lambda w, v, r=shape: setattr(r, "pos", w.pos),
                 size=lambda w, v, r=shape: setattr(r, "size", w.size))
        opt.tap_callback = lambda i=i: (show(i), on_pick(i))
        options.append((opt, bg))
        seg.add_widget(opt)
    show(index)
    return seg, show


def accent_button(colors, text, icon, cb, height=dp(46)):
    b = KitButton(text=text, glyph=glyph(icon), height=height, fill_color=media(colors),
                  label_color=[0.12, 0.10, 0.09, 1])
    b.tap_callback = cb
    return b


def quiet_button(colors, text, icon, cb, height=dp(46)):
    b = KitButton(text=text, glyph=glyph(icon) if icon else "", height=height,
                  fill_color=with_alpha(colors["text"], 0.10), label_color=colors["text"])
    b.tap_callback = cb
    return b


# ── Seek bar ────────────────────────────────────────────────────────────────

class SeekBar(Widget):
    """A thin bar with a knob; drag or tap to seek. ``on_seek(frac)`` is assigned
    after construction. While dragging, ``value`` follows the finger only."""

    value = NumericProperty(0)

    def __init__(self, colors, **kw):
        super().__init__(**kw)
        self.on_seek = None
        self.dragging = False
        with self.canvas:
            Color(*with_alpha(colors["text"], 0.14))
            self._track = RoundedRectangle(radius=[dp(2)])
            Color(*colors["text"])
            self._fill = RoundedRectangle(radius=[dp(2)])
            self._knob = RoundedRectangle(radius=[dp(8)])
        self.bind(pos=self._draw, size=self._draw, value=self._draw)

    def _draw(self, *_):
        cy = self.center_y
        w = self.width * max(0.0, min(1.0, self.value))
        self._track.pos, self._track.size = (self.x, cy - dp(2)), (self.width, dp(4))
        self._fill.pos, self._fill.size = (self.x, cy - dp(2)), (w, dp(4))
        k = dp(16) if self.dragging else dp(14)
        self._knob.pos, self._knob.size = (self.x + w - k / 2, cy - k / 2), (k, k)
        self._knob.radius = [k / 2]

    def _frac(self, touch):
        return max(0.0, min(1.0, (touch.x - self.x) / float(self.width or 1)))

    def on_touch_down(self, touch):
        hit = self.x - dp(6) <= touch.x <= self.right + dp(6) and abs(touch.y - self.center_y) < dp(18)
        if not hit:
            return super().on_touch_down(touch)
        touch.grab(self)
        self.dragging = True
        self.value = self._frac(touch)
        return True

    def on_touch_move(self, touch):
        if touch.grab_current is self:
            self.value = self._frac(touch)
            return True
        return super().on_touch_move(touch)

    def on_touch_up(self, touch):
        if touch.grab_current is not self:
            return super().on_touch_up(touch)
        touch.ungrab(self)
        self.dragging = False
        self.value = self._frac(touch)
        if self.on_seek:
            self.on_seek(self.value)
        return True


# ── Playing ─────────────────────────────────────────────────────────────────

class PlayingPage(BoxLayout):
    """The cover, song, a seek bar, the controls and what's next. Built once;
    ``update()`` changes it in place, ``tick()`` moves only the progress."""

    def __init__(self, colors, actions, **kw):
        super().__init__(spacing=dp(28), **kw)
        self.colors = c = colors
        self.actions = a = actions           # dict of callbacks
        self._duration = 0

        left = BoxLayout(orientation="vertical", size_hint_x=None, width=dp(330))
        self.cover = cover(c, dp(330), radius=dp(20))
        left.add_widget(self.cover)
        left.add_widget(Widget())
        self.add_widget(left)

        col = BoxLayout(orientation="vertical", padding=(0, dp(6), 0, 0))
        self.kicker = line("", c, size=11.5, color=media(c, fg=True), extra=True, height=dp(18))
        col.add_widget(self.kicker)

        top = BoxLayout(size_hint_y=None, spacing=dp(12), padding=(0, dp(8), 0, 0))
        titles = BoxLayout(orientation="vertical", size_hint_y=None, spacing=dp(4))
        self.title = wrap("", c, size=29, color="text", extra=True, max_lines=2)
        self.artist = line("", c, size=17, color="text", extra=True, height=dp(24))
        self.artist.color = with_alpha(c["text"], 0.82)
        self.album = line("", c, size=14, color="muted", height=dp(20))
        for w in (self.title, self.artist, self.album):
            titles.add_widget(w)
        fit_height(titles, dp(4))
        top.add_widget(titles)
        self.like = circle(c, "favorite_border", dp(44), "on")
        self.like.pos_hint = {"top": 1}
        self.like.tap_callback = lambda: a["like"]()
        top.add_widget(self.like)
        titles.bind(height=lambda w, h: setattr(top, "height", h + dp(8)))
        top.height = titles.height + dp(8)
        col.add_widget(top)
        col.add_widget(Widget())

        self.seek = SeekBar(c, size_hint_y=None, height=dp(18))
        self.seek.on_seek = lambda f: a["seek"](f * self._duration)
        col.add_widget(self.seek)
        times = BoxLayout(size_hint_y=None, height=dp(20))
        self.elapsed = hug("0:00", c, size=13, color="muted")
        self.remain = hug("-0:00", c, size=13, color="muted")
        times.add_widget(self.elapsed)
        times.add_widget(Widget())
        times.add_widget(self.remain)
        col.add_widget(times)

        controls = BoxLayout(size_hint_y=None, height=dp(78), padding=(0, 0, 0, 0))
        self.shuffle = circle(c, "shuffle", dp(48), "off")
        self.prev = circle(c, "skip_previous", dp(56), glyph_size=sp(26))
        self.play = circle(c, "pause", dp(78), "primary", glyph_size=sp(36))
        self.next = circle(c, "skip_next", dp(56), glyph_size=sp(26))
        self.repeat = circle(c, "repeat", dp(48), "off")
        for b, key in ((self.shuffle, "shuffle"), (self.prev, "previous"), (self.play, "toggle"),
                       (self.next, "next"), (self.repeat, "repeat")):
            b.tap_callback = (lambda k=key: a[k]())
            middle(b)
        for i, b in enumerate((self.shuffle, self.prev, self.play, self.next, self.repeat)):
            if i:
                controls.add_widget(Widget())
            controls.add_widget(b)
        col.add_widget(Widget(size_hint_y=None, height=dp(12)))
        col.add_widget(controls)
        col.add_widget(Widget(size_hint_y=None, height=dp(16)))

        self.up = TapBox(size_hint_y=None, height=dp(52), padding=(dp(8), 0, dp(14), 0),
                         spacing=dp(12))
        paint(self.up, with_alpha(c["card"], 0.92), dp(16))
        self.up_cover = middle(cover(c, dp(36), radius=dp(8)))
        self.up.add_widget(self.up_cover)
        texts = BoxLayout(orientation="vertical", padding=(0, dp(7)))
        texts.add_widget(line("UP NEXT", c, size=11, color="muted", extra=True, height=dp(16)))
        self.up_line = label("", c, size=14.5, extra=True, shorten=True, markup=True)
        texts.add_widget(self.up_line)
        self.up.add_widget(texts)
        self.up_count = hug("", c, size=13, color="text")
        self.up_count.color = with_alpha(c["text"], 0.8)
        self.up.add_widget(self.up_count)
        self.up.add_widget(Label(text=glyph("chevron_right"), font_name="MaterialIcons",
                                 font_size=sp(18), color=c["muted"], size_hint_x=None, width=dp(16)))
        self.up.tap_callback = lambda: a["queue"]()
        col.add_widget(self.up)
        self.add_widget(col)

    def update(self, svc, names):
        c = self.colors
        st = svc.state
        item = st["item"]
        self._duration = item["duration_ms"]
        self.cover.source = svc.art_path(item["art_url"])
        self.kicker.text = sv.context_line(st, names)
        self.title.text = item["title"]
        self.artist.text = item["artist"]
        self.album.text = item["album"]
        can_like = item["kind"] == "track" and svc.saved is not None
        self.like.opacity = 1 if can_like else 0
        self.like.disabled = not can_like
        self.like.glyph = glyph("favorite" if svc.saved else "favorite_border")
        style_circle(self.like, c, "on" if svc.saved else "off")
        self.play.glyph = glyph(sv.play_icon(st))
        style_circle(self.shuffle, c, "on" if st["shuffle"] else "off")
        self.repeat.glyph = glyph(sv.repeat_icon(st["repeat"]))
        style_circle(self.repeat, c, "off" if st["repeat"] == "off" else "on")
        q = svc.queue
        self.up.opacity = 1 if q else 0
        self.up.disabled = not q
        if q:
            muted = "".join("{:02x}".format(int(v * 255)) for v in c["muted"][:3])
            self.up_line.text = "{}[color={}]  -  {}[/color]".format(
                _esc(q[0]["title"]), muted, _esc(q[0]["artist"]))
            self.up_cover.source = svc.art_path(q[0]["thumb_url"])
            self.up_count.text = "+{}".format(len(q) - 1) if len(q) > 1 else ""
        self.tick(svc.progress_ms())

    def tick(self, ms):
        if self.seek.dragging:
            return
        d = self._duration or 1
        self.seek.value = ms / float(d)
        self.elapsed.text = sv.fmt_ms(ms)
        self.remain.text = "-" + sv.fmt_ms(max(0, d - ms))


def _esc(text):
    return (text or "").replace("&", "&amp;").replace("[", "&bl;").replace("]", "&br;")


# ── Up next ─────────────────────────────────────────────────────────────────

def queue_page(colors, svc, names, actions):
    c = colors
    st = svc.state
    item = st["item"]
    page = BoxLayout(spacing=dp(20))

    left = card(c, size_hint_x=None, width=dp(270), padding=(dp(18), dp(16)), spacing=dp(6))
    left.add_widget(kicker("PLAYING", c))
    left.add_widget(Widget(size_hint_y=None, height=dp(4)))
    left.add_widget(centered(cover(c, dp(170), svc.art_path(item["art_url"]), radius=dp(16))))
    left.add_widget(Widget(size_hint_y=None, height=dp(6)))
    left.add_widget(line(item["title"], c, size=18, color="text", extra=True, height=dp(26),
                         halign="center"))
    left.add_widget(line(item["artist"], c, size=13.5, color="muted", height=dp(20), halign="center"))
    left.add_widget(Widget())
    row = BoxLayout(size_hint_y=None, height=dp(60))
    for i, (name, key, kind, size) in enumerate((("skip_previous", "previous", "plain", dp(48)),
                                                  (sv.play_icon(st), "toggle", "primary", dp(60)),
                                                  ("skip_next", "next", "plain", dp(48)))):
        row.add_widget(Widget())
        b = middle(circle(c, name, size, kind))
        b.tap_callback = (lambda k=key: actions[k]())
        row.add_widget(b)
    row.add_widget(Widget())
    left.add_widget(row)
    page.add_widget(left)

    right = BoxLayout(orientation="vertical", spacing=dp(8))
    ctx = names.get(st.get("context_uri"), "") if st.get("context_type") == "playlist" else ""
    if not ctx and st.get("context_type") == "album":
        ctx = item["album"]
    head = ("NEXT FROM " + ctx.upper()) if ctx else "NEXT UP"
    right.add_widget(kicker(head, c, right="Shuffle on" if st["shuffle"] else None))
    q = svc.queue
    if not q:
        right.add_widget(wrap("Nothing is lined up after this song. Pick something in Library, "
                              "or add songs from your phone.", c, size=14))
        right.add_widget(Widget())
    else:
        rows = BoxLayout(orientation="vertical", spacing=dp(2))
        for i, s in enumerate(q):
            r = BoxLayout(size_hint_y=None, height=dp(54), spacing=dp(12), padding=(dp(4), 0))
            if i == 0:
                paint(r, with_alpha(c["card"], 0.92), dp(12))
            r.add_widget(middle(cover(c, dp(40), svc.art_path(s["thumb_url"]), radius=dp(8))))
            texts = BoxLayout(orientation="vertical", padding=(0, dp(8)))
            texts.add_widget(label(s["title"], c, size=14.5, extra=True, shorten=True))
            texts.add_widget(label(s["artist"], c, size=12.5, color="muted", bold=True, shorten=True))
            r.add_widget(texts)
            r.add_widget(hug(sv.fmt_ms(s["duration_ms"]), c, size=13, color="muted"))
            r.add_widget(Widget(size_hint_x=None, width=dp(6)))
            rows.add_widget(r)
        right.add_widget(scroller(rows))
    page.add_widget(right)
    return page


# ── Library ─────────────────────────────────────────────────────────────────

def reapprove_banner(colors, on_approve):
    c = colors
    b = BoxLayout(size_hint_y=None, height=dp(56), padding=(dp(14), dp(6), dp(8), dp(6)), spacing=dp(12))
    paint(b, with_alpha(media(c), 0.14), dp(16))
    b.add_widget(Label(text=glyph("library_music"), font_name="MaterialIcons", font_size=sp(22),
                       color=media(c, fg=True), size_hint_x=None, width=dp(24)))
    texts = BoxLayout(orientation="vertical")
    texts.add_widget(label("Approve PiHome again", c, size=14.5, extra=True, shorten=True))
    texts.add_widget(label("For playlists and Liked Songs", c, size=12.5,
                           color="muted", bold=True, shorten=True))
    b.add_widget(texts)
    b.add_widget(middle(accent_button(c, "Approve", "qr_code_2", on_approve, height=dp(40))))
    return b


def recent_tile(colors, svc, tile, on_tap, width=None):
    c = colors
    t = TapBox(size_hint_y=None, height=dp(58), padding=(dp(7), 0, dp(12), 0), spacing=dp(10))
    if width:
        t.size_hint_x, t.width = None, width
    paint(t, with_alpha(c["card"], 0.92), dp(14))
    t.add_widget(middle(cover(c, dp(44), svc.art_path(tile["art_url"]), radius=dp(9))))
    texts = BoxLayout(orientation="vertical", padding=(0, dp(9)))
    texts.add_widget(label(tile["title"], c, size=14, extra=True, shorten=True))
    texts.add_widget(label(tile["sub"], c, size=12, color="muted", bold=True, shorten=True))
    t.add_widget(texts)
    t.tap_callback = lambda: on_tap(tile)
    return t


def library_page(colors, svc, on_play, on_liked, on_approve):
    c = colors
    page = BoxLayout(orientation="vertical", spacing=dp(10))
    missing = bool(svc.missing_scopes())
    if missing:
        page.add_widget(reapprove_banner(c, on_approve))

    page.add_widget(kicker("JUMP BACK IN", c, right="Played recently" if svc.recent else None))
    if svc.recent:
        grid = GridLayout(cols=3, spacing=dp(10), size_hint_y=None)
        tiles = svc.recent[:3 if missing else 6]
        for tile in tiles:
            grid.add_widget(recent_tile(c, svc, tile, on_play))
        rows = (len(tiles) + 2) // 3
        grid.height = rows * dp(58) + (rows - 1) * dp(10)
        page.add_widget(grid)
    else:
        page.add_widget(line("Loading what you played lately..." if not missing else
                             "Shown once PiHome is approved again.", c, size=13.5, height=dp(24)))
    page.add_widget(Widget(size_hint_y=None, height=dp(6)))

    n = len(svc.playlists)
    page.add_widget(kicker("YOUR PLAYLISTS", c,
                           right=("{} playlists, swipe for more".format(n) if n > 5 else None)))
    strip = BoxLayout(spacing=dp(14), size_hint_y=None, height=dp(152))
    strip.add_widget(_playlist_tile(c, "", "Liked Songs",
                                    "{} songs".format(svc.liked_total) if svc.liked_total else "Your hearts",
                                    lambda: on_liked(), liked=True))
    for p in svc.playlists:
        strip.add_widget(_playlist_tile(c, svc.art_path(p["art_url"]), p["title"], p["sub"],
                                        lambda p=p: on_play(dict(p, context=True))))
    sc = scroller(strip, horizontal=True)
    sc.size_hint_y, sc.height = None, dp(152)
    sc.bar_width = 0
    page.add_widget(sc)
    page.add_widget(Widget())
    return page


def _playlist_tile(colors, art, title, sub, cb, liked=False):
    c = colors
    t = TapBox(orientation="vertical", size_hint=(None, None), size=(dp(112), dp(152)), spacing=dp(4))
    if liked:
        tile = KitGlyphTile(size_hint=(None, None), size=(dp(112), dp(112)), glyph=glyph("favorite"),
                            fill_color=with_alpha(media(c), 0.22), glyph_color=media(c, fg=True))
    else:
        tile = cover(c, dp(112), art, radius=dp(14))
    t.add_widget(tile)
    t.add_widget(line(title, c, size=13.5, color="text", extra=True, height=dp(18)))
    t.add_widget(line(sub, c, size=11.5, color="muted", height=dp(16)))
    t.tap_callback = cb
    return t


# ── Nothing playing ─────────────────────────────────────────────────────────

def idle_page(colors, svc, on_resume, on_speakers, on_play, on_approve):
    c = colors
    page = BoxLayout(spacing=dp(20))
    left = card(c, size_hint_x=None, width=dp(380), padding=(dp(20), dp(18)), spacing=dp(8))
    left.add_widget(kicker("NOTHING PLAYING", c))
    lp = svc.last_played
    dev = svc.last_device.get("name") or ""
    if lp:
        left.add_widget(line("Pick up where you left off", c, size=20, color="text", extra=True,
                             height=dp(30)))
        row = BoxLayout(size_hint_y=None, height=dp(96), spacing=dp(14))
        row.add_widget(middle(cover(c, dp(96), svc.art_path(lp["item"]["art_url"]), radius=dp(14))))
        texts = BoxLayout(orientation="vertical", padding=(0, dp(10)))
        texts.add_widget(label(lp["item"]["title"], c, size=17, extra=True, shorten=True))
        texts.add_widget(label(lp["item"]["artist"], c, size=13.5, color="muted", bold=True,
                               shorten=True))
        sub = lp["context"] + ("  -  " + lp["when"] if lp["when"] else "")
        texts.add_widget(label(sub, c, size=12.5, color="muted", bold=True, shorten=True))
        row.add_widget(texts)
        left.add_widget(row)
    else:
        left.add_widget(line("Play something", c, size=20, color="text", extra=True, height=dp(30)))
        left.add_widget(wrap("Pick a speaker and PiHome picks up where Spotify left off, or "
                             "choose something from Library.", c, size=14))
    left.add_widget(Widget())
    if dev:
        left.add_widget(accent_button(c, "Resume on " + dev[:18], "play_arrow", on_resume))
    left.add_widget(quiet_button(c, "Choose a speaker" if not dev else "Choose another speaker",
                                 "speaker_group", on_speakers))
    left.add_widget(Widget(size_hint_y=None, height=dp(2)))
    left.add_widget(line("Or start something on your phone and it shows here.", c, size=12.5,
                         height=dp(18)))
    page.add_widget(left)

    right = BoxLayout(orientation="vertical", spacing=dp(10))
    missing = bool(svc.missing_scopes())
    if missing:
        right.add_widget(reapprove_banner(c, on_approve))
    if svc.recent:
        right.add_widget(kicker("JUMP BACK IN", c))
        for tile in svc.recent[:4 if missing else 5]:
            right.add_widget(recent_tile(c, svc, tile, on_play))
    right.add_widget(Widget())
    page.add_widget(right)
    return page


# ── Connect ─────────────────────────────────────────────────────────────────

def connect_page(colors, trust_qr, auth_qr, trusted, waiting_text):
    c = colors
    page = BoxLayout(orientation="vertical", spacing=dp(12))
    page.add_widget(kicker("CONNECT SPOTIFY", c, color=media(c, fg=True)))
    page.add_widget(line("Two scans with your phone", c, size=22, color="text", extra=True,
                         height=dp(30)))
    page.add_widget(line("Once, and PiHome stays connected. Use the Spotify account that made the app.",
                         c, size=13.5, height=dp(18)))

    steps = BoxLayout(spacing=dp(16))
    steps.add_widget(_step(c, 1, "Trust PiHome on your phone",
                           "Scan, and allow the warning. iPhone: Show Details, then visit this "
                           "website. Android: Advanced, then Proceed.", trust_qr, done=trusted))
    steps.add_widget(_step(c, 2, "Approve PiHome in Spotify",
                           "Scan, sign in and tap Agree. PiHome asks to see and control what's "
                           "playing, your queue, playlists and Liked Songs.", auth_qr,
                           footer=waiting_text, active=trusted))
    page.add_widget(steps)
    return page


def _step(colors, n, title, text, qr, done=False, active=True, footer=""):
    c = colors
    box = card(c, orientation="horizontal", padding=(dp(16), dp(16)), spacing=dp(16))
    qr_box = BoxLayout(orientation="vertical", size_hint_x=None, width=dp(150))
    frame = FloatLayout(size_hint=(None, None), size=(dp(150), dp(150)))
    paint(frame, [1, 1, 1, 1], dp(12))
    if qr:
        frame.add_widget(Image(source=qr, size_hint=(None, None), size=(dp(138), dp(138)),
                               pos_hint={"center_x": 0.5, "center_y": 0.5}, allow_stretch=True,
                               nocache=True))
    qr_box.add_widget(frame)
    qr_box.add_widget(Widget())
    box.add_widget(qr_box)

    col = BoxLayout(orientation="vertical", spacing=dp(8))
    top = BoxLayout(size_hint_y=None, height=dp(28), spacing=dp(10))
    badge = Label(text=glyph("check") if done else str(n),
                  font_name="MaterialIcons" if done else "NunitoExtraBold", font_size=sp(15),
                  color=[0.12, 0.10, 0.09, 1] if (done or active) else c["text"],
                  size_hint=(None, None), size=(dp(28), dp(28)))
    paint(badge, hex_rgba(GOOD_HUE) if done else (media(c) if active else with_alpha(c["text"], 0.12)),
          dp(14))
    top.add_widget(badge)
    top.add_widget(hug("Done" if done else "STEP {} OF 2".format(n), c, size=12,
                       color=hue("plan", c, fg=True) if done else "muted"))
    top.add_widget(Widget())
    col.add_widget(top)
    col.add_widget(wrap(title, c, size=17, color="text", extra=True))
    col.add_widget(wrap(text, c, size=13))
    col.add_widget(Widget())
    if footer:
        col.add_widget(wrap(footer, c, size=12.5, color=media(c, fg=True), extra=True))
    box.add_widget(col)
    return box


def message_page(colors, icon, title, text):
    c = colors
    page = FloatLayout()
    box = BoxLayout(orientation="vertical", size_hint=(None, None), width=dp(480), spacing=dp(10),
                    pos_hint={"center_x": 0.5, "center_y": 0.55})
    box.add_widget(centered(KitGlyphTile(size=(dp(56), dp(56)), size_hint=(None, None),
                                         glyph=glyph(icon), fill_color=with_alpha(media(c), 0.17),
                                         glyph_color=media(c, fg=True)), dp(56)))
    box.add_widget(label(title, c, size=20, extra=True, halign="center", size_hint_y=None,
                         height=dp(30)))
    box.add_widget(wrap(text, c, size=14, halign="center"))
    fit_height(box, dp(10))
    page.add_widget(box)
    return page


# ── Play on (devices) ───────────────────────────────────────────────────────

def _sheet_frame(sheet, colors):
    sheet.sheet_color = colors["sheet"]
    sheet.line_color = colors["line"]
    card_box = sheet.ids.card
    body = BoxLayout(orientation="vertical", padding=(dp(22), dp(16), dp(22), dp(16)),
                     spacing=dp(12), size_hint=(None, None))
    card_box.add_widget(body)

    def place(*_):
        body.pos, body.size = card_box.pos, card_box.size
    card_box.bind(pos=place, size=place)
    place()
    return body


class PlayOnSheet(KitSheet):
    """Speakers to play on. Callbacks assigned after construction:
    on_close(), on_pick(device)."""

    def __init__(self, colors, **kw):
        super().__init__(**kw)
        self.colors = c = colors
        self.on_close = self.on_pick = None
        self._sig = None
        body = _sheet_frame(self, c)
        head = BoxLayout(size_hint_y=None, height=dp(48), spacing=dp(12))
        head.add_widget(middle(KitGlyphTile(size=(dp(44), dp(44)), size_hint=(None, None),
                                            glyph=glyph("speaker_group"),
                                            fill_color=with_alpha(media(c), 0.17),
                                            glyph_color=media(c, fg=True))))
        titles = BoxLayout(orientation="vertical")
        titles.add_widget(label("Play on", c, size=20, extra=True, shorten=True))
        titles.add_widget(label("Speakers and devices with Spotify open, on any network", c, size=13.5,
                                color="muted", bold=True, shorten=True))
        head.add_widget(titles)
        close = SpCircle(size=(dp(40), dp(40)), glyph=glyph("close"), glyph_size=sp(19),
                         fill_color=with_alpha(c["text"], 0.10), label_color=c["text"])
        close.pos_hint = {"center_y": 0.5}
        close.tap_callback = lambda: self.on_close and self.on_close()
        head.add_widget(close)
        body.add_widget(head)
        self.rows = BoxLayout(orientation="vertical", spacing=dp(8))
        body.add_widget(scroller(self.rows))
        body.add_widget(line("Not listed? Open Spotify on it once so it wakes up. This list updates "
                             "while it is open.", c, size=12.5, height=dp(20)))

    def fill(self, devices, loading):
        sig = (tuple((d["id"], d["active"], d["volume"]) for d in devices), loading)
        if sig == self._sig:
            return
        self._sig = sig
        c = self.colors
        self.rows.clear_widgets()
        if not devices:
            self.rows.add_widget(line("Looking for speakers..." if loading else
                                      "No speakers right now. Open Spotify on a phone, computer "
                                      "or speaker.", c, size=14, height=dp(40)))
            return
        for d in devices:
            r = BoxLayout(size_hint_y=None, height=dp(62), padding=(dp(12), 0, dp(10), 0), spacing=dp(12))
            paint(r, with_alpha(media(c), 0.12) if d["active"] else with_alpha(c["text"], 0.06), dp(16))
            r.add_widget(middle(KitGlyphTile(size=(dp(38), dp(38)), size_hint=(None, None),
                                             glyph=glyph(d["icon"]),
                                             fill_color=with_alpha(media(c), 0.17 if d["active"] else 0.10),
                                             glyph_color=media(c, fg=True) if d["active"] else c["muted"])))
            texts = BoxLayout(orientation="vertical", padding=(0, dp(11)))
            texts.add_widget(label(d["name"], c, size=15, extra=True, shorten=True))
            texts.add_widget(label("Playing here" if d["active"] else d["kind"], c, size=12.5,
                                   color=hue("plan", c, fg=True) if d["active"] else "muted",
                                   bold=True, shorten=True))
            r.add_widget(texts)
            if d["active"]:
                if d["volume"] is not None:
                    r.add_widget(Label(text=glyph("volume_up"), font_name="MaterialIcons",
                                       font_size=sp(18), color=c["muted"], size_hint_x=None, width=dp(20)))
                    r.add_widget(hug(str(d["volume"]), c, size=15))
                    r.add_widget(Widget(size_hint_x=None, width=dp(6)))
            elif d["restricted"]:
                r.add_widget(hug("Can't control", c, size=12.5, color="muted", extra=False))
            else:
                b = quiet_button(c, "Play here", "", lambda d=d: self.on_pick and self.on_pick(d),
                                 height=dp(40))
                r.add_widget(middle(b))
            self.rows.add_widget(r)
