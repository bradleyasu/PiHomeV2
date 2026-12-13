"""The prompt that takes over the screen when a task comes due.

The screen is ``locked`` while it shows, so nothing can navigate away until the
task is resolved: Done, one of four snoozes, or Skip / Dismiss. Words and times
come from ``services/taskmanager/taskview.py``; the state changes are the task
manager's (``complete_task``, ``snooze_task``, ``dismiss_task``).

Knob: turn to move between the six buttons, press to choose. Touching the screen
or the knob silences the alert sound.
"""

from datetime import datetime

from kivy.lang import Builder
from kivy.properties import (BooleanProperty, ColorProperty, ListProperty,
                             NumericProperty, StringProperty)
from kivy.uix.behaviors import ButtonBehavior
from kivy.uix.label import Label

from interface.pihomescreen import PiHomeScreen
from services.audio.sfx import SFX
from services.taskmanager import taskview as tv
from theme.theme import Theme
from util.phlog import PIHOME_LOGGER

# Imported for the kv file
from components.Image.networkimage import NetworkImage  # noqa: F401

Builder.load_file("./screens/Task/taskscreen.kv")

# Focus order for the knob: Done, four snoozes, Skip / Dismiss.
FOCUS_DONE, FOCUS_DISMISS = 0, 5
FOCUS_COUNT = 6


class TaskPill(ButtonBehavior, Label):
    """A rounded button; the label carries markup so it can mix in an icon."""
    fill = ColorProperty([1, 1, 1, 0.06])
    line = ColorProperty([1, 1, 1, 0.14])
    focused = BooleanProperty(False)
    radius = NumericProperty(16)


class TaskScreen(PiHomeScreen):
    # The prompt keeps its own dark look in both themes: it sits over a
    # priority glow or the task's own picture.
    bg_dark = ColorProperty([0.114, 0.102, 0.090, 1])
    # Not accent_color: a theme reload would repaint it over the priority colour.
    prio_color = ColorProperty(Theme().get_color(Theme().ACCENT_PRIMARY))
    background_image = StringProperty("")

    badge_text = StringProperty("")
    title = StringProperty("")
    description = StringProperty("")
    due_text = StringProperty("")
    repeat_text = StringProperty("")
    dismiss_text = StringProperty("Dismiss")
    snooze_labels = ListProperty(["10 min", "30 min", "1 hour", "Tonight"])
    focus = NumericProperty(FOCUS_DONE)

    task = None
    sfx = None

    # ── Showing a task ──

    def set_task(self, task):
        self.locked = True
        self.task = task
        PIHOME_LOGGER.info(f"Task Screen Set Task To: {task.name} with priority of {task.priority}")
        now = datetime.now()
        p = tv.prio(task.priority)

        t = Theme()
        self.prio_color = {tv.PRIORITY_LOW: t.get_color(t.ACCENT_PRIMARY),
                             tv.PRIORITY_MEDIUM: t.get_color(t.ALERT_WARNING),
                             tv.PRIORITY_HIGH: t.get_color(t.ALERT_DANGER)}.get(p, t.get_color(t.ACCENT_PRIMARY))
        self.badge_text = tv.badge(p)
        self.title = task.name or ""
        self.description = task.description or ""
        self.due_text = tv.due_line(task, now, self._trigger_text(task))
        self.repeat_text = tv.repeat_line(task, now)
        self.dismiss_text = tv.dismiss_label(task)
        self.snooze_labels = [label for label, _ in tv.snooze_choices(now)]
        self.background_image = getattr(task, "background_image", None) or ""
        self.focus = FOCUS_DONE

        self._stop_sound()
        if p == tv.PRIORITY_MEDIUM:
            self.sfx = SFX.play("alert")
        elif p == tv.PRIORITY_HIGH:
            self.sfx = SFX.loop("alert")

    @staticmethod
    def _trigger_text(task):
        """'When Front Door is on' for a task fired by a state change."""
        state_id = getattr(task, "state_id", None)
        if not state_id:
            return ""
        name = state_id
        try:
            from services.homeassistant.homeassistant import HOME_ASSISTANT
            st = (HOME_ASSISTANT.current_states or {}).get(state_id) or {}
            name = (st.get("attributes") or {}).get("friendly_name") or state_id
        except Exception:
            pass
        return f"When {name} is {getattr(task, 'trigger_state', '')}".rstrip()

    # ── Sound ──

    def _stop_sound(self):
        if self.sfx is not None:
            try:
                self.sfx.stop()
            except Exception:
                pass
            self.sfx = None

    def on_touch_down(self, touch):
        self._stop_sound()
        return super().on_touch_down(touch)

    def on_leave(self, *args):
        self._stop_sound()
        return super().on_leave(*args)

    # ── Actions ──

    def _finish(self):
        self.locked = False
        self._stop_sound()
        self.go_back()

    def _manager(self):
        from services.taskmanager.taskmanager import TASK_MANAGER
        return TASK_MANAGER

    def confirm(self):
        """Done. (Also reached by the acktask event.)"""
        task = self.task
        self._finish()
        if task is not None:
            self._manager().complete_task(task)

    def cancel(self):
        """Skip this time / Dismiss. (Also reached by acktask with confirm=false.)"""
        task = self.task
        self._finish()
        if task is not None:
            self._manager().dismiss_task(task)

    def snooze(self, index=0):
        task = self.task
        now = datetime.now()
        choices = tv.snooze_choices(now)
        label = self.snooze_labels[index] if index < len(self.snooze_labels) else choices[0][0]
        until = dict(choices).get(label, choices[min(index, len(choices) - 1)][1])
        self._finish()
        if task is not None:
            self._manager().snooze_task(task, until)
            try:
                from util.helpers import toast
                toast(f"Snoozed until {tv.clock(until)}", "info", 3)
            except Exception:
                pass

    def activate(self, index):
        if index == FOCUS_DONE:
            self.confirm()
        elif index == FOCUS_DISMISS:
            self.cancel()
        else:
            self.snooze(index - 1)

    # ── Knob ──

    def on_rotary_turn(self, direction, button_pressed):
        self._stop_sound()
        self.focus = (self.focus + (1 if direction > 0 else -1)) % FOCUS_COUNT
        return True

    def on_rotary_pressed(self):
        self._stop_sound()
        self.activate(self.focus)
        return True

    def on_rotary_long_pressed(self):
        self._stop_sound()     # locked: a long press never leaves the prompt
        return True
