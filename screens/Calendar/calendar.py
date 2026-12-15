"""Calendar: an Agenda of what's next, a Week of event cards and a Month grid.

Events come from the calendar service's cache (``calstore.read_events_cache``);
``calview`` turns them into what each page shows and ``calwidgets`` draws it. A
page is rebuilt only when its model changes: a fetch, another week, or the next
minute of a countdown.

Two sheets rise over the page: an event (where, which calendars, its own
reminder, a timer to its start) and Your calendars (on/off, colour, remove,
and a QR code that opens an add form on your phone, served by PiHome while the
sheet is open).

Knob: turn moves the week or month (on Agenda it moves the tabs), press
cycles Agenda, Week and Month, long press closes a sheet or goes back.
"""

from datetime import date, datetime, timedelta

from kivy.clock import Clock
from kivy.lang import Builder
from kivy.metrics import dp
from kivy.properties import ColorProperty, StringProperty

from components.Sheet.sheetkit import KitCircleButton, glyph, hue, sheet_colors, with_alpha
from interface.pihomescreen import PiHomeScreen
from screens.Calendar import addpage, calstore
from screens.Calendar import calview as cv
from screens.Calendar import calwidgets as cw
from screens.Calendar.services.calendar_service import CALENDAR_SERVICE
from theme.theme import Theme
from util.configuration import CONFIG
from util.helpers import toast
from util.phlog import PIHOME_LOGGER

Builder.load_file("./screens/Calendar/calendar.kv")

VIEWS = ("agenda", "week", "month")
TAB_LABELS = ("Agenda", "Week", "Month")


