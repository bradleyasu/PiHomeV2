"""Pi-hole screen: blocking beside the numbers, on three pages.

Today: the blocking card (pause for 5 min, 30 min or 1 hr; when paused a
countdown, Turn back on now, Add 30 min), four numbers and blocked queries per
hour. Blocked: what was just blocked, each with Allow, and the most blocked
domains. Devices: the busiest devices.

Talks to the Pi-hole v6 API from one background thread while the screen is
open (``phclient``); what to show comes from the Kivy-free ``phview`` and is
drawn by ``phwidgets``.
"""

import threading
import time

from kivy.clock import Clock
from kivy.lang import Builder
from kivy.metrics import dp
from kivy.properties import ColorProperty, StringProperty
from kivy.uix.anchorlayout import AnchorLayout
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.widget import Widget

from components.Sheet.kitparts import _line, _text, pill, segmented
from components.Sheet.sheetkit import glyph, hue, label, paint, sheet_colors, with_alpha
from interface.pihomescreen import PiHomeScreen
from screens.PiHole import phview as v
from screens.PiHole import phwidgets as w
from screens.PiHole.allowances import ALLOWANCES
from screens.PiHole.phclient import AuthError, PiHoleClient
from theme.theme import Theme
from util.configuration import CONFIG
from util.helpers import toast
from util.phlog import PIHOME_LOGGER

Builder.load_file("./screens/PiHole/pihole.kv")

_th = Theme()

PAGE_TODAY, PAGE_BLOCKED, PAGE_DEVICES = 0, 1, 2
PAGES = ["Today", "Blocked", "Devices"]
POLL_S = 15
HISTORY_S = 300


