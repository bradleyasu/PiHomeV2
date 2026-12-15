"""The calendar reminder card, shown a set time before an event.

A hidden screen, like the Timer done screen: the calendar service calls
``announce(event, lead, timeout)``, the card shows over a dimmed wallpaper with a
countdown ring, and closes itself after ``timeout`` seconds or on Got it. Remind
me in 5 shows it again five minutes later (if the event hasn't started).
Reminders that come in meanwhile wait their turn. If a locked screen (a task
prompt, a PIN pad, a finished timer) is up, the card waits until it closes.

Knob: turn moves between the two buttons, press chooses, long press is Got it.
"""

from collections import deque
from datetime import datetime

from kivy.clock import Clock
from kivy.lang import Builder
from kivy.metrics import dp
from kivy.properties import ColorProperty, NumericProperty, StringProperty

from components.Sheet.sheetkit import KitButton, hex_rgba, with_alpha
from interface.pihomescreen import PiHomeScreen
from screens.Calendar import calview as cv
from theme.theme import Theme
from util.configuration import CONFIG
from util.phlog import PIHOME_LOGGER

Builder.load_file("./screens/CalendarReminder/calreminder.kv")

SNOOZE_S = 300
SOUND = "notify"
FOCUS_SNOOZE, FOCUS_OK = 0, 1


def _blend(a, b, t):
    return [a[i] * (1 - t) + b[i] * t for i in range(3)] + [1]


