"""Shown when a timer finishes (board O).

Rings until handled, counting the time since it went off. Stop, +1 min, +5 min
or Again; the knob moves between them and presses. The screen is ``locked`` like
the task prompt, so nothing navigates away until one is chosen. Timers that
finish meanwhile wait their turn. If another locked screen (a task prompt, a PIN
pad) is up, the announcement waits until it closes.
"""

from collections import deque
from datetime import datetime

from kivy.clock import Clock
from kivy.lang import Builder
from kivy.properties import ColorProperty, NumericProperty, StringProperty

from composites.TimerDrawer.timerparts import INK, TimerButton  # noqa: F401
from interface.pihomescreen import PiHomeScreen
from services.audio.sfx import SFX
from services.timers import timerview as tv
from theme.theme import Theme
from util.configuration import CONFIG
from util.phlog import PIHOME_LOGGER

Builder.load_file("./screens/TimerDone/timerdone.kv")

SOUND = "alert"
QUIET_AFTER_S = 300        # stop ringing after 5 minutes; the screen stays
FOCUS_STOP, FOCUS_ONE, FOCUS_FIVE, FOCUS_AGAIN = range(4)


class TimerDoneScreen(PiHomeScreen):
    _th = Theme()
    bg_color = ColorProperty(_th.get_color(_th.BACKGROUND_PRIMARY))
    text_color = ColorProperty(_th.get_color(_th.TEXT_PRIMARY))
    muted_color = ColorProperty(_th.get_color(_th.TEXT_SECONDARY))
    accent_color = ColorProperty(_th.get_color(_th.ACCENT_PRIMARY))
    ink_color = ColorProperty(INK)

    title = StringProperty("")
    sub = StringProperty("")
    over = StringProperty("+0:00")
    again_text = StringProperty("Again")
    waiting_text = StringProperty("")
    focus = NumericProperty(FOCUS_STOP)

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._queue = deque()
        self._current = None        # (label, duration, on_complete)
        self._finished_at = None
        self._sound = None
        self._tick = None
        self._quiet = None
        self._retry = None

    # ── Announcing ──

    def announce(self, label, duration, on_complete=None):
        self._queue.append((label, duration, on_complete))
        if self._current is None:
            self._show_next()
        else:
            self._update_waiting()

    def _show_next(self, *_):
        self._retry = None
        if not self._queue:
            return
        mgr = self.manager
        cur = mgr.current_screen if mgr else None
        if cur is not None and cur is not self and getattr(cur, "locked", False):
            # A task prompt or PIN pad owns the screen: ask again shortly.
            self._retry = Clock.schedule_once(self._show_next, 3)
            return
        label, duration, on_complete = self._queue.popleft()
        self._current = (label, duration, on_complete)
        self._finished_at = datetime.now()
        self.title = label or "Timer"
        self.sub = "%s timer, finished at %s" % (tv.length(duration), tv.short_time(self._finished_at))
        self.again_text = "Again, " + tv.length(duration)
        self.focus = FOCUS_STOP
        self._update_waiting()
        self._update_over()
        self._ring()
        if self.manager is not None and self.manager.current != self.name:
            self.show()
        self.locked = True

    def _update_waiting(self):
        n = len(self._queue)
        self.waiting_text = "" if not n else ("1 more timer finished" if n == 1 else f"{n} more timers finished")

    def _update_over(self, *_):
        if self._finished_at is None:
            return
        secs = (datetime.now() - self._finished_at).total_seconds()
        self.over = "+" + tv.clock(max(0, secs - 0.999))

    # ── Sound ──

    def _ring(self):
        self._hush()
        try:
            self._sound = SFX.loop(SOUND)
        except Exception as e:
            PIHOME_LOGGER.error(f"Timer done: could not play sound: {e}")
            self._sound = None
        self._quiet = Clock.schedule_once(lambda dt: self._hush(), QUIET_AFTER_S)

    def _hush(self):
        if self._quiet is not None:
            self._quiet.cancel()
            self._quiet = None
        s = self._sound
        self._sound = None
        if s is not None:
            try:
                s.loop = False      # the sound object is shared with SFX.play
                s.stop()
            except Exception:
                pass

    # ── Lifecycle ──

    def on_enter(self, *args):
        super().on_enter(*args)
        super().on_config_update(CONFIG)
        if self._tick is None:
            self._tick = Clock.schedule_interval(self._update_over, 1)

    def on_leave(self, *args):
        if self._tick is not None:
            self._tick.cancel()
            self._tick = None
        self._hush()
        return super().on_leave(*args)

    def on_touch_down(self, touch):
        self._hush()
        return super().on_touch_down(touch)

    # ── Actions ──

    def _drawer(self):
        from composites.TimerDrawer.timerdrawer import TIMER_DRAWER
        return TIMER_DRAWER

    def _done(self):
        self._hush()
        self._current = None
        self._finished_at = None
        if self._queue:
            self._show_next()
            return
        self.locked = False
        self.go_back()

    def stop(self):
        self._done()

    def add(self, seconds):
        label = self._current[0] if self._current else "Timer"
        self._done()
        self._drawer().create_timer(seconds, label, remember=False)

    def again(self):
        cur = self._current
        self._done()
        if cur:
            self._drawer().create_timer(cur[1], cur[0], cur[2], alert=True)

    def activate(self, index):
        if index == FOCUS_ONE:
            self.add(60)
        elif index == FOCUS_FIVE:
            self.add(300)
        elif index == FOCUS_AGAIN:
            self.again()
        else:
            self.stop()

    # ── Knob ──

    def on_rotary_turn(self, direction, button_pressed):
        self._hush()
        self.focus = (self.focus + (1 if direction > 0 else -1)) % 4
        return True

    def on_rotary_pressed(self):
        self.activate(self.focus)
        return True

    def on_rotary_long_pressed(self):
        self.stop()
        return True
