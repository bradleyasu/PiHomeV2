import subprocess

import requests
import time
from kivy.app import App
from kivy.lang import Builder
from kivy.uix.floatlayout import FloatLayout
from kivy.uix.screenmanager import Screen
from kivy.uix.label import Label
from kivy.metrics import dp, sp
from kivy.properties import ColorProperty, StringProperty,ObjectProperty, NumericProperty,ListProperty, BooleanProperty

from components.Button.circlebutton import CircleButton
from components.SmartLight.smartlight import SmartLight
from composites.WeatherPill.weatherpill import WeatherPill, WeatherPanel, weather_enabled
from composites.WaveVisualizer.wavevisualizer import WaveVisualizer
from composites.ContextStrip.contextstrip import ContextStrip  # noqa: F401 - registers the KV class
from composites.ContextStrip.homepanel import HomePanel  # noqa: F401 - registers the KV class
from composites.TimerDrawer.homechip import HomeTimerChip  # noqa: F401 - registers the KV class
from composites.TimerDrawer.homestart import HomeTimerStart, TimerStartPanel  # noqa: F401
from interface.pihomescreen import PiHomeScreen
from interface.pihomescreenmanager import PIHOME_SCREEN_MANAGER
from listeners.ConfigurationUpdateListener import ConfigurationUpdateListener
from services.airplay.airplay import AIRPLAY
from services.audio.sfx import SFX
from services.wallpaper.wallpaper import WALLPAPER_SERVICE
from services.weather.weather import WEATHER
from theme.theme import Theme
from kivy.factory import Factory
from util.helpers import appmenu_open, get_app
from util.phlog import PIHOME_LOGGER
from kivy.clock import Clock
from kivy.animation import Animation
from util.const import (
    _SETTINGS_SCREEN, CDN_ASSET,
    GESTURE_SWIPE_DOWN, GESTURE_SWIPE_DOWN_FROM_TOP, GESTURE_SWIPE_UP,
    GESTURE_SWIPE_LEFT_TO_RIGHT, GESTURE_SWIPE_RIGHT_TO_LEFT,
)

Builder.load_file("./screens/Home/home.kv")

