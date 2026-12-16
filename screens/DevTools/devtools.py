"""Dev Tools: is the Pi okay, what went wrong, and the switches to fix it.

Three pages. Status: CPU temperature against its limit, memory, SD card, CPU
and uptime, the running version (Update, Restart) and a QR code for the web
page. Log: the problems since PiHome started, repeats folded into one row,
and how much detail to log. Tools: web server and board lights, reload
settings, a test message, clear tasks, boot splash, and power. Reboot, Shut
down, Update, Clear tasks and Boot splash ask first in a sheet.

Readings are taken on a background thread while the screen is open; what to
say comes from the Kivy-free ``dtview``, drawn by ``dtwidgets``.
"""

import logging
import threading

from kivy.clock import Clock
from kivy.lang import Builder
from kivy.metrics import dp
from kivy.properties import ColorProperty, StringProperty
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.scrollview import ScrollView
from kivy.uix.widget import Widget

from components.Sheet.kitparts import _line, _text, segmented
from components.Sheet.sheetkit import glyph, hue, sheet_colors, with_alpha
from interface.pihomescreen import PiHomeScreen
from interface.pihomescreenmanager import PIHOME_SCREEN_MANAGER
from screens.DevTools import dtview as v
from screens.DevTools import dtwidgets as w
from screens.DevTools import sysinfo as si
from theme.theme import Theme
from util.configuration import CONFIG
from util.const import SERVER_PORT
from util.helpers import toast
from util.phlog import PIHOME_LOGGER

Builder.load_file("./screens/DevTools/devtools.kv")

_th = Theme()
STATUS, LOG, TOOLS = 0, 1, 2
POLL_S = 3.0
LOG_S = 10.0


def _server():
    from server.server import SERVER
    return SERVER


