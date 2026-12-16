"""Context strip: the row of widget chips along the bottom of the Home screen.

Shows up to four chips. Which widgets are placed comes from ``HOME_LAYOUT``
(``services/homelayout``); their values come from ``HOME_WIDGETS``
(``util/homewidgets.py``), drawn through the host-owned templates in
``chip_content()``. Home never imports another screen: a screen that isn't
installed simply never registers a widget.

Chips are created once and reused; a value change only rewrites a chip's
properties. Home calls :meth:`ContextStrip.on_home_visible` /
:meth:`ContextStrip.on_home_hidden` from its own enter/leave so providers only do
work while they are actually on screen.

Edit mode (:meth:`start_editing`): chips sit in fixed slot positions, show a
remove badge and can be dragged to reorder; empty slots become dashed "Add
widget" buttons; tapping a chip asks to replace it. The knob moves a selection,
press picks a chip up (turning then moves it) or opens the picker on an Add slot.
All changes go through ``HOME_LAYOUT`` for the mode being edited.
"""

from kivy.animation import Animation
from kivy.clock import Clock
from kivy.lang import Builder
from kivy.metrics import dp, sp
from kivy.graphics import Color, Ellipse, Line, Rectangle, RoundedRectangle
from kivy.properties import (BooleanProperty, ColorProperty, ListProperty, NumericProperty,
                             ObjectProperty, StringProperty)
from kivy.uix.behaviors import ButtonBehavior
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.floatlayout import FloatLayout
from kivy.uix.label import Label
from kivy.uix.screenmanager import Screen
from kivy.uix.widget import Widget

from services.homelayout.homelayout import HOME_LAYOUT, MAX_SLOTS, LayoutError
from theme.theme import Theme
from util.homewidgets import HOME_WIDGETS, STATUS_NEEDS_SETUP, chip_content, panel_content
from util.phlog import PIHOME_LOGGER

Builder.load_file("./composites/ContextStrip/contextstrip.kv")

# Seconds between re-reads of visible widgets, for time-dependent text
# ("in 12 min", "Now: ..."). Unchanged values cause no redraw.
_TICK_SECONDS = 30
_DRAG_START = dp(16)       # finger travel before a press on a chip becomes a drag
_REMOVE_HIT = dp(40)       # square hit area for the remove badge (top-right)
_HIT_ABOVE = dp(18)        # edit mode: touches this far above/below a chip still hit it
_HIT_BELOW = dp(12)
_SLIDE = 0.14              # seconds for chips to slide aside / settle
_HOLD_S = 0.55             # press this long on a chip to run its declared tap (open the screen)


def _tone_colors():
    th = Theme()
    return {
        "default": th.get_color(th.TEXT_SECONDARY),
        "accent": th.get_color(th.ACCENT_PRIMARY),
        "good": th.get_color(th.ALERT_SUCCESS),
        "warn": th.get_color(th.ALERT_WARNING),
        "danger": th.get_color(th.ALERT_DANGER),
    }


def _accent():
    th = Theme()
    return th.get_color(th.ACCENT_PRIMARY)


def text_on(rgba):
    """White or near-black text, whichever reads on a lead tag of this colour."""
    r, g, b = rgba[:3]
    return [0.1, 0.1, 0.1, 1] if (0.2126 * r + 0.7152 * g + 0.0722 * b) > 0.6 else [1, 1, 1, 1]


def apply_content(chip, content, key_color, tones=None):
    """Fill a HomeChip (or picker preview) from ``chip_content()``'s result."""
    chip.key_text = content["key"]
    chip.value_text = content["value"]
    chip.progress = content["progress"] if content["progress"] is not None else -1
    chip.key_color = key_color
    ring = content.get("ring")
    chip.ring_frac, chip.ring_text = (ring[0], ring[1]) if ring else (-1, "")
    lead = content.get("lead")
    if lead:
        bg = list(lead[1]) if lead[1] else list(key_color[:3]) + [1]
        chip.lead_text, chip.lead_color, chip.lead_fg = lead[0], bg, text_on(bg)
    else:
        chip.lead_text = ""
    chip.spark_points = list(content.get("spark") or [])
    chip.spark_label = content.get("spark_label", "")
    chip.peek_rows = list(content.get("rows") or [])
    chip.peek_actions = list(content.get("actions") or [])
    chip.aside_text = content.get("aside", "")
    chip.aside_strong = bool(content.get("aside_strong"))
    graphic = content.get("graphic")
    if graphic and graphic.get("kind") == "timeline":
        tones = tones or _tone_colors()
        marks = [(f, label, list(rgba) if rgba else list(tones.get(tone) or key_color))
                 for f, label, rgba, tone in graphic["marks"]]
        graphic = dict(graphic, marks=marks)
    chip.graphic = graphic
    chip.graphic_kind = graphic["kind"] if graphic else ""


def _label_texture(text, size, bold=True, max_width=None):
    from kivy.core.text import Label as CoreLabel
    extra = {"text_size": (max_width, None), "shorten": True, "shorten_from": "right"} if max_width else {}
    lbl = CoreLabel(text=text, font_name="NunitoExtraBold" if bold else "NunitoSemiBold",
                    font_size=size, **extra)
    lbl.refresh()
    return lbl.texture


