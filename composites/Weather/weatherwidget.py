import json
import math
import os
import time
from datetime import datetime, timezone
from random import uniform

from composites.Weather.weatherdetails import WeatherDetails
from composites.Weather.weatherchips import (
    UVChip, WindChip, PrecipChip, HumidityChip, CloudChip, SunMoonChip,
    PrecipParticle,
)
from kivy.lang import Builder
from kivy.properties import Property, BooleanProperty, ColorProperty, StringProperty, NumericProperty, DictProperty, ListProperty, ObjectProperty, ReferenceListProperty
from kivy.metrics import dp, sp
from kivy.core.window import Window
from kivy.uix.widget import Widget
from kivy.uix.behaviors import ButtonBehavior
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.label import Label
from kivy.uix.carousel import Carousel
from kivy.uix.floatlayout import FloatLayout
from kivy.animation import Animation
from kivy.clock import Clock
from kivy.graphics import Color, RoundedRectangle, Rectangle, Ellipse, Line, InstructionGroup
from services.weather.weather import WEATHER
from services.weather.insight import Insight, Severity
from theme.theme import Theme
from util.configuration import CONFIG
from util.helpers import get_app
from util.phlog import PIHOME_LOGGER
from util.tools import get_semi_transparent_gaussian_blur_png_from_color

Builder.load_file("./composites/Weather/weatherwidget.kv")

# Persisted set of alert keys the user has dismissed. Lives in the shared,
# gitignored cache dir; entries are pruned once their alert is no longer active
# so the file self-cleans.
_DISMISSED_ALERTS_FILE = "cache/weather_dismissed_alerts.json"


class AlertDismissButton(ButtonBehavior, Label):
    """Small tappable 'X' on an alert card. Fires on_release (assigned after
    construction). ButtonBehavior grabs the touch so a tap can't be misread as
    a carousel swipe or a screen gesture."""
    on_dismiss = None

    def on_touch_down(self, touch):
        if self.collide_point(*touch.pos):
            # Not a screen swipe gesture (see PiHomeScreen.touch_up).
            touch.ud['ph_control_touch'] = True
        return super().on_touch_down(touch)

    def on_release(self):
        if self.on_dismiss is not None:
            self.on_dismiss()


