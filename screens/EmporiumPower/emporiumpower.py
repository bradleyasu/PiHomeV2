"""EmporiumPowerScreen: the home's power, in the PiHome design language.

Readings come from ``services/emporia_service.py``, the always-on singleton that
owns the Emporia session, polls live use, fetches costs, hourly and daily totals,
tracks each circuit's runs and evaluates power automations. This screen draws its
snapshots; wording and numbers live in the Kivy-free ``powerview.py``.

Tabs
  Now      what the home is using, the last hour, today and the bill; what's using it
  Today    the day by hour against a usual day; where the energy went, by circuit
  History  daily totals for 7, 14 or 30 days, the usual day, the biggest day, the bill
A circuit (tap a row) opens a sheet: now, today, this bill, the last 7 days, and
"Tell me when it finishes" (a power automation that fires when it goes quiet).

Rotary encoder
  Turn        next / previous tab
  Press       refresh the totals
  Long press  close the sheet, else back
"""

import re
import threading

from kivy.clock import Clock
from kivy.lang import Builder
from kivy.properties import ColorProperty, StringProperty

from components.Sheet.sheetkit import glyph, hue, sheet_colors, with_alpha
from interface.pihomescreen import PiHomeScreen
from screens.EmporiumPower import powerview as pv
from screens.EmporiumPower import powerwidgets as pw
from screens.EmporiumPower.services.emporia_service import EMPORIA_SERVICE, RULES
from theme.theme import Theme
from util.configuration import CONFIG
from util.helpers import toast
from util.phlog import PIHOME_LOGGER

Builder.load_file("./screens/EmporiumPower/emporiumpower.kv")

TABS = ("Now", "Today", "History")
FINISH_ID = "finish_{}"


def finish_rule_id(name):
    return FINISH_ID.format(re.sub(r"[^a-z0-9]+", "_", (name or "").lower()).strip("_") or "circuit")


