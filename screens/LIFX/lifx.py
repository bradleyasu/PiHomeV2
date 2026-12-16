"""LIFX screen: rooms on the left, a tile per light, scenes on their own page.

All network work belongs to ``LIFX_SERVICE``; what to show comes from the
Kivy-free ``lifxview`` and is drawn by ``lifxwidgets``. Widgets are built when
the rooms or the page change and updated in place on every other snapshot, so
a tap never lands on a widget that a poll has just replaced.
"""

import threading

from kivy.clock import Clock
from kivy.lang import Builder
from kivy.metrics import dp
from kivy.properties import ColorProperty, StringProperty
from kivy.uix.anchorlayout import AnchorLayout
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.gridlayout import GridLayout
from kivy.uix.scrollview import ScrollView
from kivy.uix.widget import Widget

from components.Msgbox.msgbox import MSGBOX_BUTTONS, MSGBOX_FACTORY, MSGBOX_TYPES
from components.Sheet.sheetkit import glyph, hue, label, paint, sheet_colors, with_alpha
from components.Switch.switch import PiHomeSwitch
from interface.pihomescreen import PiHomeScreen
from screens.LIFX import lifxview as v
from screens.LIFX import lifxwidgets as w
from screens.LIFX.services.lifx_service import LIFX_SERVICE
from theme.theme import Theme
from util.configuration import CONFIG
from util.helpers import toast
from util.phlog import PIHOME_LOGGER

Builder.load_file("./screens/LIFX/lifx.kv")

_th = Theme()

PAGE_LIGHTS = 0
PAGE_SCENES = 1
SEND_EVERY = 0.15        # while dragging, at most this often
SETTLE = 0.45            # a final send once the finger stops
KNOB_STEP = 5.0          # brightness per knob click