class ChipGraphic(Widget):
    """The body of a graphic template: a timeline, bars, segments or a pair.

    *graphic* is the dict ``chip_content()`` made (timeline mark colours already
    resolved by :func:`apply_content`); *color* is the chip's tone colour.
    """

    graphic = ObjectProperty(None, allownone=True)
    color = ColorProperty([1, 1, 1, 1])

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._textures = {}
        self.bind(pos=self._redraw, size=self._redraw, graphic=self._redraw, color=self._redraw)

    def _tex(self, text):
        tex = self._textures.get(text)
        if tex is None:
            if len(self._textures) > 40:
                self._textures.clear()
            tex = self._textures[text] = _label_texture(text, dp(10.5))
        return tex

    def _redraw(self, *_):
        self.canvas.clear()
        g = self.graphic
        if not g or self.width < dp(20) or self.height < dp(4):
            return
        with self.canvas:
            getattr(self, "_draw_" + g["kind"], lambda g: None)(g)

    def _draw_timeline(self, g):
        x0, w = self.x + dp(5), self.width - dp(10)
        ty = self.y + dp(9)                               # track centre
        Color(1, 1, 1, 0.16)
        RoundedRectangle(pos=(x0, ty - dp(2)), size=(w, dp(4)), radius=[dp(2)])
        if g["shade"] > 0:                                 # e.g. too soon to walk
            Color(1, 1, 1, 0.30)
            RoundedRectangle(pos=(x0, ty - dp(2)), size=(w * g["shade"], dp(4)), radius=[dp(2)])
        n = g["ticks"]
        Color(1, 1, 1, 0.28)
        for i in range(n + 1):
            tx = x0 + w * i / float(n) if n else x0
            Rectangle(pos=(tx - dp(0.5), self.y), size=(dp(1), dp(4)))
        placed = []                                        # label spans, to skip overlaps
        for frac, label, rgba in g["marks"]:
            mx = x0 + w * frac
            Color(0.08, 0.09, 0.10, 1)
            Ellipse(pos=(mx - dp(6.5), ty - dp(6.5)), size=(dp(13), dp(13)))
            Color(*rgba)
            Ellipse(pos=(mx - dp(5), ty - dp(5)), size=(dp(10), dp(10)))
            if not label:
                continue
            tex = self._tex(label)
            lx = max(self.x, min(self.right - tex.width, mx - tex.width / 2))
            if any(lx < b + dp(6) and lx + tex.width > a - dp(6) for a, b in placed):
                continue
            placed.append((lx, lx + tex.width))
            Color(1, 1, 1, 0.92)
            Rectangle(texture=tex, pos=(lx, ty + dp(7)), size=tex.size)

    def _ptex(self, text, size, bold, width=None):
        """A label texture for the pair: its natural width, cut to *width* when wider."""
        key = (text, size, bold)
        tex = self._textures.get(key)
        if tex is None:
            if len(self._textures) > 40:
                self._textures.clear()
            tex = self._textures[key] = _label_texture(text, size, bold)
        if width is not None and tex.width > width:
            ck = (text, size, bold, int(width))
            cut = self._textures.get(ck)
            if cut is None:
                cut = self._textures[ck] = _label_texture(text, size, bold, max_width=max(dp(10), width))
            return cut
        return tex

    def _draw_pair(self, g):
        """Two halves, each a key over a lead tag, a value and a dim note."""
        gap = dp(14)
        hw = (self.width - gap) / 2.0
        for i, h in enumerate(g["halves"]):
            x = self.x + i * (hw + gap)
            key = self._ptex(h["key"], sp(11), True, hw)
            Color(*self.color)
            Rectangle(texture=key, pos=(x, self.top - key.height), size=key.size)
            vy = self.y + dp(1)
            cx = x
            if h["lead"]:
                text, rgba = h["lead"]
                bg = list(rgba) if rgba else list(self.color[:3]) + [1]
                tag = self._ptex(text, sp(11.5), True)
                tw = tag.width + dp(10)
                Color(*bg)
                RoundedRectangle(pos=(cx, vy), size=(tw, dp(20)), radius=[dp(6)])
                Color(*text_on(bg))
                Rectangle(texture=tag, pos=(cx + dp(5), vy + (dp(20) - tag.height) / 2.0), size=tag.size)
                cx += tw + dp(6)
            val = self._ptex(h["value"], sp(15), True, max(dp(10), x + hw - cx))
            Color(1, 1, 1, 1)
            Rectangle(texture=val, pos=(cx, vy + (dp(20) - val.height) / 2.0), size=val.size)
            cx += val.width + dp(6)
            if h["sub"] and x + hw - cx > dp(24):
                sub_t = self._ptex(h["sub"], sp(10.5), False, x + hw - cx)
                Color(1, 1, 1, 0.6)
                Rectangle(texture=sub_t, pos=(cx, vy + (dp(20) - sub_t.height) / 2.0), size=sub_t.size)
            if i == 0:
                Color(1, 1, 1, 0.10)
                Rectangle(pos=(x + hw + gap / 2.0 - dp(0.5), self.y), size=(dp(1), self.height))

    def _draw_track(self, g):
        """A key line (lead tag, key, note on the right) over a row of stops: the
        ones the vehicle passed in its colour, the vehicle, then your stop."""
        top = self.top
        cx = self.x
        lead_rgba = None
        if g["lead"]:
            text, rgba = g["lead"]
            lead_rgba = list(rgba) if rgba else list(self.color[:3]) + [1]
            tag = self._ptex(text, sp(10.5), True)
            tw = tag.width + dp(8)
            Color(*lead_rgba)
            RoundedRectangle(pos=(cx, top - dp(17)), size=(tw, dp(17)), radius=[dp(5)])
            Color(*text_on(lead_rgba))
            Rectangle(texture=tag, pos=(cx + dp(4), top - dp(17) + (dp(17) - tag.height) / 2.0), size=tag.size)
            cx += tw + dp(7)
        note_w = 0
        if g["note"]:
            note = self._ptex(g["note"], sp(13), True)
            note_w = note.width + dp(8)
            Color(1, 1, 1, 1)
            Rectangle(texture=note, pos=(self.right - note.width, top - dp(17) + (dp(17) - note.height) / 2.0),
                      size=note.size)
        key = self._ptex(g["key"], sp(11), True, max(dp(10), self.right - note_w - cx))
        Color(*self.color)
        Rectangle(texture=key, pos=(cx, top - dp(17) + (dp(17) - key.height) / 2.0), size=key.size)

        line = lead_rgba or list(self.color[:3]) + [1]
        n, at = g["stops"], g["at"]
        ty = self.y + dp(9)
        x0, x1 = self.x + dp(6), self.right - dp(10)
        step = (x1 - x0) / float(n - 1)
        bx = x0 + step * at
        Color(0.35, 0.35, 0.36, 1)
        Rectangle(pos=(x0, ty - dp(1)), size=(x1 - x0, dp(2)))
        if bx > x0:
            Color(*line)
            Rectangle(pos=(x0, ty - dp(1.2)), size=(bx - x0, dp(2.4)))
        def ring(x, r, w, rgba):                           # filled discs, no wide Lines
            Color(*rgba)
            Ellipse(pos=(x - r, ty - r), size=(2 * r, 2 * r))
            Color(0.11, 0.11, 0.12, 1)
            Ellipse(pos=(x - r + w, ty - r + w), size=(2 * (r - w), 2 * (r - w)))
        for i in range(n - 1):
            sx = x0 + step * i
            ring(sx, dp(4.5), dp(1.4), line if sx <= bx else (0.55, 0.55, 0.56, 1))
        ring(x1, dp(8), dp(1.6), list(self.color[:3]) + [1])  # your stop
        Color(*self.color[:3], 1)
        Ellipse(pos=(x1 - dp(3.5), ty - dp(3.5)), size=(dp(7), dp(7)))
        Color(0.11, 0.11, 0.12, 1)                          # the vehicle
        Ellipse(pos=(bx - dp(9.5), ty - dp(9.5)), size=(dp(19), dp(19)))
        Color(*line)
        Ellipse(pos=(bx - dp(8), ty - dp(8)), size=(dp(16), dp(16)))
        Color(1, 1, 1, 1)
        Ellipse(pos=(bx - dp(5.8), ty - dp(5.8)), size=(dp(11.6), dp(11.6)))

    def _draw_bars(self, g):
        bars = g["bars"]
        gap = dp(3) if len(bars) <= 24 else dp(1.5)
        bw = (self.width - gap * (len(bars) - 1)) / len(bars)
        if bw < dp(1):
            return
        r, gg, b = self.color[:3]
        for i, v in enumerate(bars):
            Color(r, gg, b, 1 if i == len(bars) - 1 else 0.45)
            h = max(dp(2), self.height * v)
            RoundedRectangle(pos=(self.x + i * (bw + gap), self.y), size=(bw, h),
                             radius=[min(dp(2), bw / 2)] * 2 + [0, 0])

    def _draw_segments(self, g):
        n, gap = g["total"], dp(5)
        sw = (self.width - gap * (n - 1)) / n
        r, gg, b = self.color[:3]
        for i in range(n):
            if i < g["done"]:
                Color(r, gg, b, 0.95)
            elif i == g["done"] and g["active"]:
                Color(r, gg, b, 0.45)
            else:
                Color(1, 1, 1, 0.16)
            RoundedRectangle(pos=(self.x + i * (sw + gap), self.y), size=(sw, self.height),
                             radius=[self.height / 2])


