"""Nanoleaf screen: the wall of panels beside its controls.

The wall is drawn in the colours it shows (an effect's palette, a solid
colour, or per-panel colours). Nothing picked means the whole wall; tap
panels to pick several and colour just those. Colour and Effects tabs on the
right, brightness above them. What to show comes from the Kivy-free
``nlview``; ``nlwidgets`` draws it. Widgets are built when the shape of the
page changes and updated in place otherwise.

Every change is applied to the local copy of the controller's state at once,
then sent from one sender thread, so the screen never waits on the network
and a poll never sends anything back.
"""

import queue
import re
import threading
import time

from kivy.clock import Clock
from kivy.lang import Builder
from kivy.metrics import dp
from kivy.properties import ColorProperty, StringProperty
from kivy.uix.anchorlayout import AnchorLayout
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.widget import Widget

from components.Sheet.sheetkit import glyph, hue, label, paint, sheet_colors, with_alpha
from components.Switch.switch import PiHomeSwitch
from interface.pihomescreen import PiHomeScreen
from screens.Nanoleaf import nlview as v
from screens.Nanoleaf import nlwidgets as w
from screens.Nanoleaf.nanoleaf_api import NanoleafAPI
from screens.Nanoleaf.nanoleaf_discovery import NanoleafDiscovery
from theme.theme import Theme
from util.configuration import CONFIG
from util.helpers import toast
from util.phlog import PIHOME_LOGGER

Builder.load_file("./screens/Nanoleaf/nanoleaf.kv")

_th = Theme()

MAX_CONTROLLERS = 4
LOCK_S = 8.0             # after a change, polls don't overwrite it for this long
SEND_EVERY = 0.15        # while dragging, at most this often
KNOB_STEP = 5
PAIR_SECONDS = 30
TAB_COLOUR, TAB_EFFECTS = 0, 1
_IP = re.compile(r"^\d{1,3}(\.\d{1,3}){3}$")


