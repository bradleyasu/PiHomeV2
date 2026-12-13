"""Timers (boards M and N).

Two views in one screen:

* ``list`` (M): the timer that finishes next, big, with Pause, +1 min and
  cancel; the rest beside it (tap one to make it the big one), and past timers
  to start again. Knob: turn picks a timer, press pauses or resumes, hold adds a
  minute.
* ``new`` (N): one big duration set with -/+, quick lengths or the knob, an
  optional name, and past timers that start in one tap. Knob: turn changes the
  time, press starts it, hold goes back.

The screen opens on ``new`` when nothing is running, or when the pill's tray
asked for it (``start_in_new``). Timers live in ``TIMER_DRAWER``.
"""

from datetime import datetime

from kivy.clock import Clock
from kivy.lang import Builder
from kivy.metrics import dp
from kivy.properties import (BooleanProperty, ColorProperty, NumericProperty,
                             ObjectProperty, OptionProperty, StringProperty)
from kivy.uix.behaviors import ButtonBehavior
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.label import Label

from components.Keyboard.keyboard import PiTextInput  # noqa: F401  (kv)
from composites.TimerDrawer.timerdrawer import TIMER_DRAWER
from composites.TimerDrawer.timerparts import INK, TimerButton, TimerRing, time_color, tone_color  # noqa: F401
from interface.pihomescreen import PiHomeScreen
from services.timers import timerview as tv
from services.timers.recents import TIMER_RECENTS
from theme.theme import Theme
from util.configuration import CONFIG

Builder.load_file("./screens/Timers/TimerScreen.kv")

PAST_ROWS = 5
AGAIN_CHIPS = 3


class TsRow(ButtonBehavior, BoxLayout):
    """A running timer in the right-hand list."""
    screen = ObjectProperty(None, allownone=True)
    timer = ObjectProperty(None, allownone=True)
    name = StringProperty("")
    sub = StringProperty("")
    time = StringProperty("")
    frac = NumericProperty(1.0)
    tone = ColorProperty([1, 1, 1, 1])
    time_color = ColorProperty([1, 1, 1, 1])

    def refresh(self, now):
        t = self.timer
        left = t.remaining()
        self.name = t.label or ""
        if t.paused:
            self.sub = "Paused"
        else:
            self.sub = tv.event_sub(tv.done_at(left, now), t.on_complete) + (", under a minute" if left < tv.WARN_S else "")
        self.time = tv.clock(left)
        self.frac = left / t.duration if t.duration > 0 else 0
        self.tone = tone_color(left, t.paused)
        self.time_color = time_color(left, t.paused, self.screen.text_color)


class TsPastRow(ButtonBehavior, BoxLayout):
    """A past timer: one tap starts it."""
    screen = ObjectProperty(None, allownone=True)
    name = StringProperty("")
    when = StringProperty("")
    dur = StringProperty("")
    seconds = NumericProperty(0)


class TsChip(ButtonBehavior, Label):
    """A pill that hugs its text (no text_size: its width comes from it)."""
    fill = ColorProperty([1, 1, 1, 0.06])


