"""The timer chip on Home (boards P, Q, R).

On Home the timer pill steps aside, and this chip joins the weather pill and
the notification bell in their row, in the same glass: a small ring, the time,
the name, and "+2" for the rest. Tapping it drops the tray from under it.

Drawn inside the Home screen, not at the app root. Ticks only while Home is
showing (``start``/``stop``) and a timer is running.
"""

from kivy.animation import Animation
from kivy.clock import Clock
from kivy.lang import Builder
from kivy.metrics import dp
from kivy.properties import BooleanProperty, ColorProperty, NumericProperty, StringProperty
from kivy.uix.behaviors import ButtonBehavior
from kivy.uix.boxlayout import BoxLayout

from composites.TimerDrawer.timerparts import time_color, tone_color
from services.timers import timerview as tv

Builder.load_file("./composites/TimerDrawer/homechip.kv")

GLASS = (0.08, 0.09, 0.10, 0.55)          # the weather pill's glass
GLASS_BORDER = (1, 1, 1, 0.16)
NOTE = (0.894, 0.918, 0.941, 1)
NAME_MAX = 18      # characters; the row also holds the weather pill and bell


class HomeTimerChip(ButtonBehavior, BoxLayout):
    shown = BooleanProperty(False)
    idle = BooleanProperty(False)       # no timer, and the start button may show now
    time = StringProperty("")
    name = StringProperty("")
    more = StringProperty("")
    has_event = BooleanProperty(False)
    frac = NumericProperty(1.0)
    tone = ColorProperty([1, 1, 1, 1])
    time_color = ColorProperty([1, 1, 1, 1])
    fill_color = ColorProperty(GLASS)
    border_color = ColorProperty(GLASS_BORDER)
    note_color = ColorProperty(NOTE)
    pressed_t = NumericProperty(0)

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._tick = None
        self._bound = False

    @staticmethod
    def _drawer():
        from composites.TimerDrawer.timerdrawer import TIMER_DRAWER
        return TIMER_DRAWER

    def start(self):
        d = self._drawer()
        if not self._bound:
            d.bind(revision=self._on_revision)
            self._bound = True
        if self._tick is None:
            self._tick = Clock.schedule_interval(lambda dt: self.refresh(), 1)
        self.refresh()

    def stop(self):
        if self._bound:
            self._drawer().unbind(revision=self._on_revision)
            self._bound = False
        if self._tick is not None:
            self._tick.cancel()
            self._tick = None

    def _on_revision(self, *_):
        self.refresh()

    def refresh(self):
        d = self._drawer()
        order = d.ordered()
        if not order:
            self.shown = False
            from composites.TimerDrawer.homestart import start_button_allowed
            self.idle = start_button_allowed()
            return
        self.idle = False
        t = order[0]
        left = t.remaining()
        self.time = tv.clock(left)
        name = t.label or ""
        self.name = name if len(name) <= NAME_MAX else name[:NAME_MAX - 3].rstrip() + "..."
        self.more = "+%d" % (len(order) - 1) if len(order) > 1 else ""
        self.has_event = bool(t.on_complete)
        self.frac = left / t.duration if t.duration > 0 else 0
        self.tone = tone_color(left, t.paused)
        self.time_color = time_color(left, t.paused, (1, 1, 1, 1))
        self.shown = True

    def on_release(self):
        if not self.shown or self.opacity < 0.5:     # Home's splash or edit mode
            return
        d = self._drawer()
        if d.expanded:
            d.expanded = False
            return
        right, bottom = self.to_window(self.right, self.y)
        d.open_anchored(right, bottom - dp(8))

    def on_state(self, _inst, state):
        Animation.cancel_all(self, "pressed_t")
        Animation(pressed_t=1 if state == "down" else 0, d=0.08).start(self)