class HomeScreen(PiHomeScreen):
    theme = Theme()
    color = ColorProperty()
    time = StringProperty("--:--")
    ampm = StringProperty("")
    date = StringProperty("")
    text_color = ColorProperty(theme.get_color(theme.TEXT_PRIMARY))
    background = ColorProperty(theme.get_color(theme.BACKGROUND_PRIMARY, 0.3))

    logo_opacity = NumericProperty(0)
    logo_scale = NumericProperty(0.85)
    logo_y_offset = NumericProperty(0)

    date_time_y_offset = NumericProperty(-100)
    date_time_opacity = NumericProperty(0)
    weather_opacity = NumericProperty(0)

    weather_code = StringProperty("--")

    # ── Clock sizing (animated for Now Playing) ────────────────────────────────
    # Clock geometry (boards B / N1): 96sp ExtraBold time whose baseline sits
    # 128dp up (32dp clear of the strip), 18sp date 2dp above it, 28sp AM/PM.
    clock_font_size = NumericProperty(sp(96))
    clock_y = NumericProperty(dp(128) - 0.353 * sp(96))
    ampm_font_size = NumericProperty(sp(28))
    date_font_size = NumericProperty(sp(18))
    date_y = NumericProperty(dp(128) - 0.353 * sp(96) + 1.364 * sp(96) - 0.182 * sp(96) + dp(2))
    shadow_alpha = NumericProperty(1)
    weather_on = BooleanProperty(weather_enabled())

    # Context strip visibility multiplier (fades out while Now Playing covers it)
    strip_opacity = NumericProperty(1)

    # 0..1: the clock drops into the strip's corner while the strip is empty
    clock_drop_t = NumericProperty(0)

    # Edit mode: 0 = off, 1 = on (animated; dims the clock, hides the weather pill)
    edit_t = NumericProperty(0)

    # 0..1 while the notification bell shows; the weather pill slides left by it
    bell_t = NumericProperty(0)

    is_first_run = True
    _startup_card = None

    # ── HA favorites panel state ──────────────────────────────────────────────
    _quick        = None   # QuickControls sheet while open

    # ── Now Playing state ─────────────────────────────────────────────────────
    _now_playing = None          # True while the strip shows the media chip
    _now_playing_art_hash = None # track cover art changes


    _run_event = None

    def __init__(self, **kwargs):
        super(HomeScreen, self).__init__(**kwargs)
        self.disable_rotary_press_animation = True

        self.color = self.theme.get_color(self.theme.BACKGROUND_PRIMARY, 0.4)
        self.size = App.get_running_app().get_size()
        self.on_gesture = self.handle_gesture

        # Mount the notification overlay INSIDE this screen (not at the app root).
        # The ScreenManager renders each Screen through an Fbo created with
        # `with_stencilbuffer=True`, so a ScrollView's stencil clipping works in
        # here. At the app-root / window-framebuffer level the Pi's GL ES 2.0
        # stencil path is broken and the whole screen renders black.
        from composites.Notifications.notificationcenter import NOTIFICATION_CENTER
        if NOTIFICATION_CENTER.parent is None:
            self.add_widget(NOTIFICATION_CENTER)
        NOTIFICATION_CENTER.bind(bell_t=lambda _i, v: setattr(self, "bell_t", v))

        strip = self.ids.context_strip
        strip.attach_panel(self.ids.home_panel)
        self.clock_drop_t = 1 if strip.empty else 0
        strip.bind(empty=self._on_strip_empty)


    def _on_strip_empty(self, _strip, empty):
        """Drop the clock into the corner while no chips show; float it back up
        when a chip appears or edit mode puts Add slots on the strip."""
        Animation.cancel_all(self, "clock_drop_t")
        Animation(clock_drop_t=1 if empty else 0, t="out_cubic", d=0.35).start(self)

    def on_enter(self, *args):
        if self.is_first_run is True:
            # Hide hamburger during splash
            try:
                get_app().menu_button.disable()
            except Exception:
                pass
            # The startup card (composites/Startup/) shows what PiHome is doing
            # and reveals Home when it's done. If it can't be built, the old
            # logo and fixed delay still get Home on screen.
            card = getattr(get_app(), "startup_card", None)
            if card is None:
                from composites.Startup.startupcard import attach
                card = attach(self, on_done=self._startup_card_done)
            else:
                card.adopt(self._startup_card_done)
            self._startup_card = card
            if self._startup_card is None:
                self._logo_intro()
                Clock.schedule_once(lambda _: self.startup_animation(), 10)
            self.is_first_run = False

        if self._run_event is None:
            self._run_event = Clock.schedule_interval(lambda _: self.run(), 1)
        self._start_wave_visualizer()
        AIRPLAY.register_listener(self._on_airplay_update)
        self.ids.context_strip.on_home_visible()
        self.ids.weather_widget.start()
        self.ids.timer_chip.start()
        return super().on_enter(*args)

    def _startup_card_done(self):
        self._startup_card = None
        try:
            get_app().startup_card = None
        except Exception:
            pass
        self.startup_animation()

    def handle_back(self):
        card = getattr(self, "_startup_card", None)
        if card is not None:
            return card.handle_back()
        return False

    def _logo_intro(self):
        """Fade and scale the logo in on first load."""
        intro = Animation(logo_opacity=1, logo_scale=1.0, t='out_cubic', d=1.2)
        # Gentle breathing pulse while waiting
        breathe_in = Animation(logo_scale=1.03, t='in_out_sine', d=2.5)
        breathe_out = Animation(logo_scale=0.97, t='in_out_sine', d=2.5)
        breathe = breathe_in + breathe_out
        breathe.repeat = True
        intro.bind(on_complete=lambda *_: breathe.start(self))
        self._logo_breathe = breathe
        intro.start(self)

    def on_pre_leave(self, *args):
        if self._run_event is not None:
            self._run_event.cancel()
            self._run_event = None
        self._stop_wave_visualizer()
        AIRPLAY.unregister_listener(self._on_airplay_update)
        self.exit_edit_mode()
        self.close_weather_panel(animate=False)
        self.close_quick_controls(animate=False)
        self.close_timer_start(animate=False)
        pop = self._notif_popover()
        if pop is not None:
            pop.close_panel()
        self.ids.context_strip.on_home_hidden()
        self.ids.weather_widget.stop()
        self.ids.timer_chip.stop()
        return super().on_pre_leave(*args)

    # ── Weather pill / panel ──────────────────────────────────────────────────

    _weather_panel = None

    def on_weather_pill(self):
        if self.editing or self.weather_opacity < 0.5:
            return
        from util.configuration import CONFIG
        if not CONFIG.get("weather", "api_key", "").strip():
            try:
                self.manager.current = "_settings"
            except Exception:
                pass
            return
        if self._weather_panel is None and self._quick is None:
            self._weather_panel = WeatherPanel(on_close=lambda: self.close_weather_panel(animate=False))
            self.ids.home_root.add_widget(self._weather_panel)
            self._sync_bell()

    def close_weather_panel(self, animate=True):
        panel = self._weather_panel
        if panel is None:
            return
        if animate:
            panel.close()          # calls back here with animate=False when done
            return
        self._weather_panel = None
        if panel.parent is not None:
            panel.parent.remove_widget(panel)
        self._sync_bell()

    # ── Timer start dropdown (boards T, U) ───────────────────────────────────

    _timer_start = None

    def open_timer_start(self):
        btn = self.ids.timer_start
        if (self.editing or not btn.shown or btn.opacity < 0.5 or self._timer_start is not None
                or self._weather_panel is not None or self._quick is not None):
            return
        root = self.ids.home_root
        right, top = root.to_widget(*btn.to_window(btn.right, btn.y))
        self._timer_start = TimerStartPanel(right, top - dp(10), on_close=self._timer_start_closed)
        root.add_widget(self._timer_start)
        btn.active = True

    def close_timer_start(self, animate=True):
        if self._timer_start is None:
            return
        if animate:
            self._timer_start.close()
        else:
            self._timer_start_closed()

    def _timer_start_closed(self):
        p, self._timer_start = self._timer_start, None
        if p is not None and p.parent is not None:
            p.parent.remove_widget(p)
        self.ids.timer_start.active = False
        self.ids.timer_chip.refresh()

    def _sync_bell(self):
        """Hide the notification bell under Home's own top sheets."""
        from composites.Notifications.notificationcenter import NOTIFICATION_CENTER
        NOTIFICATION_CENTER.suppress(self.editing or self._quick is not None
                                     or self._weather_panel is not None)

    # ── Edit mode (long-press empty wallpaper) ────────────────────────────────

    _LONG_PRESS = 0.8
    _edit_bar = None
    _picker = None
    _long_press_evt = None
    _done_focused = False

    @property
    def editing(self):
        return self._edit_bar is not None

    def touch_down(self, touch):
        super().touch_down(touch)
        self._cancel_long_press()
        if self._can_start_edit(touch):
            touch.ud["ph_home_lp"] = touch.pos
            self._long_press_evt = Clock.schedule_once(
                lambda _dt: self.enter_edit_mode(), self._LONG_PRESS)
        return False

    def touch_move(self, touch):
        start = touch.ud.get("ph_home_lp")
        if start and (abs(touch.x - start[0]) > dp(12) or abs(touch.y - start[1]) > dp(12)):
            self._cancel_long_press()
        return super().touch_move(touch)

    def touch_up(self, touch):
        self._cancel_long_press()
        if self.editing:
            return False      # no swipe gestures while editing
        return super().touch_up(touch)

    def _cancel_long_press(self):
        if self._long_press_evt is not None:
            self._long_press_evt.cancel()
            self._long_press_evt = None

    def _can_start_edit(self, touch):
        """Only on bare wallpaper, once the splash is over and nothing else is up."""
        if self.editing or self.date_time_opacity < 0.9:
            return False
        if self._quick is not None:
            return False
        if self._weather_panel is not None or self._timer_start is not None:
            return False
        try:
            from composites.Notifications.notificationcenter import NOTIFICATION_CENTER
            if NOTIFICATION_CENTER.panel_open:
                return False
        except Exception:
            pass
        x, y = touch.pos
        if x < dp(136) and y > self.height - dp(70):           # Apps button
            return False
        for wid in ("context_strip", "weather_widget", "timer_chip", "timer_start"):
            w = self.ids.get(wid)
            if w is not None and w.collide_point(x, y):
                return False
        return True

    def enter_edit_mode(self):
        from composites.ContextStrip.editbar import EditBar
        from services.homelayout.homelayout import HOME_LAYOUT
        self._long_press_evt = None
        if self.editing:
            return
        SFX.play("pop")
        mode = HOME_LAYOUT.current_mode()
        bar = EditBar(on_tab=self._edit_tab, on_done=self.exit_edit_mode,
                      pos_hint={"top": 1, "x": 0})
        bar.edit_mode = bar.live_mode = mode
        self._edit_bar = bar
        self._done_focused = False
        self.ids.home_root.add_widget(bar)
        self.locked = True       # hides the hamburger and blocks navigation while editing
        Animation.cancel_all(self, "edit_t")
        Animation(edit_t=1, t="out_cubic", d=0.25).start(self)
        self.ids.context_strip.start_editing(mode, self._open_picker_add, self._open_picker_replace)
        self._sync_bell()

    def exit_edit_mode(self):
        if not self.editing:
            return
        self._close_picker()
        self.ids.home_root.remove_widget(self._edit_bar)
        self._edit_bar = None
        self.ids.context_strip.stop_editing()
        self.locked = False
        Animation.cancel_all(self, "edit_t")
        Animation(edit_t=0, t="out_cubic", d=0.25).start(self)
        self._sync_bell()

    def _edit_tab(self, mode):
        self._edit_bar.edit_mode = mode
        self.ids.context_strip.show_mode(mode)

    def _open_picker_add(self, index):
        self._open_picker(None, panel=(index == "panel"))

    def _open_picker_replace(self, widget_id):
        from util.homewidgets import HOME_WIDGETS
        self._open_picker(widget_id, panel=HOME_WIDGETS.is_panel(widget_id))

    def _open_picker(self, replace, panel=False):
        from composites.WidgetPicker.widgetpicker import WidgetPicker
        if self._picker is not None or not self.editing:
            return
        mode = self._edit_bar.edit_mode
        strip = self.ids.context_strip

        def pick(widget_id):
            from services.homelayout.homelayout import HOME_LAYOUT, LayoutError
            try:
                HOME_LAYOUT.add(widget_id, mode=mode, replace=replace)
            except LayoutError as e:
                from util.helpers import toast
                toast(e.message, "warning", 4)
            self._close_picker()

        self._picker = WidgetPicker(mode, strip.placed, on_pick=pick,
                                    on_close=self._close_picker, replace=replace,
                                    kind="panel" if panel else "strip",
                                    size_hint=(1, 1), pos_hint={"x": 0, "y": 0})
        self.ids.home_root.add_widget(self._picker)

    def _close_picker(self):
        if self._picker is not None:
            self.ids.home_root.remove_widget(self._picker)
            self._picker = None

    def _start_wave_visualizer(self):
        from util.configuration import CONFIG
        enabled = CONFIG.get("home", "wave_visualizer", "0").strip().lower() in ("1", "true")
        intensity = CONFIG.get("home", "wave_intensity", "Low").strip().lower()
        viz = self.ids.get('wave_visualizer')
        if viz:
            if enabled:
                viz.intensity = intensity
                viz.opacity = 1
                viz.start()
            else:
                viz.opacity = 0
                viz.stop()

    def _stop_wave_visualizer(self):
        viz = self.ids.get('wave_visualizer')
        if viz:
            viz.stop()

    def open_settings(self):
        PIHOME_SCREEN_MANAGER.goto(_SETTINGS_SCREEN)

    def open_pin(self):
        self.manager.current = 'pin'

    def startup_animation(self):
        SFX.play("startup")

        # Stop the breathing loop
        if hasattr(self, '_logo_breathe'):
            self._logo_breathe.cancel(self)

        # Phase 1: Logo lifts up and fades out
        logo_exit = Animation(
            logo_opacity=0,
            logo_y_offset=dp(40),
            logo_scale=1.05,
            t='in_out_cubic', d=0.8
        )

        # Phase 2: Date/time slides up smoothly
        dt_reveal = Animation(
            date_time_opacity=1,
            date_time_y_offset=0,
            t='out_cubic', d=0.7
        )

        # Phase 3: Weather fades in
        weather_reveal = Animation(weather_opacity=1, t='out_cubic', d=0.6)

        # Sequence: logo out → (short pause) → date/time → weather → hamburger
        def _after_logo(*args):
            Clock.schedule_once(lambda _: dt_reveal.start(self), 0.15)
            Clock.schedule_once(lambda _: weather_reveal.start(self), 0.45)
            # Re-enable the hamburger menu
            try:
                get_app().menu_button.enable()
            except Exception:
                pass
            # Pop the notification badge in alongside the other controls
            try:
                from composites.Notifications.notificationcenter import NOTIFICATION_CENTER
                Clock.schedule_once(lambda _: NOTIFICATION_CENTER.on_startup_complete(), 0.6)
            except Exception:
                pass

        logo_exit.bind(on_complete=_after_logo)
        logo_exit.start(self)

    def run(self):
        time.ctime()
        self.time = time.strftime("%-I:%M")
        self.ampm = time.strftime("%p")
        self.date = time.strftime("%A, %B %-d")

        self.weather_code = str(WEATHER.weather_code)

    # ── Gestures ──────────────────────────────────────────────────────────────

    def handle_gesture(self, gesture):
        if self.editing:
            return
        if gesture == GESTURE_SWIPE_DOWN_FROM_TOP:
            self.open_quick_controls()
        elif gesture == GESTURE_SWIPE_UP:
            self.close_quick_controls()

    # ── Home Assistant quick controls (board H1: sheet from the top) ─────────

    def open_quick_controls(self):
        if self._quick is not None or self._weather_panel is not None:
            return
        from composites.HomeAssistant.quickcontrols import QuickControls
        self._quick = QuickControls(on_close=self._quick_closed, on_edit=self._edit_ha_favorites)
        self.ids.home_root.add_widget(self._quick)
        try:
            get_app().menu_button.disable()     # the sheet's header sits under it
        except Exception:
            pass
        self._sync_bell()

    def close_quick_controls(self, animate=True):
        if self._quick is None:
            return
        if animate:
            self._quick.close()            # calls _quick_closed when done
        else:
            self._quick_closed()

    def _quick_closed(self):
        q, self._quick = self._quick, None
        try:
            get_app().menu_button.enable()
        except Exception:
            pass
        if q is not None and q.parent is not None:
            q.parent.remove_widget(q)
        self._sync_bell()

    def _edit_ha_favorites(self):
        try:
            self.manager.current = "_home_assistant_screen"
        except Exception as e:
            PIHOME_LOGGER.error(f"Home: cannot open Home Assistant screen: {e}")

    # ── Now Playing (board N1: a two-slot chip at the start of the strip) ──

    def _on_airplay_update(self, airplay):
        """Listener callback from AIRPLAY service (runs on main thread)."""
        from composites.ContextStrip.contextstrip import cover_texture
        strip = self.ids.context_strip
        if airplay.is_playing and airplay.title:
            art_id = id(airplay.cover_art_bytes)
            texture = None
            if art_id != self._now_playing_art_hash:     # decode only on change
                self._now_playing_art_hash = art_id
                texture = cover_texture(airplay.cover_art_bytes)
                strip.set_media_art(texture)
            strip.show_media(airplay.title, airplay.artist, texture)
            self._now_playing = True
        elif self._now_playing:
            self._now_playing = None
            self._now_playing_art_hash = None
            strip.hide_media()

    # ── Config / lifecycle ────────────────────────────────────────────────────

    def on_config_update(self, config):
        # weather_widget re-themes via the base-class child cascade in
        # super().on_config_update(); only handle hooks the cascade can't reach.
        if self.is_open:
            self._start_wave_visualizer()
        self.weather_on = weather_enabled()
        super().on_config_update(config)

    # ── Rotary encoder ────────────────────────────────────────────────────────

    def _notif_popover(self):
        from composites.Notifications.notificationcenter import NOTIFICATION_CENTER
        return NOTIFICATION_CENTER if NOTIFICATION_CENTER.panel_open else None

    def on_rotary_pressed(self):
        if getattr(self, "_startup_card", None) is not None:
            return self._startup_card.knob_press()
        if self.ids.context_strip.peek_open:
            self.ids.context_strip.close_peek()
            return
        pop = self._notif_popover()
        if pop is not None:
            pop.knob_press()
            return
        if self._timer_start is not None:
            self._timer_start.knob_press()
            return
        if self._weather_panel is not None:
            self.close_weather_panel()
            return
        if self._picker is not None:
            self._picker.knob_press()
            return
        if self.editing:
            if self._done_focused:
                self.exit_edit_mode()
            else:
                self.ids.context_strip.knob_press()
            return
        if self._quick is not None:
            self._quick.knob_press()
            return
        # Nothing open on Home: the knob opens the app menu.
        try:
            get_app().set_app_menu_open(True, by_knob=True)
        except Exception as e:
            PIHOME_LOGGER.error(f"Home: cannot open the app menu: {e}")

    def on_rotary_turn(self, direction, pressed):
        if getattr(self, "_startup_card", None) is not None:
            return True
        if self.ids.context_strip.peek_open:
            return
        pop = self._notif_popover()
        if pop is not None:
            pop.knob_turn(direction)
            return
        if self._timer_start is not None:
            self._timer_start.knob_turn(direction)
            return
        if self._weather_panel is not None:
            return
        if self._picker is not None:
            self._picker.knob_turn(direction)
            return
        if self.editing:
            self._edit_knob_turn(direction)
            return
        if self._quick is not None:
            self._quick.knob_turn(direction)
            return
        if direction == 1:
            WALLPAPER_SERVICE.next()
        elif direction == -1:
            WALLPAPER_SERVICE.previous()

    def _edit_knob_turn(self, direction):
        """Knob in edit mode: move over the slots; past the last one focuses Done."""
        strip = self.ids.context_strip
        if self._done_focused:
            if direction < 0:
                self._done_focused = False
                self._edit_bar.focus_done(False)
                strip.select(99)          # back onto the last slot
            return
        if not strip.knob_turn(direction):
            self._done_focused = True
            self._edit_bar.focus_done(True)
