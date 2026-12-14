"""BambuLabScreen — the printer, in the PiHome design language.

Printer state comes from ``services/bambu_service.py``, an always-on singleton
that owns the MQTT connection and pushes snapshots here; this screen draws them
and owns the camera stream. Keeping MQTT out of the screen is what lets
state-alert rules (screens/BambuLab/events/) fire while another screen is open.

Pages (``bambuview.mode``):
  printing  camera, progress ring, layers, temperatures, AMS; Controls sheet
            (speed, fans, light, spaghetti check, pause/resume, stop)
  idle      last print and recent history, AMS spools, temperatures; Camera sheet
  fault     the HMS / print error as a sentence, with Resume / Stop / Details
  offline / setup   what's wrong and what to do

Local network protocols
  MQTT  port 8883 (TLS)  status and commands, handled by the service
  RTSPS port 322         live camera ("LAN Only Liveview" on the printer)

Rotary encoder
  Turn        on the Controls sheet: speed level; otherwise volume
  Press       printing: Controls; idle: chamber light; fault: details;
              offline: reconnect
  Long press  close a sheet, else back
"""

import threading
import time

from kivy.clock import Clock
from kivy.graphics.texture import Texture
from kivy.lang import Builder
from kivy.metrics import dp
from kivy.properties import (
    BooleanProperty, ColorProperty, ObjectProperty, StringProperty,
)

try:
    from ffpyplayer.player import MediaPlayer as _MediaPlayer
    _FF_AVAILABLE = True
except ImportError:
    _FF_AVAILABLE = False

from components.Msgbox.msgbox import MSGBOX_BUTTONS, MSGBOX_FACTORY, MSGBOX_TYPES
from components.Sheet.sheetkit import glyph, hue, sheet_colors, with_alpha
from components.Switch.switch import PiHomeSwitch
from interface.pihomescreen import PiHomeScreen
from screens.BambuLab import bambuview as bv
from screens.BambuLab import bambuwidgets as bw
from screens.BambuLab.hmsdb import HMS_DB
from screens.BambuLab.services.bambu_service import BAMBU_SERVICE
from theme.theme import Theme
from util.configuration import CONFIG
from util.helpers import toast
from util.phlog import PIHOME_LOGGER

Builder.load_file("./screens/BambuLab/bambulab.kv")

_RTSP_PORT = 322


