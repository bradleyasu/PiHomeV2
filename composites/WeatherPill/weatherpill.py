"""Home weather pill (top-right) and the weather panel it opens.

The pill's second half says what is worth knowing next (board W1): high/low,
a change coming in the next 6 h, precipitation now and when it ends, an active
alert, stale data, or setup needed. Tapping it opens ``WeatherPanel`` (board
W2): a right-hand sheet with the hourly and daily outlook, alerts and stats.

All the wording lives in ``forecast.py`` (Kivy-free, unit-tested); this module
only draws it. Reads the weather service's cached state; never fetches.
"""

from datetime import datetime, timezone

from kivy.animation import Animation
from kivy.clock import Clock
from kivy.lang import Builder
from kivy.metrics import dp
from kivy.properties import (
    BooleanProperty, ColorProperty, ListProperty, NumericProperty, StringProperty,
)
from kivy.uix.behaviors import ButtonBehavior
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.floatlayout import FloatLayout

from composites.WeatherPill import forecast as fc
from theme.theme import Theme
from util.configuration import CONFIG
from util.phlog import PIHOME_LOGGER

Builder.load_file("./composites/WeatherPill/weatherpill.kv")

_REFRESH_SECONDS = 30
_NOTE_MAX = 30          # characters before the pill note is shortened

# Pill colours by tone. The pill always sits on the wallpaper, so it is dark
# glass with light text in both themes (like the context strip's chips).
_GLASS = (0.08, 0.09, 0.10, 0.55)
_GLASS_BORDER = (1, 1, 1, 0.16)
_TEXT = (1, 1, 1, 1)
_NOTE = (0.894, 0.918, 0.941, 1)        # #E4EAF0
_DIM = (0.788, 0.827, 0.867, 1)         # #C9D3DD
_NOW_ICON = (0.624, 0.816, 0.941, 1)    # #9FD0F0
_ALERT_FILL = (0.47, 0.306, 0.063, 0.85)
_ALERT_BORDER = (0.941, 0.753, 0.376, 1)
_ALERT_ICON = (0.969, 0.835, 0.541, 1)


def _service():
    from services.weather.weather import WEATHER
    return WEATHER


def weather_enabled():
    return CONFIG.get_int("weather", "enabled", 0) == 1


def current_snapshot():
    svc = _service()
    configured = bool(CONFIG.get("weather", "api_key", "").strip())
    return fc.snapshot(svc, configured=configured)


def _accent():
    th = Theme()
    return th.get_color(th.ACCENT_PRIMARY)


def _shorten(text, limit=_NOTE_MAX):
    return text if len(text) <= limit else text[: limit - 3].rstrip() + "..."


class WeatherPill(ButtonBehavior, BoxLayout):
    glyph = StringProperty(fc.GLYPH_CLOUD)
    temp = StringProperty("--°")
    note = StringProperty("")
    tone = StringProperty(fc.TONE_STALE)
    fill_color = ColorProperty(_GLASS)
    border_color = ColorProperty(_GLASS_BORDER)
    icon_color = ColorProperty(_TEXT)
    note_color = ColorProperty(_NOTE)
    dashed = BooleanProperty(False)
    pressed_t = NumericProperty(0)

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._tick = None
        self.refresh()

    # Shown only while Home is visible; polling the cached service is cheap.
    def start(self):
        if self._tick is None:
            self._tick = Clock.schedule_interval(lambda _dt: self.refresh(), _REFRESH_SECONDS)
        self.refresh()

    def stop(self):
        if self._tick is not None:
            self._tick.cancel()
            self._tick = None

    def refresh(self):
        try:
            p = fc.pill(current_snapshot(), datetime.now(timezone.utc))
        except Exception as e:
            PIHOME_LOGGER.error(f"WeatherPill: {e}")
            return
        self.glyph, self.temp, self.tone = p["glyph"], p["temp"], p["tone"]
        self.note = _shorten(p["note"])
        self._apply_tone()

    def _apply_tone(self):
        tone = self.tone
        accent = _accent()
        self.fill_color, self.border_color = _GLASS, _GLASS_BORDER
        self.icon_color, self.note_color, self.dashed = _TEXT, _NOTE, False
        if tone in (fc.TONE_CHANGE, fc.TONE_SETUP):
            self.note_color = accent
        elif tone == fc.TONE_NOW:
            self.icon_color = _NOW_ICON
        elif tone == fc.TONE_ALERT:
            self.fill_color, self.border_color = _ALERT_FILL, _ALERT_BORDER
            self.icon_color, self.note_color = _ALERT_ICON, _TEXT
        elif tone == fc.TONE_STALE:
            self.fill_color = (0.08, 0.09, 0.10, 0.45)
            self.border_color = (1, 1, 1, 0.40)
            self.icon_color = self.note_color = _DIM
            self.dashed = True

    def on_config_update(self, config):
        self.refresh()

    def on_state(self, _inst, state):
        Animation.cancel_all(self, "pressed_t")
        Animation(pressed_t=1 if state == "down" else 0, d=0.08).start(self)


