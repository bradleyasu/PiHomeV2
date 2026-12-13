"""The new-task drawer (boards G, H and I).

One overlay, mounted in the Tasks screen, with three modes:

* ``form``   (G) every choice as a chip, read back as a sentence, then Add task.
* ``typing`` (H) while the name or note has focus the drawer fills the screen so
  the fields sit above the on-screen keyboard; past tasks matching the name are
  offered, and picking one fills in its time, repeat and alert too.
* ``time``   (I) "Pick..." opens a day list and a big time, moved by -/+, quick
  times, or the knob (15 minutes a click).

Words, times and the sentence come from ``services/taskmanager/taskview.py``;
past tasks from ``services/taskmanager/recents.py``.
"""

from datetime import datetime, timedelta

from kivy.animation import Animation
from kivy.clock import Clock
from kivy.lang import Builder
from kivy.metrics import dp
from kivy.properties import (BooleanProperty, ColorProperty, NumericProperty,
                             ObjectProperty, OptionProperty, StringProperty)
from kivy.uix.behaviors import ButtonBehavior
from kivy.uix.floatlayout import FloatLayout
from kivy.uix.label import Label

from services.taskmanager import taskview as tv
from services.taskmanager.recents import TASK_RECENTS, entry_for, matches, next_at
from util.phlog import PIHOME_LOGGER

# Imported for the kv file
from components.Keyboard.keyboard import PiTextInput  # noqa: F401

Builder.load_file("./screens/TaskManagerScreen/newtask.kv")

FORM_H = 444          # dp: the drawer's height as a form
PICK = "pick"         # the When key for a picked time


class NtChip(ButtonBehavior, Label):
    """A choice chip. ``key`` is what it stands for; ``on`` draws it chosen."""
    key = ObjectProperty(None, allownone=True)
    on = BooleanProperty(False)
    accent = ColorProperty([1, 1, 1, 1])
    ink = ColorProperty([1, 1, 1, 1])
    label = StringProperty("")
    hint = StringProperty("")
    dot = ColorProperty([0, 0, 0, 0])


class NtTimePane(FloatLayout):
    """Board I: day list, big time, -/+ and quick times."""
    owner = ObjectProperty(None, allownone=True)
    clock_text = StringProperty("8:00")
    ampm_text = StringProperty("PM")
    summary = StringProperty("")
    can_set = BooleanProperty(True)