class BambuLabScreen(PiHomeScreen):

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
    title_text = StringProperty("Printer")
    pill_text = StringProperty("")
    pill_color = ColorProperty([1, 1, 1, 1])
    pill_fill = ColorProperty([1, 1, 1, 0.1])
    show_light = BooleanProperty(False)
    light_glyph = StringProperty("")
    light_fill = ColorProperty([1, 1, 1, 0.1])
    light_color = ColorProperty([1, 1, 1, 1])
    action_text = StringProperty("")
    action_glyph = StringProperty("")

    camera_texture = ObjectProperty(None, allownone=True)

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._camera_thread = None
        self._camera_stop = threading.Event()
        self._camera_player = None
        self._camera_tex = None
        self._camera_status = ""
        self._colors = None
        self._camera = None
        self._page_key = None
        self._page_update = None
        self._mode = None
        self._sheet = None
        self._snap = BAMBU_SERVICE.get_snapshot()
        self._load_config()
        Clock.schedule_once(self._bind_header, 0)

    def _bind_header(self, *_):
        self.ids.light_btn.tap_callback = self._toggle_light
        self.ids.action_btn.tap_callback = self._action

    # ── Configuration ──────────────────────────────────────────────────────────

    def _load_config(self):
        def _bool(key, default="0"):
            return CONFIG.get("bambulab", key, default).strip().lower() in ("1", "true")

        self._ip = CONFIG.get("bambulab", "ip", "").strip()
        self._access_code = CONFIG.get("bambulab", "access_code", "").strip()
        self._serial = CONFIG.get("bambulab", "serial", "").strip()
        self._enabled = _bool("enabled")
        self.camera_enabled = _bool("camera_enabled")
        try:
            self._camera_fps = max(1, min(30, int(CONFIG.get("bambulab", "camera_fps", "5"))))
        except ValueError:
            self._camera_fps = 5

    def _configured(self):
        return bool(self._enabled and self._ip and self._access_code and self._serial)

    def on_config_update(self, config):
        old = (self._ip, self._access_code, self._serial, self.camera_enabled)
        self._load_config()
        BAMBU_SERVICE.reload()
        super().on_config_update(config)
        self._apply_colors()
        if self.is_open:
            if old != (self._ip, self._access_code, self._serial, self.camera_enabled):
                self._stop_camera()
            self._close_sheet()
            self._page_key = None
            self._render(self._snap)

    def _apply_colors(self):
        self._colors = c = sheet_colors(self)
        self.header_glyph = glyph("print")
        self.tile_color = with_alpha(hue("devices"), 0.17)
        self.hue_color = hue("devices", c, fg=True)
        btn = self.ids.get("action_btn")
        if btn is not None:
            btn.fill_color = with_alpha(c["text"], 0.10)
            btn.label_color = c["text"]
        self._camera = bw.CameraView(c)

    # ── Lifecycle ──────────────────────────────────────────────────────────────

    def on_enter(self, *args):
        super().on_enter(*args)
        self._load_config()
        super().on_config_update(CONFIG)
        self._apply_colors()
        HMS_DB.refresh_async()
        self._page_key = None
        self._snap = BAMBU_SERVICE.get_snapshot()
        self._render(self._snap)
        BAMBU_SERVICE.add_listener(self._on_snapshot)

    def on_pre_leave(self, *args):
        BAMBU_SERVICE.remove_listener(self._on_snapshot)
        self._close_sheet()
        self._stop_camera()
        return super().on_pre_leave(*args)

    # ── Rendering ──────────────────────────────────────────────────────────────

    def _on_snapshot(self, snap):
        self._snap = snap
        try:
            self._render(snap)
        except Exception as e:
            PIHOME_LOGGER.error(f"BambuLab: render failed: {e}")

    def _page_shape(self, snap, mode):
        """Everything that changes the page's widgets (not just its numbers)."""
        spools = tuple((s.get("name"), tuple(s.get("color") or ()), s.get("remain"))
                       for s in snap.get("spools") or [])
        return (mode, spools, snap.get("active_slot"), snap.get("ams_humidity"),
                round(snap.get("ams_temp") or 0), len(BAMBU_SERVICE.history),
                snap.get("alert_code"), snap.get("alert_text"), snap.get("gcode_state")
                if mode in (bv.MODE_FAULT, bv.MODE_IDLE) else None)

    def _render(self, snap):
        if self._colors is None:
            self._apply_colors()
        c = self._colors
        mode = bv.mode(snap, self._configured())
        if isinstance(self._sheet, bw.CameraSheet) and mode != bv.MODE_IDLE:
            self._close_sheet()   # the page takes the camera back; re-renders
            return
        self._mode = mode
        text, tone = bv.pill(snap, mode)
        self.pill_text = text
        self.pill_color = bw.tone_color(c, tone)
        self.pill_fill = with_alpha(self.pill_color, 0.13)
        self.title_text = BAMBU_SERVICE.model or "Printer"

        online = mode in (bv.MODE_PRINTING, bv.MODE_IDLE, bv.MODE_FAULT)
        self.show_light = online and snap.get("light_on") is not None
        lit = bool(snap.get("light_on"))
        self.light_glyph = glyph("lightbulb")
        bulb = bw.hex_rgba("#F0D98A") if c["dark"] else bw.hex_rgba("#A87A12")
        self.light_color = bulb if lit else c["muted"]
        self.light_fill = with_alpha(self.light_color, 0.16) if lit else with_alpha(c["text"], 0.10)
        if mode == bv.MODE_PRINTING:
            self.action_text, self.action_glyph = "Controls", glyph("tune")
        elif mode == bv.MODE_IDLE and self.camera_enabled:
            self.action_text, self.action_glyph = "Camera", glyph("videocam")
        else:
            self.action_text, self.action_glyph = "", ""

        xcam = snap.get("xcam") or {}
        self._camera.badge = "Spaghetti check on" if (
            mode == bv.MODE_PRINTING and xcam.get("spaghetti_detector")) else ""

        key = self._page_shape(snap, mode)
        if key != self._page_key:
            self._page_key = key
            self._build_page(snap, mode)
        elif self._page_update is not None:
            self._page_update(snap)
        if isinstance(self._sheet, bw.ControlsSheet):
            if mode == bv.MODE_PRINTING:
                self._sheet.update(snap)
            else:
                self._close_sheet()
        self._sync_camera()

    def _build_page(self, snap, mode):
        c = self._colors
        body = self.ids.body
        body.clear_widgets()
        if self._camera.parent is not None and not isinstance(self._sheet, bw.CameraSheet):
            self._camera.parent.remove_widget(self._camera)
        if mode == bv.MODE_PRINTING:
            page, update = bw.printing_page(c, snap, self._camera)
        elif mode == bv.MODE_FAULT:
            page, update = bw.fault_page(c, snap, self._camera, {
                "resume": lambda: self._send("resume"),
                "stop": self._confirm_stop,
                "details": self.show_alert_detail})
        elif mode == bv.MODE_IDLE:
            page, update = bw.idle_page(c, snap, BAMBU_SERVICE.history)
        elif mode == bv.MODE_SETUP:
            page, update = bw.message_page(
                c, "print", "Set up your printer",
                "Turn the printer on in Settings > BambuLab and add its IP address, "
                "access code and serial number. The printer shows all three in its own "
                "settings.")
        else:
            error = snap.get("connection_state") == "error"
            page, update = bw.message_page(
                c, "wifi_off", "Can't reach the printer",
                ("The printer at {} didn't answer. Check it's on and connected to "
                 "Wi-Fi, and that the IP address in Settings > BambuLab matches the "
                 "one the printer shows in its own settings.").format(self._ip) if error else
                "Connecting to the printer at {}...".format(self._ip),
                "Try again", self._reconnect)
        body.add_widget(page)
        self._page_update = update

    # ── Camera ─────────────────────────────────────────────────────────────────

    def _wants_camera(self):
        if not (self.is_open and self.camera_enabled and self._configured()):
            return False
        return self._mode in (bv.MODE_PRINTING, bv.MODE_FAULT) or isinstance(
            self._sheet, bw.CameraSheet)

    def _sync_camera(self):
        if not self.camera_enabled:
            self._camera.message = "The camera is off in Settings"
        elif not _FF_AVAILABLE:
            self._camera.message = "Camera needs ffpyplayer"
        else:
            self._camera.message = self._camera_status or "Connecting to the camera..."
        if self._wants_camera():
            self._start_camera()
        else:
            self._stop_camera()

    def _set_camera_status(self, text):
        self._camera_status = text
        if self._camera is not None:
            self._camera.message = text

    def _start_camera(self):
        if not _FF_AVAILABLE:
            return
        if self._camera_thread and self._camera_thread.is_alive():
            return
        self._camera_stop.clear()
        self._camera_thread = threading.Thread(target=self._camera_run, daemon=True,
                                               name="bambulab-camera")
        self._camera_thread.start()

    def _stop_camera(self):
        self._camera_stop.set()
        player = self._camera_player
        if player:
            try:
                player.close_player()
            except Exception:
                pass
        self._camera_player = None
        self._camera_tex = None
        self._camera_status = ""
        if self._camera is not None:
            self._camera.texture = None

    def _camera_run(self):
        url = f"rtsps://bblp:{self._access_code}@{self._ip}:{_RTSP_PORT}/streaming/live/1"
        PIHOME_LOGGER.info("BambuLab: opening camera stream")
        stop = self._camera_stop
        try:
            player = _MediaPlayer(url, ff_opts={
                "rtsp_transport": "tcp", "an": True, "sn": False, "fflags": "nobuffer",
                "flags": "low_delay", "framedrop": True, "max_delay": "500000",
            }, out_fmt="rgb24")
            self._camera_player = player
            frame_interval = 1.0 / self._camera_fps
            last_upload = 0.0
            misses = 0
            while not stop.is_set():
                frame, val = player.get_frame()
                if val == "eof" or stop.is_set():
                    break
                if frame is not None:
                    misses = 0
                    now = time.monotonic()
                    if now - last_upload >= frame_interval:
                        last_upload = now
                        img, _pts = frame
                        Clock.schedule_once(lambda dt, i=img: self._update_texture(i), 0)
                else:
                    misses += 1
                    if misses > 150:
                        PIHOME_LOGGER.warn("BambuLab: camera stream stalled, reconnecting")
                        Clock.schedule_once(
                            lambda dt: self._set_camera_status("Reconnecting..."), 0)
                        break
                    stop.wait(0.1)
        except Exception as e:
            PIHOME_LOGGER.error(f"BambuLab: camera error: {e}")
            Clock.schedule_once(
                lambda dt: self._set_camera_status("The camera isn't available"), 0)
        finally:
            self._camera_player = None
            if not stop.is_set():
                Clock.schedule_once(lambda dt: self._wants_camera() and self._start_camera(), 3.0)

    def _update_texture(self, img):
        if self._camera_stop.is_set() or self._camera is None:
            return
        try:
            w, h = img.get_size()
            data = bytes(img.to_bytearray()[0])
            if self._camera_tex is None or self._camera_tex.size != (w, h):
                self._camera_tex = Texture.create(size=(w, h), colorfmt="rgb")
            self._camera_tex.blit_buffer(data, colorfmt="rgb", bufferfmt="ubyte")
            if self._camera.texture is not self._camera_tex:
                self._camera.texture = self._camera_tex
            else:
                self._camera.canvas.ask_update()
        except Exception as e:
            PIHOME_LOGGER.error(f"BambuLab: texture update error: {e}")

    # ── Actions ────────────────────────────────────────────────────────────────

    def _send(self, kind, value=None):
        if not BAMBU_SERVICE.send(kind, value):
            toast("The printer isn't connected", "warning", 3)
            return False
        return True

    def _toggle_light(self):
        self._send("light", not bool(self._snap.get("light_on")))

    def _action(self):
        if self._mode == bv.MODE_PRINTING:
            self.open_controls()
        elif self._mode == bv.MODE_IDLE:
            self.open_camera()

    def _reconnect(self):
        BAMBU_SERVICE.reconnect()
        self._page_key = None
        self._render(self._snap)

    def _confirm_stop(self):
        MSGBOX_FACTORY.show(
            title="Stop this print?",
            message="{} stops for good. It can't be resumed.".format(
                self._snap.get("job_name") or "The print"),
            type=MSGBOX_TYPES["WARNING"],
            buttons=MSGBOX_BUTTONS["YES_NO"],
            on_yes=lambda: self._send("stop"),
        )

    def show_alert_detail(self):
        detail = self._snap.get("alert_detail")
        if not detail:
            return
        MSGBOX_FACTORY.show(
            title="What the printer says",
            message=detail,
            type=MSGBOX_TYPES["ERROR"] if self._snap.get("alert_severe") else
            MSGBOX_TYPES["WARNING"],
            buttons=MSGBOX_BUTTONS["OK"],
        )

    # ── Sheets ─────────────────────────────────────────────────────────────────

    def _make_switch(self, on, callback):
        switch = PiHomeSwitch(size=(dp(46), dp(26)), on_change=callback)
        switch.size_hint = (None, None)
        switch.set_state(bool(on), animate=False, notify=False)
        return switch

    def open_controls(self):
        sheet = bw.ControlsSheet(self._colors, self._snap, self._make_switch)
        sheet.send = self._send
        sheet.on_stop = self._confirm_stop
        sheet.on_close = self._close_sheet
        self._show_sheet(sheet)

    def open_camera(self):
        if self._camera.parent is not None:
            self._camera.parent.remove_widget(self._camera)
        sheet = bw.CameraSheet(self._colors, self._camera)
        sheet.on_close = self._close_sheet
        self._show_sheet(sheet)
        self._sync_camera()

    def _show_sheet(self, sheet):
        self._close_sheet()
        self._sheet = sheet
        self.ids.root_layer.add_widget(sheet)
        self._nav_button(False)

    def _close_sheet(self, *_):
        sheet, self._sheet = self._sheet, None
        if sheet is None:
            return
        if sheet.parent is not None:
            sheet.parent.remove_widget(sheet)
        self._nav_button(True)
        if isinstance(sheet, bw.CameraSheet) and self.is_open:
            if self._camera.parent is not None:
                self._camera.parent.remove_widget(self._camera)
            self._page_key = None
            self._render(self._snap)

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
        if isinstance(self._sheet, bw.ControlsSheet):
            self._sheet.knob_turn(direction)
            return True
        return False

    def on_rotary_pressed(self):
        if self._sheet is not None:
            self._close_sheet()
        elif self._mode == bv.MODE_PRINTING:
            self.open_controls()
        elif self._mode == bv.MODE_IDLE:
            self._toggle_light()
        elif self._mode == bv.MODE_FAULT:
            self.show_alert_detail()
        else:
            self._reconnect()
        return True

    def on_rotary_long_pressed(self):
        if self._sheet is not None:
            self._close_sheet()
        else:
            self.go_back()
        return True