class ChipSpark(Widget):
    """A tiny line of recent values (0..1, oldest first), newest dot on the right."""

    points01 = ListProperty([])
    color = ColorProperty([1, 1, 1, 1])

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.bind(pos=self._redraw, size=self._redraw, points01=self._redraw, color=self._redraw)

    def _redraw(self, *_):
        self.canvas.clear()
        pts = self.points01
        if len(pts) < 2 or self.width < dp(8):
            return
        pad = dp(4)
        h = self.height - 2 * pad
        step = (self.width - dp(3)) / (len(pts) - 1)
        flat = []
        for i, v in enumerate(pts):
            flat += [self.x + i * step, self.y + pad + v * h]
        with self.canvas:
            Color(*self.color)
            Line(points=flat, width=dp(1.3), joint="round", cap="round")
            Ellipse(pos=(flat[-2] - dp(2.5), flat[-1] - dp(2.5)), size=(dp(5), dp(5)))


class PeekRow(BoxLayout):
    lead_text = StringProperty("")
    lead_color = ColorProperty([1, 1, 1, 0.2])
    lead_fg = ColorProperty([1, 1, 1, 1])
    label = StringProperty("")
    value = StringProperty("")


class PeekAction(ButtonBehavior, Label):
    """A round icon button in a peek (a provider's ``actions``)."""

    primary = BooleanProperty(False)


class PeekPill(ButtonBehavior, BoxLayout):
    """A labelled button in a peek (an action with a ``label``): icon + words,
    on a row of its own so Open and Close keep their room."""

    glyph = StringProperty("")
    text = StringProperty("")
    primary = BooleanProperty(False)


class ChipPeek(FloatLayout):
    """A chip opened in place (long-press): its rows, and a button to its screen.
    Mounted in the current Screen (never the app root: that blacks out the Pi)."""

    title = StringProperty("")
    open_text = StringProperty("")
    card_x = NumericProperty(0)
    card_y = NumericProperty(0)
    card_w = NumericProperty(dp(372))
    key_color = ColorProperty([1, 1, 1, 1])
    accent_color = ColorProperty(_accent())

    def __init__(self, on_open=None, on_close=None, **kwargs):
        self._on_open, self._on_close = on_open, on_close
        super().__init__(**kwargs)

    def set_rows(self, rows):
        box = self.ids.rows
        box.clear_widgets()
        for r in rows:
            w = PeekRow(label=r["label"], value=r["value"])
            if r.get("lead"):
                text, color = r["lead"]
                bg = list(color) if color else list(self.key_color[:3]) + [1]
                w.lead_text, w.lead_color, w.lead_fg = text, bg, text_on(bg)
            box.add_widget(w)

    def set_actions(self, actions, on_action):
        """The provider's buttons (previous, pause, next...), left of Open."""
        box = self.ids.actions
        box.clear_widgets()
        pills = self.ids.pills
        pills.clear_widgets()
        for a in actions:
            if a.get("label"):
                btn = PeekPill(glyph=a["glyph"], text=a["label"], primary=a["primary"])
                pills.add_widget(btn)
            else:
                btn = PeekAction(text=a["glyph"], primary=a["primary"])
                box.add_widget(btn)
            btn.bind(on_release=lambda _b, aid=a["id"]: on_action(aid))
        pills.height = dp(48) if pills.children else 0

    def do_open(self):
        if self._on_open:
            self._on_open()

    def close(self):
        if self._on_close:
            self._on_close()

    def on_touch_down(self, touch):
        if not self.ids.card.collide_point(*touch.pos):
            self.close()
            return True
        super().on_touch_down(touch)
        return True

    def on_touch_move(self, touch):
        super().on_touch_move(touch)
        return True

    def on_touch_up(self, touch):
        super().on_touch_up(touch)
        return True


