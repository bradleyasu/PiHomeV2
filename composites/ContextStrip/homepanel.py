"""Home panel: one larger widget card on the wallpaper, under the weather pill.

A widget declared with ``"size": "panel"`` and the ``panel`` template (see
``util.homewidgets.panel_content``) shows here instead of in the strip, one per
layout mode. The :class:`~composites.ContextStrip.contextstrip.ContextStrip`
drives it like a chip (visibility, redraws, taps, edit mode), so Home only
places it. In edit mode, a layout with no panel shows a dashed "Add panel" box.
"""

from kivy.lang import Builder
from kivy.metrics import dp
from kivy.graphics import Color, Ellipse, Line, Rectangle, RoundedRectangle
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


class PanelMap(Widget):
    """A small map above the title (payload ``map``, see
    ``util.homewidgets.parse_map``): route lines, stops, your place and vehicles,
    fitted to the box keeping their shape."""

    map = ObjectProperty(None, allownone=True)
    color = ColorProperty([1, 1, 1, 1])          # lines and vehicles without a colour
    accent = ColorProperty([1, 1, 1, 1])         # your place

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._textures = {}
        self.bind(pos=self._redraw, size=self._redraw, map=self._redraw,
                  color=self._redraw, accent=self._redraw)

    def _tex(self, text):
        tex = self._textures.get(text)
        if tex is None:
            from kivy.core.text import Label as CoreLabel
            from kivy.metrics import sp
            lbl = CoreLabel(text=text, font_name="NunitoExtraBold", font_size=sp(10.5))
            lbl.refresh()
            if len(self._textures) > 20:
                self._textures.clear()
            tex = self._textures[text] = lbl.texture
        return tex

    def _redraw(self, *_):
        from util.homewidgets import fit_map
        self.canvas.clear()
        m = self.map
        if not m or self.width < dp(40) or self.height < dp(40):
            return
        f = fit_map(m, self.width, self.height, dp(18))

        def at(x, y):
            px, py = f(x, y)
            return self.x + px, self.y + py
        x0, _y0 = at(0, 0)
        unit = abs(at(1, 0)[0] - x0)          # map units to pixels, for "dot" marks
        with self.canvas:
            Color(1, 1, 1, 0.05)
            RoundedRectangle(pos=self.pos, size=self.size, radius=[dp(12)])
            for pts, rgba in m["lines"]:
                flat = [c for p in pts for c in at(*p)]
                Color(*(rgba or self.color))
                Line(points=flat, width=dp(2.2), joint="round", cap="round")
            for x, y, kind, rgba, label, dim in sorted(m["marks"], key=lambda mk: ("dot", "stop", "place", "vehicle").index(mk[2])):
                cx, cy = at(x, y)
                col = list(rgba or self.color)
                if kind == "dot":
                    # A filled dot, about a cell across (dim: a faint pinprick, or a faded stone).
                    if rgba is None:
                        r = max(dp(1.2), unit * 0.12)
                        Color(1, 1, 1, 0.3)
                    else:
                        r = max(dp(2), unit * 0.42)
                        Color(col[0], col[1], col[2], 0.35 if dim else 1)
                    Ellipse(pos=(cx - r, cy - r), size=(2 * r, 2 * r))
                    if label:
                        Color(1, 1, 1, 0.9)
                        Ellipse(pos=(cx - r * 0.35, cy - r * 0.35), size=(r * 0.7, r * 0.7))
                    continue
                if kind == "stop":
                    Color(0.12, 0.12, 0.13, 1)
                    Ellipse(pos=(cx - dp(3.5), cy - dp(3.5)), size=(dp(7), dp(7)))
                    Color(1, 1, 1, 0.55)
                    Line(circle=(cx, cy, dp(3)), width=dp(1.1))
                elif kind == "place":
                    Color(*self.accent)
                    Line(circle=(cx, cy, dp(8)), width=dp(1.5))
                    Ellipse(pos=(cx - dp(4), cy - dp(4)), size=(dp(8), dp(8)))
                else:                                            # vehicle
                    a = 0.5 if dim else 1
                    r = dp(5.5) if dim else dp(7.5)
                    Color(1, 1, 1, a)
                    Ellipse(pos=(cx - r, cy - r), size=(2 * r, 2 * r))
                    Color(col[0], col[1], col[2], a)
                    Line(circle=(cx, cy, r), width=dp(2))
                if label:
                    tex = self._tex(label)
                    if kind == "vehicle":
                        tw, th = tex.width + dp(10), dp(18)
                        lx = min(max(self.x + dp(2), cx - tw / 2.0), self.right - tw - dp(2))
                        ly = cy - dp(11) - th if cy - dp(11) - th > self.y + dp(2) else cy + dp(11)
                        Color(*col)
                        RoundedRectangle(pos=(lx, ly), size=(tw, th), radius=[dp(5)])
                        Color(*_text_on(col))
                        Rectangle(texture=tex, pos=(lx + dp(5), ly + (th - tex.height) / 2.0), size=tex.size)
                    else:                                        # beside the place, clear of the line
                        right = cx + dp(13) + tex.width <= self.right - dp(4)
                        lx = cx + dp(13) if right else cx - dp(13) - tex.width
                        ly = cy - tex.height / 2.0
                        Color(*self.accent)
                        Rectangle(texture=tex, pos=(lx, ly), size=tex.size)