class DevTools(PiHomeScreen):
    """Dev Tools: health, the log and the system switches."""

    bg_color = ColorProperty(_th.get_color(_th.BACKGROUND_PRIMARY))
    header_color = ColorProperty(_th.get_color(_th.BACKGROUND_SECONDARY))
    text_color = ColorProperty(_th.get_color(_th.TEXT_PRIMARY))
    muted_color = ColorProperty(_th.get_color(_th.TEXT_SECONDARY))
    accent_color = ColorProperty(_th.get_color(_th.ACCENT_PRIMARY))
    status_color = ColorProperty(_th.get_color(_th.TEXT_SECONDARY))

    tile_color = ColorProperty([1, 1, 1, 0.1])
    hue_color = ColorProperty([1, 1, 1, 1])
    status_fill = ColorProperty([1, 1, 1, 0.08])
    status_fg = ColorProperty([1, 1, 1, 1])
    header_glyph = StringProperty(glyph("code"))
    status_text = StringProperty("")

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.disable_rotary_press_animation = True
        self._c = None
        self._page = STATUS
        self._show_all = False
        self._data = {}
        self._static = {}
        self._entries = []
        self._qr = ""
        self._shape = None
        self._ui = {}
        self._sheet = None
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._worker = None
        self._log_at = 0.0

    # ── Theme ──

    def _apply_colors(self):
        self._c = sheet_colors(self)
        self.tile_color = with_alpha(hue("system"), 0.17)
        self.hue_color = hue("system", self._c, fg=True)

    def on_config_update(self, config):
        super().on_config_update(config)
        if self.is_open:
            self._apply_colors()
            self._close_sheet()
            self._shape = None
            self._render()

    # ── Lifecycle ──

    def on_enter(self, *args):
        super().on_enter(*args)
        super().on_config_update(CONFIG)
        self._apply_colors()
        self._stop.clear()
        if self._worker is None or not self._worker.is_alive():
            self._log_at = 0.0
            self._worker = threading.Thread(target=self._poll, daemon=True, name="devtools-poll")
            self._worker.start()
        self._wake.set()
        self._shape = None
        self._render()

    def on_pre_leave(self, *args):
        self._stop.set()
        self._wake.set()
        self._close_sheet()
        return super().on_pre_leave(*args)

    # ── Readings (background thread) ──

    def _poll(self):
        import time
        first = True
        while not self._stop.is_set():
            got = {
                "temp": v.parse_temp(si.get_cpu_temp()),
                "bits": si.get_throttled(),
                "mem": si.get_memory_usage(),
                "disk": si.get_disk_usage(),
                "load": si.get_load(),
                "up": si.get_uptime_seconds(),
                "app": si.get_app_seconds(),
                "online": _server().is_online(),
            }
            if first:
                ip = si.get_local_ip()
                got["static"] = {"ip": ip, "cores": si.get_cores(), "version": si.get_version(),
                                 "os": si.get_os_info(), "python": si.get_python_version(),
                                 "host": si.get_hostname()}
                got["qr"] = self._make_qr(ip)
                first = False
            if time.monotonic() - self._log_at > LOG_S:
                self._log_at = time.monotonic()
                got["log"] = v.parse_log(si.read_log(CONFIG.get("logging", "out", "pihome.log")))
            Clock.schedule_once(lambda dt, g=got: self._on_read(g), 0)
            self._wake.wait(POLL_S)
            self._wake.clear()

    @staticmethod
    def _make_qr(ip):
        try:
            from services.qr.qr import QR
            return QR().from_url("http://{}:{}".format(ip, SERVER_PORT), filename="devtools_qr.png")
        except Exception as e:
            PIHOME_LOGGER.error("DevTools: QR failed: {}".format(e))
            return ""

    def _on_read(self, got):
        if "static" in got:
            self._static = got.pop("static")
        if "qr" in got:
            self._qr = got.pop("qr") or ""
        if "log" in got:
            self._entries = got.pop("log")
        self._data.update(got)
        self._render()

    # ── Rendering ──

    def _render(self):
        if not self.is_open or self._c is None:
            return
        c = self._c
        temp, bits = self._data.get("temp"), self._data.get("bits")
        text, tone, title, note = v.health(temp, bits)
        fg = w.tone_color(c, tone)
        self.status_text, self.status_fg, self.status_fill = text, fg, with_alpha(fg, 0.14)
        rows = v.problems(self._entries, self._show_all) if self._page == LOG else None
        key = None
        if rows is not None:
            key = (self._show_all, tuple((r["level"], r["source"], r["message"], r["count"]) for r in rows),
                   CONFIG.get("logging", "level", "INFO"))
        shape = (self._page, key, bool(self._data))
        if shape != self._shape:
            self._shape = shape
            self._build(rows)
        if self._page == STATUS and self._data:
            self._update_status(temp, tone, title, note)
        if self._page == TOOLS and "server" in self._ui:
            self._ui["server"].switch.set_state(bool(self._data.get("online")), animate=False)

    def _build(self, rows):
        c = self._c
        self._ui = {}
        box = self.ids.head_box
        box.clear_widgets()
        seg, _ = segmented(c, v.PAGES, self._page, self._set_page)
        seg.pos_hint = {"center_y": 0.5}
        box.add_widget(seg)
        body = self.ids.body
        body.clear_widgets()
        if self._page == STATUS:
            body.add_widget(self._status() if self._data else Widget())
        elif self._page == LOG:
            body.add_widget(self._log(rows))
        else:
            body.add_widget(self._tools())

    def _status(self):
        c = self._c
        page = BoxLayout(spacing=dp(16), padding=(dp(16), dp(8), dp(16), dp(16)))
        health = w.HealthCard(c)
        page.add_widget(health)
        right = BoxLayout(orientation="vertical", spacing=dp(12))
        vit = w.VitalsCard(c)
        right.add_widget(vit)
        lower = BoxLayout(spacing=dp(12))
        ver = w.VersionCard(c)
        ver.on_update = self.ask_update
        ver.on_restart = self.restart_pihome
        phone = w.PhoneCard(c)
        lower.add_widget(ver)
        lower.add_widget(phone)
        right.add_widget(lower)
        page.add_widget(right)
        self._ui.update(health=health, vitals=vit, version=ver, phone=phone)
        return page

    def _update_status(self, temp, tone, title, note):
        d, st = self._data, self._static
        self._ui["health"].show(temp, v.temp_frac(temp), tone, title, note)
        self._ui["vitals"].show(v.vitals(d.get("mem") or {}, d.get("disk") or {}, d.get("load"),
                                         st.get("cores"), d.get("up"), d.get("app")))
        line, quote = v.version_text(st.get("version"))
        facts = "%s, Python %s" % (st.get("os", ""), st.get("python", ""))
        self._ui["version"].show(line, quote, facts)
        self._ui["phone"].show(self._qr, "%s:%s" % (st.get("ip", "--"), SERVER_PORT), d.get("online"))

    def _log(self, rows):
        c = self._c
        page = BoxLayout(orientation="vertical", spacing=dp(10), padding=(dp(16), dp(8), dp(16), dp(12)))
        head = BoxLayout(size_hint_y=None, height=dp(40), spacing=dp(12))
        t = _text("Since PiHome started", c, 15)
        t.pos_hint = {"center_y": 0.5}
        head.add_widget(t)
        head.add_widget(_line(v.log_summary(self._entries), c, 12, color="muted"))
        filt, _ = segmented(c, ["Everything", "Problems"], 0 if self._show_all else 1,
                            self._set_filter, height=dp(38), font=13)
        filt.pos_hint = {"center_y": 0.5}
        head.add_widget(filt)
        page.add_widget(head)
        scroll = ScrollView(do_scroll_x=False, bar_width=dp(3))
        lst = BoxLayout(orientation="vertical", spacing=dp(8), size_hint_y=None)
        lst.bind(minimum_height=lst.setter("height"))
        for r in rows:
            lst.add_widget(w.ProblemRow(c, r))
        if not rows:
            lst.add_widget(_line("Nothing to show. Everything is running quietly." if not self._show_all
                                 else "The log is empty.", c, 14, color="muted", extra=False,
                                 size_hint_y=None, height=dp(40)))
        scroll.add_widget(lst)
        page.add_widget(scroll)
        foot = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(10))
        ic = w._icon("tune", c, 16, "muted")
        ic.pos_hint = {"center_y": 0.5}
        foot.add_widget(ic)
        foot.add_widget(_line("DETAIL WRITTEN TO THE LOG", c, 12, color="muted"))
        lv, _ = segmented(c, v.LOG_LABELS, v.level_index(CONFIG.get("logging", "level", "INFO")),
                          self.set_log_level, height=dp(44))
        lv.pos_hint = {"center_y": 0.5}
        foot.add_widget(lv)
        page.add_widget(foot)
        return page

    def _tools(self):
        c = self._c
        page = BoxLayout(spacing=dp(16), padding=(dp(16), dp(12), dp(16), dp(16)))
        left = BoxLayout(orientation="vertical", spacing=dp(10))
        left.add_widget(_line("SWITCHES AND CHECKS", c, 12, color="muted", size_hint_y=None, height=dp(16)))
        server = w.ToolTile(c, "dns", "Web server", "Phone page and API on :%s" % SERVER_PORT,
                            switch=bool(self._data.get("online")))
        server.on_toggle = self.set_server
        leds = w.ToolTile(c, "lightbulb", "Board lights", "The Pi's red and green LEDs",
                          switch=self._leds_on())
        leds.on_toggle = self.set_leds
        reload_ = w.ToolTile(c, "refresh", "Reload settings", "Read base.ini again")
        reload_.tap_callback = self.reload_settings
        test = w.ToolTile(c, "notifications", "Test message", "Show a sample toast")
        test.tap_callback = lambda: toast("Hello from Dev Tools", "info", 4)
        for t in (server, leds, reload_, test):
            left.add_widget(t)
        left.add_widget(Widget())
        right = BoxLayout(orientation="vertical", spacing=dp(10))
        right.add_widget(_line("SETUP", c, 12, color="muted", size_hint_y=None, height=dp(16)))
        clear = w.ToolTile(c, "delete_sweep", "Clear task cache", "Forget all saved tasks")
        clear.tap_callback = self.ask_clear_tasks
        splash = w.ToolTile(c, "image", "Boot splash", "Install the PiHome splash, quiet boot")
        splash.tap_callback = self.ask_splash
        power = w.PowerCard(c)
        power.on_restart = self.restart_pihome
        power.on_reboot = self.ask_reboot
        power.on_shutdown = self.ask_shutdown
        for t in (clear, splash, power):
            right.add_widget(t)
        right.add_widget(Widget())
        page.add_widget(left)
        page.add_widget(right)
        self._ui.update(server=server, leds=leds)
        return page

    # ── Intent ──

    def _set_page(self, i):
        self._page = i
        if i == LOG:
            self._log_at = 0.0
            self._wake.set()
        self._render()

    def _set_filter(self, i):
        self._show_all = i == 0
        self._render()

    def set_log_level(self, i):
        level = v.LOG_LEVELS[i]
        CONFIG.set("logging", "level", level)
        try:
            PIHOME_LOGGER.logger.setLevel(getattr(logging, level))
        except Exception:
            pass
        toast("Logging %s and above" % v.LOG_LABELS[i].lower(), "info", 3)
        self._render()

    def set_server(self, on):
        srv = _server()
        try:
            srv.start_server() if on else srv.stop_server()
        except Exception as e:
            PIHOME_LOGGER.error("DevTools: web server: {}".format(e))
        self._wake.set()

    @staticmethod
    def _leds_on():
        return CONFIG.get("devtools", "leds_enabled", "1").strip().lower() in ("1", "true")

    def set_leds(self, on):
        from system.leds import set_leds
        CONFIG.set("devtools", "leds_enabled", "1" if on else "0")
        set_leds(on)

    def reload_settings(self):
        CONFIG.reload()
        PIHOME_SCREEN_MANAGER.reload_all()
        toast("Settings reloaded", "success", 3)

    def restart_pihome(self):
        PIHOME_LOGGER.info("DevTools: restarting PiHome")
        self._power("restart_pihome")

    @staticmethod
    def _power(action):
        from events.rebootevent import RebootEvent
        RebootEvent(action=action).execute()

    def _confirm(self, icon, title, sub, body, yes, do, danger=True):
        sheet = w.ConfirmSheet(self._c, icon, title, sub, body, yes, danger=danger)

        def go():
            self._close_sheet()
            do()
        sheet.on_yes = go
        self._show_sheet(sheet)

    def ask_reboot(self):
        self._confirm("restart_alt", "Reboot the Pi?",
                      "The screen goes dark for about a minute, then PiHome comes back.",
                      "Timers and anything playing stop. Automations wait until it's back.",
                      "Reboot now", lambda: self._power("reboot"))

    def ask_shutdown(self):
        self._confirm("power_settings_new", "Shut down the Pi?",
                      "It stays off until you unplug it and plug it back in.",
                      "Nothing runs while it's off: no timers, automations or Home widgets.",
                      "Shut down", lambda: self._power("shutdown"))

    def ask_update(self):
        self._confirm("system_update", "Update PiHome?",
                      "Gets the newest version, then restarts PiHome.",
                      "Takes about a minute. If there's nothing new it just restarts.",
                      "Update and restart", lambda: PIHOME_SCREEN_MANAGER.goto("_shutdown"),
                      danger=False)

    def ask_clear_tasks(self):
        def clear():
            from services.taskmanager.taskmanager import TASK_MANAGER
            TASK_MANAGER.delete_task_cache()
            toast("Task cache cleared", "success", 3)
        self._confirm("delete_sweep", "Clear the task cache?",
                      "Every saved task is forgotten. This can't be undone.",
                      "Tasks you add later are kept as usual.", "Clear tasks", clear)

    def ask_splash(self):
        def run():
            def work():
                from screens.DevTools.splash import install_splash
                msg = install_splash()
                Clock.schedule_once(lambda dt: toast(msg, "info", 8), 0)
            threading.Thread(target=work, daemon=True, name="splash-install").start()
            toast("Installing the boot splash...", "info", 4)
        self._confirm("image", "Install the boot splash?",
                      "Shows the PiHome logo while the Pi starts, and quiets the boot text.",
                      "Changes the boot settings and the PiHome service. Reboot afterwards to see it.",
                      "Install", run, danger=False)

    # ── Sheets ──

    def _show_sheet(self, sheet):
        self._close_sheet()
        self._sheet = sheet
        sheet.on_close = self._close_sheet
        self.ids.root_layer.add_widget(sheet)
        self._nav_button(False)

    def _close_sheet(self, *_):
        sheet, self._sheet = self._sheet, None
        if sheet is None:
            return
        if sheet.parent is not None:
            sheet.parent.remove_widget(sheet)
        self._nav_button(True)

    def handle_back(self):
        if self._sheet is not None:
            self._close_sheet()
            return True
        return False

    @staticmethod
    def _nav_button(show):
        try:
            from util.helpers import get_app
            btn = get_app().menu_button
            btn.enable() if show else btn.disable()
        except Exception:
            pass

    # ── Knob: turn for pages, long press to go back ──

    def on_rotary_turn(self, direction, button_pressed):
        if self._sheet is not None:
            return True
        self._set_page((self._page + direction) % len(v.PAGES))
        return True

    def on_rotary_pressed(self):
        if self._sheet is not None:
            self._close_sheet()
            return True
        return False

    def on_rotary_long_pressed(self):
        if self.handle_back():
            return True
        self.go_back()
        return True