def drop_slot(widths, spacing, x):
    """Where a dragged chip lands among the others (*widths*, left to right) when
    its left edge is *x* (relative to the strip): ``(index, landing_x)``. Works
    for chips of mixed widths. Pure, unit-tested."""
    best, at = 0, 0.0
    pos = 0.0
    for i in range(len(widths) + 1):
        if abs(pos - x) < abs(at - x) or i == 0:
            best, at = i, pos
        if i < len(widths):
            pos += widths[i] + spacing
    return best, at


def drop_index(centers, x):
    """Slot index for a dragged chip whose centre is at *x*. Pure, unit-tested."""
    if not centers:
        return 0
    return min(range(len(centers)), key=lambda i: abs(centers[i] - x))


class HomeChip(ButtonBehavior, BoxLayout):
    """One chip. Every template draws through these few properties."""

    widget_id = StringProperty("")
    key_text = StringProperty("")
    value_text = StringProperty("")
    progress = NumericProperty(-1)          # 0..1, or -1 for no bar
    key_color = ColorProperty([1, 1, 1, 1])

    # Optional payload extras (util/homewidgets.chip_content): none = today's chip
    ring_frac = NumericProperty(-1)         # 0..1, or -1 for no ring
    ring_text = StringProperty("")
    lead_text = StringProperty("")
    lead_color = ColorProperty([1, 1, 1, 0.2])
    lead_fg = ColorProperty([1, 1, 1, 1])
    spark_points = ListProperty([])
    spark_label = StringProperty("")
    peek_rows = ListProperty([])            # rows for the long-press peek
    peek_actions = ListProperty([])         # its buttons: [{"id", "glyph", "primary"}]

    # Graphic templates (timeline, bars, segments): drawn by ChipGraphic
    graphic = ObjectProperty(None, allownone=True)
    graphic_kind = StringProperty("")       # "" for text templates
    aside_text = StringProperty("")         # right of the key: a note, or bars' value
    aside_strong = BooleanProperty(False)
    units = NumericProperty(1)              # strip slots: 2 for a wide widget

    # The strip sits on a photo, so the glass stays dark in both themes.
    fill_color = ColorProperty([0.08, 0.09, 0.10, 0.70])
    border_color = ColorProperty([1, 1, 1, 0.14])
    text_color = ColorProperty([1, 1, 1, 1])
    accent_color = ColorProperty(_accent())

    editing = BooleanProperty(False)
    selected = BooleanProperty(False)       # knob focus in edit mode
    lifted = BooleanProperty(False)         # picked up by the knob or a finger
    flash = NumericProperty(0)              # 1 -> 0 accent ring after a tap acted

    __events__ = ("on_hold",)

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._hold_evt = None
        self._held = False
        self._down_pos = None

    def remove_hit(self, x, y):
        return self.editing and x >= self.right - _REMOVE_HIT and y >= self.top - _REMOVE_HIT + dp(4)

    # ── Hold (outside edit mode): fires on_hold and swallows the release ──

    def on_touch_down(self, touch):
        handled = super().on_touch_down(touch)
        if handled and not self.editing and self.state == "down":
            self._held = False
            self._down_pos = touch.pos
            self._cancel_hold()
            self._hold_evt = Clock.schedule_once(self._fire_hold, _HOLD_S)
        return handled

    def on_touch_move(self, touch):
        p = self._down_pos
        if p and self._hold_evt and (abs(touch.x - p[0]) > dp(12) or abs(touch.y - p[1]) > dp(12)):
            self._cancel_hold()
        return super().on_touch_move(touch)

    def on_touch_up(self, touch):
        self._cancel_hold()
        return super().on_touch_up(touch)

    def _cancel_hold(self):
        if self._hold_evt is not None:
            self._hold_evt.cancel()
            self._hold_evt = None

    def _fire_hold(self, _dt):
        self._hold_evt = None
        if self.state == "down" and not self.editing:
            self._held = True
            self.dispatch("on_hold")

    def on_hold(self):
        pass

    def take_held(self):
        """True once if the press that just ended was a hold (its release is moot)."""
        held, self._held = self._held, False
        return held

    def pulse(self):
        """Brief accent ring: the tap did something."""
        Animation.cancel_all(self, "flash")
        self.flash = 1
        Animation(flash=0, d=0.6, t="out_quad").start(self)


MEDIA_SLOTS = 2          # the Now Playing chip is two slots wide


def shown_ids(placed, media, editing, units=None):
    """Placed widget ids that get a chip. While media plays (outside edit mode)
    the media chip takes two slots, so only the first ones that still fit show.
    *units* maps an id to the slots it takes (default 1)."""
    if not media or editing:
        return list(placed)
    out, free = [], MAX_SLOTS - MEDIA_SLOTS
    for wid in placed:
        u = units(wid) if units else 1
        if u > free:
            break
        out.append(wid)
        free -= u
    return out


