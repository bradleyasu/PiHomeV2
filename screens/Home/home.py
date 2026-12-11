import subprocess

from composites.HomeAssistant.hadevicecard import make_ha_card, load_ha_favorites  # noqa — also loads hadevicecard.kv
from services.homeassistant.homeassistant import HOME_ASSISTANT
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
from interface.pihomescreen import PiHomeScreen
from interface.pihomescreenmanager import PIHOME_SCREEN_MANAGER
from listeners.ConfigurationUpdateListener import ConfigurationUpdateListener
from services.airplay.airplay import AIRPLAY
from services.audio.sfx import SFX
from services.wallpaper.wallpaper import WALLPAPER_SERVICE
from services.weather.weather import WEATHER
from composites.NowPlaying.nowplaying import NowPlayingWidget
from theme.theme import Theme
from kivy.factory import Factory
from util.helpers import appmenu_open, get_app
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

    # Edit mode: 0 = off, 1 = on (animated; dims the clock, hides the weather pill)
    edit_t = NumericProperty(0)

    is_first_run = True

    # ── HA favorites panel state ──────────────────────────────────────────────
    _ha_card      = None   # currently displayed HADeviceCard widget, or None
    _ha_favorites = []     # ordered list of favorited entity_ids
    _ha_idx       = -1     # index into _ha_favorites of the displayed card (-1 = none shown)

    # ── Now Playing state ─────────────────────────────────────────────────────
    _now_playing = None          # NowPlayingWidget instance, or None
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


    def on_enter(self, *args):
        if self.is_first_run is True:
            # Hide hamburger during splash
            try:
                get_app().menu_button.disable()
            except Exception:
                pass
            # Logo fades + scales in immediately
            self._logo_intro()
            # Main reveal after loading delay
            Clock.schedule_once(lambda _: self.startup_animation(), 10)
            self.is_first_run = False

        if self._run_event is None:
            self._run_event = Clock.schedule_interval(lambda _: self.run(), 1)
        self._start_wave_visualizer()
        AIRPLAY.register_listener(self._on_airplay_update)
        self.ids.context_strip.on_home_visible()
        self.ids.weather_widget.start()
        return super().on_enter(*args)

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
        self.ids.context_strip.on_home_hidden()
        self.ids.weather_widget.stop()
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
        if self._weather_panel is None:
            self._weather_panel = WeatherPanel(on_close=lambda: self.close_weather_panel(animate=False))
            self.ids.home_root.add_widget(self._weather_panel)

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
        if self._ha_card is not None or self._now_playing is not None:
            return False
        if self._weather_panel is not None:
            return False
        try:
            from composites.Notifications.notificationcenter import NOTIFICATION_CENTER
            if NOTIFICATION_CENTER.panel_open:
                return False
        except Exception:
            pass
        x, y = touch.pos
        if x < dp(70) and y > self.height - dp(70):            # hamburger
            return False
        for wid in ("context_strip", "weather_widget"):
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

    def _edit_tab(self, mode):
        self._edit_bar.edit_mode = mode
        self.ids.context_strip.show_mode(mode)

    def _open_picker_add(self, _index):
        self._open_picker(None)

    def _open_picker_replace(self, widget_id):
        self._open_picker(widget_id)

    def _open_picker(self, replace):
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
            self._handle_swipe_down()
        elif gesture == GESTURE_SWIPE_UP:
            self._handle_swipe_up()
        elif gesture == GESTURE_SWIPE_LEFT_TO_RIGHT:
            self._ha_step(-1)   # swipe right → previous favorite
        elif gesture == GESTURE_SWIPE_RIGHT_TO_LEFT:
            self._ha_step(+1)   # swipe left  → next favorite

    def _handle_swipe_down(self):
        """Swipe down: show the first HA favorite (or nothing if none)."""
        if self._ha_card is not None:
            return  # card already visible — ignore
        favs = sorted(load_ha_favorites())
        if not favs:
            return
        self._ha_favorites = favs
        self._show_ha_card(0)

    def _handle_swipe_up(self):
        """Swipe up: dismiss the current HA card."""
        if self._ha_card is not None:
            self._dismiss_ha_card_animated()

    def _ha_step(self, delta):
        """Cycle through favorites by *delta* (+1 = next, -1 = previous)."""
        favs = sorted(load_ha_favorites())
        if not favs:
            return
        self._ha_favorites = favs
        if self._ha_card is None:
            return  # card not visible — only swipe-down should show it
        else:
            new_idx = (self._ha_idx + delta) % len(favs)
            # Slide current card out in the swipe direction, new card in from the opposite edge
            self._slide_ha_card_out(delta, then=lambda: self._slide_ha_card_in(new_idx, delta))

    # ── HA card animation ─────────────────────────────────────────────────────

    def _show_ha_card(self, idx):
        """Create the HA device card for favorites[idx] and slide it down into view."""
        if not self._ha_favorites or idx < 0 or idx >= len(self._ha_favorites):
            return

        eid = self._ha_favorites[idx]
        state_dict = HOME_ASSISTANT.current_states.get(eid)
        if state_dict is None:
            return

        card = make_ha_card(eid, state_dict)
        if card is None:
            return

        card.size_hint = (None, None)
        card.width  = min(dp(360), self.width - dp(32))
        card.height = dp(150)

        target_x = (self.width  - card.width)  / 2.0
        target_y = self.height * 0.72 - card.height / 2.0

        card.opacity = 0
        card.pos = (target_x, target_y + dp(60))

        self._ha_card = card
        self._ha_idx  = idx
        self.add_widget(card, index=1)

        Animation(y=target_y, opacity=1, t='out_quad', d=0.35).start(card)

    def _dismiss_ha_card_animated(self, then=None):
        """Slide the HA card upward and fade it out, then optionally call *then*."""
        card = self._ha_card
        if card is None:
            if then:
                then()
            return

        self._ha_card = None  # detach immediately so rotary reverts
        self._ha_idx  = -1
        card.pos_hint = {}
        card.pos = card.pos  # lock absolute position

        anim = Animation(y=card.y + dp(80), opacity=0, t='out_quad', d=0.35)

        def _on_complete(anim, widget):
            if widget.parent:
                self.remove_widget(widget)
            if then:
                then()

        anim.bind(on_complete=_on_complete)
        anim.start(card)

    def _slide_ha_card_out(self, direction, then=None):
        """Slide the current HA card out horizontally.
        direction=+1 (next): exits to the left.
        direction=-1 (prev): exits to the right.
        """
        card = self._ha_card
        if card is None:
            if then:
                then()
            return

        self._ha_card = None
        self._ha_idx  = -1
        card.pos_hint = {}
        card.pos = card.pos  # lock absolute position

        exit_x = (card.x - card.width - dp(32)
                  if direction > 0
                  else card.x + card.width + dp(32))
        anim = Animation(x=exit_x, opacity=0, t='out_quad', d=0.28)

        def _on_complete(anim, widget):
            if widget.parent:
                self.remove_widget(widget)
            if then:
                then()

        anim.bind(on_complete=_on_complete)
        anim.start(card)

    def _slide_ha_card_in(self, idx, from_direction):
        """Create the HA card for favorites[idx] and slide it in horizontally.
        from_direction=+1 (next): enters from the right.
        from_direction=-1 (prev): enters from the left.
        """
        if not self._ha_favorites or idx < 0 or idx >= len(self._ha_favorites):
            return

        eid = self._ha_favorites[idx]
        state_dict = HOME_ASSISTANT.current_states.get(eid)
        if state_dict is None:
            return

        card = make_ha_card(eid, state_dict)
        if card is None:
            return

        card.size_hint = (None, None)
        card.width  = min(dp(360), self.width - dp(32))
        card.height = dp(150)

        target_x = (self.width - card.width) / 2.0
        target_y  = self.height * 0.72 - card.height / 2.0

        # Start off-screen on the opposite edge to the swipe direction
        start_x = (target_x + card.width + dp(32)
                   if from_direction > 0
                   else target_x - card.width - dp(32))

        card.opacity = 0
        card.pos = (start_x, target_y)

        self._ha_card = card
        self._ha_idx  = idx
        self.add_widget(card, index=1)

        Animation(x=target_x, opacity=1, t='out_quad', d=0.28).start(card)

    # ── Now Playing ─────────────────────────────────────────────────────────

    def _on_airplay_update(self, airplay):
        """Listener callback from AIRPLAY service (runs on main thread)."""
        if airplay.is_playing and airplay.title:
            if self._now_playing is None:
                self._show_now_playing(airplay)
            else:
                self._update_now_playing(airplay)
        else:
            if self._now_playing is not None:
                self._hide_now_playing()

    def _show_now_playing(self, airplay):
        """Create the Now Playing card and animate it in, shrinking the clock."""
        card = NowPlayingWidget()
        card.update_data(airplay)
        card.set_cover_art(airplay.cover_art_bytes)
        self._now_playing_art_hash = id(airplay.cover_art_bytes)

        card.pos = (dp(16), dp(16))
        card.opacity = 0
        self._now_playing = card
        self.add_widget(card, index=1)

        # Shrink clock and slide it up
        clock_anim = Animation(
            clock_font_size=sp(50), clock_y=dp(110),
            date_font_size=sp(13), date_y=dp(170),
            strip_opacity=0,
            t='out_cubic', d=0.3,
        )
        clock_anim.start(self)

        # Fade card in with slight upward slide
        card.y = dp(6)
        Animation(y=dp(16), opacity=1, t='out_cubic', d=0.3).start(card)

    def _update_now_playing(self, airplay):
        """Update the existing Now Playing card with new metadata."""
        if self._now_playing is None:
            return
        self._now_playing.update_data(airplay)
        # Only rebuild texture if cover art actually changed
        art_id = id(airplay.cover_art_bytes)
        if art_id != self._now_playing_art_hash:
            self._now_playing_art_hash = art_id
            self._now_playing.set_cover_art(airplay.cover_art_bytes)

    def _hide_now_playing(self):
        """Fade out the Now Playing card and restore the clock."""
        card = self._now_playing
        if card is None:
            return
        self._now_playing = None
        self._now_playing_art_hash = None

        # Restore clock size
        clock_anim = Animation(
            clock_font_size=sp(80), clock_y=dp(96),
            date_font_size=sp(18), date_y=dp(202),
            strip_opacity=1,
            t='out_cubic', d=0.3,
        )
        clock_anim.start(self)

        # Fade card out
        fade = Animation(y=dp(6), opacity=0, t='in_cubic', d=0.3)

        def _on_done(anim, widget):
            if widget.parent:
                self.remove_widget(widget)

        fade.bind(on_complete=_on_done)
        fade.start(card)

    # ── Config / lifecycle ────────────────────────────────────────────────────

    def on_config_update(self, config):
        # weather_widget re-themes via the base-class child cascade in
        # super().on_config_update(); only handle hooks the cascade can't reach.
        if self._now_playing is not None:
            self._now_playing.update_theme()
        if self.is_open:
            self._start_wave_visualizer()
        self.weather_on = weather_enabled()
        super().on_config_update(config)

    # ── Rotary encoder ────────────────────────────────────────────────────────

    def on_rotary_pressed(self):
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
        if self._ha_card is not None:
            self._ha_card.do_toggle()
            return
        WALLPAPER_SERVICE.shuffle()

    def on_rotary_turn(self, direction, pressed):
        if self._weather_panel is not None:
            return
        if self._picker is not None:
            self._picker.knob_turn(direction)
            return
        if self.editing:
            self._edit_knob_turn(direction)
            return
        if self._ha_card is not None:
            self._ha_card.adjust_brightness(direction * 5.0)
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