class PanelRow(BoxLayout):
    lead_text = StringProperty("")
    lead_color = ColorProperty([1, 1, 1, 0.2])
    lead_fg = ColorProperty([1, 1, 1, 1])
    label = StringProperty("")
    value = StringProperty("")
    sub = StringProperty("")
    text_color = ColorProperty([1, 1, 1, 1])


class PanelAction(ButtonBehavior, BoxLayout):
    """A button along the panel's bottom: an icon, and a label when it has one.
    Does nothing in edit mode, where a tap anywhere on the card edits it."""

    glyph = StringProperty("")
    text = StringProperty("")
    primary = BooleanProperty(False)
    fill_color = ColorProperty([1, 1, 1, 0.10])
    label_color = ColorProperty([1, 1, 1, 1])

    def __init__(self, panel, action_id, **kwargs):
        super().__init__(**kwargs)
        self.panel = panel
        self.action_id = action_id

    def on_touch_down(self, touch):
        if self.panel.editing:
            return False
        return super().on_touch_down(touch)

    def on_release(self):
        cb = self.panel.on_action
        if cb:
            cb(self.action_id)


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
    has_actions = BooleanProperty(False)                 # buttons along the bottom
    map = ObjectProperty(None, allownone=True)           # a small map above the title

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
        self.on_action = None     # (action_id) -> None, a button along the bottom
        self._actions_sig = None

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

    def set_actions(self, actions, key_color):
        """Buttons along the bottom (``panel_content()["actions"]``). Labelled ones
        share the width; icon-only ones are round. Rebuilt only when they change."""
        sig = (tuple((a["id"], a["glyph"], a["label"], a["primary"]) for a in actions),
               tuple(key_color))
        if sig == self._actions_sig:
            return
        self._actions_sig = sig
        box = self.ids.actions
        box.clear_widgets()
        for a in actions:
            btn = PanelAction(self, a["id"], glyph=a["glyph"], text=a["label"], primary=a["primary"])
            if a["primary"]:
                btn.fill_color = list(key_color[:3]) + [1]
                btn.label_color = _text_on(key_color)
            if not a["label"]:
                btn.size_hint_x = None
                btn.bind(height=lambda w, h: setattr(w, "width", h))
                btn.width = dp(40)
            box.add_widget(btn)
        self.has_actions = bool(actions)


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
    panel.set_actions(content.get("actions") or [], key_color)
    progress = content.get("progress")
    panel.progress = progress if progress is not None else -1
    panel.map = content.get("map")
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