def cover_texture(raw_bytes):
    """Decode AirPlay cover art bytes to a Kivy texture (None on failure)."""
    if not raw_bytes:
        return None
    from io import BytesIO
    from kivy.core.image import Image as CoreImage
    buf = BytesIO(raw_bytes)
    try:
        return CoreImage(buf, ext="jpg").texture
    except Exception as e:
        PIHOME_LOGGER.error(f"ContextStrip: cover art decode failed: {e}")
        return None
    finally:
        buf.close()


class MediaChip(ButtonBehavior, BoxLayout):
    """Now Playing (board N1): cover art, source, title and artist."""

    source_text = StringProperty("AIRPLAY")
    title = StringProperty("")
    artist = StringProperty("")
    art_texture = ObjectProperty(None, allownone=True)
    fill_color = ColorProperty([0.08, 0.09, 0.10, 0.62])
    accent_color = ColorProperty(_accent())


class AddSlot(ButtonBehavior, FloatLayout):
    """A dashed empty slot shown in edit mode; opens the widget picker."""

    index = NumericProperty(0)
    selected = BooleanProperty(False)
    accent_color = ColorProperty(_accent())


class ContextStrip(Widget):
    """Lays its chips out itself (not a BoxLayout) so a dragged chip can float on
    top while the others slide aside to show where it will land."""

    spacing = NumericProperty(dp(8))
    # True when nothing is drawn: no chips, no media, not editing (edit mode
    # always shows Add slots). Home drops the clock into the freed corner.
    empty = BooleanProperty(False)

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._chips = []
        for _ in range(MAX_SLOTS):
            chip = HomeChip()
            chip.bind(on_release=self._on_chip_release, on_hold=self._on_chip_hold)
            self._chips.append(chip)
        self._adds = []
        for i in range(MAX_SLOTS):
            slot = AddSlot(index=i)
            slot.bind(on_release=lambda s: self._request_add(s.index))
            self._adds.append(slot)
        self._placed = []
        self._shown = []           # placed ids that currently have a chip
        self._media = False        # Now Playing chip showing
        self._media_chip = MediaChip()
        self._media_chip.bind(on_release=self._on_media_release)
        self._order = []           # widgets left to right (chips, then Add slots)
        self._mode = None          # set while edit mode shows a specific tab
        self._visible = False
        self._tick = None
        self._tones = _tone_colors()
        self._peek = None          # ChipPeek while a chip is opened in place
        self._panel = None         # HomePanel on the wallpaper (attach_panel)
        self._panel_id = None

        # Edit mode state
        self.editing = False
        self._on_add = None        # callback(index) -> open picker to add
        self._on_replace = None    # callback(widget_id) -> open picker to replace
        self._panel_hidden = False  # the placed panel's payload says hide
        self._sel = -1             # selection: slot index, -1 = none shown
        self._lifted = None        # widget id picked up with the knob
        self._drag = None          # {"chip", "touch_x", "chip_x", "moved", "from", "to"}

        self._layout_trigger = Clock.create_trigger(lambda _dt: self.refresh_layout(), 0)
        self.bind(size=self._relayout, pos=self._relayout)
        HOME_WIDGETS.add_listener(self._on_registry)
        HOME_LAYOUT.add_listener(self._layout_trigger)

    # ── The Home panel (one larger card on the wallpaper, driven like a chip) ──

    def attach_panel(self, panel):
        self._panel = panel
        panel.on_tap = lambda: self._chip_action(panel, hold=False)
        panel.on_edit_tap = self._on_panel_edit_tap
        panel.on_remove = lambda: self._panel_id and self._layout_op(
            HOME_LAYOUT.remove, self._panel_id, mode=self._mode)
        panel.on_action = self._on_panel_action
        panel.accent_color = _accent()

    def _on_panel_action(self, action_id):
        """A button along the panel's bottom: run it on the provider, which
        publishes what changed."""
        if self._panel_id and not self.editing:
            HOME_WIDGETS.act(self._panel_id, action_id)

    def _on_panel_edit_tap(self):
        if not self.editing:
            return
        if self._panel_id is None:
            if self._on_add:
                self._on_add("panel")
        elif self._on_replace:
            self._on_replace(self._panel_id)

    def _sync_panel(self):
        try:
            pid = HOME_LAYOUT.panel_id(self._mode)
        except Exception as e:
            PIHOME_LOGGER.error(f"ContextStrip: panel read failed: {e}")
            pid = None
        changed = pid != self._panel_id
        self._panel_id = pid
        panel = self._panel
        if panel is not None:
            panel.widget_id = pid or ""
            panel.editing = self.editing
            panel.empty_slot = self.editing and pid is None
            if changed:
                self._panel_hidden = False
            self._show_panel()
        return changed

    def _show_panel(self):
        """Placed panels show unless their payload asked to hide; edit mode shows
        every one, so a hidden panel can still be removed or swapped."""
        panel = self._panel
        if panel is not None:
            placed = bool(self._panel_id)
            panel.shown = self.editing or (placed and not self._panel_hidden)

    def _visible_ids(self):
        return list(self._shown) + ([self._panel_id] if self._panel_id else [])

    def _draw_panel(self):
        from composites.ContextStrip.homepanel import apply_panel
        entry = HOME_WIDGETS.get(self._panel_id) if self._panel_id else None
        if self._panel is None or entry is None:
            return
        status, payload = HOME_WIDGETS.read(self._panel_id)
        HOME_WIDGETS.remember(self._panel_id, (status, payload))
        content = panel_content(status, payload, entry.label)
        apply_panel(self._panel, content, self._tones)
        if content["hidden"] != self._panel_hidden:
            self._panel_hidden = content["hidden"]
            self._show_panel()

    # ── Layout ──

    def _slot_width(self):
        return max(0, (self.width - self.spacing * (MAX_SLOTS - 1)) / MAX_SLOTS)

    def _span(self, units):
        """Edit-mode width of a widget *units* slots wide."""
        return self._slot_width() * units + self.spacing * (units - 1)

    def _relayout(self, *_):
        self._resize()
        self._place()

    def _resize(self, *_):
        """Chips share the strip's width, but none grows past two slots.

        Four chips get a quarter each; one chip is two slots wide instead of a
        lone quarter-width chip in the corner; two or three fill the strip. In
        edit mode every slot is a quarter, so positions don't jump while editing.
        """
        slot = self._slot_width()
        media = self._media and not self.editing
        self._media_chip.size_hint = (None, None)
        self._media_chip.width = slot * MEDIA_SLOTS + self.spacing * (MEDIA_SLOTS - 1)
        self._media_chip.height = self.height
        self._media_chip.y = self.y
        chips = self._chips[: len(self._shown)]
        if self.editing or media:
            for c in chips:
                c.width = self._span(c.units)
        else:
            # Share the strip by slots taken; none grows past twice its slots.
            total = max(1, sum(c.units for c in chips))
            free = self.width - self.spacing * max(0, len(chips) - 1)
            for c in chips:
                c.width = max(0, min(free * c.units / total, self._span(c.units * 2)))
        for w in self._chips + self._adds:
            w.size_hint = (None, None)
            if isinstance(w, AddSlot):
                w.width = slot
            w.height = self.height
            w.y = self.y

    def _place(self, order=None, animate=False, skip=None):
        """Put widgets in *order* (default: the current order) left to right."""
        x = self.x
        for w in (order if order is not None else self._order):
            if w is not None and w is not skip:
                Animation.cancel_all(w, "x")
                if animate:
                    Animation(x=x, t="out_quad", d=_SLIDE).start(w)
                else:
                    w.x = x
            gap = skip.width if skip is not None else self._slot_width()   # the dragged chip's hole
            x += (w.width if w is not None else gap) + self.spacing

    def refresh_layout(self, force=False):
        """Re-read which widgets are placed; rebind chips only if that changed."""
        try:
            ids = HOME_LAYOUT.placed_ids(self._mode)
            slots = HOME_LAYOUT.slots()
        except Exception as e:
            PIHOME_LOGGER.error(f"ContextStrip: layout read failed: {e}")
            ids, slots = [], MAX_SLOTS
        shown = shown_ids(ids, self._media, self.editing, HOME_WIDGETS.units)
        panel_changed = self._sync_panel()
        if panel_changed and self._visible:
            HOME_WIDGETS.set_visible(self._visible_ids())
        if force or ids != self._placed or shown != self._shown:
            self._drag = None
            self.clear_widgets()
            order = [self._media_chip] if (self._media and not self.editing) else []
            for chip, wid in zip(self._chips, shown):
                chip.widget_id = wid
                chip.units = HOME_WIDGETS.units(wid)
                chip.editing = self.editing
                chip.lifted = (wid == self._lifted)
                order.append(chip)
            if self.editing:
                for n, add in enumerate(self._adds[: max(0, slots - HOME_LAYOUT.used(ids))]):
                    add.index = len(ids) + n
                    order.append(add)
            for w in order:
                self.add_widget(w)
            self._order = order
            self._placed = ids
            self._shown = shown
            self._resize()
            self._place()
            self._apply_selection()
            if self._visible:
                HOME_WIDGETS.set_visible(self._visible_ids())
        # Outside the rebuild branch: the first refresh of an empty layout
        # matches the initial [] state and skips the rebuild.
        self.empty = not self._order
        for wid in self._shown:
            self._draw(wid)
        self._draw_panel()

    def _chip_for(self, widget_id):
        for chip in self._chips[: len(self._shown)]:
            if chip.widget_id == widget_id:
                return chip
        return None

    def _draw(self, widget_id):
        chip = self._chip_for(widget_id)
        entry = HOME_WIDGETS.get(widget_id)
        if chip is None or entry is None:
            return
        status, payload = HOME_WIDGETS.read(widget_id)
        HOME_WIDGETS.remember(widget_id, (status, payload))
        content = chip_content(entry.template, status, payload, entry.label)
        apply_content(chip, content, self._tones.get(content["tone"], self._tones["accent"]), self._tones)

    # ── Registry events (main thread) ──

    def _on_registry(self, kind, ids):
        if kind in ("registered", "unregistered"):
            self._layout_trigger()
            return
        for wid in ids:
            if wid in self._shown:
                self._draw(wid)
            elif wid == self._panel_id:
                self._draw_panel()
        # With no saved layout the default fill depends on status (a widget that
        # finishes setup should appear), so re-derive it.
        if not HOME_LAYOUT.has_saved_layout():
            self._layout_trigger()

    # ── Visibility (called by Home) ──

    def on_home_visible(self):
        self._visible = True
        self.refresh_layout()
        HOME_WIDGETS.set_visible(self._visible_ids())
        if self._tick is None:
            self._tick = Clock.schedule_interval(self._on_tick, _TICK_SECONDS)

    def _on_tick(self, _dt):
        # Picks up a scheduled mode change (cheap: the layout file is cached).
        if not self.editing:
            self.refresh_layout()
        HOME_WIDGETS.refresh_visible()

    def show_mode(self, mode):
        """Show *mode*'s layout (edit mode tabs), or None for the current mode."""
        self._mode = mode
        self._lifted = None
        self.refresh_layout(force=True)

    @property
    def placed(self):
        return list(self._placed)

    def on_home_hidden(self):
        self.close_peek()
        self._visible = False
        HOME_WIDGETS.set_visible([])
        if self._tick is not None:
            self._tick.cancel()
            self._tick = None

    # ── Edit mode (driven by Home) ──

    def start_editing(self, mode, on_add, on_replace):
        self.editing = True
        self._mode = mode
        self._on_add, self._on_replace = on_add, on_replace
        self._sel, self._lifted = -1, None      # no highlight until knob or touch
        self.refresh_layout(force=True)

    def stop_editing(self):
        self.editing = False
        self._mode = None
        self._sel, self._lifted, self._drag = -1, None, None
        self.refresh_layout(force=True)

    def _slots(self):
        """Widgets left to right."""
        return list(self._order)

    def _apply_selection(self):
        slots = self._slots()
        if self.editing and slots and self._sel >= 0:
            self._sel = min(self._sel, len(slots) - 1)
        for i, w in enumerate(slots):
            w.selected = self.editing and i == self._sel

    def knob_turn(self, direction):
        """Move the selection, or the lifted chip, one slot.

        Returns False when turning past the last slot (Home then focuses Done).
        """
        if not self.editing:
            return True
        if self._lifted is not None:
            index = self._placed.index(self._lifted) + direction
            if 0 <= index < len(self._placed):
                self._sel = index
                self._layout_op(HOME_LAYOUT.move, self._lifted, index, mode=self._mode)
            return True
        if self._sel < 0:                       # first turn shows the selection
            self.select(0)
            return True
        if self._sel + direction >= len(self._slots()):
            self.select(-1)
            return False
        self.select(max(0, self._sel + direction))
        return True

    def select(self, index):
        """Set the knob selection; -1 clears it, a large number picks the last slot."""
        self._sel = index
        if index < 0:
            for w in self._slots():
                w.selected = False
            return
        self._apply_selection()

    def knob_press(self):
        """Pick up / drop the selected chip, or open the picker on an Add slot."""
        if not self.editing:
            return
        slots = self._slots()
        if not slots or not (0 <= self._sel < len(slots)):
            return
        target = slots[self._sel]
        if isinstance(target, AddSlot):
            self._request_add(target.index)
            return
        if self._lifted is None:
            self._lifted = target.widget_id
            target.lifted = True
        else:
            for chip in self._chips:
                chip.lifted = False
            self._lifted = None

    def _layout_op(self, fn, *args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except LayoutError as e:
            PIHOME_LOGGER.warn(f"ContextStrip: {e.message}")
        except Exception as e:
            PIHOME_LOGGER.error(f"ContextStrip: layout change failed: {e}")

    def _request_add(self, index):
        if self.editing and self._on_add:
            self._on_add(index)

    # ── Touch (edit mode) ──

    def _hit(self, touch):
        """The slot widget under *touch* in edit mode, with a forgiving margin."""
        x, y = touch.pos
        if not (self.x <= x <= self.right and self.y - _HIT_BELOW <= y <= self.top + _HIT_ABOVE):
            return None
        for w in self._order:
            if w.x - self.spacing / 2 <= x < w.right + self.spacing / 2:
                return w
        return None

    def on_touch_down(self, touch):
        # Hidden (e.g. while Now Playing covers the bottom edge): let touches through.
        if self.opacity < 0.05:
            return False
        if not self.editing:
            return super().on_touch_down(touch)
        target = self._hit(touch)
        if target is None:
            return False
        self.select(self._order.index(target))   # highlight follows the finger
        if isinstance(target, AddSlot):
            self._request_add(target.index)
            return True
        if target.remove_hit(*touch.pos):
            self._layout_op(HOME_LAYOUT.remove, target.widget_id, mode=self._mode)
            return True
        touch.grab(self)
        touch.ud["ph_control_touch"] = True       # not a screen swipe
        start = self._placed.index(target.widget_id)
        self._drag = {"chip": target, "touch_x": touch.x, "chip_x": target.x,
                      "moved": False, "from": start, "to": start}
        return True

    def _preview(self, d):
        """Order with the dragged chip removed and a gap (None) where it would land."""
        chips = [c for c in self._order if isinstance(c, HomeChip) and c is not d["chip"]]
        chips.insert(d["to"], None)
        return chips + [w for w in self._order if isinstance(w, AddSlot)]

    def on_touch_move(self, touch):
        if touch.grab_current is not self:
            return super().on_touch_move(touch) if not self.editing else False
        d = self._drag
        if not d:
            return True
        dx = touch.x - d["touch_x"]
        if not d["moved"]:
            if abs(dx) < _DRAG_START:
                return True
            d["moved"] = True
            d["chip"].lifted = True
            self.remove_widget(d["chip"])          # re-add so it draws on top
            self.add_widget(d["chip"])
        chip = d["chip"]
        others = [c.width for c in self._order if isinstance(c, HomeChip) and c is not chip]
        last = self.x + sum(others) + self.spacing * len(others)
        chip.x = max(self.x, min(last, d["chip_x"] + dx))
        to, _at = drop_slot(others, self.spacing, chip.x - self.x)
        if to != d["to"]:
            d["to"] = to
            self._place(self._preview(d), animate=True, skip=chip)
        return True

    def on_touch_up(self, touch):
        if touch.grab_current is not self:
            return super().on_touch_up(touch) if not self.editing else False
        touch.ungrab(self)
        d, self._drag = self._drag, None
        if not d:
            return True
        chip = d["chip"]
        if not d["moved"]:
            if self._on_replace:
                self._on_replace(chip.widget_id)
            return True
        self._sel = d["to"]

        def settle(*_):
            chip.lifted = False
            if d["to"] != d["from"]:
                self._layout_op(HOME_LAYOUT.move, chip.widget_id, d["to"], mode=self._mode)
            else:
                self._place()
            self._apply_selection()
        others = [c.width for c in self._order if isinstance(c, HomeChip) and c is not chip]
        land = self.x + sum(others[: d["to"]]) + self.spacing * d["to"]
        anim = Animation(x=land, t="out_quad", d=_SLIDE)
        anim.bind(on_complete=settle)
        anim.start(chip)
        return True

    # ── Taps ──

    # ── Now Playing (driven by Home from the AirPlay service) ──

    def show_media(self, title, artist, texture=None, source="AIRPLAY"):
        mc = self._media_chip
        mc.title, mc.artist, mc.source_text = title or "Unknown title", artist or "", source
        if texture is not None or not self._media:
            mc.art_texture = texture
        if not self._media:
            self._media = True
            self.refresh_layout(force=True)

    def set_media_art(self, texture):
        self._media_chip.art_texture = texture

    def hide_media(self):
        if self._media:
            self._media = False
            self._media_chip.art_texture = None
            self.refresh_layout(force=True)

    def _on_media_release(self, *_):
        if self.editing:
            return
        try:
            from interface.pihomescreenmanager import PIHOME_SCREEN_MANAGER
            PIHOME_SCREEN_MANAGER.goto("_speakers")
        except Exception as e:
            PIHOME_LOGGER.error(f"ContextStrip: media tap failed: {e}")

    def _on_chip_release(self, chip):
        if self.editing or chip.take_held():
            return
        self._chip_action(chip, hold=False)

    def _on_chip_hold(self, chip):
        if self.editing:
            return
        if ((chip.peek_rows or chip.peek_actions)
                and HOME_WIDGETS.status_of(chip.widget_id) != STATUS_NEEDS_SETUP):
            self.open_peek(chip)
        else:
            self._chip_action(chip, hold=True)

    # ── Peek: a chip opened in place ──

    @property
    def peek_open(self):
        return self._peek is not None

    def open_peek(self, chip):
        self.close_peek()
        screen = self.parent
        while screen is not None and not isinstance(screen, Screen):
            screen = screen.parent
        if screen is None:
            self._chip_action(chip, hold=True)
            return
        entry = HOME_WIDGETS.get(chip.widget_id)
        tap = (entry.tap or {}) if entry else {}
        label = entry.label if entry else ""
        peek = ChipPeek(on_open=lambda: self._peek_open_screen(chip),
                        on_close=self.close_peek)
        peek.title = (label or chip.key_text).upper()
        peek.key_color = chip.key_color
        if "screen" in tap:
            # With buttons beside it there is room for "Open" only; the title names the screen.
            # Icon buttons share Open's row, so it shortens; labelled ones have their own.
            icons = any(not a.get("label") for a in chip.peek_actions)
            peek.open_text = "Open" if icons else "Open " + (entry.screen_label or label)
        elif tap.get("event"):
            peek.open_text = label or "Run"
        else:
            peek.open_text = ""
        peek.set_rows(chip.peek_rows)
        on_action = lambda aid, wid=chip.widget_id: HOME_WIDGETS.act(wid, aid)
        peek.set_actions(chip.peek_actions, on_action)
        # The provider's next snapshot (after a button) redraws the open peek.
        peek._follow = lambda *_: (peek.set_rows(chip.peek_rows),
                                   peek.set_actions(chip.peek_actions, on_action))
        chip.bind(peek_rows=peek._follow, peek_actions=peek._follow)
        peek._chip = chip
        # The card covers the chip, grows up from the strip, and stays on screen.
        wx, wy = chip.to_window(chip.x, chip.y)
        sx, sy = screen.to_widget(wx, wy)
        peek.card_w = min(screen.width - dp(32), max(dp(372), chip.width))
        peek.card_x = max(dp(16), min(sx, screen.width - dp(16) - peek.card_w))
        peek.card_y = sy
        peek.size_hint = (None, None)       # sized now, not on a later layout pass
        peek.size, peek.pos = screen.size, (0, 0)
        self._peek = peek
        screen.add_widget(peek)

    def close_peek(self):
        if self._peek is not None:
            chip = getattr(self._peek, "_chip", None)
            if chip is not None:
                chip.unbind(peek_rows=self._peek._follow, peek_actions=self._peek._follow)
            if self._peek.parent is not None:
                self._peek.parent.remove_widget(self._peek)
            self._peek = None

    def _peek_open_screen(self, chip):
        self.close_peek()
        self._chip_action(chip, hold=True)

    def _chip_action(self, chip, hold):
        """A tap lets the provider act first (e.g. toggle a light); a hold, or a
        tap the provider declines, runs the widget's declared ``tap``."""
        wid = chip.widget_id
        entry = HOME_WIDGETS.get(wid)
        if entry is None:
            return
        from interface.pihomescreenmanager import PIHOME_SCREEN_MANAGER
        from util.const import _SETTINGS_SCREEN
        try:
            if HOME_WIDGETS.status_of(wid) == STATUS_NEEDS_SETUP:
                settings = PIHOME_SCREEN_MANAGER.loaded_screens.get(_SETTINGS_SCREEN)
                if settings is not None and hasattr(settings, "request_section"):
                    settings.request_section(entry.screen_dir)
                PIHOME_SCREEN_MANAGER.goto(_SETTINGS_SCREEN)
                return
            if not hold and entry.provider is not None and entry.provider.on_tap():
                chip.pulse()
                return
            tap = entry.tap or {}
            if "screen" in tap:
                PIHOME_SCREEN_MANAGER.goto(tap["screen"])
            elif isinstance(tap.get("event"), dict):
                from events.pihomeevent import PihomeEventFactory
                payload = dict(tap["event"])
                event_type = payload.pop("type", None)
                if event_type:
                    PihomeEventFactory.create_event(event_type, **payload).execute()
        except Exception as e:
            PIHOME_LOGGER.error(f"ContextStrip: tap on '{wid}' failed: {e}")

    # ── Theme (reached by the Home screen's on_config_update cascade) ──

    def on_config_update(self, config):
        self._tones = _tone_colors()
        accent = _accent()
        for w in self._chips + self._adds + [self._media_chip]:
            w.accent_color = accent
        for wid in self._shown:
            self._draw(wid)
        if self._panel is not None:
            self._panel.accent_color = accent
            self._draw_panel()
