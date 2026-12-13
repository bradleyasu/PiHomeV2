from datetime import datetime, timedelta

from kivy.clock import Clock
from kivy.lang import Builder
from kivy.metrics import dp, sp
from kivy.properties import BooleanProperty, ColorProperty, NumericProperty, StringProperty
from kivy.uix.label import Label
from theme.theme import Theme

from components.Msgbox.msgbox import MSGBOX_FACTORY, MSGBOX_TYPES, MSGBOX_BUTTONS
from interface.pihomescreen import PiHomeScreen
from screens.TaskManagerScreen.taskrow import TaskRow
from services.taskmanager import taskview as tv
from services.taskmanager.taskmanager import TASK_MANAGER, TaskPriority, TaskStatus
from util.configuration import CONFIG
from util.helpers import toast
from util.phlog import PIHOME_LOGGER

Builder.load_file("./screens/TaskManagerScreen/TaskManagerScreen.kv")

# ── Constants ──────────────────────────────────────────────────────────────────

_WARN   = Theme().get_color(Theme().ALERT_WARNING)
_DANGER = Theme().get_color(Theme().ALERT_DANGER)


class TaskManagerScreen(PiHomeScreen):
    """Browse, create and act on scheduled tasks (board B: up next + list)."""

    _th = Theme()
    bg_color     = ColorProperty(_th.get_color(_th.BACKGROUND_PRIMARY))
    header_color = ColorProperty(_th.get_color(_th.BACKGROUND_SECONDARY))
    card_color   = ColorProperty(_th.get_color(_th.BACKGROUND_SECONDARY))
    text_color   = ColorProperty(_th.get_color(_th.TEXT_PRIMARY))
    muted_color  = ColorProperty(_th.get_color(_th.TEXT_SECONDARY))
    accent_color = ColorProperty(_th.get_color(_th.ACCENT_PRIMARY))
    ring_hole    = ColorProperty(_th.get_color(_th.BACKGROUND_PRIMARY))
    task_count   = NumericProperty(0)

    # The big card: the selected task, else the next one due
    card_id      = StringProperty("")
    card_label   = StringProperty("UP NEXT")
    card_title   = StringProperty("")
    card_desc    = StringProperty("")
    card_time    = StringProperty("")
    card_repeat  = StringProperty("")
    card_num     = StringProperty("")
    card_unit    = StringProperty("")
    card_has_ring = BooleanProperty(False)
    card_timed   = BooleanProperty(False)
    ring_frac    = NumericProperty(1.0)
    upcoming_text = StringProperty("")
    done_text    = StringProperty("")


    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._selected = None       # task id picked by a tap or the knob
        self._order = []            # task ids in list order
        self._tick = None
        self._sheet = None          # the new-task drawer while it is up

    # ── Screen lifecycle ───────────────────────────────────────────────────────

    def on_config_update(self, config):
        super().on_config_update(config)
        self._apply_theme_extras()

    def _apply_theme_extras(self):
        # The create panel needs a solid sheet, not the base class's derived
        # card colour, so the list doesn't show through it.
        hc = self.header_color
        self.card_color = (hc[0], hc[1], hc[2], 1.0)
        bg = self.bg_color
        a = self.accent_color
        # The ring's centre: the card tint laid over the background
        self.ring_hole = [bg[0] * 0.9 + a[0] * 0.1, bg[1] * 0.9 + a[1] * 0.1, bg[2] * 0.9 + a[2] * 0.1, 1]

    def on_enter(self, *args):
        super().on_enter(*args)
        super().on_config_update(CONFIG)
        self._apply_theme_extras()
        self._selected = None
        self.refresh_tasks()
        if self._tick is None:
            self._tick = Clock.schedule_interval(lambda dt: self.refresh_tasks(), 30)

    def on_pre_leave(self, *args):
        if self._sheet_up():
            self._sheet.close()
        if self._tick is not None:
            self._tick.cancel()
            self._tick = None
        return super().on_pre_leave(*args)

    # ── Task list ──────────────────────────────────────────────────────────────

    @staticmethod
    def _is_open(t):
        return t.status not in (TaskStatus.COMPLETED, TaskStatus.CANCELED)

    def _upcoming(self):
        """Open tasks in list order: timed ones by time, then event tasks."""
        far = datetime.max
        tasks = [t for t in TASK_MANAGER.get_tasks() if self._is_open(t)]
        return sorted(tasks, key=lambda t: (getattr(t, "start_time", None) is None,
                                            getattr(t, "start_time", None) or far))

    def refresh_tasks(self):
        now = datetime.now()
        tasks = self._upcoming()
        by_id = {t.id: t for t in tasks}
        self.task_count = len(tasks)
        self.upcoming_text = f"{len(tasks)} upcoming" if tasks else ""
        cutoff = now - timedelta(hours=12)
        done = sum(1 for t in TASK_MANAGER.get_tasks()
                   if t.status == TaskStatus.COMPLETED and (getattr(t, "terminated_at", None) or now) >= cutoff)
        self.done_text = f"{done} done recently" if done else ""

        if self._selected not in by_id:
            self._selected = None
        shown = by_id.get(self._selected) or (tasks[0] if tasks else None)
        self._show_card(shown, now, picked=self._selected is not None)

        box = self.ids.task_scroll
        box.clear_widgets()
        self._order = []
        self._rows = {}
        last = None
        for t in tasks:
            start = getattr(t, "start_time", None)
            g = tv.group(start, now)
            if g != last:
                box.add_widget(self._header(g))
                last = g
            row = self._make_row(t, now, selected=(shown is not None and t.id == shown.id))
            box.add_widget(row)
            self._rows[t.id] = row
            self._order.append(t.id)
        self.ids.empty_state.opacity = 0 if tasks else 1

    def _header(self, text):
        lbl = Label(text=text.upper(), font_name="Nunito", font_size=sp(12), bold=True,
                    color=self.muted_color, halign="left", valign="bottom",
                    size_hint_y=None, height=dp(26), padding=(dp(4), dp(2)))
        lbl.bind(size=lambda l, sz: setattr(l, "text_size", sz))
        return lbl

    def _show_card(self, t, now, picked):
        if t is None:
            self.card_id = ""
            self.card_label = "UP NEXT"
            self.card_title = "Nothing coming up"
            self.card_desc = "Tap + to add a task."
            self.card_time = self.card_repeat = ""
            self.card_has_ring = self.card_timed = False
            return
        start = getattr(t, "start_time", None)
        self.card_id = t.id
        self.card_label = "SELECTED" if picked else "UP NEXT"
        self.card_title = t.name or ""
        self.card_desc = t.description or ""
        self.card_repeat = tv.repeat_label(getattr(t, "repeat_days", 0))
        self.card_timed = start is not None
        self.card_has_ring = start is not None
        if start is not None:
            self.card_num, self.card_unit = tv.countdown(start, now)
            self.ring_frac = tv.ring_fraction(start, now)
            when = tv.clock(start)
            day = tv.day_label(start, now)
            self.card_time = when if day == "Today" else f"{day}, {when}"
        else:
            self.card_time = self._trigger(t)

    @staticmethod
    def _trigger(t):
        from screens.Task.taskscreen import TaskScreen
        return TaskScreen._trigger_text(t)

    def _make_row(self, task, now, selected):
        p = tv.prio(task.priority)
        tint = {1: self.muted_color, 2: _WARN, 3: _DANGER}[p] if p in (1, 2, 3) else self.muted_color
        start = getattr(task, "start_time", None)
        if start is None:
            glyph, when = "\ue3e7", "On trigger"
        else:
            glyph = "\ue040" if getattr(task, "repeat_days", 0) else "\ue8b5"
            days = (start.date() - now.date()).days
            if days <= 1:
                when = tv.clock(start)
            elif days < 7:
                when = start.strftime("%a ") + tv.clock(start)
            else:
                when = start.strftime("%b ") + str(start.day)
        bits = [task.description or ""]
        rep = tv.repeat_label(getattr(task, "repeat_days", 0))
        if rep:
            bits.append(rep)
        if getattr(task, "is_passive", False):
            bits.append("Silent")
        tc = self.text_color
        row = TaskRow(task_id=task.id, name=task.name or "", meta=" - ".join(b for b in bits if b),
                      time_text=when, glyph=glyph, urgent=(p == 3), selected=selected,
                      tile_bg=[tint[0], tint[1], tint[2], 0.16], tile_fg=tint,
                      surface=[tc[0], tc[1], tc[2], 0.04], border=[tc[0], tc[1], tc[2], 0.08],
                      text_color=tc, muted_color=self.muted_color, danger=_DANGER)
        row.bind(on_release=lambda r: self.select_task(r.task_id))
        return row

    # ── Acting on the card's task ──────────────────────────────────────────────

    def select_task(self, task_id, scroll=False):
        """Move the highlight and the card; the list itself is not rebuilt
        (that cost a full rebuild per knob detent, which lagged on the Pi)."""
        task = TASK_MANAGER.get_task_by_id(task_id) if task_id else None
        rows = getattr(self, "_rows", {})
        if task is None or task_id not in rows:
            self._selected = None
            self.refresh_tasks()
            return
        self._selected = task_id
        self._show_card(task, datetime.now(), picked=True)
        for tid, row in rows.items():
            row.selected = tid == task_id
        if scroll:
            try:
                self.ids.task_scroll.parent.scroll_to(rows[task_id], padding=dp(32), animate=False)
            except Exception:
                pass

    def _card_task(self):
        return TASK_MANAGER.get_task_by_id(self.card_id) if self.card_id else None

    def done_selected(self):
        t = self._card_task()
        if t is None:
            return
        TASK_MANAGER.complete_early(t)
        self._selected = None
        toast(f"Done: {t.name}", "success", 3)
        self.refresh_tasks()

    def push_selected(self):
        t = self._card_task()
        if t is None:
            return
        TASK_MANAGER.push_task(t, timedelta(hours=1))
        toast(f"{t.name} moved to {tv.clock(t.start_time)}", "info", 3)
        self.refresh_tasks()

    def delete_selected(self):
        if self.card_id:
            self._delete_task(self.card_id)

    def _delete_task(self, task_id):
        MSGBOX_FACTORY.show(
            title="Delete Task",
            message="Are you sure you want to delete this task?",
            type=MSGBOX_TYPES["WARNING"],
            buttons=MSGBOX_BUTTONS["YES_NO"],
            on_yes=lambda: self._confirm_delete(task_id),
        )

    def _confirm_delete(self, task_id):
        TASK_MANAGER.remove_task_by_id(task_id)
        TASK_MANAGER.serialize_tasks()
        self._selected = None
        self.refresh_tasks()

    # ── Knob: turn to move the selection through the list ──────────────────────

    def on_rotary_turn(self, direction, button_pressed):
        if self._sheet_up():
            return self._sheet.on_rotary_turn(direction, button_pressed)
        if not self._order:
            return False
        cur = self.card_id if self.card_id in self._order else self._order[0]
        i = (self._order.index(cur) + (1 if direction > 0 else -1)) % len(self._order)
        self.select_task(self._order[i], scroll=True)
        return True

    def on_rotary_pressed(self):
        if self._sheet_up():
            return self._sheet.on_rotary_pressed()
        self._selected = None          # back to Up next
        if self._order:
            self.select_task(self._order[0], scroll=True)
            self._selected = None
            self.card_label = "UP NEXT"
        return True

    # ── New-task drawer ────────────────────────────────────────────────────────

    def open_new_task(self):
        from screens.TaskManagerScreen.newtask import NewTaskSheet
        if self._sheet_up():
            return
        sheet = NewTaskSheet(on_created=self._on_task_created)
        sheet.sheet_color = self.card_color
        sheet.text_color = self.text_color
        sheet.muted_color = self.muted_color
        sheet.accent_color = self.accent_color
        self._sheet = sheet
        self.add_widget(sheet)           # last child: drawn and touched first
        sheet.open()

    def _on_task_created(self, task, start):
        self._selected = None
        self.refresh_tasks()
        self.select_task(task.id, scroll=True)
        toast(f"Added: {task.name}, {tv.at_phrase(start, datetime.now())}", "success", 3)

    def _sheet_up(self):
        return self._sheet is not None and self._sheet.is_open
