"""Running timers: the pill at the top of every screen, and its tray (boards K, L).

At rest the pill is compact: a ring and the time of the timer that finishes
next, plus "+N" for the others. A tap grows it to the full pill (name, time,
+1 min); left alone for IDLE_S it shrinks back, and in a timer's last
URGENT_S seconds it grows on its own. Tapping the full pill opens the
tray: every timer with pause, +1 min and cancel, and a New timer button. The
pill hides on the Timers and Done screens, which show the same timers bigger.

``TIMER_DRAWER`` also owns the timers themselves: creating, pausing, saving them
to ``timers.pihome`` and handing finished ones to the Done screen.

Mounted at the app root (main.py). On the Pi, root-level widgets must stay
simple (see timerparts.py), and rows are only in the tree while the tray is open.
"""

import os
import pickle

from kivy.animation import Animation
from kivy.clock import Clock
from kivy.core.window import Window
from kivy.lang import Builder
from kivy.metrics import dp
from kivy.properties import (BooleanProperty, ColorProperty, NumericProperty,
                             ObjectProperty, StringProperty)
from kivy.uix.behaviors import ButtonBehavior
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.floatlayout import FloatLayout

from composites.TimerDrawer.timerparts import INK, TimerButton, TimerRing, time_color, tone_color  # noqa: F401
from services.audio.sfx import SFX
from services.timers import timerview as tv
from services.timers.recents import TIMER_RECENTS
from services.timers.timer import Timer
from theme.theme import Theme
from util.phlog import PIHOME_LOGGER

Builder.load_file("./composites/TimerDrawer/timerdrawer.kv")

PILL_W, PILL_H = 340, 60
MINI_H = 48              # touch height; the pill drawn inside is 36
TOP_MINI = 4             # puts the drawn pill 8 below the top, centred on the header
IDLE_S = 6.0             # the full pill shrinks back after this long without a touch
TRAY_W = 500
ROW_H, GAP = 72, 6
TOP = 10
# Screens that show the timers their own way: the pill steps aside there.
# Home has its own chip in the weather row (homechip.py), which opens the tray
# anchored under it with open_anchored().
HIDE_ON = ("_home", "_timers", "_timer_done")
DONE_SCREEN = "_timer_done"
TIMERS_SCREEN = "_timers"


class TdPill(ButtonBehavior, BoxLayout):
    drawer = ObjectProperty(None, allownone=True)


class TdMini(ButtonBehavior, BoxLayout):
    drawer = ObjectProperty(None, allownone=True)


class TdTray(BoxLayout):
    drawer = ObjectProperty(None, allownone=True)


class TdRow(BoxLayout):
    drawer = ObjectProperty(None, allownone=True)
    timer = ObjectProperty(None, allownone=True)
    name = StringProperty("")
    time = StringProperty("")
    sub = StringProperty("")
    frac = NumericProperty(1.0)
    tone = ColorProperty([1, 1, 1, 1])
    time_color = ColorProperty([1, 1, 1, 1])
    paused = BooleanProperty(False)

    def refresh(self):
        t = self.timer
        if t is None:
            return
        left = t.remaining()
        self.name = t.label or ""
        self.time = tv.clock(left)
        self.sub = "Paused" if t.paused else tv.event_sub("of " + tv.clock(t.duration), t.on_complete)
        self.frac = left / t.duration if t.duration > 0 else 0
        self.tone = tone_color(left, t.paused)
        self.time_color = time_color(left, t.paused, self.drawer.text_color if self.drawer else (1, 1, 1, 1))
        self.paused = t.paused


