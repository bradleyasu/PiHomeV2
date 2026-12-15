"""Home panel: one larger widget card on the wallpaper, under the weather pill.

A widget declared with ``"size": "panel"`` and the ``panel`` template (see
``util.homewidgets.panel_content``) shows here instead of in the strip, one per
layout mode. The :class:`~composites.ContextStrip.contextstrip.ContextStrip`
drives it like a chip (visibility, redraws, taps, edit mode), so Home only
places it. In edit mode, a layout with no panel shows a dashed "Add panel" box.
"""

from kivy.lang import Builder
from kivy.metrics import dp
from kivy.graphics import Color, Ellipse, Line
from kivy.properties import (BooleanProperty, ColorProperty, ListProperty, NumericProperty,
                             ObjectProperty, StringProperty)
from kivy.uix.behaviors import ButtonBehavior
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.widget import Widget

Builder.load_file("./composites/ContextStrip/homepanel.kv")

PANEL_WIDTH = dp(296)
_REMOVE_HIT = dp(40)


def _text_on(rgba):
    r, g, b = rgba[:3]
    return [0.1, 0.1, 0.1, 1] if (0.2126 * r + 0.7152 * g + 0.0722 * b) > 0.6 else [1, 1, 1, 1]


class PanelTrack(Widget):
    """Stops leading to yours (the last dot) and the vehicle between them."""

    track = ObjectProperty(None, allownone=True)
    color = ColorProperty([1, 1, 1, 1])          # the route / tone colour
    accent = ColorProperty([1, 1, 1, 1])         # your stop

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.bind(pos=self._redraw, size=self._redraw, track=self._redraw,
                  color=self._redraw, accent=self._redraw)

    def _redraw(self, *_):
        self.canvas.clear()
        t = self.track
        if not t or self.width < dp(40):
            return
        n = t["stops"]
        x0, x1 = self.x + dp(8), self.right - dp(9)
        cy = self.center_y
        step = (x1 - x0) / float(n - 1)
        bus_x = x0 + step * t["at"]
        with self.canvas:
            Color(1, 1, 1, 0.18)
            Line(points=[x0, cy, x1, cy], width=dp(1.5))
            Color(*self.color)
            Line(points=[x0, cy, bus_x, cy], width=dp(1.8))
            for i in range(n - 1):
                x = x0 + step * i
                Color(0.12, 0.12, 0.13, 1)
                Ellipse(pos=(x - dp(4), cy - dp(4)), size=(dp(8), dp(8)))
                Color(*(self.color if x <= bus_x else (1, 1, 1, 0.45)))
                Line(circle=(x, cy, dp(3.5)), width=dp(1.1))
            Color(*self.accent)                              # your stop
            Line(circle=(x1, cy, dp(7.5)), width=dp(1.4))
            Ellipse(pos=(x1 - dp(4), cy - dp(4)), size=(dp(8), dp(8)))
            Color(0.12, 0.12, 0.13, 1)                       # the vehicle
            Ellipse(pos=(bus_x - dp(9), cy - dp(9)), size=(dp(18), dp(18)))
            Color(*self.color)
            Line(circle=(bus_x, cy, dp(8)), width=dp(1.6))
            Ellipse(pos=(bus_x - dp(4.5), cy - dp(4.5)), size=(dp(9), dp(9)))


class PanelRow(BoxLayout):
    lead_text = StringProperty("")
    lead_color = ColorProperty([1, 1, 1, 0.2])
    lead_fg = ColorProperty([1, 1, 1, 1])
    label = StringProperty("")
    value = StringProperty("")
    sub = StringProperty("")
    text_color = ColorProperty([1, 1, 1, 1])


