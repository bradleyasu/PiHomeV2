"""Small pieces shared by the timer pill, tray, Timers screen and Done screen.

Drawn with RoundedRectangle, Ellipse and Labels only: the pill and tray live at
the app root, where the Pi's GL ES driver has blacked out the screen for richer
widgets (Buttons with images, ScrollViews).
"""

from kivy.lang import Builder
from kivy.properties import BooleanProperty, ColorProperty, NumericProperty, StringProperty
from kivy.uix.behaviors import ButtonBehavior
from kivy.uix.label import Label
from kivy.uix.widget import Widget

from services.timers import timerview as tv
from theme.theme import Theme

Builder.load_file("./composites/TimerDrawer/timerparts.kv")

INK = (0.118, 0.102, 0.090, 1)       # dark text on accent fills


def tone_colors():
    th = Theme()
    return {"normal": th.get_color(th.ACCENT_PRIMARY), "warn": th.get_color(th.ALERT_WARNING),
            "urgent": th.get_color(th.ALERT_DANGER), "paused": th.get_color(th.TEXT_SECONDARY)}


def tone_color(remaining, paused=False):
    return tone_colors()[tv.tone(remaining, paused)]


class TimerRing(Widget):
    """A ring that drains clockwise from 12 o'clock; ``frac`` 1 = full."""
    frac = NumericProperty(1.0)
    color = ColorProperty([1, 0.6, 0.4, 1])
    track = ColorProperty([1, 1, 1, 0.12])
    hole = ColorProperty([0.1, 0.1, 0.1, 1])
    thickness = NumericProperty(4)
    glyph = StringProperty("")
    glyph_size = NumericProperty(18)


class TimerButton(ButtonBehavior, Label):
    """A rounded button; ``round`` makes it a circle for an icon."""
    fill = ColorProperty([1, 1, 1, 0.08])
    under = ColorProperty([0.09, 0.1, 0.11, 1])     # the ground, for the focus halo
    radius = NumericProperty(-1)        # -1: half the height
    focused = BooleanProperty(False)
    accent = ColorProperty([1, 0.6, 0.4, 1])


def time_color(remaining, paused, normal):
    """The countdown's own colour: plain text until under a minute."""
    t = tv.tone(remaining, paused)
    return tone_colors()[t] if t in ("warn", "urgent") else normal