# ── Panel ─────────────────────────────────────────────────────────────────


class HourColumn(BoxLayout):
    label = StringProperty("")
    temp = StringProperty("")
    pop = NumericProperty(0)          # 0-100
    muted_color = ColorProperty([1, 1, 1, 0.6])
    text_color = ColorProperty([1, 1, 1, 1])
    bar_color = ColorProperty([0.498, 0.702, 0.835, 1])


class DayRow(BoxLayout):
    name = StringProperty("")
    cond = StringProperty("")
    lo_text = StringProperty("")
    hi_text = StringProperty("")
    lo_frac = NumericProperty(0)      # bar start, 0-1 of the week's range
    hi_frac = NumericProperty(1)
    muted_color = ColorProperty([1, 1, 1, 0.6])
    text_color = ColorProperty([1, 1, 1, 1])
    track_color = ColorProperty([1, 1, 1, 0.1])
    accent_color = ColorProperty(_accent())


class StatTile(BoxLayout):
    key = StringProperty("")
    value = StringProperty("")
    tile_color = ColorProperty([1, 1, 1, 0.06])
    muted_color = ColorProperty([1, 1, 1, 0.6])
    text_color = ColorProperty([1, 1, 1, 1])


class AlertBar(ButtonBehavior, BoxLayout):
    text = StringProperty("")
    count_text = StringProperty("")


class PanelClose(ButtonBehavior, FloatLayout):
    tile_color = ColorProperty([1, 1, 1, 0.08])
    text_color = ColorProperty([1, 1, 1, 1])