class HomePanel(ButtonBehavior, BoxLayout):
    """The card. Filled by :func:`apply_panel`; touches go to the strip's callbacks."""

    widget_id = StringProperty("")
    shown = BooleanProperty(False)          # a panel is placed (or edit mode shows the Add box)
    empty_slot = BooleanProperty(False)     # edit mode, nothing placed: dashed "Add panel"
    editing = BooleanProperty(False)
    selected = BooleanProperty(False)

    key_text = StringProperty("")
    key_color = ColorProperty([1, 1, 1, 1])
    badge_text = StringProperty("")
    badge_color = ColorProperty([1, 1, 1, 1])
    hero = StringProperty("")
    hero_unit = StringProperty("")
    lead_text = StringProperty("")
    lead_color = ColorProperty([1, 1, 1, 0.2])
    lead_fg = ColorProperty([1, 1, 1, 1])
    title = StringProperty("")
    subtitle = StringProperty("")
    track = ObjectProperty(None, allownone=True)
    track_left = StringProperty("")
    track_right = StringProperty("")
    has_rows = BooleanProperty(False)
    art_texture = ObjectProperty(None, allownone=True)   # a cover, left of the title
    progress = NumericProperty(-1)                       # 0..1, or -1 for no bar

    fill_color = ColorProperty([0.08, 0.09, 0.10, 0.78])
    border_color = ColorProperty([1, 1, 1, 0.14])
    text_color = ColorProperty([1, 1, 1, 1])
    accent_color = ColorProperty([1, 1, 1, 1])

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        # Set by the ContextStrip that drives this panel
        self.on_tap = None        # () -> None, outside edit mode
        self.on_edit_tap = None   # () -> None, edit mode: replace, or add when empty
        self.on_remove = None     # () -> None, edit mode remove badge

    def remove_hit(self, x, y):
        return (self.editing and not self.empty_slot and x >= self.right - _REMOVE_HIT
                and y >= self.top - _REMOVE_HIT)

    def on_touch_down(self, touch):
        if not self.shown or self.opacity < 0.05 or not self.collide_point(*touch.pos):
            return False
        if self.remove_hit(*touch.pos):
            if self.on_remove:
                self.on_remove()
            return True
        touch.ud["ph_control_touch"] = True       # not a screen swipe / long-press
        return super().on_touch_down(touch)

    def pulse(self):
        """The tap acted (e.g. the provider toggled something): flash the border."""
        from kivy.clock import Clock
        self.selected = True
        Clock.schedule_once(lambda _dt: setattr(self, "selected", False), 0.35)

    def on_release(self):
        cb = self.on_edit_tap if self.editing else self.on_tap
        if cb:
            cb()

    def set_rows(self, rows, tones_text):
        box = self.ids.rows
        box.clear_widgets()
        for r in rows:
            lead = r.get("lead")
            row = PanelRow(label=r["label"], value=r["value"], sub=r.get("sub", ""),
                           text_color=tones_text)
            if lead:
                bg = list(lead[1]) if lead[1] else [1, 1, 1, 0.2]
                row.lead_text, row.lead_color, row.lead_fg = lead[0], bg, _text_on(bg)
            box.add_widget(row)
        self.has_rows = bool(rows)


def apply_panel(panel, content, tones):
    """Fill a :class:`HomePanel` from ``panel_content()``'s result."""
    key_color = tones.get(content["tone"], tones["accent"])
    panel.key_text = content["key"]
    panel.key_color = key_color
    badge = content.get("badge")
    panel.badge_text = badge[0] if badge else ""
    panel.badge_color = tones.get(badge[1], tones["good"]) if badge else key_color
    panel.hero, panel.hero_unit = content["hero"], content["hero_unit"]
    lead = content.get("lead")
    if lead:
        bg = list(lead[1]) if lead[1] else list(key_color[:3]) + [1]
        panel.lead_text, panel.lead_color, panel.lead_fg = lead[0], bg, _text_on(bg)
    else:
        panel.lead_text = ""
    # The hero's unit leads the subtitle ("min - 7 min walk"), as in the design.
    sub = " - ".join(x for x in (content["hero_unit"], content["subtitle"]) if x)
    panel.title, panel.subtitle = content["title"], sub
    track = content.get("track")
    panel.track = track
    panel.track_left = track["left"] if track else ""
    panel.track_right = track["right"] if track else ""
    panel.set_rows(content.get("rows") or [], panel.text_color)
    progress = content.get("progress")
    panel.progress = progress if progress is not None else -1
    art = content.get("art") or ""
    if art != getattr(panel, "_art_path", ""):
        panel._art_path = art
        panel.art_texture = _load_art(art)


def _load_art(path):
    """A cover file as a texture (None when missing or unreadable). Covers are
    small (a provider downloads ~300 px), well under the Pi's texture limit."""
    if not path:
        return None
    try:
        from kivy.core.image import Image as CoreImage
        return CoreImage(path).texture
    except Exception as e:
        from util.phlog import PIHOME_LOGGER
        PIHOME_LOGGER.warning(f"HomePanel: cover not loaded: {e}")
        return None
