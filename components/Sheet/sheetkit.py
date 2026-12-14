"""Building blocks for screens in the PiHome design language: pill buttons,
glyph tiles, choice tiles, and a sheet that rises from the bottom.

Used by the Bluetooth screen and the Automations screen (and the shared
ActionPicker). Everything is handed its colours at construction from
``sheet_colors(screen)``, so rebuild on a theme change.
"""

from kivy.clock import Clock
from kivy.lang import Builder
from kivy.metrics import dp, sp
from kivy.properties import (
    BooleanProperty, ColorProperty, NumericProperty, ObjectProperty, StringProperty,
)
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.floatlayout import FloatLayout
from kivy.uix.label import Label
from kivy.uix.widget import Widget

Builder.load_file("./components/Sheet/sheetkit.kv")

CLEAR = (0, 0, 0, 0)
DEVICE_HUE = "#9FD0F0"   # the "devices" category hue, as in the app menu


# ── Colours and icons ───────────────────────────────────────────────────────

def with_alpha(rgba, a):
    return [rgba[0], rgba[1], rgba[2], a]


def hex_rgba(h):
    h = h.lstrip("#")
    return [int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4)] + [1.0]


def glyph(name):
    """MaterialIcons character for an icon name ('' when unknown)."""
    try:
        from components.Toast.toastmodel import icon_glyph
        return icon_glyph(name) or ""
    except Exception:
        return ""


def sheet_colors(screen):
    """The palette a kit widget needs, from a themed screen's colour properties."""
    from theme.theme import Theme
    th = Theme()
    surface = th.get_color(th.BACKGROUND_SURFACE)
    border = th.get_color(th.BACKGROUND_BORDER)
    sheet = th.get_color(th.BACKGROUND_SECONDARY)
    accent = list(screen.accent_color)
    lum = 0.2126 * accent[0] + 0.7152 * accent[1] + 0.0722 * accent[2]
    bg = list(screen.bg_color)
    return {
        "text": list(screen.text_color),
        "muted": list(screen.muted_color),
        "accent": accent,
        "on_accent": [0.12, 0.1, 0.09, 1] if lum > 0.5 else [1, 1, 1, 1],
        "card": [surface[0], surface[1], surface[2], 1.0],
        "line": [border[0], border[1], border[2], 1.0],
        "sheet": [sheet[0], sheet[1], sheet[2], 1.0],
        "good": th.get_color(th.ALERT_SUCCESS),
        "warn": th.get_color(th.ALERT_WARNING),
        "danger": th.get_color(th.ALERT_DANGER),
        "dark": (0.2126 * bg[0] + 0.7152 * bg[1] + 0.0722 * bg[2]) < 0.5,
    }


def hue(name, colors=None, fg=False):
    """A category hue; as a glyph colour on a light theme it is darkened."""
    try:
        from composites.AppMenu.appmodel import CATEGORY_HUES
        rgba = hex_rgba(CATEGORY_HUES.get(name, DEVICE_HUE))
    except Exception:
        rgba = hex_rgba(DEVICE_HUE)
    if fg and colors is not None and not colors["dark"]:
        rgba = [rgba[0] * 0.5, rgba[1] * 0.5, rgba[2] * 0.5, 1]
    return rgba


# ── Widgets ─────────────────────────────────────────────────────────────────

class KitTap:
    """Mixin: ``tap_callback`` on a tap inside the widget (grab-based)."""

    pressed = BooleanProperty(False)
    focused = BooleanProperty(False)
    tap_callback = ObjectProperty(None, allownone=True)

    def on_touch_down(self, touch):
        if not self.collide_point(*touch.pos):
            return super().on_touch_down(touch)
        # Children (a button inside a row) get the first chance.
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


class KitButton(KitTap, BoxLayout):
    text = StringProperty("")
    glyph = StringProperty("")
    font_size = NumericProperty(sp(14.5))
    fill_color = ColorProperty([1, 1, 1, 0.08])
    label_color = ColorProperty([1, 1, 1, 1])
    ring_color = ColorProperty([1, 1, 1, 1])


class KitCircleButton(KitTap, Widget):
    glyph = StringProperty("")
    fill_color = ColorProperty([1, 1, 1, 0.08])
    label_color = ColorProperty([1, 1, 1, 1])


class KitTokenPill(Label):
    fill_color = ColorProperty([1, 1, 1, 0.1])


class KitGlyphTile(Widget):
    glyph = StringProperty("")
    fill_color = ColorProperty([1, 1, 1, 0.1])
    glyph_color = ColorProperty([1, 1, 1, 1])


class KitChoiceTile(KitTap, Widget):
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


class KitKindRow(KitTap, Widget):
    label = StringProperty("")
    glyph = StringProperty("")
    selected = BooleanProperty(False)
    sel_fill = ColorProperty([1, 1, 1, 0.1])
    accent_color = ColorProperty([1, 1, 1, 1])
    tile_color = ColorProperty([1, 1, 1, 0.1])
    hue_color = ColorProperty([1, 1, 1, 1])
    text_color = ColorProperty([1, 1, 1, 1])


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
                bold=bold and not extra, font_size=sp(size),
                color=colors[color] if isinstance(color, str) else color,
                halign=halign, valign=valign, **kw)
    lbl.bind(size=lambda w, s: setattr(w, "text_size", s))
    return lbl


def kicker(text, colors):
    return label(text, colors, size=11, color="muted", extra=True,
                 size_hint_y=None, height=dp(18))


class KitSheet(FloatLayout):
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