class TimerScreen(PiHomeScreen):
    _th = Theme()
    bg_color = ColorProperty(_th.get_color(_th.BACKGROUND_PRIMARY))
    header_color = ColorProperty(_th.get_color(_th.BACKGROUND_SECONDARY))
    text_color = ColorProperty(_th.get_color(_th.TEXT_PRIMARY))
    muted_color = ColorProperty(_th.get_color(_th.TEXT_SECONDARY))
    accent_color = ColorProperty(_th.get_color(_th.ACCENT_PRIMARY))
    ring_hole = ColorProperty(_th.get_color(_th.BACKGROUND_PRIMARY))
    ink_color = ColorProperty(INK)

    view = OptionProperty("new", options=["list", "new"])
    count_text = StringProperty("")
    has_others = BooleanProperty(False)
    has_again = BooleanProperty(False)

    # The big card (list view)
    c_badge = StringProperty("FINISHES NEXT")
    c_done_at = StringProperty("")
    c_name = StringProperty("")
    c_time = StringProperty("")
    c_of = StringProperty("")
    c_frac = NumericProperty(1.0)
    c_tone = ColorProperty([1, 1, 1, 1])
    c_time_color = ColorProperty([1, 1, 1, 1])
    c_paused = BooleanProperty(False)

    # New timer
    n_secs = NumericProperty(300)
    n_dur = StringProperty("5:00")
    n_unit = StringProperty("minutes : seconds")
    n_done_at = StringProperty("")
    has_past = BooleanProperty(False)

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.start_in_new = False
        self._selected = None
        self._rows = []
        self._tick = None
        self._bound = False

    # ── Theme ──

    def on_config_update(self, config):
        super().on_config_update(config)
        self._theme_extras()

    def _theme_extras(self):
        bg, a = self.bg_color, self.accent_color
        self.ring_hole = [bg[0] * 0.9 + a[0] * 0.1, bg[1] * 0.9 + a[1] * 0.1, bg[2] * 0.9 + a[2] * 0.1, 1]

    # ── Lifecycle ──

    def on_kv_post(self, *_):
        # kv ids are weak proxies: hold the real widgets, or the view that is
        # out of the tree gets garbage-collected.
        self._views = {"list": self.ids.list_view.__self__, "new": self.ids.new_view.__self__}
        self.ids.body.remove_widget(self.ids.list_view)
        self._on_view()

    def on_enter(self, *args):
        super().on_enter(*args)
        super().on_config_update(CONFIG)
        self._theme_extras()
        if not self._bound:
            TIMER_DRAWER.bind(revision=self._on_revision)
            self._bound = True
        want_new = self.start_in_new or not TIMER_DRAWER.timers
        self.start_in_new = False
        self._selected = None
        if want_new:
            self._reset_new()
        self.view = "new" if want_new else "list"
        self._on_view()
        if self._tick is None:
            self._tick = Clock.schedule_interval(lambda dt: self._live(), 1)

    def on_pre_leave(self, *args):
        if self._bound:
            TIMER_DRAWER.unbind(revision=self._on_revision)
            self._bound = False
        if self._tick is not None:
            self._tick.cancel()
            self._tick = None
        if self.ids.name_input.focus:
            self.ids.name_input.focus = False
        return super().on_pre_leave(*args)

    def on_view(self, *_):
        self._on_view()

    def _on_view(self):
        if not hasattr(self, "_views"):
            return
        body = self.ids.body
        want = self._views[self.view]
        if want.parent is None:
            body.clear_widgets()
            body.add_widget(want)
        if self.view == "list":
            self._rebuild_list()
        else:
            self._rebuild_new()

    def _on_revision(self, *_):
        if self.view == "list":
            if not TIMER_DRAWER.timers:
                self._reset_new()
                self.view = "new"
            else:
                self._rebuild_list()

    # ── List view (M) ──

    def _sel(self):
        order = TIMER_DRAWER.ordered()
        if self._selected not in order:
            self._selected = order[0] if order else None
        return self._selected

    def _rebuild_list(self):
        order = TIMER_DRAWER.ordered()
        n = len(order)
        self.count_text = "" if not n else ("1 running" if n == 1 else f"{n} running")
        sel = self._sel()
        box = self.ids.rows
        box.clear_widgets()
        self._rows = []
        for t in order:
            if t is sel:
                continue
            row = TsRow(screen=self, timer=t)
            row.bind(on_release=lambda r: self.select(r.timer))
            box.add_widget(row)
            self._rows.append(row)
        self.has_others = bool(self._rows)
        box.height = len(self._rows) * dp(62)

        chips = self.ids.again_chips
        chips.clear_widgets()
        running = {(t.label or "").lower() for t in order}
        shown = 0
        for e in TIMER_RECENTS.items():
            if e["label"].lower() in running:
                continue
            c = TsChip(text="%s  [color=#%s]%s[/color]" % (e["label"], self._hex(self.muted_color), tv.length(e["seconds"])))
            c.bind(on_release=lambda ch, e=e: self.start_past(e["label"], e["seconds"]))
            chips.add_widget(c)
            shown += 1
            if shown >= AGAIN_CHIPS:
                break
        self.has_again = shown > 0
        self._live()

    @staticmethod
    def _hex(c):
        return "%02x%02x%02x" % tuple(int(max(0, min(1, v)) * 255) for v in c[:3])

    def _live(self):
        if self.view == "new":
            self.n_done_at = tv.done_at(self.n_secs)
            return
        now = datetime.now()
        t = self._sel()
        if t is None:
            return
        left = t.remaining()
        order = TIMER_DRAWER.ordered()
        if t.paused:
            self.c_badge = "PAUSED"
        else:
            self.c_badge = "FINISHES NEXT" if order and order[0] is t else "RUNNING"
        self.c_done_at = "Paused" if t.paused else tv.event_sub(tv.done_at(left, now), t.on_complete)
        self.c_name = t.label or ""
        self.c_time = tv.clock(left)
        self.c_of = "of " + tv.clock(t.duration)
        self.c_frac = left / t.duration if t.duration > 0 else 0
        self.c_tone = tone_color(left, t.paused)
        self.c_time_color = time_color(left, t.paused, self.text_color)
        self.c_paused = t.paused
        for row in self._rows:
            row.refresh(now)

    def select(self, timer):
        self._selected = timer
        self._rebuild_list()

    def toggle_selected(self):
        t = self._sel()
        if t is not None:
            TIMER_DRAWER.toggle(t)

    def add_selected(self, seconds=60):
        t = self._sel()
        if t is not None:
            TIMER_DRAWER.add_time(t, seconds)

    def cancel_selected(self):
        t = self._sel()
        if t is not None:
            self._selected = None
            TIMER_DRAWER.cancel(t)

    # ── New view (N) ──

    def _reset_new(self):
        self.n_secs = 300
        self.ids.name_input.text = ""

    def on_n_secs(self, *_):
        s = int(self.n_secs)
        self.n_dur = tv.clock(s)
        self.n_unit = "hours : minutes : seconds" if s >= 3600 else "minutes : seconds"
        self.n_done_at = tv.done_at(s)
        self._mark_quick()

    def _rebuild_new(self):
        grid = self.ids.quick
        if not grid.children:
            for label, secs in tv.QUICK:
                b = TimerButton(text=label)
                b.secs = secs
                b.bind(on_release=lambda btn: self.set_secs(btn.secs))
                grid.add_widget(b)
        self._mark_quick()
        box = self.ids.past
        box.clear_widgets()
        now = datetime.now()
        items = TIMER_RECENTS.items()[:PAST_ROWS]
        for e in items:
            row = TsPastRow(screen=self, name=e["label"], when=tv.when_used(e["used"], now),
                            dur=tv.length(e["seconds"]), seconds=e["seconds"])
            row.bind(on_release=lambda r: self.start_past(r.name, r.seconds))
            box.add_widget(row)
        self.has_past = bool(items)
        self.n_done_at = tv.done_at(self.n_secs)

    def _mark_quick(self):
        if "quick" not in self.ids:
            return
        for b in self.ids.quick.children:
            on = getattr(b, "secs", None) == int(self.n_secs)
            b.fill = self.accent_color if on else [self.text_color[0], self.text_color[1], self.text_color[2], 0.06]
            b.color = self.ink_color if on else self.text_color

    def set_secs(self, secs):
        self.n_secs = secs

    def step(self, direction):
        self.n_secs = tv.knob_step(int(self.n_secs), direction)

    def start_new(self):
        name = " ".join(self.ids.name_input.text.split())
        if self.ids.name_input.focus:
            self.ids.name_input.focus = False
        timer = TIMER_DRAWER.create_timer(int(self.n_secs), name)
        self._after_start(timer)

    def start_past(self, label, seconds):
        timer = TIMER_DRAWER.create_timer(int(seconds), label)
        self._after_start(timer)

    def _after_start(self, timer):
        self._selected = timer
        self._reset_new()
        self.view = "list"
        self._on_view()

    def new_timer(self):
        self._reset_new()
        self.view = "new"

    def back_from_new(self):
        if self.ids.name_input.focus:
            self.ids.name_input.focus = False
        if TIMER_DRAWER.timers:
            self.view = "list"
        else:
            self.go_back()

    # ── Knob ──

    def on_rotary_turn(self, direction, button_pressed):
        if self.view == "new":
            self.step(1 if direction > 0 else -1)
            return True
        order = TIMER_DRAWER.ordered()
        if order:
            sel = self._sel()
            i = order.index(sel) if sel in order else 0
            self.select(order[(i + (1 if direction > 0 else -1)) % len(order)])
        return True

    def on_rotary_pressed(self):
        if self.view == "new":
            self.start_new()
        else:
            self.toggle_selected()
        return True

    def on_rotary_long_pressed(self):
        if self.view == "new":
            self.back_from_new()
        else:
            self.add_selected(60)
        return True