class TimerDrawer(FloatLayout):
    cache_file = "timers.pihome"

    expanded = BooleanProperty(False)
    compact = BooleanProperty(True)        # the small pill; False = the full one
    idle_frac = NumericProperty(0.0)       # the full pill's shrink-back bar, 1 -> 0
    revision = NumericProperty(0)          # bumps whenever the set of timers or their state changes

    # The pill
    p_name = StringProperty("")
    p_time = StringProperty("")
    p_frac = NumericProperty(1.0)
    p_tone = ColorProperty([1, 1, 1, 1])
    p_time_color = ColorProperty([1, 1, 1, 1])
    p_more = StringProperty("")
    p_count = StringProperty("")
    count_text = StringProperty("")

    _th = Theme()
    bg_color = ColorProperty(_th.get_color(_th.BACKGROUND_PRIMARY))
    surface_color = ColorProperty(_th.get_color(_th.BACKGROUND_SURFACE))
    border_color = ColorProperty(_th.get_color(_th.BACKGROUND_BORDER))
    text_color = ColorProperty(_th.get_color(_th.TEXT_PRIMARY))
    muted_color = ColorProperty(_th.get_color(_th.TEXT_SECONDARY))
    accent_color = ColorProperty(_th.get_color(_th.ACCENT_PRIMARY))
    ink_color = ColorProperty(INK)

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.size_hint = (None, None)
        self.size = (dp(PILL_W), dp(PILL_H))
        self.pos = (0, Window.height + dp(20))
        self.timers = []
        self._shown = False
        self._content = None
        self._rows = []
        self._screen_bound = False
        self._anchor = None          # (right, top) in window coords while opened from Home's chip
        self._idle_ev = None
        self._apply_theme()
        Clock.schedule_interval(self._tick, 1.0)
        Window.bind(size=lambda *_: self._place(animate=False))

    # ── Theme ──

    def _apply_theme(self):
        th = Theme()
        bg = th.get_color(th.BACKGROUND_PRIMARY)
        self.bg_color = [bg[0], bg[1], bg[2], 0.96]
        s = th.get_color(th.BACKGROUND_SURFACE)
        self.surface_color = [s[0], s[1], s[2], 1]
        self.border_color = th.get_color(th.BACKGROUND_BORDER)
        self.text_color = th.get_color(th.TEXT_PRIMARY)
        self.muted_color = th.get_color(th.TEXT_SECONDARY)
        self.accent_color = th.get_color(th.ACCENT_PRIMARY)
        if self._content is not None:
            self._build()

    def on_config_update(self, config=None):
        self._apply_theme()

    # ── Persistence ──

    def on_parent(self, instance, value):
        if value is not None:
            try:
                self.deserialize()
            except Exception as e:
                PIHOME_LOGGER.error(f"TimerDrawer: could not restore timers: {e}")
            Clock.schedule_once(self._bind_screens, 0)

    def serialize(self):
        try:
            with open(self.cache_file, "wb") as f:
                pickle.dump([t.to_dict() for t in self.timers], f)
        except Exception as e:
            PIHOME_LOGGER.error(f"TimerDrawer: could not save timers: {e}")

    def deserialize(self):
        if not os.path.exists(self.cache_file):
            return
        with open(self.cache_file, "rb") as f:
            saved = pickle.load(f)
        for d in saved:
            t = Timer.from_dict(d)
            if t is not None:
                self.add_timer(t, save=False)
        PIHOME_LOGGER.info(f"TimerDrawer: restored {len(self.timers)} timers")

    # ── The timers ──

    def ordered(self):
        """Running timers soonest first, then paused ones."""
        return sorted(self.timers, key=lambda t: (t.paused, t.remaining()))

    def add_timer(self, timer, save=True):
        self.timers.append(timer)
        timer.add_listener(lambda _e, t=timer: Clock.schedule_once(lambda dt: self._ended(t), 0))
        timer.start()
        self._changed(save)

    def create_timer(self, duration, label, on_complete=None, remember=True, alert=False, id=None):
        """Start a timer. ``remember`` puts named ones on the Start again
        lists; extra time from the Done screen passes False. With an ``id``
        that a running timer already has, that timer is updated instead."""
        return self.start_or_update(duration, label, on_complete, remember, alert, id)[0]

    def start_or_update(self, duration, label, on_complete=None, remember=True, alert=False,
                        id=None):
        """Like create_timer; returns (timer, updated)."""
        duration = max(1, int(duration))
        label = (label or "").strip() or tv.auto_label(duration)
        existing = self.find(id)
        if existing is not None:
            existing.restart(duration, label, on_complete, alert=alert)
            self._changed()
            updated, timer = True, existing
        else:
            timer = Timer(duration, label, on_complete, alert=alert, id=id)
            self.add_timer(timer)
            updated = False
        if remember:
            TIMER_RECENTS.record(label, duration)
        SFX.play("pop")
        return timer, updated

    def find(self, id):
        """The running timer with this id, or None."""
        key = str(id).strip() if id not in (None, "") else None
        if key is None:
            return None
        return next((t for t in self.timers if t.id == key and t.is_running), None)

    def pause(self, timer):
        timer.pause()
        self._changed()

    def resume(self, timer):
        timer.resume()
        self._changed()

    def toggle(self, timer):
        self.resume(timer) if timer.paused else self.pause(timer)

    def add_time(self, timer, seconds=60):
        timer.add_time(seconds)
        self._changed()

    def cancel(self, timer):
        timer.cancel()             # listeners remove it via _ended

    def _ended(self, timer):
        if timer in self.timers:
            self.timers.remove(timer)
        self._changed()
        if timer.finished and not timer.cancelled:
            if tv.is_quiet(timer.on_complete, timer.alert):
                self._report_event(timer)
            else:
                self._announce(timer)

    def _report_event(self, timer):
        """A quiet timer: its event already ran, so just say so."""
        try:
            from util.rulestore import describe_event
            from events.notificationevent import NotificationEvent
            title, desc, level = tv.event_note(timer.label, describe_event(timer.on_complete),
                                               timer.event_ok)
            NotificationEvent(title=title, description=desc, level=level).execute()
        except Exception as e:
            PIHOME_LOGGER.error(f"TimerDrawer: could not report the timer event: {e}")

    def _announce(self, timer):
        try:
            from interface.pihomescreenmanager import PIHOME_SCREEN_MANAGER
            screen = PIHOME_SCREEN_MANAGER.loaded_screens.get(DONE_SCREEN)
            if screen is not None:
                screen.announce(timer.label, timer.duration, timer.on_complete)
                return
        except Exception as e:
            PIHOME_LOGGER.error(f"TimerDrawer: could not show the Done screen: {e}")
        SFX.play("success")

    def _changed(self, save=True):
        if save:
            self.serialize()
        self.revision += 1
        if len(self.timers) == 0:
            self.expanded = False
        self._build()
        self._tick(0)
        self._place()

    # ── Pill and tray ──

    def open_anchored(self, right, top):
        """Open the tray hanging from a point (Home's timer chip)."""
        if not self.timers:
            return
        self._anchor = (right, top)
        if self.expanded:
            self._place(animate=False)
        else:
            self.expanded = True

    # ── Compact and full ──

    def _auto_size(self, urgent):
        """Grow for a timer about to ring; arm the shrink when it isn't."""
        if self.expanded:
            return
        if urgent:
            self._stop_idle()
            if self.compact:
                self.compact = False
        elif not self.compact and self._idle_ev is None:
            self.poke()

    def grow(self):
        """The compact pill was tapped."""
        self.compact = False
        self.poke()

    def poke(self):
        """A touch on the full pill: start the shrink-back wait again."""
        self._stop_idle()
        if self.compact or self.expanded:
            return
        self._idle_ev = Clock.schedule_once(self._shrink, IDLE_S)
        self.idle_frac = 1.0
        Animation(idle_frac=0.0, d=IDLE_S).start(self)

    def _stop_idle(self):
        if self._idle_ev is not None:
            self._idle_ev.cancel()
            self._idle_ev = None
        Animation.cancel_all(self, "idle_frac")
        self.idle_frac = 0.0

    def _shrink(self, _dt):
        self._idle_ev = None
        t = self.primary()
        if t is not None and tv.is_urgent(t.remaining(), t.paused):
            return
        self.compact = True

    def on_compact(self, *_):
        if self.expanded:
            return
        self._build()
        self._tick(0)
        self._place(animate=False)

    def _fit_mini(self, *_):
        if self.compact and not self.expanded and isinstance(self._content, TdMini):
            self.width = self._content.minimum_width
            if self._anchor is None:
                self.x = (Window.width - self.width) / 2.0

    def on_expanded(self, *_):
        if not self.expanded:
            self._stop_idle()
            self.compact = True
        if not self.expanded and self._anchor is not None:
            # Closing a tray opened from Home's chip: vanish, don't slide a pill away.
            self._anchor = None
            Animation.cancel_all(self, "y")
            self.y = Window.height + dp(20)
            self._shown = False
        self._build()
        self._tick(0)
        self._place(animate=False)

    def _build(self):
        """Put the pill or the tray in the tree (never both)."""
        self.clear_widgets()
        self._rows = []
        self._content = None
        if not self.timers:
            return
        if self.expanded:
            tray = TdTray(drawer=self)
            for t in self.ordered():
                row = TdRow(drawer=self, timer=t)
                row.refresh()
                tray.ids.rows.add_widget(row)
                self._rows.append(row)
            n = len(self.timers)
            self.count_text = "1 timer" if n == 1 else f"{n} timers"
            self.size = (dp(TRAY_W), dp(8 + 44 + GAP + n * (ROW_H + GAP) + 44 + 12))
            self._content = tray
        elif self.compact:
            mini = TdMini(drawer=self)
            self._content = mini
            self.size = (dp(120), dp(MINI_H))
            mini.bind(minimum_width=self._fit_mini)
        else:
            self.size = (dp(PILL_W), dp(PILL_H))
            self._content = TdPill(drawer=self)
        self._content.pos = self.pos
        self._content.size = self.size
        self.add_widget(self._content)
        self._fit_mini()

    def on_pos(self, *_):
        if getattr(self, "_content", None) is not None:
            self._content.pos = self.pos

    def on_size(self, *_):
        if getattr(self, "_content", None) is not None:
            self._content.size = self.size

    def _tick(self, _dt):
        if not self.timers:
            return
        order = self.ordered()
        first = order[0]
        left = first.remaining()
        self.p_name = first.label or ""
        self.p_time = tv.clock(left)
        self.p_frac = left / first.duration if first.duration > 0 else 0
        self.p_tone = tone_color(left, first.paused)
        self.p_time_color = time_color(left, first.paused, self.text_color)
        more = len(order) - 1
        self.p_more = f"+{more} more" if more else ""
        self.p_count = f"+{more}" if more else ""
        for row in self._rows:
            row.refresh()
        self._auto_size(tv.is_urgent(left, first.paused))

    def primary(self):
        order = self.ordered()
        return order[0] if order else None

    def pill_add_minute(self):
        t = self.primary()
        if t is not None:
            self.add_time(t, 60)

    def open_new_timer(self):
        self.expanded = False
        try:
            from interface.pihomescreenmanager import PIHOME_SCREEN_MANAGER
            screen = PIHOME_SCREEN_MANAGER.loaded_screens.get(TIMERS_SCREEN)
            if screen is not None:
                screen.start_in_new = True
            PIHOME_SCREEN_MANAGER.goto(TIMERS_SCREEN)
        except Exception as e:
            PIHOME_LOGGER.error(f"TimerDrawer: could not open the Timers screen: {e}")

    # ── Showing and hiding ──

    def _bind_screens(self, _dt):
        if self._screen_bound:
            return
        try:
            from interface.pihomescreenmanager import PIHOME_SCREEN_MANAGER
            PIHOME_SCREEN_MANAGER.bind(current=lambda *_: self._place())
            self._screen_bound = True
        except Exception:
            pass
        self._place()

    def _should_show(self):
        if not self.timers:
            return False
        if self._anchor is not None and self.expanded:
            return True
        try:
            from interface.pihomescreenmanager import PIHOME_SCREEN_MANAGER
            return PIHOME_SCREEN_MANAGER.current not in HIDE_ON
        except Exception:
            return True

    def _place(self, animate=True):
        show = self._should_show()
        if not show and self.expanded:
            self.expanded = False
        if show and self._anchor is not None:
            right, top = self._anchor
            Animation.cancel_all(self, "y")
            self.x = max(dp(8), right - self.width)
            self.y = top - self.height
            self._shown = True
            return
        self.x = (Window.width - self.width) / 2.0
        top = TOP_MINI if (self.compact and not self.expanded) else TOP
        target = Window.height - dp(top) - self.height if show else Window.height + dp(20)
        Animation.cancel_all(self, "y")
        if not animate or show == self._shown:
            self.y = target
        else:
            Animation(y=target, t="out_back" if show else "in_back", d=0.35).start(self)
        self._shown = show

    # ── Touch ──

    def on_touch_down(self, touch):
        if not self._shown:
            return False
        if not self.collide_point(*touch.pos):
            if self.expanded:
                self.expanded = False      # a tap outside closes the tray
                return True
            return False
        if not self.expanded and not self.compact:
            self.poke()
        super().on_touch_down(touch)
        return True

    def on_touch_move(self, touch):
        if self._shown and self.collide_point(*touch.pos):
            super().on_touch_move(touch)
            return True
        return False

    def on_touch_up(self, touch):
        if self._shown and self.collide_point(*touch.pos):
            super().on_touch_up(touch)
            return True
        return False

    # ── Shutdown ──

    def shutdown(self):
        self.serialize()
        for t in self.timers:
            t.is_running = False


TIMER_DRAWER = TimerDrawer()