class CalendarReminderScreen(PiHomeScreen):
    _th = Theme()
    text_color = ColorProperty(_th.get_color(_th.TEXT_PRIMARY))
    muted_color = ColorProperty(_th.get_color(_th.TEXT_SECONDARY))
    accent_color = ColorProperty(_th.get_color(_th.ACCENT_PRIMARY))
    bg_color = ColorProperty(_th.get_color(_th.BACKGROUND_PRIMARY))
    card_color = ColorProperty([0.13, 0.12, 0.11, 0.95])
    line_color = ColorProperty([1, 1, 1, 0.1])
    ring_color = ColorProperty([0.5, 0.7, 0.94, 1])
    track_color = ColorProperty([0.2, 0.22, 0.25, 1])
    close_color = ColorProperty([1, 1, 1, 0.3])

    kicker = StringProperty("COMING UP")
    title = StringProperty("")
    line = StringProperty("")
    hint = StringProperty("")
    minutes_text = StringProperty("")
    minutes_unit = StringProperty("min")
    ring_frac = NumericProperty(1.0)
    close_frac = NumericProperty(1.0)

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._queue = deque()
        self._current = None          # (event, lead, timeout_s)
        self._shown_at = None
        self._tick = None
        self._retry = None
        self._snoozes = []
        self._focus = FOCUS_OK
        self._buttons = []

    # ── Announcing ──

    def announce(self, ev, lead, timeout_s=600):
        self._queue.append((ev, lead, max(30, int(timeout_s))))
        if self._current is None:
            self._show_next()

    def _show_next(self, *_):
        self._retry = None
        if not self._queue:
            return
        mgr = self.manager
        cur = mgr.current_screen if mgr else None
        if cur is not None and cur is not self and getattr(cur, "locked", False):
            self._retry = Clock.schedule_once(self._show_next, 3)
            return
        self._current = self._queue.popleft()
        self._shown_at = datetime.now()
        self._focus = FOCUS_OK
        self._theme()
        self._update()
        try:
            from services.audio.sfx import SFX
            SFX.play(SOUND)
        except Exception as e:
            PIHOME_LOGGER.error(f"Calendar reminder: no sound: {e}")
        if self.manager is not None and self.manager.current != self.name:
            self.show()

    # ── Drawing ──

    def _theme(self):
        th = Theme()
        self.text_color = th.get_color(th.TEXT_PRIMARY)
        self.muted_color = th.get_color(th.TEXT_SECONDARY)
        self.accent_color = th.get_color(th.ACCENT_PRIMARY)
        sec = th.get_color(th.BACKGROUND_SECONDARY)
        self.card_color = [sec[0], sec[1], sec[2], 0.96]
        border = th.get_color(th.BACKGROUND_BORDER)
        self.line_color = [border[0], border[1], border[2], 1]
        self.close_color = with_alpha(self.text_color, 0.3)
        ev = self._current[0] if self._current else {}
        color = hex_rgba(cv._hex(ev.get("color")))
        dark = (0.2126 * sec[0] + 0.7152 * sec[1] + 0.0722 * sec[2]) < 0.5
        self.ring_color = color if dark else _blend(color, [0, 0, 0], 0.4)
        # Opaque, so the wide ring needs no stencil (see the Pi blackout note).
        self.track_color = _blend(self.card_color, self.ring_color, 0.2)
        self._build_buttons()

    def _build_buttons(self):
        box = self.ids.buttons
        box.clear_widgets()
        snooze = KitButton(text="Remind me in 5", height=dp(50))
        ok = KitButton(text="Got it", height=dp(50))
        snooze.tap_callback = self.snooze
        ok.tap_callback = self.done
        self._buttons = [snooze, ok]
        from kivy.uix.widget import Widget
        box.add_widget(Widget())
        for b in self._buttons:
            box.add_widget(b)
        box.add_widget(Widget())
        self._show_focus()

    def _show_focus(self):
        on = [0.12, 0.1, 0.09, 1]
        for i, b in enumerate(self._buttons):
            primary = i == FOCUS_OK
            b.fill_color = self.accent_color if primary else with_alpha(self.text_color, 0.10)
            b.label_color = on if primary else self.text_color
            b.focused = i == self._focus

    def _update(self, *_):
        if self._current is None:
            return
        ev, lead, timeout_s = self._current
        now = datetime.now().astimezone()
        card = cv.reminder_card(ev, lead, now)
        self.kicker = card["kicker"]
        self.title = card["title"]
        self.line = card["line"]
        self.minutes_text = str(card["minutes"]) if card["minutes"] > 0 else "Now"
        self.minutes_unit = "min" if card["minutes"] > 0 else ""
        self.ring_frac = card["frac"]
        shown = (datetime.now() - self._shown_at).total_seconds()
        left = max(0.0, timeout_s - shown)
        self.close_frac = left / float(timeout_s)
        mins = int(round(left / 60.0))
        self.hint = "Press the knob for Got it. Closes on its own in {}.".format(
            "{} minute{}".format(mins, "" if mins == 1 else "s") if mins >= 1 else "a moment")
        if left <= 0:
            self.done()

    # ── Lifecycle ──

    def on_enter(self, *args):
        super().on_enter(*args)
        super().on_config_update(CONFIG)
        if self._tick is None:
            self._tick = Clock.schedule_interval(self._update, 1)

    def on_leave(self, *args):
        if self._tick is not None:
            self._tick.cancel()
            self._tick = None
        return super().on_leave(*args)

    # ── Actions ──

    def done(self, *_):
        self._current = None
        self._shown_at = None
        if self._queue:
            self._show_next()
            return
        if self.manager is not None and self.manager.current == self.name:
            self.go_back()

    def snooze(self, *_):
        cur = self._current
        if cur is not None:
            ev, lead, timeout_s = cur
            start = cv._parse(ev.get("start"), datetime.now().astimezone().tzinfo)
            if start is not None and (start - datetime.now().astimezone()).total_seconds() > SNOOZE_S:
                self._snoozes.append(Clock.schedule_once(
                    lambda dt, e=ev, l=lead, t=timeout_s: self.announce(e, l, t), SNOOZE_S))
            else:
                self._snoozes.append(Clock.schedule_once(
                    lambda dt, e=ev, l=lead, t=timeout_s: self.announce(e, 0, t),
                    max(5, (start - datetime.now().astimezone()).total_seconds()) if start else 5))
        self.done()

    # ── Knob ──

    def on_rotary_turn(self, direction, button_pressed):
        self._focus = FOCUS_OK if self._focus == FOCUS_SNOOZE else FOCUS_SNOOZE
        self._show_focus()
        return True

    def on_rotary_pressed(self):
        (self.snooze if self._focus == FOCUS_SNOOZE else self.done)()
        return True

    def on_rotary_long_pressed(self):
        self.done()
        return True
