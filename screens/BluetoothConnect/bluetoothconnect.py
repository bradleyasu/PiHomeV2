"""Bluetooth: your BLE devices, what they send, and what each button does.

The BLE link itself belongs to screens/BluetoothConnect/services/ble_service.py
and runs whether or not this screen is open. The screen shows paired devices as
cards and a live feed of the commands they send; tapping Bind on a command
opens a sheet that binds it to an action, so nothing needs an API call. What to
show is decided in btmodel.py (tests/test_btmodel.py).
"""

import time

from kivy.clock import Clock
from kivy.lang import Builder
from kivy.metrics import dp, sp
from kivy.properties import BooleanProperty, ColorProperty, StringProperty
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.scrollview import ScrollView
from kivy.uix.widget import Widget

from interface.pihomescreen import PiHomeScreen
from theme.theme import Theme
from util.configuration import CONFIG
from util.helpers import toast
from util.phlog import PIHOME_LOGGER

from screens.BluetoothConnect import btmodel as bm
from screens.BluetoothConnect.btwidgets import (
    BtBindSheet, BtButton, BtDeviceCard, BtFeedRow, BtGlyphTile, BtPairSheet,
    BtTokenPill, kicker, label, paint, with_alpha,
)
from screens.BluetoothConnect.services.ble_service import BINDINGS, BLE_SERVICE

Builder.load_file("./screens/BluetoothConnect/bluetoothconnect.kv")

_TH = Theme()

_DEVICE_HUE = "#9FD0F0"   # the "devices" category hue, as in the app menu


def _hex(h):
    h = h.lstrip("#")
    return [int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4)] + [1.0]


def _glyph(name):
    try:
        from components.Toast.toastmodel import icon_glyph
        return icon_glyph(name) or ""
    except Exception:
        return ""