class PiHoleScreen(PiHomeScreen):
    """Pi-hole: pause blocking, see and allow what it blocked."""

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
    header_glyph = StringProperty(glyph("verified_user"))
    status_text = StringProperty("")

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._c = None
        self._page = PAGE_TODAY
        self._client = None
        self._conf = None
        self._data = {}
        self._problem = None       # None | "unreachable" | "auth"
        self._blocking_at = 0.0     # monotonic time the blocking state was read
        self._history_at = 0.0
        self._wrote_at = 0.0         # monotonic time of the last blocking change
        self._allowed = set()       # allowed from here this session
        self._shape = None
        self._ui = {}
        self._sheet = None
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._worker = None
        self._tick = None

    # ── Configuration ──

    def _settings(self):
        return (v.is_enabled(CONFIG.get("pihole", "enabled", "0")),
                CONFIG.get("pihole", "host", "").strip(),
                CONFIG.get("pihole", "api_key", "").strip())

    def _ensure_client(self):
        conf = self._settings()
        if conf != self._conf:
            if self._client is not None:
                old = self._client
                threading.Thread(target=old.logout, daemon=True).start()
            self._conf = conf
            self._client = PiHoleClient(conf[1], conf[2]) if conf[0] and conf[1] else None
            self._data, self._problem, self._history_at = {}, None, 0.0
        return self._client

    def on_config_update(self, config):
        super().on_config_update(config)
        if self.is_open:
            self._apply_colors()
            self._close_sheet()
            self._ensure_client()
            self._shape = None
            self._render()
            self._wake.set()

    def _apply_colors(self):
        self._c = sheet_colors(self)
        self.tile_color = with_alpha(hue("devices"), 0.17)
        self.hue_color = hue("devices", self._c, fg=True)

    # ── Lifecycle ──

    def on_enter(self, *args):
        super().on_enter(*args)
        super().on_config_update(CONFIG)
        self._apply_colors()
        self._ensure_client()
        self._stop.clear()
        if self._worker is None or not self._worker.is_alive():
            self._worker = threading.Thread(target=self._poll, daemon=True, name="pihole-poll")
            self._worker.start()
        self._wake.set()
        if self._tick is None:
            self._tick = Clock.schedule_interval(lambda dt: self._countdown(), 1.0)
        self._shape = None
        self._render()

    def on_pre_leave(self, *args):
        self._stop.set()
        self._wake.set()
        if self._tick is not None:
            self._tick.cancel()
            self._tick = None
        self._close_sheet()
        return super().on_pre_leave(*args)

    # ── Reading (background thread) ──

    def _poll(self):
        while not self._stop.is_set():
            client = self._client
            if client is not None:
                self._read(client, self._page)
            self._wake.wait(POLL_S)
            self._wake.clear()

    def _read(self, client, page):
        got = {}
        started = time.monotonic()
        try:
            got["blocking"] = client.blocking()
            got["summary"] = client.summary()
            if time.monotonic() - self._history_at > HISTORY_S:
                got["history"] = client.history()
            if page == PAGE_BLOCKED:
                got["recent"] = client.recent_blocked()
                got["top"] = client.top_blocked()
            elif page == PAGE_DEVICES:
                got["clients"] = client.top_clients()
            problem = None
        except AuthError:
            problem = "auth"
        except Exception as e:
            if self._problem is None:
                PIHOME_LOGGER.warn("Pi-hole: can't reach it: %s" % e)
            problem = "unreachable"
        Clock.schedule_once(lambda dt: self._on_read(client, got, problem, started), 0)

    def _on_read(self, client, got, problem, started=0.0):
        if client is not self._client:
            return
        if started < self._wrote_at:
            got.pop("blocking", None)      # read before our last change: stale
        self._problem = problem if not got.get("summary") else None
        now = time.monotonic()
        if "blocking" in got:
            self._blocking_at = now
        if "history" in got:
            self._history_at = now
        self._data.update(got)
        self._render()

    def _refresh(self):
        self._wake.set()

    # ── Rendering ──

    def _kind(self):
        enabled, host, _ = self._conf or self._settings()
        if not enabled:
            return "off"
        if not host:
            return "nohost"
        if self._problem:
            return self._problem
        if "summary" not in self._data:
            return "loading"
        return "ok"

    def _blocking(self):
        state, left = v.blocking_state(self._data.get("blocking"))
        if left is not None:
            left = max(0, left - int(time.monotonic() - self._blocking_at))
        return state, left

    def _render(self):
        if not self.is_open or self._c is None:
            return
        kind = self._kind()
        state, left = self._blocking()
        c = self._c
        if kind == "ok":
            text, tone = v.status(state, left)
        elif kind == "unreachable":
            text, tone = v.status(state, left, reachable=False)
        elif kind == "auth":
            text, tone = "Wrong password", "warn"
        else:
            text, tone = "", "muted"
        fg = {"good": c["good"], "warn": c["warn"], "danger": c["danger"]}.get(tone, c["muted"])
        self.status_text, self.status_fg, self.status_fill = text, fg, with_alpha(fg, 0.14)
        lists = None
        if kind == "ok" and self._page == PAGE_BLOCKED:
            lists = (tuple(r["domain"] for r in self._recent()), tuple(sorted(self._allowed)),
                     tuple(d.get("domain") for d in self._data.get("top") or []),
                     "recent" in self._data)
        elif kind == "ok" and self._page == PAGE_DEVICES:
            lists = tuple((r["name"], r["count"]) for r in v.device_rows(self._data.get("clients")))
        shape = (kind, self._page, lists)
        if shape != self._shape:
            self._shape = shape
            self._build(kind)
        if kind == "ok" and self._page == PAGE_TODAY:
            self._update_today(state, left)

    def _recent(self):
        allowed = self._allowed | ALLOWANCES.domains()
        return v.recent_rows(self._data.get("recent"), time.time(), allowed)

    def _build(self, kind):
        c = self._c
        self._ui = {}
        box = self.ids.head_box
        box.clear_widgets()
        body = self.ids.body
        body.clear_widgets()
        if kind != "ok":
            body.add_widget(self._empty(kind))
            return
        seg, _ = segmented(c, PAGES, self._page, self._set_page)
        seg.pos_hint = {"center_y": 0.5}
        box.add_widget(seg)
        if self._page == PAGE_TODAY:
            body.add_widget(self._today())
        elif self._page == PAGE_BLOCKED:
            body.add_widget(self._blocked())
        else:
            body.add_widget(self._devices())

    def _today(self):
        c = self._c
        page = BoxLayout(spacing=dp(16), padding=(dp(16), dp(8), dp(16), dp(16)))
        card = w.ShieldCard(c)
        card.on_pause = self.pause
        card.on_resume = self.resume
        card.on_add = self.add_time
        page.add_widget(card)
        right = BoxLayout(orientation="vertical", spacing=dp(12))
        stats = w.StatsCard(c)
        chart = w.ChartCard(c)
        right.add_widget(stats)
        right.add_widget(chart)
        page.add_widget(right)
        self._ui.update(card=card, stats=stats, chart=chart)
        return page

    def _update_today(self, state, left):
        st = v.stats(self._data.get("summary"))
        self._ui["card"].show(state, left, st["blocked"], st["listed"])
        self._ui["stats"].show(v.stat_tiles(st))
        self._ui["chart"].show(v.hourly(self._data.get("history")), state == "paused")

    def _blocked(self):
        c = self._c
        page = BoxLayout(spacing=dp(16), padding=(dp(16), dp(8), dp(16), dp(16)))
        left = BoxLayout(orientation="vertical", spacing=dp(8))
        head = BoxLayout(size_hint_y=None, height=dp(26), spacing=dp(10))
        t = _text("Just blocked", c, 15)
        t.pos_hint = {"center_y": 0.5}
        head.add_widget(t)
        head.add_widget(_line("Something not loading? Allow it here.", c, 12, color="muted"))
        left.add_widget(head)
        rows = self._recent()
        for row in rows[:5]:
            left.add_widget(w.BlockedRow(c, row, self.ask_allow))
        if not rows:
            msg = "Reading what it blocked..." if "recent" not in self._data else \
                "Nothing blocked lately."
            left.add_widget(_line(msg, c, 14, color="muted", extra=False, size_hint_y=None,
                                  height=dp(40)))
        left.add_widget(Widget())
        page.add_widget(left)
        right = BoxLayout(orientation="vertical", spacing=dp(10), padding=(dp(18), dp(16)),
                          size_hint_x=None, width=dp(312))
        paint(right, c["card"], dp(22))
        right.add_widget(_line("Most blocked today", c, 15, size_hint_y=None, height=dp(22)))
        for r in v.top_rows(self._data.get("top")):
            right.add_widget(w.MeterRow(c, r["domain"], r["count"], r["frac"], c["accent"]))
        right.add_widget(Widget())
        page.add_widget(right)
        return page

    def _devices(self):
        c = self._c
        page = BoxLayout(orientation="vertical", spacing=dp(8), padding=(dp(16), dp(12), dp(16), dp(16)))
        head = BoxLayout(size_hint_y=None, height=dp(26), spacing=dp(10))
        t = _text("Busiest devices", c, 15)
        t.pos_hint = {"center_y": 0.5}
        head.add_widget(t)
        head.add_widget(_line("DNS lookups in the last 24 h. Phones and TVs ask the most.",
                              c, 12, color="muted"))
        page.add_widget(head)
        rows = v.device_rows(self._data.get("clients"))
        for row in rows:
            page.add_widget(w.DeviceRow(c, row, self.hue_color))
        if not rows:
            page.add_widget(_line("Reading the devices...", c, 14, color="muted", extra=False,
                                  size_hint_y=None, height=dp(40)))
        page.add_widget(Widget())
        return page

    def _empty(self, kind):
        c = self._c
        holder = AnchorLayout(padding=(0, dp(30), 0, dp(40)))
        box = BoxLayout(orientation="vertical", spacing=dp(10), size_hint=(None, None),
                        size=(dp(460), dp(196)), padding=(dp(24), dp(20)))
        paint(box, c["card"], dp(22))
        btn = None
        host = (self._conf or self._settings())[1]
        if kind == "off":
            title, hint = "Pi-hole is off", "Turn it on in Settings and give PiHome its address."
            btn = pill(c, "Open Settings", "settings", self._open_settings, kind="accent")
        elif kind == "nohost":
            title, hint = "Where is your Pi-hole?", "Add its address in Settings, like http://pi.hole."
            btn = pill(c, "Open Settings", "settings", self._open_settings, kind="accent")
        elif kind == "auth":
            title = "Pi-hole refused the password"
            hint = "Check the password (or app password) in Settings."
            btn = pill(c, "Open Settings", "settings", self._open_settings, kind="accent")
        elif kind == "unreachable":
            title = "Can't reach Pi-hole"
            hint = "Check it is running at %s." % host
            btn = pill(c, "Try again", "refresh", self._retry, kind="accent")
        else:
            title, hint = "Asking Pi-hole", "Reading today's numbers."
        box.add_widget(label(title, c, size=20, extra=True, halign="center",
                             size_hint_y=None, height=dp(30)))
        box.add_widget(label(hint, c, size=14, color="muted", bold=True, halign="center",
                             valign="top"))
        if btn is not None:
            btn.pos_hint = {"center_x": 0.5}
            box.add_widget(btn)
        holder.add_widget(box)
        return holder

    def _countdown(self):
        if self._kind() != "ok":
            return
        state, left = self._blocking()
        if state == "paused" and left is not None:
            if left <= 0:
                self._refresh()
            self._render()

    # ── Intent ──

    def _set_page(self, i):
        self._page = i
        self._render()
        self._refresh()

    def _retry(self):
        self._problem = None
        self._render()
        self._refresh()

    def _open_settings(self):
        try:
            from interface.pihomescreenmanager import PIHOME_SCREEN_MANAGER
            from util.const import _SETTINGS_SCREEN
            settings = PIHOME_SCREEN_MANAGER.loaded_screens.get(_SETTINGS_SCREEN)
            if settings is not None and hasattr(settings, "request_section"):
                settings.request_section("PiHole")
            PIHOME_SCREEN_MANAGER.goto(_SETTINGS_SCREEN)
        except Exception:
            pass

    def _do(self, fn, done=None, fail="Pi-hole didn't take that"):
        client = self._client
        if client is None:
            return

        def run():
            try:
                result = fn(client)
            except Exception as e:
                PIHOME_LOGGER.error("Pi-hole: %s" % e)
                Clock.schedule_once(lambda dt: toast(fail, "error", 4), 0)
                return
            Clock.schedule_once(lambda dt: done and done(result), 0)
        threading.Thread(target=run, daemon=True, name="pihole-do").start()

    def _blocking_now(self, result):
        self._wrote_at = time.monotonic()
        if isinstance(result, dict) and "blocking" in result:
            self._data["blocking"] = result
            self._blocking_at = self._wrote_at
        self._render()
        self._refresh()

    def pause(self, seconds):
        self._do(lambda cl: cl.set_blocking(False, seconds),
                 lambda r: (self._blocking_now(r),
                            toast("Blocking paused for %s" % v.length(seconds), "warning", 3)))

    def resume(self):
        self._do(lambda cl: cl.set_blocking(True),
                 lambda r: (self._blocking_now(r), toast("Blocking is back on", "success", 3)))

    def add_time(self):
        _, left = self._blocking()
        seconds = (left or 0) + v.ADD_SECONDS
        self._do(lambda cl: cl.set_blocking(False, seconds), self._blocking_now)

    def ask_allow(self, domain):
        sub = v.allow_sub(domain, self._data.get("recent"), time.time())
        sheet = w.AllowSheet(self._c, domain, sub)
        sheet.on_allow = self.allow
        self._show_sheet(sheet)

    def allow(self, domain, seconds):
        self._close_sheet()

        def done(_):
            self._allowed.add(domain)
            if seconds:
                ALLOWANCES.add(domain, time.time() + seconds)
                toast("%s allowed for %s" % (domain, v.length(seconds)), "success", 4)
            else:
                ALLOWANCES.forget(domain)
                toast("%s is allowed" % domain, "success", 4)
            self._render()
        self._do(lambda cl: cl.allow(domain), done)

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

    # ── Knob: turn for pages, press to turn blocking back on ──

    def on_rotary_turn(self, direction, button_pressed):
        if self._sheet is not None or self._kind() != "ok":
            return False
        self._set_page((self._page + direction) % len(PAGES))
        return True

    def on_rotary_pressed(self):
        if self._sheet is None and self._kind() == "ok" and self._blocking()[0] == "paused":
            self.resume()
            return True
        return False

    def on_rotary_long_pressed(self):
        if self.handle_back():
            return True
        self.go_back()
        return True


PIHOME_LOGGER.info("Pi-hole screen module loaded")