class EmporiumPowerScreen(PiHomeScreen):

    _th = Theme()
    bg_color = ColorProperty(_th.get_color(_th.BACKGROUND_PRIMARY))
    header_color = ColorProperty(_th.get_color(_th.BACKGROUND_SECONDARY))
    text_color = ColorProperty(_th.get_color(_th.TEXT_PRIMARY))
    muted_color = ColorProperty(_th.get_color(_th.TEXT_SECONDARY))
    accent_color = ColorProperty(_th.get_color(_th.ACCENT_PRIMARY))
    status_color = ColorProperty(_th.get_color(_th.TEXT_SECONDARY))

    header_glyph = StringProperty("")
    tile_color = ColorProperty([1, 1, 1, 0.1])
    hue_color = ColorProperty([1, 1, 1, 1])
    pill_text = StringProperty("")
    pill_color = ColorProperty([1, 1, 1, 1])
    pill_fill = ColorProperty([1, 1, 1, 0.1])

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._colors = None
        self._tab = 0
        self._days = 14
        self._page_key = None
        self._page_update = None
        self._show_tab = None
        self._sheet = None
        self._snap = {}
        self._load_config()

    # ── Configuration ──────────────────────────────────────────────────────────

    def _load_config(self):
        self._email = CONFIG.get("emporiumpower", "email", "").strip()
        self._password = CONFIG.get("emporiumpower", "password", "").strip()
        self._enabled = CONFIG.get("emporiumpower", "enabled", "0").strip().lower() in ("1", "true")
        days = CONFIG.get_int("emporiumpower", "default_days", 14)
        self._days = min(pw.RANGES, key=lambda r: abs(r - days))

    def _configured(self):
        return bool(self._enabled and self._email and self._password)

    def on_config_update(self, config):
        self._load_config()
        super().on_config_update(config)
        if self.is_open:
            self._apply_colors()
            self._close_sheet()
            self._page_key = None
            self._render(EMPORIA_SERVICE.get_snapshot())

    def _apply_colors(self):
        self._colors = c = sheet_colors(self)
        self.header_glyph = glyph("bolt")
        self.tile_color = with_alpha(hue("devices"), 0.17)
        self.hue_color = hue("devices", c, fg=True)
        holder = self.ids.tabs_holder
        holder.clear_widgets()
        seg, show = pw.segmented(c, list(TABS), self._tab, self._pick_tab)
        holder.add_widget(seg)
        self._show_tab = show

    # ── Lifecycle ──────────────────────────────────────────────────────────────

    def on_enter(self, *args):
        super().on_enter(*args)
        self._load_config()
        super().on_config_update(CONFIG)
        self._apply_colors()
        self._page_key = None
        self._render(EMPORIA_SERVICE.get_snapshot())
        EMPORIA_SERVICE.add_listener(self._on_snapshot)

    def on_pre_leave(self, *args):
        EMPORIA_SERVICE.remove_listener(self._on_snapshot)
        self._close_sheet()
        return super().on_pre_leave(*args)

    # ── Rendering ──────────────────────────────────────────────────────────────

    def _on_snapshot(self, snap):
        try:
            self._render(snap)
        except Exception as e:
            PIHOME_LOGGER.error(f"EmporiumPower: render failed: {e}")

    def _state(self, snap):
        if not EMPORIA_SERVICE.available:
            return "missing"
        if not self._configured():
            return "setup"
        return "ok" if snap and snap.get("ok") else "connecting"

    def _render(self, snap):
        if self._colors is None:
            self._apply_colors()
        self._snap = snap or {}
        c = self._colors
        state = self._state(self._snap)
        self.pill_text, tone = {"ok": ("Live", "good"), "connecting": ("Connecting", "muted"),
                                "setup": ("Not set up", "warn"), "missing": ("", "muted")}[state]
        self.pill_color = c.get(tone, c["muted"]) if tone != "muted" else c["muted"]
        self.pill_fill = with_alpha(self.pill_color, 0.14)
        self.ids.tabs_holder.opacity = 1 if state == "ok" else 0
        self.ids.tabs_holder.disabled = state != "ok"

        key = (state, self._tab, self._days if self._tab == 2 else None)
        if key != self._page_key:
            self._page_key = key
            self._build_page(state)
        elif self._page_update is not None:
            self._page_update(self._snap)
        if isinstance(self._sheet, pw.CircuitSheet):
            self._sheet.update(self._snap)

    def _build_page(self, state):
        c = self._colors
        body = self.ids.body
        body.clear_widgets()
        if state == "missing":
            page, update = pw.message_page(
                c, "bolt", "Power needs one more piece",
                "The pyemvue package isn't installed yet. PiHome installs it on the next "
                "restart.")
        elif state == "setup":
            page, update = pw.message_page(
                c, "bolt", "Set up your Emporia monitor",
                "Add your Emporia email and password in Settings > Emporia Power and turn "
                "it on. Readings start a few seconds later.")
        elif state == "connecting":
            page, update = pw.message_page(
                c, "bolt", "Connecting to Emporia...",
                "The first reading usually takes a few seconds.")
        elif self._tab == 0:
            page, update = pw.now_page(c, self._snap, self._open_circuit)
        elif self._tab == 1:
            page, update = pw.today_page(c, self._snap, self._open_circuit)
        else:
            page, update = pw.history_page(c, self._snap, self._days, self._pick_days)
        body.add_widget(page)
        self._page_update = update

    def _pick_tab(self, index):
        if index != self._tab:
            self._tab = index
            if self._show_tab:
                self._show_tab(index)
            self._render(self._snap)

    def _pick_days(self, days):
        if days != self._days:
            self._days = days
            Clock.schedule_once(lambda dt: self._render(self._snap), 0)

    # ── The circuit sheet ──────────────────────────────────────────────────────

    def _open_circuit(self, key):
        self._close_sheet()
        sheet = pw.CircuitSheet(self._colors, key)
        sheet.on_close = self._close_sheet
        sheet.on_finish = lambda: self._toggle_finish(sheet)
        sheet.on_automations = self._open_automations
        sheet.update(self._snap)
        self._sync_finish(sheet)
        self._sheet = sheet
        self.ids.root_layer.add_widget(sheet)
        self._nav_button(False)
        channel = (self._snap.get("channels") or {}).get(key)
        threading.Thread(target=self._fetch_week, args=(sheet, channel), daemon=True,
                         name="emporia-week").start()

    def _fetch_week(self, sheet, channel):
        vals, dates = EMPORIA_SERVICE.daily(channel, 7)
        Clock.schedule_once(lambda dt: sheet.set_week(vals or [], dates or []), 0)

    def _finish_rule(self, sheet):
        rid = finish_rule_id(getattr(sheet, "name", ""))
        rules = RULES.list()["body"]["rules"]
        return next((r for r in rules if r.get("id") == rid), None), rid

    def _sync_finish(self, sheet):
        rule, _rid = self._finish_rule(sheet)
        sheet.set_finish(rule is not None)

    def _toggle_finish(self, sheet):
        rule, rid = self._finish_rule(sheet)
        name = getattr(sheet, "name", "")
        if rule is not None:
            EMPORIA_SERVICE.remove_rule(rid)
            toast(f"Won't tell you when {name} finishes", "info", 4, title="Power", icon="bolt")
        else:
            row = next((r for r in self._snap.get("rows") or [] if r.get("key") == sheet.key), None)
            device = (row or {}).get("name") or name
            resp = EMPORIA_SERVICE.add_or_update_rule({
                "id": rid, "device": device, "direction": "finishes", "limit": pv.RUN_WATTS,
                "quiet": 5, "cooldown": 60,
                "event": {"type": "toast", "title": "Power", "icon": "bolt", "level": "success",
                          "message": "$device finished after $minutes min", "timeout": 15},
            })
            if resp.get("code") == 200:
                toast(f"You'll be told when {name} finishes", "success", 4, title="Power",
                      icon="bolt")
            else:
                toast(resp.get("body", {}).get("message", "Couldn't save that"), "error", 5)
        self._sync_finish(sheet)

    def _open_automations(self):
        self._close_sheet()
        try:
            from interface.pihomescreenmanager import PIHOME_SCREEN_MANAGER
            PIHOME_SCREEN_MANAGER.goto("_automations")
        except Exception as e:
            PIHOME_LOGGER.error(f"EmporiumPower: can't open Automations: {e}")

    def _close_sheet(self, *_):
        sheet, self._sheet = self._sheet, None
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

    # ── Rotary encoder ─────────────────────────────────────────────────────────

    def on_rotary_turn(self, direction, button_pressed):
        if self._sheet is not None or self._state(self._snap) != "ok":
            return True
        self._tab = (self._tab + direction) % len(TABS)
        if self._show_tab:
            self._show_tab(self._tab)
        self._render(self._snap)
        return True

    def on_rotary_pressed(self):
        EMPORIA_SERVICE.refresh()
        return True

    def on_rotary_long_pressed(self):
        if self._sheet is not None:
            self._close_sheet()
        else:
            self.go_back()
        return True
