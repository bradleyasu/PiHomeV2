from datetime import datetime, timedelta

from kivy.animation import Animation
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

_DUE_PRESETS = [
    ("15m",   timedelta(minutes=15)),
    ("30m",   timedelta(minutes=30)),
    ("1h",    timedelta(hours=1)),
    ("2h",    timedelta(hours=2)),
    ("4h",    timedelta(hours=4)),
    ("1 day", timedelta(days=1)),
]

# ── Panel heights (dp values — must match KV row heights) ──────────────────
# Due-in mode:  header 48 + name 48 + desc 44 + priority 42
#               + toggle row 40 + due-in chips 42 + create btn 54  = 318
# Date mode:    same base − chips 42 + date picker 96 + repeat 48  = 420
_PANEL_HEIGHT_DUE_IN = 318
_PANEL_HEIGHT_DATE   = 420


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

    _panel_open    = False
    _panel_closing  = False   # True while the hide animation is running
    _date_mode     = False       # False = due-in presets, True = specific date
    _switching     = False       # suppresses toggle handler during panel reset
    _selected_prio = 2          # MEDIUM default
    _selected_due  = 2          # "1h" default (index into _DUE_PRESETS)

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._selected = None       # task id picked by a tap or the knob
        self._order = []            # task ids in list order
        self._tick = None
        from kivy.clock import Clock as _Clock
        _Clock.schedule_once(self._bind_switch)

    def _bind_switch(self, *args):
        self.ids.date_mode_switch.bind(
            enabled=lambda sw, v: self.on_date_mode_toggle(v)
        )
        # Bind create button directly on the widget — avoids coordinate
        # conversion issues when checking collide_point at the Screen level.
        self.ids.create_btn.bind(on_touch_up=self._on_create_btn_touch)

    def _on_create_btn_touch(self, widget, touch):
        """Direct handler bound on the create_btn label."""
        if widget.collide_point(*touch.pos):
            if self._panel_open:
                self.submit_create()
                return True
        return False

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
        if self._panel_open or not self._order:
            return False
        cur = self.card_id if self.card_id in self._order else self._order[0]
        i = (self._order.index(cur) + (1 if direction > 0 else -1)) % len(self._order)
        self.select_task(self._order[i], scroll=True)
        return True

    def on_rotary_pressed(self):
        if self._panel_open:
            return False
        self._selected = None          # back to Up next
        if self._order:
            self.select_task(self._order[0], scroll=True)
            self._selected = None
            self.card_label = "UP NEXT"
        return True

    # ── Date mode toggle ──────────────────────────────────────────────────────

    def on_date_mode_toggle(self, enabled):
        """Called by PiHomeSwitch.on_change."""
        self._date_mode = enabled
        self._update_toggle_labels(enabled)
        from kivy.metrics import dp
        if enabled:
            # Hide chips, show date section
            Animation(height=0, opacity=0, duration=0.15, t='in_cubic').start(
                self.ids.due_in_row)
            target_sec = dp(96 + 48)  # date picker + repeat row
            Animation(height=target_sec, opacity=1, duration=0.2, t='out_cubic').start(
                self.ids.specific_date_section)
            # Grow panel
            Animation(
                height=dp(_PANEL_HEIGHT_DATE), duration=0.2, t='out_cubic'
            ).start(self.ids.create_panel)
        else:
            # Show chips, hide date section
            Animation(
                height=dp(42), opacity=1, duration=0.2, t='out_cubic'
            ).start(self.ids.due_in_row)
            Animation(height=0, opacity=0, duration=0.15, t='in_cubic').start(
                self.ids.specific_date_section)
            # Shrink panel
            Animation(
                height=dp(_PANEL_HEIGHT_DUE_IN), duration=0.2, t='out_cubic'
            ).start(self.ids.create_panel)

    def _update_toggle_labels(self, date_mode):
        lbl_in = self.ids.lbl_due_in
        lbl_sp = self.ids.lbl_specific
        if date_mode:
            lbl_in.color  = self.muted_color[:3] + [0.45]
            lbl_in.bold   = False
            lbl_sp.color  = self.accent_color
            lbl_sp.bold   = True
        else:
            lbl_in.color  = self.accent_color
            lbl_in.bold   = True
            lbl_sp.color  = self.muted_color[:3] + [0.45]
            lbl_sp.bold   = False

    # ── Priority / due-in selectors ───────────────────────────────────────────

    def toggle_create_panel(self):
        if self._panel_open:
            self.hide_create_panel()
        else:
            self.show_create_panel()

    def show_create_panel(self):
        self._panel_open = True
        from kivy.metrics import dp
        panel = self.ids.create_panel
        panel.disabled = False
        panel.y = 0

        # Reset form to defaults
        self.ids.name_input.text = ""
        self.ids.desc_input.text = ""
        self._select_priority(2)
        self._select_due(2)

        # Always open in due-in mode
        self._switching = True
        self._date_mode = False
        sw = self.ids.date_mode_switch
        if sw.enabled:
            sw.enabled = False
        self._switching = False
        self.ids.due_in_row.height      = dp(42)
        self.ids.due_in_row.opacity     = 1
        specific = self.ids.specific_date_section
        specific.height  = 0
        specific.opacity = 0
        self._update_toggle_labels(False)

        # Reset date picker to current time — user can adjust from here
        from datetime import datetime, timedelta as _td
        self.ids.date_picker.set_date(datetime.now())
        self.ids.repeat_stepper.value = 0

        target_h = dp(_PANEL_HEIGHT_DUE_IN)
        anim = Animation(height=target_h, opacity=1,
                         duration=0.25, transition='out_cubic')
        anim.start(panel)

        # Fade in scrim overlay
        Animation(opacity=1, duration=0.25, t='out_cubic').start(self.ids.panel_scrim)

    def hide_create_panel(self):
        # Unfocus any active text field so focus state doesn't carry over
        # into the next panel open cycle.
        for field_id in ('name_input', 'desc_input'):
            field = self.ids.get(field_id)
            if field and field.focus:
                field.focus = False
        self._panel_open   = False
        self._panel_closing = True
        panel = self.ids.create_panel
        anim = Animation(height=0, opacity=0,
                         duration=0.18, transition='in_cubic')
        anim.bind(on_complete=self._on_panel_hidden)
        anim.start(panel)

        # Fade out scrim overlay
        Animation(opacity=0, duration=0.18, t='in_cubic').start(self.ids.panel_scrim)

    def _on_panel_hidden(self, *args):
        self._panel_closing = False
        panel = self.ids.create_panel
        panel.disabled = True
        # Move offscreen so collapsed children can't intercept touches
        panel.y = -9999

    def _select_priority(self, value):
        """Highlight the chosen priority pill (1=LOW, 2=MEDIUM, 3=HIGH)."""
        self._selected_prio = value
        pill_colors = {
            1: [0.39, 0.71, 1.00, 1.0],
            2: [1.00, 0.60, 0.20, 1.0],
            3: [1.00, 0.28, 0.28, 1.0],
        }
        for p, lbl_id in [(1, 'prio_low'), (2, 'prio_med'), (3, 'prio_high')]:
            lbl = self.ids[lbl_id]
            if p == value:
                lbl.color = pill_colors[p]
                lbl.bold  = True
            else:
                lbl.color = [1, 1, 1, 0.30]
                lbl.bold  = False

    def _select_due(self, index):
        """Highlight the chosen due-in preset."""
        self._selected_due = index
        for i, lbl_id in enumerate(['due_0', 'due_1', 'due_2', 'due_3', 'due_4', 'due_5']):
            lbl = self.ids[lbl_id]
            if i == index:
                lbl.color = self.accent_color
                lbl.bold  = True
            else:
                lbl.color = [1, 1, 1, 0.30]
                lbl.bold  = False

    def submit_create(self):
        name = self.ids.name_input.text.strip()
        if not name:
            PIHOME_LOGGER.warn("TaskManagerScreen: create attempted with empty name")
            return

        desc  = self.ids.desc_input.text.strip()
        prio  = self._selected_prio

        try:
            if self._date_mode:
                chosen_date = self.ids.date_picker.get_date()
                PIHOME_LOGGER.info(f"TaskManagerScreen: date picker returned {chosen_date}")
                # TaskEvent.execute() rejects anything where start_time <= now.
                # Ensure the chosen time is at least 1 minute in the future.
                min_future = datetime.now() + timedelta(minutes=1)
                if chosen_date <= datetime.now():
                    chosen_date = min_future
                    PIHOME_LOGGER.warn(
                        "TaskManagerScreen: chosen datetime was in the past, "
                        "nudged to 1 minute from now"
                    )
                start = chosen_date.strftime("%m/%d/%Y %H:%M")
                PIHOME_LOGGER.info(f"TaskManagerScreen: create with start_time={start}")
                repeat_days = int(self.ids.repeat_stepper.value)
            else:
                offset = _DUE_PRESETS[self._selected_due][1]
                start  = (datetime.now() + offset).strftime("%m/%d/%Y %H:%M")
                repeat_days = 0
                PIHOME_LOGGER.info(f"TaskManagerScreen: due-in create with start_time={start}")

            from events.taskevent import TaskEvent
            result = TaskEvent(
                name        = name,
                description = desc,
                priority    = prio,
                start_time  = start,
                repeat_days = repeat_days,
            ).execute()
            PIHOME_LOGGER.info(f"TaskManagerScreen: create result = {result}")

            if result and result.get("code") != 200:
                PIHOME_LOGGER.error(
                    f"TaskManagerScreen: task not created — {result.get('body')}"
                )
                return

        except Exception as e:
            PIHOME_LOGGER.error(f"TaskManagerScreen: create failed — {e}")
            return

        self.hide_create_panel()
        Clock.schedule_once(lambda dt: self.refresh_tasks(), 0.3)

    # ── Touch handling ─────────────────────────────────────────────────────────

    def on_touch_down(self, touch):
        if self._panel_closing:
            return True

        if self._panel_open:
            panel = self.ids.create_panel
            if panel.collide_point(*touch.pos):
                touch.ud['_tm_panel'] = True
                return panel.on_touch_down(touch)
            # Block everything outside the panel
            return True

        return super().on_touch_down(touch)

    def on_touch_move(self, touch):
        if self._panel_closing or self._panel_open:
            if touch.ud.get('_tm_panel'):
                return self.ids.create_panel.on_touch_move(touch)
            return True
        return super().on_touch_move(touch)

    def on_touch_up(self, touch):
        if self._panel_closing:
            return True

        if self._panel_open:
            panel = self.ids.create_panel
            if touch.ud.get('_tm_panel'):
                if self.ids.close_panel_btn.collide_point(*touch.pos):
                    self.hide_create_panel()
                    return True
                for p, lbl_id in [(1, 'prio_low'), (2, 'prio_med'), (3, 'prio_high')]:
                    if self.ids[lbl_id].collide_point(*touch.pos):
                        self._select_priority(p)
                        return True
                for i, lbl_id in enumerate(['due_0', 'due_1', 'due_2', 'due_3', 'due_4', 'due_5']):
                    if self.ids[lbl_id].collide_point(*touch.pos):
                        self._select_due(i)
                        return True
                return panel.on_touch_up(touch)
            return True

        if not self.collide_point(*touch.pos):
            return super().on_touch_up(touch)

        if self.ids.add_btn.collide_point(*touch.pos):
            self.toggle_create_panel()
            return True

        return super().on_touch_up(touch)