class NewTaskSheet(FloatLayout):
    mode = OptionProperty("form", options=["form", "typing", "time"])
    sheet_y = NumericProperty(-dp(FORM_H))
    scrim_a = NumericProperty(0)

    # Theme, set by the screen before opening
    sheet_color = ColorProperty([0.13, 0.12, 0.11, 1])
    text_color = ColorProperty([1, 1, 1, 1])
    muted_color = ColorProperty([1, 1, 1, 0.6])
    accent_color = ColorProperty([1, 0.6, 0.4, 1])

    sentence = StringProperty("")
    can_add = BooleanProperty(False)
    suggest_label = StringProperty("Again?")
    focus_note = BooleanProperty(False)

    def __init__(self, on_created=None, **kwargs):
        super().__init__(**kwargs)
        self.on_created = on_created
        self.is_open = False
        self._when = None            # key: a when_choices label or PICK
        self._picked = None          # datetime for PICK
        self._repeat = 0             # days
        self._every = 3              # N for "Every N days"
        self._prio = tv.PRIORITY_MEDIUM
        self._time_pane = None
        self._t_day = 0
        self._t_min = 20 * 60
        self._closing = None
        self.bind(mode=self._on_mode)

    # ── Opening and closing ──

    def open(self):
        if self.is_open:
            return
        self.is_open = True
        now = datetime.now()
        last = TASK_RECENTS.last()
        labels = [l for l, _, _ in tv.when_choices(now)]
        want = last.get("when")
        self._when = want if want in labels else ("Tonight 8 PM" if "Tonight 8 PM" in labels else "Tomorrow 9 AM")
        self._picked = None
        self._repeat = 0             # a repeat is never carried over by surprise
        self._every = int(last.get("every", 3) or 3)
        self._prio = int(last.get("prio", tv.PRIORITY_MEDIUM) or tv.PRIORITY_MEDIUM)
        self.ids.name_input.text = ""
        self.ids.note_input.text = ""
        self.mode = "form"
        self._build_rows()
        if self._closing is not None:
            self._closing.cancel(self)
            self._closing = None
        Animation.cancel_all(self)
        self.sheet_y = -dp(FORM_H)
        Animation(sheet_y=0, scrim_a=0.5, d=0.25, t="out_cubic").start(self)

    def close(self, *_):
        if not self.is_open:
            return
        self.is_open = False
        for f in (self.ids.name_input, self.ids.note_input):
            if f.focus:
                f.focus = False
        self._drop_time_pane()
        Animation.cancel_all(self)
        a = Animation(sheet_y=-self.height, scrim_a=0, d=0.18, t="in_cubic")
        a.bind(on_complete=lambda *_: self.parent and self.parent.remove_widget(self))
        self._closing = a
        a.start(self)

    def on_touch_down(self, touch):
        if not self.is_open:
            return False
        if self.mode == "form" and not self.ids.sheet.collide_point(*touch.pos):
            self.close()
            return True
        super().on_touch_down(touch)
        return True                      # nothing reaches the list underneath

    def on_touch_move(self, touch):
        super().on_touch_move(touch)
        return self.is_open

    def on_touch_up(self, touch):
        super().on_touch_up(touch)
        return self.is_open

    # ── Modes ──

    def on_field_focus(self, field, focused):
        if focused:
            self.focus_note = field is self.ids.note_input
            self.mode = "typing"
            self._build_suggestions()
        else:
            Clock.schedule_once(self._maybe_form, 0.05)

    def _maybe_form(self, _dt):
        if self.mode == "typing" and not (self.ids.name_input.focus or self.ids.note_input.focus):
            self.mode = "form"

    def _on_mode(self, *_):
        if self.mode == "form":
            self._build_suggestions()
        self._update_sentence()

    # ── Rows ──

    def _chip(self, label, key, on, cb, **kw):
        c = NtChip(label=label, key=key, on=on, accent=self.accent_color, ink=self.text_color, **kw)
        c.bind(on_release=lambda ch: cb(ch.key))
        return c

    def _build_rows(self):
        now = datetime.now()
        row = self.ids.when_row
        row.clear_widgets()
        for label, _t, _p in tv.when_choices(now):
            row.add_widget(self._chip(label, label, self._when == label, self.pick_when))
        pick_text = tv.pick_label(self._picked, now) if (self._when == PICK and self._picked) else "Pick..."
        row.add_widget(self._chip(pick_text, PICK, self._when == PICK, self.pick_when))

        row = self.ids.repeat_row
        row.clear_widgets()
        for label, days in (("Once", 0), ("Daily", 1), ("Weekly", 7)):
            row.add_widget(self._chip(label, days, self._repeat == days, self.pick_repeat))
        every_on = self._repeat not in (0, 1, 7)
        n = self._repeat if every_on else self._every
        row.add_widget(self._chip("Every %d days" % n, "every", every_on, self.pick_repeat))
        if every_on:
            for sym, step in (("-", -1), ("+", 1)):
                row.add_widget(self._chip(sym, step, False, self.step_every))

        row = self.ids.alert_row
        row.clear_widgets()
        dots = {tv.PRIORITY_LOW: self.muted_color, tv.PRIORITY_MEDIUM: tv_warn(), tv.PRIORITY_HIGH: tv_danger()}
        for value, label, hint in tv.ALERTS:
            c = NtChip(label=label, hint=hint, key=value, on=self._prio == value, accent=self.accent_color,
                       ink=self.text_color, dot=dots[value])
            c.bind(on_release=lambda ch: self.pick_prio(ch.key))
            row.add_widget(c)
        self._build_suggestions()
        self._update_sentence()

    def _past_tasks(self):
        extra = []
        try:
            from services.taskmanager.taskmanager import TASK_MANAGER
            for t in TASK_MANAGER.get_tasks():
                start = getattr(t, "start_time", None)
                if start is not None and t.name:
                    extra.append(entry_for(t.name, t.description, tv.prio(t.priority),
                                           getattr(t, "repeat_days", 0), start))
        except Exception:
            pass
        return TASK_RECENTS.tasks(extra=extra)

    def _build_suggestions(self):
        row = self.ids.suggest_row
        row.clear_widgets()
        if self.mode == "typing" and self.focus_note:
            self.suggest_label = ""
            return
        typed = self.ids.name_input.text if self.mode == "typing" else ""
        found = matches(self._past_tasks(), typed, limit=3 if self.mode == "form" else 2)
        if self.mode == "typing" and typed.strip() and not found:
            self.suggest_label = ""
            return
        self.suggest_label = "Again?" if self.mode == "form" else "Done this before"
        for e in found:
            label = e["name"]
            if self.mode == "typing":
                bits = [tv.repeat_label(e.get("repeat_days")).lower()]
                if e.get("time"):
                    bits.append(tv.clock(datetime.strptime(e["time"], "%H:%M")))
                label += "  -  " + ", ".join(b for b in bits if b)
            row.add_widget(self._chip(label, e, False, self.use_past))

    def on_name_text(self, *_):
        self._update_sentence()
        if self.mode == "typing" and not self.focus_note:
            self._build_suggestions()

    # ── Choices ──

    def pick_when(self, key):
        if key == PICK:
            self.open_time()
            return
        self._when = key
        self._build_rows()

    def pick_repeat(self, key):
        if key == "every":
            self._repeat = self._every if self._repeat in (0, 1, 7) else self._repeat
        else:
            self._repeat = key
        self._build_rows()

    def step_every(self, step):
        n = (self._repeat if self._repeat not in (0, 1, 7) else self._every) + step
        if n == 7:
            n += step                    # 7 is Weekly, its own chip
        self._every = self._repeat = max(2, min(30, n))
        self._build_rows()

    def pick_prio(self, value):
        self._prio = value
        self._build_rows()

    def use_past(self, e):
        """Fill the drawer from a past task."""
        self.ids.name_input.text = e["name"]
        self.ids.note_input.text = e.get("description") or ""
        self._prio = int(e.get("priority") or tv.PRIORITY_MEDIUM)
        self._repeat = int(e.get("repeat_days") or 0)
        if self._repeat not in (0, 1, 7):
            self._every = self._repeat
        if e.get("time"):
            now = datetime.now()
            at = next_at(e["time"], now)
            preset = tv.preset_for(at, now)
            self._picked = None if preset else at
            self._when = preset or PICK
        for f in (self.ids.name_input, self.ids.note_input):
            f.focus = False
        self.mode = "form"
        self._build_rows()

    def _due(self, now):
        if self._when == PICK and self._picked:
            return self._picked, tv.at_phrase(self._picked, now)
        for label, t, phrase in tv.when_choices(now):
            if label == self._when:
                return t, phrase
        label, t, phrase = tv.when_choices(now)[0]
        return t, phrase

    def _update_sentence(self, *_):
        name = self.ids.name_input.text
        _t, phrase = self._due(datetime.now())
        self.sentence = tv.sentence(name, phrase, self._repeat, self._prio)
        self.can_add = bool(name.strip())

    # ── Add ──

    def add_task(self):
        name = " ".join(self.ids.name_input.text.split())
        if not name:
            return
        now = datetime.now()
        start, _phrase = self._due(now)
        if start <= now:
            start = now + timedelta(minutes=1)
        note = self.ids.note_input.text.strip()
        try:
            from services.taskmanager.taskmanager import (TASK_MANAGER, ScheduledTask,
                                                          TaskPriority, TaskStatus)
            task = ScheduledTask(name=name, description=note, start_time=start, status=TaskStatus.PENDING,
                                 priority=TaskPriority(self._prio), repeat_days=self._repeat)
            TASK_MANAGER.add_task(task)
        except Exception as e:
            PIHOME_LOGGER.error(f"New task: could not add '{name}': {e}")
            return
        TASK_RECENTS.record(entry_for(name, note, self._prio, self._repeat, start),
                            last={"when": self._when if self._when != PICK else None,
                                  "repeat": self._repeat, "every": self._every, "prio": self._prio})
        self.close()
        if self.on_created:
            self.on_created(task, start)

    # ── Time pane (board I) ──

    def open_time(self):
        now = datetime.now()
        base = self._picked or self._due(now)[0]
        self._t_day = max(0, min(6, (base.date() - now.date()).days))
        self._t_min = base.hour * 60 + (base.minute // 15) * 15
        for f in (self.ids.name_input, self.ids.note_input):
            f.focus = False
        pane = NtTimePane(owner=self)
        self._time_pane = pane
        self.add_widget(pane)
        self.mode = "time"
        self._render_time()

    def _drop_time_pane(self):
        if self._time_pane is not None:
            self.remove_widget(self._time_pane)
            self._time_pane = None

    def time_back(self):
        self._drop_time_pane()
        self.mode = "form"

    def _time_value(self, now):
        day = tv.day_options(now)[self._t_day][2]
        return datetime(day.year, day.month, day.day, self._t_min // 60, self._t_min % 60)

    def _render_time(self):
        pane = self._time_pane
        if pane is None:
            return
        now = datetime.now()
        h24, mm = divmod(self._t_min, 60)
        pane.clock_text = "%d:%02d" % (((h24 + 11) % 12) + 1, mm)
        pane.ampm_text = "AM" if h24 < 12 else "PM"
        when = self._time_value(now)
        pane.can_set = when > now
        pane.summary = ("Comes up " + tv.at_phrase(when, now)) if pane.can_set else "That time has passed"
        days = pane.ids.days
        days.clear_widgets()
        for i, (label, sub, _d) in enumerate(tv.day_options(now)):
            days.add_widget(self._chip(label, i, i == self._t_day, self.time_day, hint=sub))
        quick = pane.ids.quick
        quick.clear_widgets()
        for label, mins in tv.QUICK_TIMES:
            c = self._chip(label, mins, mins == self._t_min, self.time_quick)
            c.size_hint_x = 1
            quick.add_widget(c)

    def time_day(self, i):
        self._t_day = i
        self._render_time()

    def time_quick(self, mins):
        self._t_min = mins
        self._render_time()

    def time_step(self, minutes):
        self._t_min = (self._t_min + minutes) % (24 * 60)
        self._render_time()

    def time_set(self):
        now = datetime.now()
        when = self._time_value(now)
        if when <= now:
            return
        self._picked = when
        self._when = PICK
        self.time_back()
        self._build_rows()

    # ── Knob ──

    def on_rotary_turn(self, direction, button_pressed):
        if self.mode == "time":
            self.time_step(15 if direction > 0 else -15)
            return True
        return False

    def on_rotary_pressed(self):
        if self.mode == "time":
            self.time_set()
            return True
        return False


def tv_warn():
    from theme.theme import Theme
    t = Theme()
    return t.get_color(t.ALERT_WARNING)


def tv_danger():
    from theme.theme import Theme
    t = Theme()
    return t.get_color(t.ALERT_DANGER)