class CalendarScreen(PiHomeScreen):
    _th = Theme()
    bg_color = ColorProperty(_th.get_color(_th.BACKGROUND_PRIMARY))
    header_color = ColorProperty(_th.get_color(_th.BACKGROUND_SECONDARY))
    text_color = ColorProperty(_th.get_color(_th.TEXT_PRIMARY))
    muted_color = ColorProperty(_th.get_color(_th.TEXT_SECONDARY))
    accent_color = ColorProperty(_th.get_color(_th.ACCENT_PRIMARY))
    status_color = ColorProperty(_th.get_color(_th.TEXT_SECONDARY))

    tile_color = ColorProperty([1, 1, 1, 0.1])
    hue_color = ColorProperty([1, 1, 1, 1])
    button_fill = ColorProperty([1, 1, 1, 0.08])
    header_glyph = StringProperty(glyph("event"))
    cal_glyph = StringProperty(glyph("tune"))

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.view = "agenda"
        self.week_anchor = cv.week_start(date.today())
        self.month_first = date.today().replace(day=1)
        self.selected = date.today()
        self._colors = None
        self._occs = []
        self._occs_mtime = None
        self._sig = None
        self._tick = None
        self._sheet = None
        self._event_sheet = None
        self._cal_sheet = None
        self._token = None
        self._show_tab = None
        Clock.schedule_once(lambda dt: self._wire(), 0)

    def _wire(self):
        self.ids.cal_btn.tap_callback = self.open_calendars

    # ── Lifecycle ──

    @staticmethod
    def _enabled():
        return CONFIG.get("calendar", "enabled", "1").strip().lower() in ("1", "true")

    def on_enter(self, *args):
        super().on_enter(*args)
        # Settings writes base.ini at once but the live CONFIG lags until it
        # closes; re-read so a just-flipped Enabled shows straight away.
        CONFIG.reload()
        today = date.today()
        self.view = "agenda"
        self.week_anchor = cv.week_start(today)
        self.month_first = today.replace(day=1)
        self.selected = today
        super().on_config_update(CONFIG)
        self._apply_colors()
        self._build_header()
        CALENDAR_SERVICE.add_listener(self._on_data)
        if self._enabled():
            CALENDAR_SERVICE.request_refresh()
        self._render(force=True)
        if self._tick is None:
            self._tick = Clock.schedule_interval(lambda dt: self._minute(), 20)

    def on_pre_leave(self, *args):
        CALENDAR_SERVICE.remove_listener(self._on_data)
        if self._tick is not None:
            self._tick.cancel()
            self._tick = None
        self._close_sheet()
        return super().on_pre_leave(*args)

    def on_config_update(self, config):
        super().on_config_update(config)
        if self.is_open:
            self._apply_colors()
            self._close_sheet()
            self._build_header()
            if self._enabled():
                CALENDAR_SERVICE.request_refresh()
            self._render(force=True)

    def _apply_colors(self):
        self._colors = c = sheet_colors(self)
        self.tile_color = with_alpha(hue("plan"), 0.17)
        self.hue_color = hue("plan", c, fg=True)
        self.button_fill = with_alpha(c["text"], 0.10)

    def _on_data(self):
        Clock.schedule_once(lambda dt: self._data_changed(), 0)

    def _data_changed(self):
        if not self.is_open:
            return
        self._render()
        if self._cal_sheet is not None:
            self._fill_calendars()
        if self._event_sheet is not None:
            self._event_sheet.refresh(self._now(), CALENDAR_SERVICE.leads(), calstore.load_overrides())

    def _minute(self):
        self._render()
        if self._event_sheet is not None:
            self._event_sheet.refresh(self._now(), CALENDAR_SERVICE.leads(), calstore.load_overrides())

    # ── Data ──

    @staticmethod
    def _now():
        return datetime.now().astimezone()

    def _load(self):
        """Occurrences from the events cache, re-read only when it changes."""
        import os
        try:
            mtime = os.path.getmtime(calstore.EVENTS_FILE)
        except OSError:
            mtime = None
        if mtime != self._occs_mtime:
            self._occs_mtime = mtime
            events = calstore.read_events_cache().get("events", [])
            self._occs = cv.occurrences(events, self._now().tzinfo)
        return self._occs

    # ── Header ──

    def _build_header(self):
        c = self._colors
        holder = self.ids.tabs_holder
        holder.clear_widgets()
        seg, self._show_tab = cw.segmented(c, list(TAB_LABELS), VIEWS.index(self.view),
                                           lambda i: self.set_view(VIEWS[i]), height=dp(34), font=13.5)
        holder.add_widget(seg)
        self._build_period()

    def _build_period(self):
        c = self._colors
        box = self.ids.period
        box.clear_widgets()
        if self.view == "agenda":
            now = self._now()
            box.add_widget(cw.hug(cv.day_title(now.date()), c, size=15, color="muted"))
            return
        text = cv.week_label(self.week_anchor) if self.view == "week" else cv.month_label(self.month_first)
        for icon, step in (("chevron_left", -1), (None, 0), ("chevron_right", 1)):
            if icon is None:
                lbl = cw.hug(text, c, size=15)
                box.add_widget(lbl)
                continue
            b = KitCircleButton(glyph=glyph(icon), size_hint=(None, None), size=(dp(34), dp(34)),
                                fill_color=with_alpha(c["text"], 0.08), label_color=c["text"],
                                pos_hint={"center_y": 0.5})
            b.tap_callback = lambda s=step: self.shift(s)
            box.add_widget(b)
        if not self._is_current():
            t = cw.TapBox(size_hint=(None, None), size=(dp(64), dp(30)), pos_hint={"center_y": 0.5})
            cw.paint(t, with_alpha(hue("plan"), 0.16), dp(15))
            t.add_widget(cw.label("Today", c, size=13, color=hue("plan", c, fg=True), extra=True,
                                  halign="center"))
            t.tap_callback = self.go_today
            box.add_widget(cw.Widget(size_hint_x=None, width=dp(4)))
            box.add_widget(t)

    def _is_current(self):
        today = date.today()
        if self.view == "week":
            return self.week_anchor == cv.week_start(today)
        if self.view == "month":
            return self.month_first == today.replace(day=1)
        return True

    # ── Navigation ──

    def set_view(self, name):
        if name not in VIEWS or name == self.view:
            return
        self.view = name
        if self._show_tab:
            self._show_tab(VIEWS.index(name))
        self._build_period()
        self._render(force=True)

    def shift(self, step):
        if self.view == "week":
            self.week_anchor += timedelta(days=7 * step)
        elif self.view == "month":
            self.month_first = cv.shift_month(self.month_first, step)
            today = date.today()
            self.selected = today if self.month_first == today.replace(day=1) else self.month_first
        self._build_period()
        self._render(force=True)

    def go_today(self):
        today = date.today()
        self.week_anchor = cv.week_start(today)
        self.month_first = today.replace(day=1)
        self.selected = today
        self._build_period()
        self._render(force=True)

    def pick_day(self, d):
        self.selected = d
        if d.month != self.month_first.month or d.year != self.month_first.year:
            self.month_first = d.replace(day=1)
            self._build_period()
        self._render(force=True)

    def see_week(self, d=None):
        self.week_anchor = cv.week_start(d or self.selected)
        self.set_view("week")
        self._build_period()
        self._render(force=True)

    # ── Pages ──

    def _render(self, force=False):
        body = self.ids.get("body")
        if body is None or self._colors is None:
            return
        state = self._state()
        if state is not None:
            sig = ("state", state)
        else:
            now = self._now()
            self._load()
            sig = (self.view, self._occs_mtime, now.strftime("%Y%m%d%H%M"), self.week_anchor,
                   self.month_first, self.selected)
        if sig == self._sig and not force:
            return
        self._sig = sig
        body.clear_widgets()
        try:
            body.add_widget(self._page(state))
        except Exception as e:
            PIHOME_LOGGER.error(f"Calendar: could not draw the {self.view} page: {e}")
            body.add_widget(cw.message_page(self._colors, "event", "Something went wrong",
                                            "The calendar couldn't be drawn. Details are in the log."))

    def _state(self):
        """A message to show instead of a page, or None."""
        if not self._enabled():
            return "disabled"
        if not calstore.AVAILABLE:
            return "installing"
        if not calstore.load_calendars():
            return "empty"
        return None

    def _page(self, state):
        c = self._colors
        if state == "disabled":
            return cw.message_page(c, "event_busy", "Calendar is off",
                                   "Turn it on in Settings to see your calendars here and get reminders.")
        if state == "installing":
            return cw.message_page(c, "downloading", "Getting the calendar ready",
                                   "PiHome is installing what the calendar needs. Restart PiHome to finish.")
        if state == "empty":
            return cw.message_page(c, "event", "Add your first calendar",
                                   "Use the secret iCal address from Google, iCloud or Outlook. "
                                   "Scan a code with your phone to paste it in.",
                                   button="Add a calendar", on_button=self.open_calendars)
        now = self._now()
        occs = self._occs
        if self.view == "week":
            cols, bars = cv.week(occs, self.week_anchor, now)
            return cw.week_page(c, cols, bars, now, self.open_event)
        if self.view == "month":
            cells = cv.month(occs, self.month_first, now.date(), self.selected)
            return cw.month_page(c, cells, self.selected, now.date(), cv.day_list(occs, self.selected),
                                 self.pick_day, self.open_event, lambda: self.see_week(self.selected))
        return cw.agenda_page(c, cv.agenda(occs, now), now, self.open_event)

    # ── Sheets ──

    def _show_sheet(self, sheet):
        self._close_sheet()
        self._sheet = sheet
        self.ids.root_layer.add_widget(sheet)
        self._nav_button(False)

    def _close_sheet(self):
        self._stop_add_page()
        sheet, self._sheet = self._sheet, None
        self._event_sheet = None
        self._cal_sheet = None
        if sheet is None:
            return
        if sheet.parent is not None:
            sheet.parent.remove_widget(sheet)
        self._nav_button(True)

    @staticmethod
    def _nav_button(show):
        try:
            from util.helpers import get_app
            btn = get_app().menu_button
            btn.enable() if show else btn.disable()
        except Exception:
            pass

    # The event sheet

    def open_event(self, occ):
        now = self._now()
        sheet = cw.EventSheet(self._colors, occ, now, CALENDAR_SERVICE.leads(), calstore.load_overrides())
        sheet.on_close = self._close_sheet
        sheet.on_remind = lambda m, o=occ: self._set_reminder(o, m)
        sheet.on_timer = lambda o=occ: self._timer_to(o)
        sheet.on_day = lambda o=occ: self._see_day(o)
        self._show_sheet(sheet)
        self._event_sheet = sheet

    def _set_reminder(self, occ, minutes):
        CALENDAR_SERVICE.set_reminder(occ["key"], minutes)
        if self._event_sheet is not None:
            self._event_sheet.refresh(self._now(), CALENDAR_SERVICE.leads(), calstore.load_overrides())

    def _timer_to(self, occ):
        seconds = int((occ["start"] - self._now()).total_seconds())
        if seconds < 60:
            toast("It's starting now", "info", 3)
            return
        try:
            from composites.TimerDrawer.timerdrawer import TIMER_DRAWER
            TIMER_DRAWER.create_timer(seconds, occ["title"][:24], remember=False, alert=True)
            toast("Timer to " + cv.clock(occ["start"]) + " started", "success", 3)
        except Exception as e:
            PIHOME_LOGGER.error(f"Calendar: timer failed: {e}")
            toast("Couldn't start a timer", "warning", 3)
        self._close_sheet()

    def _see_day(self, occ):
        self._close_sheet()
        d = occ["start"].date()
        self.selected = d
        self.month_first = d.replace(day=1)
        if self.view != "month":
            self.set_view("month")
        else:
            self._build_period()
            self._render(force=True)

    # The calendars sheet

    def open_calendars(self):
        sheet = cw.CalendarsSheet(self._colors)
        sheet.on_close = self._close_sheet
        sheet.on_toggle = self._toggle_calendar
        sheet.on_color = self._color_calendar
        sheet.on_remove = self._remove_calendar
        sheet.on_refresh = self._refresh_now
        sheet.on_type = self._typed_calendar
        self._show_sheet(sheet)
        self._cal_sheet = sheet
        self._fill_calendars()
        sheet.show_qr(self._start_add_page())

    def _fill_calendars(self):
        sheet = self._cal_sheet
        if sheet is None:
            return
        now = self._now()
        start = cv.week_start(now.date())
        counts = {}
        for o in self._load():
            if start <= o["start"].date() < start + timedelta(days=7):
                for name in o["calendars"]:
                    counts[name] = counts.get(name, 0) + 1
        fetched = calstore.parse_iso(calstore.read_events_cache().get("fetched_at", ""))
        updated = ""
        if fetched is not None:
            mins = int((now - fetched).total_seconds() // 60)
            updated = "Updated just now" if mins < 1 else (
                "Updated {} min ago".format(mins) if mins < 60 else "Updated at " + cv.clock(fetched))
        sheet.set_calendars(calstore.load_calendars(), counts, updated)

    def _toggle_calendar(self, cid, on):
        calstore.update_calendar(cid, enabled=bool(on))
        CALENDAR_SERVICE.request_refresh()
        Clock.schedule_once(lambda dt: self._fill_calendars(), 0.3)

    def _color_calendar(self, cid, hexcolor):
        calstore.update_calendar(cid, color=hexcolor)
        CALENDAR_SERVICE.request_refresh()
        self._fill_calendars()

    def _remove_calendar(self, cid):
        from components.Msgbox.msgbox import MSGBOX_BUTTONS, MSGBOX_FACTORY, MSGBOX_TYPES
        cal = next((x for x in calstore.load_calendars() if x.get("id") == cid), {})

        def yes(*_):
            calstore.remove_calendar(cid)
            CALENDAR_SERVICE.request_refresh()
            self._fill_calendars()
            self._render(force=True)

        MSGBOX_FACTORY.show(title="Remove {}?".format(cal.get("name") or "this calendar"),
                            message="Its events leave PiHome. You can add it again with its address.",
                            type=MSGBOX_TYPES["WARNING"], buttons=MSGBOX_BUTTONS["YES_NO"], on_yes=yes)

    def _refresh_now(self):
        CALENDAR_SERVICE.request_refresh()
        toast("Refreshing your calendars", "info", 2)

    def _typed_calendar(self, name, url):
        url = addpage.normalize_url(url)
        if url is None:
            toast("That address should start with https:// or webcal://", "warning", 4)
            return
        self._added(name.strip() or "Calendar", url)
        if self._cal_sheet is not None:
            self._cal_sheet.show_qr(self._cal_sheet._qr_source)

    def _added(self, name, url):
        calstore.add_calendar(name, url)
        CALENDAR_SERVICE.request_refresh()
        toast("Added " + name, "success", 3)
        self._fill_calendars()
        self._render(force=True)

    # Add from a phone: a form served by PiHome while the sheet is open

    def _start_add_page(self):
        """Register the add form and return the QR image path (None offline)."""
        from server.callbacks import register_callback
        from util.const import SERVER_PORT
        try:
            from util.helpers import local_ip
            host = local_ip()
        except Exception:
            return None
        self._token = token = addpage.new_token()
        register_callback(addpage.PATH, lambda params, t=token: self._add_request(params, t))
        try:
            from services.qr.qr import QR
            return QR().from_url(addpage.page_url(host, SERVER_PORT, token), "calendar_add_qr.png")
        except Exception as e:
            PIHOME_LOGGER.error(f"Calendar: no QR code: {e}")
            return None

    def _stop_add_page(self):
        if self._token is None:
            return
        self._token = None
        try:
            from server.callbacks import unregister_callback
            unregister_callback(addpage.PATH)
        except Exception:
            pass

    def _add_request(self, params, token):
        """On the HTTP thread. Never logs the address."""
        if token != self._token:
            token = None
        method = (params.get("_method") or ["GET"])[0]
        html, added = addpage.handle(params, token, calstore.fetch_ics, method)
        if added:
            Clock.schedule_once(lambda dt, a=added: self._added(*a), 0)
        return html

    # ── Knob ──

    def on_rotary_turn(self, direction, button_pressed):
        if self._sheet is not None:
            return True
        if self.view == "agenda":
            self.set_view("week" if direction > 0 else "month")
        else:
            self.shift(direction)
        return True

    def on_rotary_pressed(self):
        if self._sheet is not None:
            self._close_sheet()
            return True
        self.set_view(VIEWS[(VIEWS.index(self.view) + 1) % len(VIEWS)])
        return True

    def on_rotary_long_pressed(self):
        if self._sheet is not None:
            self._close_sheet()
        else:
            self.go_back()
        return True