class NanoleafScreen(PiHomeScreen):
    """Nanoleaf panels: colour, effects, brightness, several controllers."""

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
    header_glyph = StringProperty(glyph("category"))
    status_text = StringProperty("")

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._c = None
        self._controllers = []
        self._active = 0
        self._states = {}        # controller index -> last state (with local changes)
        self._reach = {}         # controller index -> reachable
        self._palettes = {}      # controller index -> {effect: [rgb]}
        self._effects = {}       # controller index -> [effect names]
        self._per_panel = {}     # controller index -> {panel id: rgb}
        self._chosen = None      # ("hs", (h, s)) or ("ct", k): last colour picked here
        self._selected = []
        self._tab = TAB_COLOUR
        self._shape = None
        self._sheet = None
        self._last_change = 0.0
        self._stop = threading.Event()
        self._wake_ev = threading.Event()
        self._poller = None
        self._jobs = queue.Queue()
        self._sender = None
        self._pending = {}
        self._tick = None
        self._discovery = None
        self._found = []
        self._pair_stop = None
        self._ui = {}
        self._load_config()

    # ── Configuration ──

    def _load_config(self):
        ctrls = []
        for i in range(1, MAX_CONTROLLERS + 1):
            ip = CONFIG.get("nanoleaf", "ip_%d" % i, "").strip()
            if not ip:
                continue
            token = CONFIG.get("nanoleaf", "token_%d" % i, "").strip()
            name = CONFIG.get("nanoleaf", "name_%d" % i, "").strip() or "Controller %d" % i
            ctrls.append({"ip": ip, "token": token, "name": name, "slot": i,
                          "api": NanoleafAPI(ip, token) if token else None})
        old = [(c["ip"], c["token"]) for c in self._controllers]
        if old != [(c["ip"], c["token"]) for c in ctrls]:
            self._states, self._reach, self._palettes = {}, {}, {}
            self._effects, self._per_panel = {}, {}
        self._controllers = ctrls
        self._active = min(self._active, max(0, len(ctrls) - 1))
        self._refresh = max(3, CONFIG.get_int("nanoleaf", "refresh_interval", 5))

    def _ctrl(self, idx=None):
        idx = self._active if idx is None else idx
        return self._controllers[idx] if 0 <= idx < len(self._controllers) else None

    def on_config_update(self, config):
        self._load_config()
        super().on_config_update(config)
        if self.is_open:
            self._apply_colors()
            self._close_sheet()
            self._shape = None
            self._render()
            self._wake_ev.set()

    def _apply_colors(self):
        c = sheet_colors(self)
        c["bg"] = list(self.bg_color)
        self._c = c
        self.tile_color = with_alpha(hue("devices"), 0.17)
        self.hue_color = hue("devices", c, fg=True)

    # ── Lifecycle ──

    def on_enter(self, *args):
        super().on_enter(*args)
        super().on_config_update(CONFIG)
        self._load_config()
        self._apply_colors()
        self._stop.clear()
        if self._poller is None or not self._poller.is_alive():
            self._poller = threading.Thread(target=self._poll, daemon=True, name="nanoleaf-poll")
            self._poller.start()
        if self._sender is None or not self._sender.is_alive():
            self._sender = threading.Thread(target=self._send_loop, daemon=True,
                                            name="nanoleaf-send")
            self._sender.start()
        self._shape = None
        self._render()

    def on_pre_leave(self, *args):
        self._flush()
        self._close_sheet()
        self._stop.set()
        self._wake_ev.set()
        return super().on_pre_leave(*args)

    # ── Polling ──

    def _poll(self):
        while not self._stop.is_set():
            idx = self._active
            ctrl = self._ctrl(idx)
            api = ctrl["api"] if ctrl else None
            if api is not None:
                self._poll_once(idx, api)
            self._wake_ev.wait(self._refresh)
            self._wake_ev.clear()

    def _poll_once(self, idx, api):
        try:
            state = api.get_state()
        except Exception as exc:
            PIHOME_LOGGER.warn("Nanoleaf: can't reach controller %d: %s" % (idx + 1, exc))
            Clock.schedule_once(lambda dt: self._on_state(idx, None, None, None), 0)
            return
        per_panel = None
        if ((state.get("effects") or {}).get("select")) == "*Static*":
            try:
                per_panel = api.get_panel_colors()
            except Exception:
                per_panel = None
        effects = None
        if idx not in self._effects:
            try:
                effects = api.get_all_effects()
            except Exception as exc:
                PIHOME_LOGGER.warn("Nanoleaf: effects not read: %s" % exc)
        Clock.schedule_once(lambda dt: self._on_state(idx, state, per_panel, effects), 0)

    def _on_state(self, idx, state, per_panel, effects):
        if effects is not None:
            self._palettes[idx] = v.palettes_from(effects)
            names = [a.get("animName") for a in effects if a.get("animName")]
            self._effects[idx] = sorted(names, key=lambda n: n.strip().lower())
        if state is None:
            self._reach[idx] = False
        else:
            self._reach[idx] = True
            locked = (time.monotonic() - self._last_change) < LOCK_S
            if not locked or idx not in self._states:
                self._states[idx] = state
                if per_panel is not None:
                    self._per_panel[idx] = per_panel
                elif v.effect_name(state) or state.get("state", {}).get("colorMode") != "effect":
                    self._per_panel[idx] = {}
        if idx == self._active:
            self._render()

    # ── Rendering ──

    def _kind(self):
        ctrl = self._ctrl()
        if ctrl is None:
            return "none"
        if not ctrl["token"]:
            return "unpaired"
        state = self._states.get(self._active)
        if state is None:
            return "unreachable" if self._reach.get(self._active) is False else "connecting"
        return "on" if v.is_on(state) else "off"

    def _render(self):
        if not self.is_open or self._c is None:
            return
        idx = self._active
        state = self._states.get(idx)
        kind = self._kind()
        text, tone = v.status(self._ctrl(), state, self._reach.get(idx, True) is not False)
        c = self._c
        fg = {"good": c["good"], "warn": c["warn"], "danger": c["danger"]}.get(tone, c["muted"])
        self.status_text, self.status_fg, self.status_fill = text, fg, with_alpha(fg, 0.14)
        ids = tuple(p.get("panelId") for p in v.panels(state))
        shape = (kind, idx, ids, self._tab, tuple(c_["name"] for c_ in self._controllers),
                 tuple(self._effects.get(idx) or ()) if self._tab == TAB_EFFECTS else None)
        if shape != self._shape:
            self._shape = shape
            self._build(kind)
        self._update(kind)

    def _build(self, kind):
        c = self._c
        self._ui = {}
        self._build_header(kind)
        body = self.ids.body
        body.clear_widgets()
        if kind in ("none", "unpaired", "unreachable", "connecting"):
            body.add_widget(self._empty(kind))
            return
        if kind == "off":
            body.add_widget(self._off_page())
            return
        page = BoxLayout(spacing=dp(16), padding=(dp(16), dp(6), dp(16), dp(16)))
        left = BoxLayout(orientation="vertical", spacing=dp(6))
        line = BoxLayout(size_hint_y=None, height=dp(32), spacing=dp(10))
        self._ui["sel"] = w._text("", c, 14)
        self._ui["sel"].pos_hint = {"center_y": 0.5}
        self._ui["hint"] = w._line("Tap panels to colour just those", c, 13, color="muted")
        line.add_widget(self._ui["sel"])
        line.add_widget(self._ui["hint"])
        self._ui["clear"] = w.pill(c, "Clear", "", self.clear_selection, height=dp(32))
        line.add_widget(self._ui["clear"])
        left.add_widget(line)
        holder = BoxLayout()
        paint(holder, with_alpha(c["text"], 0.03), dp(22))
        wall = w.PanelWall(c)
        wall.on_panel = self.tap_panel
        holder.add_widget(wall)
        left.add_widget(holder)
        self._ui["wall"] = wall
        page.add_widget(left)

        right = BoxLayout(orientation="vertical", spacing=dp(14), size_hint_x=None, width=dp(312))
        seg, _ = w.segmented(c, ["Colour", "Effects"], self._tab, self._set_tab, width=dp(312))
        right.add_widget(seg)
        pill = w.BrightnessPill(c)
        pill.on_change = lambda level: self.set_brightness(level, False)
        pill.on_done = lambda level: self.set_brightness(level, True)
        right.add_widget(pill)
        self._ui["pill"] = pill
        if self._tab == TAB_COLOUR:
            panel = w.ColourPanel(c)
            panel.on_color = self.pick_color
            panel.on_white = self.pick_white
            panel.on_wheel = self.open_wheel
            self._ui["colour"] = panel
        else:
            rows = v.effect_rows(self._effects.get(self._active), self._palettes.get(self._active),
                                 None)
            panel = w.EffectsPanel(c, rows)
            panel.on_effect = self.pick_effect
            self._ui["effects"] = panel
        right.add_widget(panel)
        page.add_widget(right)
        body.add_widget(page)

    def _build_header(self, kind):
        c = self._c
        box = self.ids.head_box
        box.clear_widgets()
        if len(self._controllers) > 1:
            names = [v.short_name(x["name"]) for x in self._controllers]
            seg, _ = w.segmented(c, names, self._active, self.select_controller)
            seg.pos_hint = {"center_y": 0.5}
            box.add_widget(seg)
        if len(self._controllers) < MAX_CONTROLLERS:
            box.add_widget(w.circle(c, "add", dp(40), self.open_add))
        if kind in ("on", "off"):
            sw = PiHomeSwitch(size=(dp(52), dp(30)))
            sw.size_hint = (None, None)
            sw.pos_hint = {"center_y": 0.5}
            sw.on_change = lambda value: self.set_power(bool(value))
            box.add_widget(sw)
            self._ui["switch"] = sw

    def _update(self, kind):
        state = self._states.get(self._active)
        sw = self._ui.get("switch")
        if sw is not None:
            sw.set_state(v.is_on(state), animate=False)
        if kind == "off":
            self._ui["wall"].set(v.panels(state), {}, [], dim=True)
            self._ui["off"].text = v.off_text(self._ctrl()["name"], state)
            return
        if kind != "on":
            return
        shown = self._shown()
        self._selected = [p for p in self._selected if p in shown] if shown else self._selected
        self._ui["wall"].set(v.panels(state), shown, self._selected)
        n = len(self._selected)
        sel = self._ui["sel"]
        sel.text = v.selection_text(n)
        self._ui["hint"].opacity = 0 if n else 1
        self._ui["clear"].opacity = 1 if n else 0
        self._ui["clear"].disabled = not n
        self._ui["pill"].set_level(v.brightness(state))
        fx = v.effect_name(state)
        if "effects" in self._ui:
            self._ui["effects"].set_playing(fx)
        if "colour" in self._ui:
            hs = kelvin = None
            mode = state.get("state", {}).get("colorMode")
            if not fx and self._chosen and (n or state.get("effects", {}).get("select") == "*Static*"):
                hs, kelvin = (self._chosen[1], None) if self._chosen[0] == "hs" else (None, self._chosen[1])
            elif not fx and mode == "hs":
                hs = (state["state"]["hue"]["value"], state["state"]["sat"]["value"])
            elif not fx and mode == "ct":
                kelvin = state["state"]["ct"]["value"]
            self._ui["colour"].mark(hs, kelvin)

    def _shown(self):
        idx = self._active
        return v.wall_colors(self._states.get(idx), self._palettes.get(idx),
                             self._per_panel.get(idx))

    def _empty(self, kind):
        c = self._c
        ctrl = self._ctrl()
        holder = AnchorLayout(padding=(0, dp(30), 0, dp(40)))
        box = BoxLayout(orientation="vertical", spacing=dp(10), size_hint=(None, None),
                        size=(dp(460), dp(196)), padding=(dp(24), dp(20)),
                        pos_hint={"center_x": 0.5, "center_y": 0.5})
        paint(box, c["card"], dp(22))
        btn = None
        if kind == "none":
            title = "No controllers yet"
            hint = "Add the Nanoleaf controllers on this network to colour their panels here."
            btn = w.pill(c, "Add a controller", "add", self.open_add, kind="accent")
        elif kind == "unpaired":
            title = "%s isn't paired" % ctrl["name"]
            hint = "Pair it once and PiHome remembers it. It takes a press on the controller."
            btn = w.pill(c, "Pair", "link", lambda: self.start_pairing(self._active), kind="accent")
        elif kind == "unreachable":
            title = "Can't reach %s" % ctrl["name"]
            hint = "Check it is powered and on this network (%s)." % ctrl["ip"]
            btn = w.pill(c, "Try again", "refresh", self.retry, kind="accent")
        else:
            title = "Connecting to %s" % ctrl["name"]
            hint = "Reading its panels and effects."
        box.add_widget(label(title, c, size=20, extra=True, halign="center",
                             size_hint_y=None, height=dp(30)))
        box.add_widget(label(hint, c, size=14, color="muted", bold=True, halign="center",
                             valign="top"))
        if btn is not None:
            btn.pos_hint = {"center_x": 0.5}
            box.add_widget(btn)
        holder.add_widget(box)
        return holder

    def _off_page(self):
        c = self._c
        page = BoxLayout(orientation="vertical", spacing=dp(12), padding=(dp(16), dp(6), dp(16), dp(16)))
        holder = BoxLayout()
        paint(holder, with_alpha(c["text"], 0.03), dp(22))
        wall = w.PanelWall(c)
        holder.add_widget(wall)
        page.add_widget(holder)
        self._ui["wall"] = wall
        off = label("", c, size=15, color="muted", bold=True, halign="center",
                    size_hint_y=None, height=dp(24))
        self._ui["off"] = off
        page.add_widget(off)
        row = BoxLayout(size_hint_y=None, height=dp(48))
        row.add_widget(Widget())
        row.add_widget(w.pill(c, "Turn on", "power_settings_new", lambda: self.set_power(True),
                              kind="accent", height=dp(48)))
        row.add_widget(Widget())
        page.add_widget(row)
        return page

    # ── Intent ──

    def select_controller(self, i):
        if i == self._active:
            return
        self._flush()
        self._active = i
        self._selected = []
        self._chosen = None
        self._shape = None
        self._render()
        self._wake_ev.set()

    def retry(self):
        self._reach.pop(self._active, None)
        self._shape = None
        self._render()
        self._wake_ev.set()

    def _set_tab(self, i):
        self._tab = i
        self._render()

    def tap_panel(self, pid):
        self._selected = v.toggle(self._selected, pid)
        self._render()

    def clear_selection(self):
        self._selected = []
        self._render()

    def _local(self, fn):
        """Change the local copy of the state, then redraw."""
        state = self._states.get(self._active)
        if state is None:
            return None
        self._last_change = time.monotonic()
        fn(state.setdefault("state", {}), state)
        self._render()
        return state

    def _wake(self, api):
        state = self._states.get(self._active)
        if state is not None and not v.is_on(state):
            self._local(lambda s, st: s.__setitem__("on", {"value": True}))
            self._jobs.put(lambda: api.set_power(True))

    def _plain(self, st):
        st.setdefault("effects", {})["select"] = "*Solid*"
        self._per_panel[self._active] = {}

    def pick_color(self, hue_, sat):
        self._apply_rgb(v.hsv_rgb(hue_, sat), ("hs", (hue_, sat)),
                        lambda api: api.set_hs(hue_, sat),
                        lambda s: (s.__setitem__("colorMode", "hs"),
                                   s.__setitem__("hue", {"value": int(round(hue_)) % 360}),
                                   s.__setitem__("sat", {"value": int(round(sat))})))

    def pick_white(self, kelvin):
        self._apply_rgb(v.kelvin_rgb(kelvin), ("ct", kelvin),
                        lambda api: api.set_ct(kelvin),
                        lambda s: (s.__setitem__("colorMode", "ct"),
                                   s.__setitem__("ct", {"value": int(kelvin)})))

    def _apply_rgb(self, rgb, chosen, send_all, local_all, final=True):
        ctrl = self._ctrl()
        api = ctrl and ctrl["api"]
        if not api:
            return
        self._wake(api)
        self._chosen = chosen
        kind, data = v.send_plan(self._selected, self._shown(), rgb)
        if kind == "all":
            def change(s, st):
                local_all(s)
                self._plain(st)
            self._local(change)
            self._queue("color", lambda: send_all(api), final)
        else:
            def change(s, st):
                s["colorMode"] = "effect"
                st.setdefault("effects", {})["select"] = "*Static*"
                self._per_panel[self._active] = dict(data)
            self._local(change)
            self._queue("color", lambda: api.set_panel_colors(data), final)

    def pick_effect(self, name):
        ctrl = self._ctrl()
        api = ctrl and ctrl["api"]
        if not api:
            return
        self._wake(api)
        self._selected = []

        def change(s, st):
            s["colorMode"] = "effect"
            st.setdefault("effects", {})["select"] = name
            self._per_panel[self._active] = {}
        self._local(change)
        self._queue("effect", lambda: api.set_effect(name), True)

    def set_brightness(self, level, final):
        ctrl = self._ctrl()
        api = ctrl and ctrl["api"]
        if not api:
            return
        level = int(max(1, min(100, round(level))))
        self._wake(api)
        self._local(lambda s, st: s.__setitem__("brightness", {"value": level}))
        self._queue("bri", lambda: api.set_brightness(level), final)

    def set_power(self, on):
        ctrl = self._ctrl()
        api = ctrl and ctrl["api"]
        if not api:
            return
        self._local(lambda s, st: s.__setitem__("on", {"value": bool(on)}))
        self._queue("power", lambda: api.set_power(bool(on)), True)

    # ── Sending: one thread, coalesced while dragging ──

    def _queue(self, kind, job, final):
        self._pending[kind] = job
        if final:
            self._flush()
            return
        if self._tick is None:
            self._flush_pending()
            self._tick = Clock.schedule_interval(lambda dt: self._flush_pending(), SEND_EVERY)

    def _flush_pending(self):
        pending, self._pending = self._pending, {}
        for job in pending.values():
            self._jobs.put(job)
        if not pending and self._tick is not None:
            self._tick.cancel()
            self._tick = None

    def _flush(self):
        if self._tick is not None:
            self._tick.cancel()
            self._tick = None
        self._flush_pending()

    def _send_loop(self):
        while True:
            try:
                job = self._jobs.get(timeout=1.0)
            except queue.Empty:
                if self._stop.is_set():
                    return
                continue
            try:
                job()
            except Exception as exc:
                PIHOME_LOGGER.error("Nanoleaf: send failed: %s" % exc)
                Clock.schedule_once(lambda dt: toast("The Nanoleaf didn't take that", "warning", 3), 0)

    # ── Sheets ──

    def _show_sheet(self, sheet):
        self._close_sheet()
        self._sheet = sheet
        sheet.on_close = self._close_sheet
        self.ids.root_layer.add_widget(sheet)
        self._nav_button(False)

    def _close_sheet(self, *_):
        sheet, self._sheet = self._sheet, None
        if self._discovery is not None:
            self._discovery.stop()
            self._discovery = None
        if self._pair_stop is not None:
            self._pair_stop.set()
            self._pair_stop = None
        if sheet is None:
            return
        self._flush()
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

    def open_wheel(self):
        state = self._states.get(self._active) or {}
        if self._chosen and self._chosen[0] == "hs":
            h, s = self._chosen[1]
        else:
            h = state.get("state", {}).get("hue", {}).get("value", 0)
            s = state.get("state", {}).get("sat", {}).get("value", 100) or 100
        sheet = w.WheelSheet(self._c, v.selection_text(len(self._selected)), h, s)
        sheet.on_color = self._wheel_color
        self._show_sheet(sheet)

    def _wheel_color(self, hue_, sat):
        ctrl = self._ctrl()
        api = ctrl and ctrl["api"]
        if not api:
            return
        self._apply_rgb(v.hsv_rgb(hue_, sat), ("hs", (hue_, sat)),
                        lambda a: a.set_hs(hue_, sat),
                        lambda s: (s.__setitem__("colorMode", "hs"),
                                   s.__setitem__("hue", {"value": int(round(hue_)) % 360}),
                                   s.__setitem__("sat", {"value": int(round(sat))})),
                        final=False)

    # ── Adding and pairing ──

    def open_add(self):
        sheet = w.AddSheet(self._c)
        sheet.on_add = self._add_found
        sheet.on_typed = sheet.show_ip
        sheet.on_ip = self._add_typed
        self._show_sheet(sheet)
        if not NanoleafDiscovery.is_available():
            sheet.show_ip()
            return
        self._found = []
        sheet.show_find("Looking on this network...", [])
        disc = NanoleafDiscovery(
            on_found=lambda d: Clock.schedule_once(lambda dt: self._on_found(d), 0),
            on_complete=lambda ds: Clock.schedule_once(lambda dt: self._on_found(None, True), 0))
        self._discovery = disc
        disc.start()

    def _on_found(self, device, done=False):
        sheet = self._sheet
        if not isinstance(sheet, w.AddSheet) or sheet.mode != "find":
            return
        if device is not None and device.get("ip") not in [d.get("ip") for d in self._found]:
            self._found.append(device)
        n = len(self._found)
        if done:
            sub = "None found. Type its address instead." if not n else \
                ("Found 1" if n == 1 else "Found %d" % n)
        else:
            sub = "Looking on this network... %d found" % n
        sheet.show_find(sub, v.found_rows(self._found, self._controllers))

    def _add_found(self, row):
        self._add(row["ip"], row["name"])

    def _add_typed(self, text):
        ip = (text or "").strip()
        if not _IP.match(ip):
            toast("That doesn't look like an IP address", "warning", 3)
            return
        if ip in [c["ip"] for c in self._controllers]:
            toast("That controller is already added", "info", 3)
            return
        self._add(ip, "Nanoleaf %s" % ip.split(".")[-1])

    def _add(self, ip, name):
        slot = v.next_slot(self._controllers, MAX_CONTROLLERS)
        if slot is None:
            toast("PiHome holds 4 controllers. Remove one in Settings first.", "warning", 4)
            return
        if self._discovery is not None:
            self._discovery.stop()
            self._discovery = None
        CONFIG.set("nanoleaf", "ip_%d" % slot, ip)
        CONFIG.set("nanoleaf", "name_%d" % slot, name)
        self._load_config()
        idx = next(i for i, c in enumerate(self._controllers) if c["slot"] == slot)
        self.select_controller(idx)
        self.start_pairing(idx)

    def start_pairing(self, idx):
        ctrl = self._ctrl(idx)
        if ctrl is None:
            return
        sheet = self._sheet if isinstance(self._sheet, w.AddSheet) else None
        if sheet is None:
            sheet = w.AddSheet(self._c)
            self._show_sheet(sheet)
        if self._pair_stop is not None:
            self._pair_stop.set()
        stop = threading.Event()
        self._pair_stop = stop
        sheet.on_retry = lambda: self.start_pairing(idx)
        sheet.mode = None
        sheet.show_pair(ctrl["name"], PAIR_SECONDS)
        threading.Thread(target=self._pair, args=(stop, ctrl["ip"], ctrl["slot"], ctrl["name"]),
                         daemon=True, name="nanoleaf-pair").start()

    def _pair(self, stop, ip, slot, name):
        api = NanoleafAPI(ip)
        end = time.monotonic() + PAIR_SECONDS
        while not stop.is_set() and time.monotonic() < end:
            left = int(end - time.monotonic())
            Clock.schedule_once(lambda dt, l=left: self._pair_tick(stop, name, l), 0)
            try:
                token = api.pair()
            except Exception:
                token = None
            if token:
                Clock.schedule_once(lambda dt, t=token: self._paired(stop, slot, name, t), 0)
                return
            stop.wait(2)
        if not stop.is_set():
            Clock.schedule_once(lambda dt: self._pair_tick(stop, name, 0, failed=True), 0)

    def _pair_tick(self, stop, name, left, failed=False):
        if stop is not self._pair_stop or not isinstance(self._sheet, w.AddSheet):
            return
        self._sheet.show_pair(name, left, failed=failed)

    def _paired(self, stop, slot, name, token):
        if stop.is_set():
            return
        CONFIG.set("nanoleaf", "token_%d" % slot, token)
        self._close_sheet()
        self._load_config()
        self._shape = None
        self._render()
        self._wake_ev.set()
        toast("Paired with %s" % name, "success", 3)

    # ── Knob: turn for brightness, press for on/off ──

    def on_rotary_turn(self, direction, button_pressed):
        state = self._states.get(self._active)
        if state is None or self._sheet is not None or not (self._ctrl() or {}).get("api"):
            return False
        level = v.brightness(state) if v.is_on(state) else 0
        self.set_brightness(level + direction * KNOB_STEP, False)
        return True

    def on_rotary_pressed(self):
        state = self._states.get(self._active)
        if state is None or self._sheet is not None or not (self._ctrl() or {}).get("api"):
            return False
        self.set_power(not v.is_on(state))
        return True

    def on_rotary_long_pressed(self):
        if self.handle_back():
            return True
        self.go_back()
        return True


PIHOME_LOGGER.info("Nanoleaf screen module loaded")