class WeatherPanel(FloatLayout):
    """Modal right-hand sheet. Touches anywhere are consumed; outside closes."""

    _th = Theme()
    sheet_color = ColorProperty(_th.get_color(_th.BACKGROUND_PRIMARY))
    border_color = ColorProperty(_th.get_color(_th.BACKGROUND_BORDER))
    tile_color = ColorProperty(_th.get_color(_th.BACKGROUND_SURFACE))
    text_color = ColorProperty(_th.get_color(_th.TEXT_PRIMARY))
    muted_color = ColorProperty(_th.get_color(_th.TEXT_SECONDARY))
    accent_color = ColorProperty(_th.get_color(_th.ACCENT_PRIMARY))

    temp = StringProperty("--°")
    cond_line = StringProperty("")
    range_line = StringProperty("")
    summary = StringProperty("")
    has_alert = BooleanProperty(False)
    alert_text = StringProperty("")
    alert_count = StringProperty("")
    sheet_x = NumericProperty(0)      # slide offset while animating in/out
    status = StringProperty("")       # setup / waiting message instead of data

    def __init__(self, on_close=None, **kwargs):
        super().__init__(**kwargs)
        self._on_close = on_close
        self._alerts = []
        self._alert_i = 0
        self._apply_theme()
        self.refresh()
        self.sheet_x = dp(40)
        self.opacity = 0
        Animation(sheet_x=0, opacity=1, t="out_cubic", d=0.22).start(self)

    def _apply_theme(self):
        th = Theme()
        self.sheet_color = th.get_color(th.BACKGROUND_PRIMARY)
        self.border_color = th.get_color(th.BACKGROUND_BORDER)
        self.tile_color = th.get_color(th.BACKGROUND_SURFACE)
        self.text_color = th.get_color(th.TEXT_PRIMARY)
        self.muted_color = th.get_color(th.TEXT_SECONDARY)
        self.accent_color = th.get_color(th.ACCENT_PRIMARY)

    def on_config_update(self, config):
        self._apply_theme()
        self.refresh()

    def refresh(self):
        now = datetime.now(timezone.utc)
        snap = current_snapshot()
        if not snap["configured"]:
            self.status = "Add a tomorrow.io API key in Settings > Weather to see the forecast here."
        elif not snap["available"]:
            self.status = "Waiting for the first forecast..."
        else:
            self.status = ""
        hi, lo = fc.high_low(snap, now)
        self.temp = fc.deg(snap["temp"]) if snap["available"] else "--°"
        cond = fc.condition(snap["code"])
        feels = (" · feels %s" % fc.deg(snap["feels"])) if snap.get("feels") is not None else ""
        self.cond_line = (cond + feels).strip(" ·")
        self.range_line = ("H %s  L %s" % (fc.deg(hi), fc.deg(lo))) if hi is not None else ""
        self.summary = fc.summary_line(snap, now) if snap["available"] else ""
        self._alerts = fc.active_alerts(snap, now)
        self._alert_i = min(self._alert_i, max(0, len(self._alerts) - 1))
        self._show_alert()
        self._build_lists(snap, now)

    def _show_alert(self):
        self.has_alert = bool(self._alerts)
        if not self._alerts:
            self.alert_text = self.alert_count = ""
            return
        a = self._alerts[self._alert_i]
        until = (" until " + _until(a["end"])) if a.get("end") else ""
        self.alert_text = _shorten(a["title"] + until, 44)
        self.alert_count = ("%d of %d" % (self._alert_i + 1, len(self._alerts))) if len(self._alerts) > 1 else ""

    def next_alert(self):
        if len(self._alerts) > 1:
            self._alert_i = (self._alert_i + 1) % len(self._alerts)
            self._show_alert()

    def _build_lists(self, snap, now):
        ids = self.ids
        muted = list(self.muted_color)
        text = list(self.text_color)

        ids.hours.clear_widgets()
        for h in (fc.hourly(snap, now) if snap["available"] else []):
            ids.hours.add_widget(HourColumn(label=h["label"], temp=h["temp"], pop=h["pop"],
                                            muted_color=muted, text_color=text))

        ids.days.clear_widgets()
        rows = fc.daily(snap, now) if snap["available"] else []
        if rows:
            lo = min(r["lo"] for r in rows)
            span = max(1.0, max(r["hi"] for r in rows) - lo)
            for r in rows:
                ids.days.add_widget(DayRow(
                    name=r["name"], cond=r["cond"], lo_text=fc.deg(r["lo"]), hi_text=fc.deg(r["hi"]),
                    lo_frac=(r["lo"] - lo) / span, hi_frac=(r["hi"] - lo) / span,
                    muted_color=muted, text_color=text,
                    track_color=list(self.tile_color), accent_color=list(self.accent_color)))

        ids.stats.clear_widgets()
        for key, value in (fc.stats(snap) if snap["available"] else []):
            ids.stats.add_widget(StatTile(key=key, value=value, tile_color=list(self.tile_color),
                                          muted_color=muted, text_color=text))

    def close(self):
        anim = Animation(sheet_x=dp(40), opacity=0, t="in_cubic", d=0.16)
        anim.bind(on_complete=lambda *_: self._on_close and self._on_close())
        anim.start(self)

    # Modal: everything is consumed; a tap outside the sheet closes it.
    def on_touch_down(self, touch):
        if not self.ids.sheet.collide_point(*touch.pos):
            touch.ud["ph_control_touch"] = True
            self.close()
            return True
        super().on_touch_down(touch)
        return True

    def on_touch_move(self, touch):
        super().on_touch_move(touch)
        return True

    def on_touch_up(self, touch):
        super().on_touch_up(touch)
        return True


def _until(dt):
    local = dt.astimezone()
    today = datetime.now().astimezone().date()
    h = local.hour % 12 or 12
    clock = ("%d %s" % (h, "AM" if local.hour < 12 else "PM")) if local.minute == 0 else \
        ("%d:%02d %s" % (h, local.minute, "AM" if local.hour < 12 else "PM"))
    if local.date() == today:
        return clock
    return "%s %s" % (clock, local.strftime("%a"))