class WeatherWidget(Widget):
    theme = Theme()
    text_color = ColorProperty(theme.get_color(theme.TEXT_PRIMARY))
    background = ColorProperty(theme.get_color(theme.BACKGROUND_SECONDARY))
    blur = StringProperty(get_semi_transparent_gaussian_blur_png_from_color(theme.get_color(theme.BACKGROUND_PRIMARY), True))

    background_color = ColorProperty((0,1, 0, 0))
    icon = StringProperty("")
    icon_large = StringProperty("")
    temp = StringProperty("--")

    uvIndex = StringProperty("--")
    windSpeed = StringProperty("--")
    precipPercent = StringProperty("--")
    humidity = StringProperty("--")
    airQuality = StringProperty("--")
    cloudCover = StringProperty("--")
    dayIcon = StringProperty("")
    nightIcon = StringProperty("")
    sunrise = StringProperty("")
    sunset = StringProperty("")
    feelsLike = StringProperty("")
    future = ListProperty([])

    overlay_opacity = NumericProperty(0)
    overlay_y_offset = NumericProperty(10)
    overlay_active = False
    overlay_size = ListProperty([100, 100])
    # Anchor position of the expanded overlay. Computed from the live Window
    # size so the card always appears top-right, just below the pill, on any
    # display — not pinned to the bottom-left corner.
    overlay_x = NumericProperty(dp(20))
    overlay_y = NumericProperty(dp(20))

    pill_stat = StringProperty("")
    pill_stat_color = ColorProperty([1.0, 1.0, 1.0, 1.0])
    pill_icon = StringProperty("")
    icon_fallback = StringProperty("")  # always the daytime variant; used when night icon is missing
    icon_fallback_large = StringProperty("")  # always the daytime variant; used when night icon is missing

    # Theme-aware surface colors — applied in _apply_theme_colors() at init and
    # on every theme change. Defaults derive from tokens for correct first paint.
    card_color         = ColorProperty(theme.get_color(theme.BACKGROUND_SURFACE))
    card_border_color  = ColorProperty(theme.get_color(theme.BACKGROUND_BORDER))
    chip_bg_color      = ColorProperty(theme.get_color(theme.BACKGROUND_BORDER))
    divider_color      = ColorProperty(theme.get_color(theme.BACKGROUND_BORDER))
    pill_bg_color      = ColorProperty(theme.get_color(theme.BACKGROUND_SURFACE))
    pill_border_color  = ColorProperty(theme.get_color(theme.BACKGROUND_BORDER))
    pill_divider_color = ColorProperty(theme.get_color(theme.BACKGROUND_BORDER))

    is_loaded = False
    show_hourly = BooleanProperty(True)
    trend_metric = StringProperty("temp")  # "temp", "uv", "wind"
    future_daily = ListProperty([])

    y_offset = NumericProperty(50)

    # ── Forecast scroll state ──
    _hourly_count = 0   # track widget count to avoid unnecessary rebuilds
    _daily_count = 0
    _hourly_start = None  # startTime of first hourly item
    _daily_start = None   # startTime of first daily item

    # ── Alert carousel state ──
    alert_count = NumericProperty(0)
    alert_opacity = NumericProperty(0)

    def on_trend_metric(self, instance, value):
        """Propagate the active trend metric to all WeatherDetails cards."""
        for container_id in ("hourly_container", "daily_container"):
            container = self.ids.get(container_id)
            if container:
                for child in container.children:
                    if hasattr(child, "trend_metric"):
                        child.trend_metric = value

    def _apply_theme_colors(self):
        # All surfaces derive from theme tokens so the widget tracks light/dark
        # and any custom theme.ini. Subtle tints/dividers are built from
        # text_color at low alpha so they invert correctly between modes.
        t = Theme()
        self.text_color = t.get_color(t.TEXT_PRIMARY)
        surface = t.get_color(t.BACKGROUND_SURFACE)
        border  = t.get_color(t.BACKGROUND_BORDER)
        tc = self.text_color
        self.card_color         = list(surface)
        self.pill_bg_color       = list(surface)
        self.card_border_color  = list(border)
        self.pill_border_color  = list(border)
        self.divider_color      = list(border)
        self.chip_bg_color      = [tc[0], tc[1], tc[2], 0.06]
        self.pill_divider_color = [tc[0], tc[1], tc[2], 0.22]
        # Default the pill stat to text_color so it's always readable before
        # the first weather update populates a real value
        self.pill_stat_color = list(self.text_color)

    def __init__(self, size=(dp(100), dp(50)), pos=(dp(0), dp(0)), delay = 0, **kwargs):
        super(WeatherWidget, self).__init__(**kwargs)
        self.size = size
        self.pos = pos
        self.overlay_size = [Window.width - dp(40), Window.height - dp(80)]
        self._position_overlay()
        # Re-anchor the overlay whenever the window is resized so it stays
        # below the pill in the top-right on larger displays.
        Window.bind(size=self._position_overlay)
        self._apply_theme_colors()
        self._clock_event = None
        self._last_alert_keys = []
        # Alerts the user has hidden — persisted across launches.
        self._dismissed_keys = self._load_dismissed()
        # (time_label, insight) pairs on the current alert cards, so the
        # relative "ends in / starts in" text can be refreshed without
        # rebuilding the carousel.
        self._alert_time_labels = []
        self._last_alert_time_refresh = 0.0

        # Ambient overlay precipitation particles
        self._overlay_particles = []
        self._overlay_particle_group = InstructionGroup()
        self._overlay_particle_clock = None
        self._overlay_spawn_timer = 0

        if CONFIG.get_int("weather", "enabled", 0) == 1:
            self._clock_event = Clock.schedule_interval(lambda _: self.update(), 1)
            PIHOME_LOGGER.info("Weather is enabled.  Weather update thread will be running.")
        else:
            self.opacity = 0
            PIHOME_LOGGER.warn("Weather is not enabled.  Weather update thread will not be running.")

    def on_touch_down(self, touch):
        if self.is_loaded == False:
            return False
        # Only respond to touches that land on the visible pill, not the full-width widget
        pill_x = self.right - dp(178)
        pill_y = self.y + dp(self.y_offset)
        if (pill_x <= touch.x <= pill_x + dp(178) and
                pill_y <= touch.y <= pill_y + dp(44)):
            if self.overlay_active == True:
                self.overlay_animate(opacity = 0, offset = 10)
            else:
                self.overlay_animate(opacity = 1, offset = 0)
            self.overlay_active = not self.overlay_active
            return True
        # Pass touches to children (e.g. Hourly/Daily toggle), but never to a
        # hidden layer: the closed overlay card and the empty alert carousel are
        # still in the tree and would swallow taps meant for the Home strip.
        hidden = []      # ids are weak proxies: compare the real widgets
        if not self.overlay_active and 'overlay_card' in self.ids:
            hidden.append(self.ids.overlay_card.__self__)
        if self.alert_count <= 0 and 'alert_layer' in self.ids:
            hidden.append(self.ids.alert_layer.__self__)
        for child in self.children[:]:
            if any(child is h for h in hidden):
                continue
            if child.dispatch('on_touch_down', touch):
                return True
        return False
    
    def _position_overlay(self, *args):
        """Anchor the expanded overlay to the top-right, below the pill.

        Uses the live Window size so the card tracks the actual display rather
        than the resolution that was active when the widget was first built.
        The formula reproduces the original (dp(20), dp(20)) anchor on an
        800x480 Pi display, so that case is unchanged.
        """
        w, h = self.overlay_size
        self.overlay_x = max(dp(20), Window.width - dp(20) - w)
        self.overlay_y = max(dp(20), Window.height - dp(60) - h)

    def overlay_animate(self, opacity = 1, offset = 0):
        # Bring overlay to the top of the z-order so it renders above alerts
        overlay = self.ids.get('overlay_card')
        if overlay and opacity == 1:
            self.remove_widget(overlay)
            self.add_widget(overlay)

        animation = Animation(overlay_opacity = opacity, t='linear', d=0.5)
        animation &= Animation(overlay_y_offset = offset, t='out_elastic', d=2)
        animation.start(self)

        # Start/stop precipitation particles based on overlay visibility
        precip_chip = self.ids.get('chip_precip')
        if precip_chip:
            if opacity == 1:
                precip_chip.start_particles()
            else:
                precip_chip.stop_particles()

        # Ambient overlay particles
        if opacity == 1:
            self._start_overlay_particles()
        else:
            self._stop_overlay_particles()

    # ── Ambient overlay precipitation ──

    def _start_overlay_particles(self):
        if self._overlay_particle_clock is not None:
            return
        overlay = self.ids.get('overlay_card')
        if overlay:
            overlay.canvas.after.add(self._overlay_particle_group)
        self._overlay_particle_clock = Clock.schedule_interval(self._overlay_particle_tick, 1 / 20.0)

    def _stop_overlay_particles(self):
        if self._overlay_particle_clock is not None:
            self._overlay_particle_clock.cancel()
            self._overlay_particle_clock = None
        self._overlay_particles.clear()
        self._overlay_particle_group.clear()
        overlay = self.ids.get('overlay_card')
        if overlay:
            try:
                overlay.canvas.after.remove(self._overlay_particle_group)
            except ValueError:
                pass

    def _overlay_particle_tick(self, dt):
        intensity = WEATHER.precip_intensity
        prob = WEATHER.precip_propability
        is_snow = WEATHER.temperature <= 32

        # Only animate when precipitation is likely
        if intensity <= 0 and prob <= 20:
            if self._overlay_particles:
                self._overlay_particles.clear()
                self._overlay_particle_group.clear()
            return

        overlay = self.ids.get('overlay_card')
        if not overlay or overlay.width == 0:
            return

        ox, oy = overlay.pos
        ow, oh = overlay.size

        # Spawn particles — intensity is in inches/hr (imperial)
        # Light ~0.05, moderate ~0.2, heavy ~0.5+
        max_particles = min(40, max(6, int(intensity * 50)))
        spawn_rate = max(0.03, 0.30 - intensity * 0.5)
        self._overlay_spawn_timer += dt
        while self._overlay_spawn_timer >= spawn_rate and len(self._overlay_particles) < max_particles:
            self._overlay_spawn_timer -= spawn_rate
            x = uniform(ox, ox + ow)
            y = oy + oh
            if is_snow:
                vy = -uniform(dp(20), dp(35))
                vx = uniform(-dp(5), dp(5))
                size = uniform(2.5, 4.5)
                life = uniform(2.5, 4.0)
            else:
                vy = -uniform(dp(60), dp(120))
                vx = uniform(-dp(4), dp(4))
                size = uniform(1.5, 3.0)
                life = uniform(0.8, 1.8)
            self._overlay_particles.append(PrecipParticle(x, y, vx, vy, size, life))

        # Update particles
        dead = []
        for p in self._overlay_particles:
            p.age += dt
            if is_snow:
                p.x += math.sin(p.age * 1.5 + p.phase) * dp(12) * dt
                p.y += p.vy * dt
            else:
                p.x += p.vx * dt
                p.y += p.vy * dt
            if p.age >= p.life or p.y < oy:
                dead.append(p)
        for p in dead:
            self._overlay_particles.remove(p)

        # Redraw
        self._overlay_particle_group.clear()
        for p in self._overlay_particles:
            opacity = max(0, 1.0 - (p.age / p.life)) * 0.5
            if is_snow:
                self._overlay_particle_group.add(Color(0.9, 0.93, 1.0, opacity))
            else:
                self._overlay_particle_group.add(Color(0.4, 0.6, 1.0, opacity))
            self._overlay_particle_group.add(Ellipse(
                pos=(p.x - p.size / 2, p.y - p.size / 2),
                size=(p.size, p.size)))

    def animate_in(self):
        animation = Animation(y_offset = 0, t='out_elastic', d=2)
        animation.start(self)

    def on_config_update(self, config):
        weather_enabled = CONFIG.get_int("weather", "enabled", 0)
        if weather_enabled == 1:
            self.opacity = 1
            # Re-read credentials in case they changed
            api_key = CONFIG.get("weather", "api_key", "")
            lat = CONFIG.get("weather", "latitude", "0")
            lon = CONFIG.get("weather", "longitude", "0")
            if api_key and not WEATHER.data_avail:
                WEATHER.enabled = 1
                WEATHER.api_key = api_key
                WEATHER.latitude = lat
                WEATHER.longitude = lon
                WEATHER.register_weather_api_call(
                    WEATHER.api_url.format(lat, lon, api_key),
                    WEATHER.interval,
                    WEATHER.update_weather
                )
            if self._clock_event is None:
                self._clock_event = Clock.schedule_interval(lambda _: self.update(), 1)
                PIHOME_LOGGER.info("WeatherWidget: clock started after config update")
        else:
            self.opacity = 0
            if self._clock_event is not None:
                self._clock_event.cancel()
                self._clock_event = None
                PIHOME_LOGGER.info("WeatherWidget: clock stopped after config update")
        self._apply_theme_colors()
        for widget in self.walk():
            if isinstance(widget, WeatherDetails):
                widget.on_config_update(config)
            if hasattr(widget, 'on_config_update') and isinstance(widget, (UVChip, WindChip, PrecipChip, HumidityChip, CloudChip, SunMoonChip)):
                widget.on_config_update(config)

    def update(self):
        try:
            self.temp = str(round(WEATHER.temperature))
            self.uvIndex = str(WEATHER.uv_index)
            self.pill_icon = ""

            try:
                uv_val = float(WEATHER.uv_index)
                if uv_val > 5:
                    self.pill_stat = "UV {}".format(int(uv_val))
                    if uv_val > 7:
                        self.pill_icon = '\ue002'
                        self.pill_stat_color = list(Theme().get_color(Theme().ALERT_DANGER))
                    else:
                        self.pill_icon = '\ue000'
                        self.pill_stat_color = list(self.text_color)
                else:
                    self.pill_icon = '\ue798'
                    self.pill_stat = "{}%".format(WEATHER.precip_propability)
                    self.pill_stat_color = list(self.text_color)
            except Exception:
                pass
            self.windSpeed = "{} MPH".format(WEATHER.wind_speed)
            self.precipPercent = "{}%".format(WEATHER.precip_propability)
            self.humidity = "{}%".format(WEATHER.humidity)
            self.airQuality = WEATHER.epa_air_lookup[WEATHER.epa_air_quality]
            self.airQuality = "NA"
            self.sunrise = "{}".format(WEATHER.sunrise_time)
            self.sunset = "{}".format(WEATHER.sunset_time)
            self.feelsLike = "{}".format(WEATHER.feels_like)
            self.cloudCover = "{}%".format(WEATHER.cloud_cover)
            self.future = WEATHER.future
            self.future_daily = WEATHER.future_daily
            self.day = WEATHER.future[1]
            self._rebuild_forecast()

            conf = get_app().web_conf
            if conf != None:
                host = conf["host"]
                path = conf["weather_icons"]
                day_code = 0
                if WEATHER.is_currently_day() == False:
                    day_code = 1
                self.icon = "{}{}{}{}.png".format(host, path, str(WEATHER.weather_code), str(day_code))
                self.icon_large = "{}{}{}{}_large@2x.png".format(host, path, str(WEATHER.weather_code), str(day_code))
                self.icon_fallback = "{}{}{}{}.png".format(host, path, str(WEATHER.weather_code), 0)
                self.icon_fallback_large = "{}{}{}{}_large@2x.png".format(host, path, str(WEATHER.weather_code), 0)
                self.dayIcon = "{}{}{}.png".format(host, path, str(WEATHER.weather_code_day))
                self.nightIcon = "{}{}{}.png".format(host, path, str(WEATHER.weather_code_night))

            if self.is_loaded is False:
                self.animate_in()
                self.is_loaded = True

            # Update stat chips
            for chip_id in ('chip_uv', 'chip_wind', 'chip_precip',
                            'chip_humidity', 'chip_cloud', 'chip_sunmoon'):
                chip = self.ids.get(chip_id)
                if chip:
                    chip.update_data(WEATHER)

            self._update_alerts()

        except Exception as e:
            PIHOME_LOGGER.error(e)

    # ── Forecast scroll ──

    def _rebuild_forecast(self):
        """Rebuild hourly/daily forecast widgets when data changes."""
        hourly_data = self.future[:24]  # cap at 24 hours
        daily_data = self.future_daily

        # Detect data shifts by checking count OR first item's startTime
        hourly_start = hourly_data[0]["startTime"] if hourly_data else None
        if len(hourly_data) != self._hourly_count or hourly_start != self._hourly_start:
            self._hourly_count = len(hourly_data)
            self._hourly_start = hourly_start
            container = self.ids.get("hourly_container")
            if container:
                for child in container.children:
                    if hasattr(child, "cleanup"):
                        child.cleanup()
                container.clear_widgets()
                widgets = []
                for item in hourly_data:
                    wd = WeatherDetails(details=item)
                    wd.trend_metric = self.trend_metric
                    container.add_widget(wd)
                    widgets.append(wd)
                self._set_next_values(widgets, hourly_data)

        daily_start = daily_data[0]["startTime"] if daily_data else None
        if len(daily_data) != self._daily_count or daily_start != self._daily_start:
            self._daily_count = len(daily_data)
            self._daily_start = daily_start
            container = self.ids.get("daily_container")
            if container:
                for child in container.children:
                    if hasattr(child, "cleanup"):
                        child.cleanup()
                container.clear_widgets()
                widgets = []
                for item in daily_data:
                    wd = WeatherDetails(details=item, is_daily=True)
                    wd.trend_metric = self.trend_metric
                    container.add_widget(wd)
                    widgets.append(wd)
                self._set_next_values(widgets, daily_data)

    @staticmethod
    def _set_next_values(widgets, data):
        """Set next temp/uv/wind values on each WeatherDetails for the trend line."""
        for i, wd in enumerate(widgets):
            try:
                if i < len(data) - 1:
                    nxt = data[i + 1]["values"]
                else:
                    nxt = data[i]["values"]
                wd.next_temp_value = nxt.get("temperature", 0) or 0
                wd.next_uv_value = nxt.get("uvIndex", 0) or 0
                wd.next_wind_value = nxt.get("windSpeed", 0) or 0
            except (KeyError, TypeError):
                pass

    # ── Alert carousel ──

    SEVERITY_COLORS = {
        Severity.EXTREME:  [0.80, 0.15, 0.15, 1.0],  # red
        Severity.SEVERE:   [0.90, 0.40, 0.15, 1.0],  # orange
        Severity.MODERATE: [0.90, 0.75, 0.20, 1.0],  # yellow
        Severity.MINOR:    [0.30, 0.70, 0.90, 1.0],  # blue
        Severity.UNKNOWN:  [0.50, 0.50, 0.50, 1.0],  # gray
    }

    SEVERITY_ICONS = {
        Severity.EXTREME:  "\ue000",  # error
        Severity.SEVERE:   "\ue002",  # warning
        Severity.MODERATE: "\ue88e",  # info
        Severity.MINOR:    "\ue88e",  # info
        Severity.UNKNOWN:  "\ue88e",  # info
    }

    def _get_alert_key(self, insight):
        """Generate a stable key for an insight to detect changes."""
        return (insight.insight, insight.severity,
                str(insight.start_time), str(insight.end_time),
                insight.title)

    def _dismiss_key(self, insight):
        """Stable string identity for persisting a dismissal (survives rebuilds
        and relaunches; a re-issued alert has different start/end times so it
        reappears rather than staying hidden)."""
        return "|".join(str(p) for p in self._get_alert_key(insight))

    def _load_dismissed(self):
        try:
            with open(_DISMISSED_ALERTS_FILE, "r") as f:
                data = json.load(f)
            return set(data) if isinstance(data, list) else set()
        except (FileNotFoundError, json.JSONDecodeError):
            return set()
        except Exception as e:
            PIHOME_LOGGER.error(f"WeatherWidget: failed to load dismissed alerts: {e}")
            return set()

    def _save_dismissed(self):
        try:
            os.makedirs(os.path.dirname(_DISMISSED_ALERTS_FILE), exist_ok=True)
            with open(_DISMISSED_ALERTS_FILE, "w") as f:
                json.dump(sorted(self._dismissed_keys), f)
        except Exception as e:
            PIHOME_LOGGER.error(f"WeatherWidget: failed to save dismissed alerts: {e}")

    def _dismiss_alert(self, insight):
        """Hide a single alert. Persists so it stays hidden across relaunches
        until the alert itself ends."""
        self._dismissed_keys.add(self._dismiss_key(insight))
        self._save_dismissed()
        # Force a rebuild so the dismissed card is removed immediately.
        self._last_alert_keys = None
        self._update_alerts()

    def _update_alerts(self):
        """Sync the alert carousel with current WEATHER.insights."""
        insights = WEATHER.insights
        # Show active and upcoming alerts, sorted by severity (most severe first)
        all_relevant = [i for i in insights if i.is_active or i.is_upcoming]

        # Forget dismissals whose alert is no longer relevant, so the file
        # self-cleans and a later re-issue isn't silently suppressed.
        live_keys = {self._dismiss_key(i) for i in all_relevant}
        stale = self._dismissed_keys - live_keys
        if stale:
            self._dismissed_keys -= stale
            self._save_dismissed()

        relevant = [i for i in all_relevant
                    if self._dismiss_key(i) not in self._dismissed_keys]
        relevant = Insight.sort_by_severity(relevant, descending=True)

        new_keys = [self._get_alert_key(i) for i in relevant]
        if new_keys == self._last_alert_keys and self.alert_count == len(relevant):
            # No data change, but the countdown text is relative to now —
            # keep it (and the upcoming -> active wording) ticking.
            self._refresh_alert_times()
            return  # no change
        self._last_alert_keys = new_keys

        carousel = self.ids.get("alert_carousel")
        dots_box = self.ids.get("alert_dots")
        if not carousel or not dots_box:
            return

        # Clear existing slides
        carousel.clear_widgets()
        dots_box.clear_widgets()
        self._alert_time_labels = []

        self.alert_count = len(relevant)

        if not relevant:
            self.alert_opacity = 0
            return

        # Build slides
        for insight in relevant:
            slide = self._build_alert_slide(insight)
            carousel.add_widget(slide)

        # Build dots
        self._rebuild_dots(dots_box, len(relevant), 0)

        # Unbind any previous index listener, then rebind
        if hasattr(self, '_carousel_index_cb'):
            carousel.unbind(index=self._carousel_index_cb)
        count = len(relevant)
        self._carousel_index_cb = lambda inst, idx, c=count: self._rebuild_dots(dots_box, c, idx)
        carousel.bind(index=self._carousel_index_cb)

        # Animate in
        if self.alert_opacity == 0:
            Animation(alert_opacity=1, t='linear', d=0.4).start(self)

    def _rebuild_dots(self, dots_box, count, active_idx):
        """Rebuild the page indicator dots."""
        dots_box.clear_widgets()
        for i in range(count):
            is_active = (i == active_idx)
            dot = Widget(size_hint=(None, None), size=(dp(8), dp(8)))
            alpha = 0.9 if is_active else 0.3
            tc = self.text_color
            with dot.canvas:
                Color(tc[0], tc[1], tc[2], alpha)
                Ellipse(pos=dot.pos, size=dot.size)
            # Bind pos so the ellipse follows layout changes (use default arg to capture)
            dot.bind(pos=lambda w, p, a=is_active: self._redraw_dot(w, a))
            dots_box.add_widget(dot)

    def _redraw_dot(self, widget, is_active):
        """Redraw a single dot after layout."""
        widget.canvas.clear()
        alpha = 0.9 if is_active else 0.3
        tc = self.text_color
        with widget.canvas:
            Color(tc[0], tc[1], tc[2], alpha)
            Ellipse(pos=widget.pos, size=widget.size)

    def _build_alert_slide(self, insight):
        """Build a single alert card widget for the carousel."""
        sev_color = self.SEVERITY_COLORS.get(insight.severity, self.SEVERITY_COLORS[Severity.UNKNOWN])
        sev_icon = self.SEVERITY_ICONS.get(insight.severity, "\ue88e")
        dark = Theme().mode == 1

        # -- Outer container (centers the card in the slide) --
        container = FloatLayout(size_hint=(1, 1))

        card_width = min(Window.width - dp(80), dp(500))
        card_height = dp(160)

        card = BoxLayout(
            orientation='vertical',
            size_hint=(None, None),
            size=(card_width, card_height),
            pos_hint={'center_x': 0.5, 'center_y': 0.5},
            padding=[dp(20), dp(16), dp(20), dp(16)],
            spacing=dp(6),
        )

        # Card background — themed surface so it reads in light and dark.
        is_extreme = (insight.severity == Severity.EXTREME)
        surface = Theme().get_color(Theme().BACKGROUND_SURFACE)
        bg_color = [surface[0], surface[1], surface[2], 0.95]
        border_color = sev_color[:3] + [1]

        border_width = 1.5
        half_bw = border_width / 2.0

        def update_card_bg(widget, *args):
            widget.canvas.before.clear()
            with widget.canvas.before:
                Color(*bg_color)
                RoundedRectangle(pos=widget.pos, size=widget.size, radius=[dp(16)])
                Color(*border_color)
                Line(
                    rounded_rectangle=[
                        widget.pos[0] + half_bw,
                        widget.pos[1] + half_bw,
                        widget.size[0] - border_width,
                        widget.size[1] - border_width,
                        dp(20)
                    ],
                    width=border_width,
                )
        card.bind(pos=update_card_bg, size=update_card_bg)

        # -- Row 1: icon + title + severity badge --
        header = BoxLayout(orientation='horizontal', size_hint_y=None, height=dp(28), spacing=dp(8))

        icon_lbl = Label(
            text=sev_icon,
            font_name='MaterialIcons',
            font_size=sp(20),
            color=sev_color,
            size_hint_x=None,
            width=dp(24),
            halign='center',
            valign='middle',
        )
        icon_lbl.text_size = (dp(24), None)
        header.add_widget(icon_lbl)

        title_text = insight.title or insight.insight.replace("_", " ").title()
        title_lbl = Label(
            text=title_text,
            font_name='Nunito',
            font_size=sp(14),
            bold=True,
            color=self.text_color,
            halign='left',
            valign='middle',
            shorten=True,
            shorten_from='right',
        )
        title_lbl.bind(size=lambda w, s: setattr(w, 'text_size', (w.width, None)))
        header.add_widget(title_lbl)

        # Severity badge
        badge_text = insight.severity.upper()
        badge = Label(
            text=badge_text,
            font_name='Nunito',
            font_size=sp(10),
            bold=True,
            color=sev_color,
            size_hint_x=None,
            width=dp(64),
            halign='right',
            valign='middle',
        )
        badge.text_size = (dp(64), None)
        header.add_widget(badge)

        # Dismiss (X) — hides this alert until it ends
        dismiss_btn = AlertDismissButton(
            text="",   # close
            font_name='MaterialIcons',
            font_size=sp(18),
            color=(self.text_color[0], self.text_color[1], self.text_color[2], 0.55),
            size_hint_x=None,
            width=dp(26),
            halign='center',
            valign='middle',
        )
        dismiss_btn.text_size = (dp(26), None)
        dismiss_btn.on_dismiss = lambda ins=insight: self._dismiss_alert(ins)
        header.add_widget(dismiss_btn)

        card.add_widget(header)

        # -- Row 2: description --
        desc_text = insight.description or ""
        if len(desc_text) > 200:
            desc_text = desc_text[:197] + "..."

        if desc_text:
            desc_lbl = Label(
                text=desc_text,
                font_name='Nunito',
                font_size=sp(11),
                color=self.text_color[:3] + [0.7],
                halign='left',
                valign='top',
                size_hint_y=1,
            )
            desc_lbl.bind(size=lambda w, s: setattr(w, 'text_size', (w.width, w.height)))
            card.add_widget(desc_lbl)
        else:
            card.add_widget(Widget())  # spacer

        # -- Row 3: time info + origin --
        footer = BoxLayout(orientation='horizontal', size_hint_y=None, height=dp(20), spacing=dp(8))

        time_str = self._format_alert_time(insight)
        time_lbl = Label(
            text=time_str,
            font_name='Nunito',
            font_size=sp(10),
            color=self.text_color[:3] + [0.45],
            halign='left',
            valign='middle',
        )
        time_lbl.bind(size=lambda w, s: setattr(w, 'text_size', (w.width, None)))
        footer.add_widget(time_lbl)
        self._alert_time_labels.append((time_lbl, insight))

        if insight.origin:
            origin_lbl = Label(
                text=insight.origin,
                font_name='Nunito',
                font_size=sp(10),
                color=self.text_color[:3] + [0.35],
                size_hint_x=None,
                width=dp(60),
                halign='right',
                valign='middle',
            )
            origin_lbl.text_size = (dp(60), None)
            footer.add_widget(origin_lbl)

        card.add_widget(footer)

        container.add_widget(card)
        return container

    def _refresh_alert_times(self, min_interval=60):
        """Recompute the relative time text on the existing alert cards.

        Cards only rebuild when the alert data changes, but 'ends in 48h' /
        'Starts in 3h' is relative to now — without this it would stay frozen
        at whatever it said when the card was built. Called from the 1 Hz
        update tick, throttled to once per *min_interval* seconds (the text
        has at best minute granularity).
        """
        now = time.time()
        if now - self._last_alert_time_refresh < min_interval:
            return
        self._last_alert_time_refresh = now
        for lbl, insight in self._alert_time_labels:
            try:
                lbl.text = self._format_alert_time(insight)
            except Exception as e:
                PIHOME_LOGGER.error(f"WeatherWidget: alert time refresh failed: {e}")

    def _format_alert_time(self, insight):
        """Format a human-readable time string for an alert."""
        now = datetime.now(timezone.utc)
        parts = []
        if insight.is_active:
            parts.append("Active now")
            if insight.end_time:
                delta = insight.end_time - now
                hours = int(delta.total_seconds() / 3600)
                if hours > 0:
                    parts.append("ends in {}h".format(hours))
                else:
                    mins = max(1, int(delta.total_seconds() / 60))
                    parts.append("ends in {}m".format(mins))
        elif insight.is_upcoming:
            if insight.start_time:
                delta = insight.start_time - now
                hours = int(delta.total_seconds() / 3600)
                if hours > 24:
                    parts.append("Starts in {}d".format(hours // 24))
                elif hours > 0:
                    parts.append("Starts in {}h".format(hours))
                else:
                    mins = max(1, int(delta.total_seconds() / 60))
                    parts.append("Starts in {}m".format(mins))
        if insight.duration_hours is not None:
            parts.append("Duration: {}h".format(round(insight.duration_hours, 1)))
        return "  |  ".join(parts) if parts else ""