class BluetoothConnectScreen(PiHomeScreen):

    bg_color = ColorProperty(_TH.get_color(_TH.BACKGROUND_PRIMARY))
    header_color = ColorProperty(_TH.get_color(_TH.BACKGROUND_SECONDARY))
    text_color = ColorProperty(_TH.get_color(_TH.TEXT_PRIMARY))
    muted_color = ColorProperty(_TH.get_color(_TH.TEXT_SECONDARY))
    accent_color = ColorProperty(_TH.get_color(_TH.ACCENT_PRIMARY))
    status_color = ColorProperty(_TH.get_color(_TH.TEXT_SECONDARY))

    tile_color = ColorProperty([0.62, 0.82, 0.94, 0.17])
    hue_color = ColorProperty(_hex(_DEVICE_HUE))
    pill_fill = ColorProperty([1, 1, 1, 0.07])
    pill_color = ColorProperty([0.6, 0.6, 0.6, 1])
    pill_text = StringProperty("")
    header_glyph = StringProperty(_glyph("bluetooth"))
    show_add = BooleanProperty(True)

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._snapshot = None
        self._view = None
        self._device_box = None
        self._feed_box = None
        self._sheet = None
        self._tick_ev = None
        self._colors = None
        Clock.schedule_once(self._wire, 0)

    def _wire(self, *_):
        btn = self.ids.get("add_btn")
        if btn is not None:
            btn.tap_callback = self.open_pair

    # ── Lifecycle ────────────────────────────────────────────────────────────

    def on_enter(self, *args):
        super().on_enter(*args)
        # Theme first: rows are handed colours when they are built.
        self.on_config_update(CONFIG)
        BLE_SERVICE.add_listener(self._on_snapshot)
        self._apply(BLE_SERVICE.get_snapshot())
        # "12 s ago" has to keep counting even when nothing arrives.
        self._tick_ev = Clock.schedule_interval(
            lambda dt: self._apply(BLE_SERVICE.get_snapshot()), 10)
        return None

    def on_pre_leave(self, *args):
        BLE_SERVICE.remove_listener(self._on_snapshot)
        # A scan left running keeps the radio busy and starves reconnects.
        BLE_SERVICE.stop_scan()
        if self._tick_ev is not None:
            self._tick_ev.cancel()
            self._tick_ev = None
        self._close_sheet()
        return super().on_pre_leave(*args)

    def on_config_update(self, config):
        super().on_config_update(config)
        self._colors = self._make_colors()
        c = self._colors
        self.tile_color = with_alpha(self._hue("devices"), 0.17)
        self.hue_color = self._hue("devices", fg=True)
        btn = self.ids.get("add_btn")
        if btn is not None:
            btn.fill_color = c["accent"]
            btn.label_color = c["on_accent"]
        if self.is_open:
            self._view = None   # rebuild with the new colours
            self._apply(BLE_SERVICE.get_snapshot())

    def _make_colors(self):
        th = Theme()
        surface = th.get_color(th.BACKGROUND_SURFACE)
        border = th.get_color(th.BACKGROUND_BORDER)
        sheet = th.get_color(th.BACKGROUND_SECONDARY)
        accent = list(self.accent_color)
        lum = 0.2126 * accent[0] + 0.7152 * accent[1] + 0.0722 * accent[2]
        bg = list(self.bg_color)
        return {
            "text": list(self.text_color),
            "muted": list(self.muted_color),
            "accent": accent,
            "on_accent": [0.12, 0.1, 0.09, 1] if lum > 0.5 else [1, 1, 1, 1],
            "card": [surface[0], surface[1], surface[2], 1.0],
            "line": [border[0], border[1], border[2], 1.0],
            "sheet": [sheet[0], sheet[1], sheet[2], 1.0],
            "good": th.get_color(th.ALERT_SUCCESS),
            "warn": th.get_color(th.ALERT_WARNING),
            "dark": (0.2126 * bg[0] + 0.7152 * bg[1] + 0.0722 * bg[2]) < 0.5,
        }

    def _hue(self, name, fg=False):
        """A category hue; as a glyph colour on a light theme it is darkened."""
        try:
            from composites.AppMenu.appmodel import CATEGORY_HUES
            rgba = _hex(CATEGORY_HUES.get(name, _DEVICE_HUE))
        except Exception:
            rgba = _hex(_DEVICE_HUE)
        if fg and self._colors is not None and not self._colors["dark"]:
            rgba = [rgba[0] * 0.5, rgba[1] * 0.5, rgba[2] * 0.5, 1]
        return rgba

    def _tone(self, tone):
        c = self._colors
        return {bm.TONE_OK: c["good"], bm.TONE_WARN: c["warn"],
                bm.TONE_ACCENT: c["accent"]}.get(tone, c["muted"])

    # ── Snapshot -> UI ───────────────────────────────────────────────────────

    def _on_snapshot(self, snapshot):
        self._apply(snapshot)

    def _apply(self, snapshot):
        if self._colors is None:
            self._colors = self._make_colors()
        self._snapshot = snapshot
        view, pill, tone = bm.screen_state(snapshot)
        self.pill_text = pill
        self.pill_color = self._tone(tone)
        self.pill_fill = with_alpha(self.pill_color, 0.12)
        self.header_glyph = _glyph({
            bm.VIEW_INSTALLING: "bluetooth_disabled", bm.VIEW_OFF: "bluetooth_disabled",
        }.get(view, "bluetooth_connected" if tone == bm.TONE_OK else "bluetooth"))
        self.show_add = view in (bm.VIEW_DEVICES, )

        if view != self._view:
            self._view = view
            self._build_view(view)
        if view == bm.VIEW_DEVICES:
            self._render_devices(snapshot.get("devices") or [])
            self._render_feed(snapshot.get("recent") or [])

    def _build_view(self, view):
        body = self.ids.get("body")
        if body is None:
            return
        body.clear_widgets()
        self._build_view_reset()
        self._device_box = self._feed_box = None
        if view == bm.VIEW_DEVICES:
            self._build_devices(body)
        elif view == bm.VIEW_EMPTY:
            self._build_empty(body)
        else:
            self._build_off(body, installing=(view == bm.VIEW_INSTALLING))

    # Devices + live feed

    def _build_devices(self, body):
        c = self._colors
        left = BoxLayout(orientation="vertical", size_hint_x=None, width=dp(420),
                         spacing=dp(8))
        left.add_widget(kicker(" DEVICES", c))
        scroll = ScrollView(do_scroll_x=False, bar_width=dp(3),
                            bar_color=with_alpha(c["accent"], 0.6))
        self._device_box = BoxLayout(orientation="vertical", size_hint_y=None, spacing=dp(10))
        self._device_box.bind(minimum_height=self._device_box.setter("height"))
        scroll.add_widget(self._device_box)
        left.add_widget(scroll)

        panel = BoxLayout(orientation="vertical", padding=dp(10), spacing=dp(6))
        paint(panel, with_alpha(c["text"], 0.045), dp(18))
        head = BoxLayout(size_hint_y=None, height=dp(20), spacing=dp(8), padding=(dp(4), 0))
        live = kicker("LIVE", c)
        live.size_hint_x = None
        live.width = dp(36)
        head.add_widget(live)
        head.add_widget(label("What your devices send", c, size=12, color="muted", bold=True,
                              halign="right"))
        panel.add_widget(head)
        feed_scroll = ScrollView(do_scroll_x=False, bar_width=dp(3),
                                 bar_color=with_alpha(c["accent"], 0.6))
        self._feed_box = BoxLayout(orientation="vertical", size_hint_y=None, spacing=dp(4))
        self._feed_box.bind(minimum_height=self._feed_box.setter("height"))
        feed_scroll.add_widget(self._feed_box)
        self._feed_scroll = feed_scroll
        panel.add_widget(feed_scroll)

        body.add_widget(left)
        body.add_widget(panel)

    def _render_devices(self, devices):
        box = self._device_box
        if box is None:
            return
        c = self._colors
        box.clear_widgets()
        for device in devices:
            card = bm.device_card(device)
            on = card["connected"]
            widget = BtDeviceCard(
                name=card["name"], state=card["state"], sub=card["sub"],
                glyph=_glyph("settings_remote"),
                card_color=with_alpha(c["text"], 0.07 if on else 0.035),
                tile_color=with_alpha(self._hue("devices"), 0.17) if on else with_alpha(c["text"], 0.07),
                hue_color=self._hue("devices", fg=True) if on else c["muted"],
                state_color=self._tone(card["tone"]),
                text_color=c["text"], muted_color=c["muted"],
                button_color=with_alpha(c["text"], 0.06))
            widget.ids.forget_btn.tap_callback = (
                lambda a=card["address"], n=card["name"]: self._confirm_forget(a, n))
            box.add_widget(widget)

    def _render_feed(self, recent):
        box = self._feed_box
        if box is None:
            return
        c = self._colors
        box.clear_widgets()
        rows = bm.feed_rows(recent, BINDINGS.list()["body"]["rules"], limit=20)
        if not rows:
            box.add_widget(label("Press a button on a device and it shows up here, "
                                 "ready to bind.", c, size=13.5, color="muted", bold=True,
                                 halign="center", size_hint_y=None, height=dp(90)))
            return
        for row in rows:
            widget = BtFeedRow(
                token=row["token"], action=row["action"], meta=row["meta"],
                row_color=with_alpha(c["accent"], 0.12) if row["fresh"] else (0, 0, 0, 0),
                pill_color=with_alpha(c["accent"], 0.18), text_color=c["text"],
                action_color=self._tone(row["tone"]) if row["tone"] else c["text"],
                muted_color=c["muted"])
            if row["unbound"]:
                btn = BtButton(text="Bind", height=dp(34), font_size=sp(13),
                               fill_color=(0, 0, 0, 0), label_color=c["accent"])
                from kivy.graphics import Color, Line
                with btn.canvas.after:
                    Color(*c["accent"])
                    ring = Line(width=1)
                btn.bind(pos=lambda w, v, r=ring: setattr(
                    r, "rounded_rectangle", [w.x, w.y, w.width, w.height, w.height / 2.0]),
                    size=lambda w, v, r=ring: setattr(
                    r, "rounded_rectangle", [w.x, w.y, w.width, w.height, w.height / 2.0]))
                btn.tap_callback = lambda r=row: self.open_bind(r)
                widget.add_trailing(btn)
            if row["bound"] or row["unbound"]:
                widget.tap_callback = lambda r=row: self.open_bind(r)
            box.add_widget(widget)

    def _confirm_forget(self, address, name):
        try:
            from components.Msgbox.msgbox import MSGBOX_BUTTONS, MSGBOX_FACTORY, MSGBOX_TYPES
            MSGBOX_FACTORY.show(
                title=f"Forget {name}?",
                message="PiHome stops connecting to it. Its button bindings are kept.",
                type=MSGBOX_TYPES["WARNING"], buttons=MSGBOX_BUTTONS["YES_NO"],
                on_yes=lambda *_: self._forget(address))
        except Exception as e:
            PIHOME_LOGGER.error(f"Bluetooth: forget prompt failed: {e}")
            self._forget(address)

    def _forget(self, address):
        response = BLE_SERVICE.forget(address)
        toast(response["body"].get("message", "Removed"), "info", 3)

    # Empty: what to flash, and the one rule

    def _build_empty(self, body):
        c = self._colors
        body.padding = (dp(24), dp(10), dp(24), dp(12))
        body.spacing = dp(24)
        left = BoxLayout(orientation="vertical", spacing=dp(12))
        left.add_widget(label("Make a button that runs PiHome", c, size=26, extra=True,
                              valign="top", size_hint_y=None, height=dp(36)))
        left.add_widget(label("Any BLE board works, like an Arduino Nano 33 BLE. Each press "
                              "sends one word, and you choose what that word does here.",
                              c, size=14.5, color="muted", bold=True, valign="top",
                              size_hint_y=None, height=dp(64)))
        steps = ("Flash a sketch that uses the PiHome service UUID",
                 "Tap Add device and pick it from the list",
                 "Press its buttons, then bind each one to an action")
        for i, text in enumerate(steps, 1):
            row = BoxLayout(size_hint_y=None, height=dp(40), spacing=dp(12))
            num = label(str(i), c, size=14, extra=True, halign="center",
                        size_hint=(None, None), width=dp(30), height=dp(30),
                        pos_hint={"center_y": 0.5})
            num.color = self._hue("devices", fg=True)
            paint(num, with_alpha(self._hue("devices"), 0.17), dp(15))
            row.add_widget(num)
            row.add_widget(label(text, c, size=14.5, extra=True))
            left.add_widget(row)
        btn_row = BoxLayout(size_hint_y=None, height=dp(46))
        add = BtButton(text="Add device", glyph=_glyph("add"), height=dp(46),
                       fill_color=c["accent"], label_color=c["on_accent"])
        add.tap_callback = self.open_pair
        btn_row.add_widget(add)
        btn_row.add_widget(Widget())
        left.add_widget(btn_row)
        left.add_widget(Widget())

        card = BoxLayout(orientation="vertical", size_hint=(None, None), width=dp(320),
                         padding=(dp(16), dp(14)), spacing=dp(10), pos_hint={"top": 1})
        card.height = dp(290)
        paint(card, with_alpha(c["text"], 0.05), dp(18))
        card.add_widget(kicker("THE ONLY RULE", c))
        card.add_widget(label("Send a line of text for each press, ending in a new line. "
                              "A number after a colon becomes its value.", c, size=13.5,
                              color="muted", bold=True, valign="top", size_hint_y=None,
                              height=dp(58)))
        for token, note in (("btn_a", "a press"), ("door:open", "with a value"),
                            ("knob:42", "a number, for brightness")):
            line = BoxLayout(size_hint_y=None, height=dp(30), spacing=dp(10))
            pill = BtTokenPill(text=token, color=c["text"], pos_hint={"center_y": 0.5},
                               fill_color=with_alpha(c["accent"], 0.18))
            line.add_widget(pill)
            line.add_widget(label(note, c, size=13, color="muted", bold=True))
            card.add_widget(line)
        card.add_widget(label("New words show up on this screen as Not bound, ready to tap.",
                              c, size=12.5, color="muted", bold=True, valign="top",
                              size_hint_y=None, height=dp(40)))
        right = BoxLayout(orientation="vertical", size_hint_x=None, width=dp(320))
        right.add_widget(card)
        right.add_widget(Widget())
        body.add_widget(left)
        body.add_widget(right)

    # Off / installing

    def _build_off(self, body, installing):
        c = self._colors
        body.padding = (dp(120), dp(10), dp(120), dp(40))
        col = BoxLayout(orientation="vertical", spacing=dp(14))
        col.add_widget(Widget())
        icon = BtGlyphTile(size=(dp(84), dp(84)), pos_hint={"center_x": 0.5},
                           glyph=_glyph("bluetooth_disabled"),
                           fill_color=with_alpha(c["text"], 0.07), glyph_color=c["muted"])
        col.add_widget(icon)
        title = "Bluetooth support is installing" if installing else "Bluetooth is off"
        text = ("PiHome is adding the bleak package. Restart PiHome once it finishes "
                "and this screen comes alive." if installing else
                "PiHome leaves the radio alone while this is off. Turn it on to "
                "reconnect your devices.")
        col.add_widget(label(title, c, size=26, extra=True, halign="center",
                             size_hint_y=None, height=dp(36)))
        col.add_widget(label(text, c, size=15, color="muted", bold=True, halign="center",
                             valign="top", size_hint_y=None, height=dp(48)))
        btn = BtButton(text="Restart PiHome" if installing else "Turn on Bluetooth",
                       height=dp(46), fill_color=c["accent"], label_color=c["on_accent"],
                       pos_hint={"center_x": 0.5})
        btn.tap_callback = self._restart if installing else self._turn_on
        col.add_widget(btn)
        col.add_widget(Widget())
        body.add_widget(col)

    def _turn_on(self):
        CONFIG.set("bluetoothconnect", "enabled", "1")
        self._apply(BLE_SERVICE.get_snapshot())

    def _restart(self):
        try:
            from events.rebootevent import RebootEvent
            RebootEvent(action="restart_pihome", ask=False).execute_safe()
        except Exception as e:
            PIHOME_LOGGER.error(f"Bluetooth: restart failed: {e}")

    def _build_view_reset(self):
        body = self.ids.get("body")
        if body is not None:
            body.padding = (dp(16), dp(4), dp(16), dp(12))
            body.spacing = dp(12)

    # ── Sheets ───────────────────────────────────────────────────────────────

    def _show_sheet(self, sheet):
        self._close_sheet()
        self._sheet = sheet
        self.ids.root_layer.add_widget(sheet)
        self._nav_button(False)   # it sits on the sheet's top-left corner

    @staticmethod
    def _nav_button(show):
        try:
            from util.helpers import get_app
            btn = get_app().menu_button
            btn.enable() if show else btn.disable()
        except Exception:
            pass

    def _close_sheet(self):
        sheet, self._sheet = self._sheet, None
        if sheet is None:
            return
        if isinstance(sheet, BtPairSheet):
            sheet.close()
            BLE_SERVICE.stop_scan()
        if sheet.parent is not None:
            sheet.parent.remove_widget(sheet)
        self._nav_button(True)

    # Bind

    def open_bind(self, row):
        bindings = BINDINGS.list()["body"]["rules"]
        existing = bm.find_binding(bindings, row["command"], row.get("address"))
        sheet = BtBindSheet(self._colors, _glyph, self._hue, row, existing,
                            lambda kind, r=row: self._catalogue(kind, r), ask=self._ask_number)
        sheet.on_save = lambda event, desc, device, r=row: self._save_binding(r, event, desc, device, existing)
        sheet.on_test = lambda event, r=row: self._test_event(event, r)
        sheet.on_remove = lambda e=existing, r=row: self._remove_binding(r, e)
        sheet.on_close = self._close_sheet
        self._show_sheet(sheet)

    def _ask_number(self, spec, current, done):
        from components.ActionPicker.keypad import ask_number
        ask_number(self.ids.root_layer, self._colors, spec, current, done, kicker="Bluetooth")

    def _catalogue(self, kind, row):
        try:
            if kind == bm.KIND_HA:
                from composites.HomeAssistant.hadevicecard import load_ha_favorites
                from services.homeassistant.homeassistant import HOME_ASSISTANT
                states = getattr(HOME_ASSISTANT, "current_states", None) or []
                return bm.ha_choices(load_ha_favorites(), states)
            if kind == bm.KIND_APP:
                from composites.AppMenu import appmodel as am
                apps = [(e.id, e.label, e.glyph) for e in
                        am.menu_entries(list(am.load_entries("./screens").values()))
                        if not e.requires_pin and e.id != "_bluetoothconnect"]
                return bm.app_choices(apps)
            if kind == bm.KIND_TIMER:
                return bm.timer_choices()
            if kind == bm.KIND_SCREEN:
                return bm.screen_choices()
            if kind == bm.KIND_SOUND:
                from services.audio.sfx import SFX
                return bm.sound_choices(list(SFX.SOURCES.keys()))
            if kind == bm.KIND_MESSAGE:
                return bm.message_choices(row["command"], row.get("device")) + [bm.question_choice()]
            from util import screenactions
            if screenactions.has(kind):
                return screenactions.choices(kind)
        except Exception as e:
            PIHOME_LOGGER.error(f"Bluetooth: could not list {kind} actions: {e}")
        return []

    def _save_binding(self, row, event, description, device, existing):
        # Binding to the other scope replaces the old binding, not adds a second.
        if existing and (existing.get("device") or None) != (device or None):
            BLE_SERVICE.unbind(row["command"], device=existing.get("device"))
        response = BLE_SERVICE.bind(row["command"], event, device=device,
                                    description=description)
        ok = response.get("code") == 200
        toast(f"{row['command']} now: {description}" if ok
              else response["body"].get("message", "Could not save"),
              "success" if ok else "warning", 3)
        if ok:
            self._close_sheet()
            self._render_feed((self._snapshot or {}).get("recent") or [])

    def _remove_binding(self, row, existing):
        if not existing:
            return
        BLE_SERVICE.unbind(row["command"], device=existing.get("device"))
        toast(f"{row['command']} is not bound now", "info", 3)
        self._close_sheet()
        self._render_feed((self._snapshot or {}).get("recent") or [])

    def _test_event(self, event, row):
        try:
            from events.pihomeevent import PihomeEventFactory
            from util.rulestore import substitute
            value = row.get("value")
            payload = substitute(event, {"1": value if value is not None else "50"})
            PihomeEventFactory.create_event_from_dict(payload).execute()
        except Exception as e:
            PIHOME_LOGGER.error(f"Bluetooth: test failed: {e}")
            toast("That action failed - check the log", "warning", 3)

    # Pair

    def open_pair(self):
        snapshot = self._snapshot or BLE_SERVICE.get_snapshot()
        if not snapshot.get("available") or not snapshot.get("enabled"):
            return
        seconds = min(30, max(3, CONFIG.get_int("bluetoothconnect", "scan_seconds", 8)))
        pair_key = CONFIG.get("bluetoothconnect", "pair_key", "").strip()
        sheet = BtPairSheet(self._colors, _glyph, self._hue, seconds, bool(pair_key))
        sheet.on_close = self._close_sheet
        sheet.on_pair = self._pair
        sheet.on_rescan = lambda stop=False: (BLE_SERVICE.stop_scan() if stop else self._start_scan())
        self._show_sheet(sheet)
        self._start_scan()

    def _start_scan(self):
        sheet = self._sheet
        if not isinstance(sheet, BtPairSheet):
            return
        started = BLE_SERVICE.start_scan(
            on_found=lambda d, s=sheet: s is self._sheet and s.found(d),
            on_complete=lambda found, s=sheet: s is self._sheet and s.done())
        sheet.scanning(bool(started))
        if not started:
            toast("Could not start a scan. Is another one still running?", "warning", 3)

    def _pair(self, device):
        response = BLE_SERVICE.pair(device.get("address"), device.get("name"))
        ok = response.get("code") == 200
        toast(response["body"].get("message", "Paired"), "success" if ok else "warning", 3)
        if ok:
            self._close_sheet()

    # ── Rotary encoder ───────────────────────────────────────────────────────

    def on_rotary_turn(self, direction, button_pressed):
        if isinstance(self._sheet, BtBindSheet):
            self._sheet.knob_turn(direction)
            return True
        scroll = getattr(self, "_feed_scroll", None)
        if scroll is not None and self._feed_box is not None:
            scroll.scroll_y = max(0.0, min(1.0, scroll.scroll_y - 0.2 * direction))
        return True

    def on_rotary_pressed(self):
        if isinstance(self._sheet, BtBindSheet):
            self._sheet.knob_press()
            return True
        if self._sheet is not None:
            return True
        # Bind the newest unbound command, else add a device.
        if self._view == bm.VIEW_DEVICES:
            rows = bm.feed_rows((self._snapshot or {}).get("recent") or [],
                                BINDINGS.list()["body"]["rules"], limit=20)
            for row in rows:
                if row["unbound"]:
                    self.open_bind(row)
                    return True
        self.open_pair()
        return True

    def on_rotary_long_pressed(self):
        if self._sheet is not None:
            self._close_sheet()
            return True
        self.go_back()
        return True