class LIFXScreen(PiHomeScreen):
    """Discover, group and control LIFX bulbs over the LAN."""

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
    header_glyph = StringProperty(glyph("lightbulb"))
    status_text = StringProperty("")

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._c = None
        self._snap = None
        self._key = v.ALL
        self._key_chosen = False
        self._page = PAGE_LIGHTS
        self._shape = None          # what the built widgets were built for
        self._sheet = None
        self._sheet_serials = None
        self._rail = {}
        self._tiles = {}
        self._room = None
        self._pending = {}          # kind -> (serials, args) not sent yet
        self._latest = {}           # kind -> the last values of this gesture
        self._send_ev = None
        self._settle_ev = None
        self._woken = set()         # sheets/rooms already switched on this gesture

    # ── Lifecycle ──

    def on_enter(self, *args):
        super().on_enter(*args)
        super().on_config_update(CONFIG)
        self._apply_colors()
        LIFX_SERVICE.set_fast_poll(True)
        LIFX_SERVICE.add_listener(self._on_snapshot)
        self._shape = None
        self._on_snapshot(LIFX_SERVICE.get_snapshot())

    def on_pre_leave(self, *args):
        LIFX_SERVICE.set_fast_poll(False)
        LIFX_SERVICE.remove_listener(self._on_snapshot)
        self._flush()
        self._close_sheet()
        return super().on_pre_leave(*args)

    def on_config_update(self, config):
        LIFX_SERVICE.reload()
        super().on_config_update(config)
        if self.is_open:
            self._apply_colors()
            self._close_sheet()
            self._shape = None
            self._on_snapshot(LIFX_SERVICE.get_snapshot())

    def _apply_colors(self):
        self._c = c = sheet_colors(self)
        self.tile_color = with_alpha(hue("devices"), 0.17)
        self.hue_color = hue("devices", c, fg=True)

    # ── Snapshots ──

    def _on_snapshot(self, snap):
        self._snap = snap
        if not self.is_open or self._c is None:
            return
        self._update_status(snap)
        rooms = [r["name"] for r in snap.get("rooms") or []]
        if not self._key_chosen and rooms and self._key is v.ALL:
            self._key = rooms[0]
        if v.selection_serials(snap, self._key) is None:
            self._key = v.ALL
        ready = bool(snap.get("enabled")) and bool(snap.get("bulbs"))
        shape = (ready, self._page, v.structure(snap), self._key,
                 tuple(c["id"] for c in v.scene_cards(snap)) if self._page == PAGE_SCENES else None)
        if shape != self._shape:
            self._shape = shape
            self._build(snap, ready)
        self._update(snap)

    def _update_status(self, snap):
        text, tone = v.status(snap)
        c = self._c
        fg = {"good": c["good"], "warn": c["warn"], "danger": c["danger"]}.get(tone, c["muted"])
        self.status_text = text
        self.status_fg = fg
        self.status_fill = with_alpha(fg, 0.14)

    # ── Building ──

    def _build(self, snap, ready):
        body = self.ids.body
        body.clear_widgets()
        self._rail, self._tiles, self._room = {}, {}, None
        self.ids.page_box.clear_widgets()
        if not ready:
            body.add_widget(self._empty(snap))
            return
        seg, _ = w.segmented(self._c, ["Lights", "Scenes"], self._page, self._set_page)
        seg.pos_hint = {"center_y": 0.5}
        self.ids.page_box.add_widget(seg)
        self.ids.page_box.width = seg.width
        if self._page == PAGE_SCENES:
            body.add_widget(self._scenes_page(snap))
        else:
            body.add_widget(self._lights_page(snap))

    def _empty(self, snap):
        c = self._c
        holder = AnchorLayout(padding=(0, dp(30), 0, dp(40)))
        box = BoxLayout(orientation="vertical", spacing=dp(10), size_hint=(None, None),
                        size=(dp(440), dp(196)), padding=(dp(24), dp(20)),
                        pos_hint={"center_x": 0.5, "center_y": 0.5})
        paint(box, c["card"], dp(22))
        if not snap.get("enabled"):
            title, hint = "LIFX is off", "Turn it on in Settings to find the lights on this network."
            btn = w.pill(c, "Open Settings", "settings", self._open_settings, kind="accent")
        elif snap.get("scanning"):
            title, hint = "Looking for lights", "LIFX lights on this network show up here."
            btn = None
        else:
            title = "No lights found"
            hint = "Check the lights are on the same network as PiHome, then look again."
            btn = w.pill(c, "Look again", "refresh", self.rescan, kind="accent")
        box.add_widget(label(title, c, size=20, extra=True, halign="center",
                             size_hint_y=None, height=dp(30)))
        box.add_widget(label(hint, c, size=14, color="muted", bold=True, halign="center",
                             valign="top"))
        if btn is not None:
            btn.pos_hint = {"center_x": 0.5}
            box.add_widget(btn)
        holder.add_widget(box)
        return holder

    def _lights_page(self, snap):
        c = self._c
        page = BoxLayout(spacing=dp(16), padding=(dp(16), dp(4), dp(16), dp(14)))

        # Rooms
        rail = BoxLayout(orientation="vertical", spacing=dp(6), size_hint_y=None)
        rail.bind(minimum_height=rail.setter("height"))
        for item in v.rail(snap):
            row = w.RailItem(c)
            row.tap_callback = lambda k=item["key"]: self.select(k)
            rail.add_widget(row)
            self._rail[item["key"]] = row
        sv = ScrollView(size_hint_x=None, width=dp(196), do_scroll_x=False, bar_width=0)
        sv.add_widget(rail)
        page.add_widget(sv)

        # The room
        col = BoxLayout(orientation="vertical", spacing=dp(12))
        head = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(10))
        names = BoxLayout(orientation="vertical")
        title = w._line("", c, 21)
        sub = w._line("", c, 13, color="muted", extra=False)
        names.add_widget(title)
        names.add_widget(sub)
        head.add_widget(names)
        colour = w.pill(c, "Colour", "palette", self.open_room_sheet, height=dp(40))
        colour.pos_hint = {"center_y": 0.5}
        head.add_widget(colour)
        switch = PiHomeSwitch(size=(dp(58), dp(32)))
        switch.pos_hint = {"center_y": 0.5}
        switch.on_change = lambda value: self._room_power(bool(value))
        head.add_widget(switch)
        col.add_widget(head)

        pill = w.BrightnessPill(c, height=dp(54))
        pill.on_change = lambda level: self._brightness(self._room_serials(), level, False)
        pill.on_done = lambda level: self._brightness(self._room_serials(), level, True)
        col.add_widget(pill)

        grid = GridLayout(cols=3, spacing=dp(10), size_hint_y=None)
        grid.bind(minimum_height=grid.setter("height"))
        room = v.room_view(snap, self._key)
        for t in room["tiles"]:
            tile = w.LightTile(c, on_tune=lambda s=t["serial"]: self.open_light_sheet(s))
            tile.tap_callback = lambda s=t["serial"]: self.toggle_light(s)
            grid.add_widget(tile)
            self._tiles[t["serial"]] = tile
        for _ in range(len(room["tiles"]), 3):      # keep tiles a third wide
            grid.add_widget(Widget(size_hint_y=None, height=dp(120)))
        tiles = ScrollView(do_scroll_x=False, bar_width=dp(3), bar_color=with_alpha(c["text"], 0.2))
        tiles.add_widget(grid)
        col.add_widget(tiles)

        strip = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(8))
        scenes = v.room_scenes(v.scene_cards(snap), room["serials"])
        for card in scenes:
            chip = w.SceneChip(c, card)
            chip.tap_callback = lambda card=card: self.set_scene(card)
            strip.add_widget(chip)
        strip.add_widget(w.pill(c, "Save" if scenes else "Save as a scene", "add",
                                lambda: self.open_save(self._room_serials(), room["title"]),
                                height=dp(44)))
        strip.add_widget(Widget())
        col.add_widget(strip)
        page.add_widget(col)
        self._room = {"title": title, "sub": sub, "switch": switch, "pill": pill}
        return page

    def _scenes_page(self, snap):
        c = self._c
        page = BoxLayout(orientation="vertical", spacing=dp(8), padding=(dp(16), dp(4), dp(16), dp(10)))
        grid = GridLayout(cols=3, spacing=dp(12), size_hint_y=None)
        grid.bind(minimum_height=grid.setter("height"))
        for card in v.scene_cards(snap):
            sc = w.SceneCard(c, card)
            sc.tap_callback = lambda card=card: self.set_scene(card)
            sc.hold_callback = lambda card=card: self.open_scene_menu(card)
            grid.add_widget(sc)
        save = w.SaveCard(c)
        save.tap_callback = lambda: self.open_save(sorted((self._snap or {}).get("bulbs") or {}),
                                                   "All lights")
        grid.add_widget(save)
        sv = ScrollView(do_scroll_x=False, bar_width=dp(3), bar_color=with_alpha(c["text"], 0.2))
        sv.add_widget(grid)
        page.add_widget(sv)
        page.add_widget(label("Tap a scene to set it. Hold one to update or delete it.", c,
                              size=13, color="muted", bold=True, halign="center",
                              size_hint_y=None, height=dp(20)))
        return page

    # ── Updating in place ──

    def _update(self, snap):
        for item in v.rail(snap):
            row = self._rail.get(item["key"])
            if row is not None:
                row.update(item, item["key"] == self._key)
        if self._room is not None:
            room = v.room_view(snap, self._key)
            r = self._room
            r["title"].text, r["sub"].text = room["title"], room["sub"]
            r["switch"].set_state(room["any_on"], animate=False)
            r["pill"].set_level(room["brightness"], off=not room["any_on"])
            for t in room["tiles"]:
                tile = self._tiles.get(t["serial"])
                if tile is not None:
                    tile.update(t)
        if isinstance(self._sheet, w.LightSheet) and self._sheet_serials:
            self._sheet.update(self._sheet_target())

    def _sheet_target(self):
        serials = self._sheet_serials
        bulbs = (self._snap or {}).get("bulbs") or {}
        if len(serials) == 1:
            title = bulbs.get(serials[0], {}).get("label") or serials[0]
        else:
            title = v.room_view(self._snap, self._key)["title"]
        return v.sheet_target(self._snap, serials, title)

    def _room_serials(self):
        return v.room_view(self._snap or {}, self._key)["serials"] if self._snap else []

    # ── Navigation ──

    def select(self, key):
        self._key = key
        self._key_chosen = True
        self._on_snapshot(self._snap)

    def _set_page(self, i):
        self._page = i
        self._on_snapshot(self._snap)

    def _open_settings(self):
        try:
            from interface.pihomescreenmanager import PIHOME_SCREEN_MANAGER
            from util.const import _SETTINGS_SCREEN
            settings = PIHOME_SCREEN_MANAGER.loaded_screens.get(_SETTINGS_SCREEN)
            if settings is not None and hasattr(settings, "request_section"):
                settings.request_section("LIFX")
            PIHOME_SCREEN_MANAGER.goto(_SETTINGS_SCREEN)
        except Exception:
            pass

    def rescan(self):
        LIFX_SERVICE.discover_now()
        toast("Looking for LIFX lights...", "info", 3)

    # ── Sheets ──

    def _show_sheet(self, sheet):
        self._close_sheet()
        self._sheet = sheet
        sheet.on_close = self._close_sheet
        self.ids.root_layer.add_widget(sheet)
        self._nav_button(False)

    def _close_sheet(self, *_):
        sheet, self._sheet = self._sheet, None
        self._sheet_serials = None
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

    def open_light_sheet(self, serial):
        bulbs = (self._snap or {}).get("bulbs") or {}
        if serial not in bulbs or not v.online(bulbs[serial]):
            return
        self._open_tune([serial])

    def open_room_sheet(self):
        serials = [s for s in self._room_serials()
                   if v.online(((self._snap or {}).get("bulbs") or {}).get(s, {}))]
        if serials:
            self._open_tune(serials)

    def _open_tune(self, serials):
        self._sheet_serials = list(serials)
        sheet = w.LightSheet(self._c, self._sheet_target())
        self._show_sheet(sheet)             # closing the old one clears the serials
        self._sheet_serials = list(serials)
        sheet.on_power = lambda on: self._power(self._sheet_serials or [], on)
        sheet.on_color = lambda h, s: self._queue("color", self._sheet_serials, h, s)
        sheet.on_kelvin = lambda k: self._queue("kelvin", self._sheet_serials, k)
        sheet.on_brightness = lambda level, final: self._brightness(self._sheet_serials or [],
                                                                    level, final)

    def open_save(self, serials, title):
        snap = self._snap or {}
        names = [s.get("name") for s in snap.get("scenes") or []]
        n = len(serials)
        what = "%s, %s, as they are now" % (title, v.plural(n, "light"))
        sheet = w.SaveSheet(self._c, what, v.suggest_name(title, names))
        sheet.on_save = lambda name, s=list(serials): self._save_scene(name, s)
        self._show_sheet(sheet)

    def open_scene_menu(self, card):
        sheet = w.SceneMenu(self._c, card)
        sheet.on_set = lambda: (self._close_sheet(), self.set_scene(card))
        sheet.on_update = lambda: self._update_scene(card)
        sheet.on_delete = lambda: self._confirm_delete(card)
        self._show_sheet(sheet)

    # ── Intent ──

    def toggle_light(self, serial):
        entry = ((self._snap or {}).get("bulbs") or {}).get(serial)
        if entry is None or not v.online(entry):
            return
        LIFX_SERVICE.set_power([serial], not entry.get("power"))

    def _room_power(self, on):
        self._power(self._room_serials(), on)

    def _power(self, serials, on):
        bulbs = (self._snap or {}).get("bulbs") or {}
        serials = [s for s in serials if v.online(bulbs.get(s, {}))]
        if serials:
            LIFX_SERVICE.set_power(serials, on)

    def _wake(self, serials):
        """Switch on lights that are off, once per gesture, so a colour or
        brightness change on them can be seen."""
        off = [s for s in v.to_switch_on(self._snap or {}, serials) if s not in self._woken]
        if off:
            self._woken.update(off)
            LIFX_SERVICE.set_power(off, True)

    def _brightness(self, serials, level, final):
        self._queue("bri", serials, level, final=final)

    def _queue(self, kind, serials, *args, final=False):
        """Coalesce a drag: send at most every SEND_EVERY, then the last value
        once more, acknowledged, when it settles (or at once when final)."""
        serials = list(serials or [])
        if not serials:
            return
        self._wake(serials)
        self._pending[kind] = (serials, args)
        self._latest[kind] = (serials, args)
        if self._send_ev is None:
            self._send(self._pending, False)
            self._pending = {}
            self._send_ev = Clock.schedule_once(lambda dt: self._send_done(), SEND_EVERY)
        if self._settle_ev is not None:
            self._settle_ev.cancel()
        self._settle_ev = Clock.schedule_once(lambda dt: self._flush(), 0 if final else SETTLE)

    def _send_done(self):
        self._send_ev = None
        if self._pending:
            self._send(self._pending, False)
            self._pending = {}

    @staticmethod
    def _send(jobs, final):
        for kind, (serials, args) in jobs.items():
            if kind == "color":
                LIFX_SERVICE.set_color(serials, args[0], args[1], final=final)
            elif kind == "kelvin":
                LIFX_SERVICE.set_kelvin(serials, args[0], final=final)
            elif kind == "bri":
                LIFX_SERVICE.set_brightness(serials, args[0], final=final)

    def _flush(self):
        """The last value of each kind, sent acknowledged; the gesture ends."""
        if self._settle_ev is not None:
            self._settle_ev.cancel()
            self._settle_ev = None
        latest, self._latest, self._pending = self._latest, {}, {}
        if latest:
            self._send(latest, True)
        self._woken = set()

    # ── Scenes ──

    def set_scene(self, card):
        def run():
            result = LIFX_SERVICE.apply_scene(card["id"])
            ok = result.get("ok")
            msg = ("%s is on" % card["name"]) if ok else ("Some lights missed %s" % card["name"])
            Clock.schedule_once(lambda dt: toast(msg, "success" if ok else "warning", 3), 0)
        threading.Thread(target=run, daemon=True, name="lifx-scene").start()

    def _save_scene(self, name, serials):
        if not name:
            toast("Give the scene a name", "warning", 3)
            return
        try:
            LIFX_SERVICE.save_scene(name, serials or None)
        except ValueError as exc:
            toast(str(exc), "error", 3)
            return
        self._close_sheet()
        toast("Saved %s" % name, "success", 3)

    def _update_scene(self, card):
        try:
            LIFX_SERVICE.save_scene(card["name"], card["serials"] or None)
        except ValueError as exc:
            toast(str(exc), "error", 3)
            return
        self._close_sheet()
        toast("%s now has the lights as they are" % card["name"], "success", 3)

    def _confirm_delete(self, card):
        self._close_sheet()
        MSGBOX_FACTORY.show(
            title="Delete %s?" % card["name"],
            message="This removes the scene from PiHome. The lights stay as they are.",
            type=MSGBOX_TYPES["WARNING"], buttons=MSGBOX_BUTTONS["YES_NO"],
            yes_label="Delete", no_label="Cancel",
            on_yes=lambda *a: self._delete_scene(card))

    def _delete_scene(self, card):
        if LIFX_SERVICE.remove_scene(card["id"]):
            toast("Deleted %s" % card["name"], "info", 3)

    # ── Knob: turn for brightness, press to switch, of the sheet or the room ──

    def _knob_serials(self):
        if self._sheet_serials:
            return self._sheet_serials
        return self._room_serials() if self._page == PAGE_LIGHTS else []

    def on_rotary_turn(self, direction, button_pressed):
        serials = self._knob_serials()
        if not serials or self._snap is None:
            return False
        level = v.sheet_target(self._snap, serials, "")["brightness"]
        if not v.sheet_target(self._snap, serials, "")["any_on"]:
            level = 0
        self._brightness(serials, max(1.0, min(100.0, level + direction * KNOB_STEP)), False)
        return True

    def on_rotary_pressed(self):
        serials = self._knob_serials()
        if not serials or self._snap is None:
            return False
        self._power(serials, not v.sheet_target(self._snap, serials, "")["any_on"])
        return True

    def on_rotary_long_pressed(self):
        if self.handle_back():
            return True
        self.go_back()
        return True


PIHOME_LOGGER.info("LIFX screen module loaded")
