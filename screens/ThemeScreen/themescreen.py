"""Themes: every theme at once, as a tiny PiHome in its own colours.

Tap a tile (or turn the knob and press) to use it; the app recolours live and
the toast offers Undo for a few seconds. Dark / Light sits in the header. The
theme files and their colours come from the Kivy-free ``themeview``.
"""

from kivy.clock import Clock
from kivy.graphics import Color, Ellipse, RoundedRectangle
from kivy.lang import Builder
from kivy.metrics import dp, sp
from kivy.properties import BooleanProperty, ColorProperty, StringProperty
from kivy.uix.label import Label
from kivy.uix.widget import Widget

from components.Sheet.sheetkit import KitTap, glyph, hue, with_alpha
from interface.pihomescreen import PiHomeScreen
from screens.ThemeScreen import themeview as v
from theme.theme import Theme
from util.configuration import CONFIG
from util.const import THEME_FILE
from util.helpers import get_app, toast
from util.phlog import PIHOME_LOGGER

Builder.load_file("./screens/ThemeScreen/themescreen.kv")

_th = Theme()
CLEAR = [0, 0, 0, 0]
PREVIEW_H = dp(96)


class ThemeTile(KitTap, Widget):
    """A theme as a tiny PiHome: header with a tile and the alert dots, a card
    with a title, a switch, a line of text and the accent button; its name
    below. A ring in the text colour + tick = in use; an accent ring = the knob."""

    active = BooleanProperty(False)
    focused = BooleanProperty(False)

    def __init__(self, theme, ui, **kw):
        super().__init__(size_hint_y=None, height=PREVIEW_H + dp(32), **kw)
        self.theme, self.ui = theme, ui
        k = theme["colors"]
        with self.canvas:
            self._ring_c = Color(*CLEAR)
            self._ring = RoundedRectangle(radius=[dp(17)])
            self._gap_c = Color(*ui["bg"])
            self._gap = RoundedRectangle(radius=[dp(15)])
            Color(*k["line"])
            self._edge = RoundedRectangle(radius=[dp(14)])
            Color(*k["bg"])
            self._bg = RoundedRectangle(radius=[dp(13)])
            # header row
            Color(*k["accent"])
            self._h_tile = RoundedRectangle(radius=[dp(3)])
            Color(*k["text"])
            self._h_title = RoundedRectangle(radius=[dp(3)])
            # the card
            Color(*k["surface"])
            self._card = RoundedRectangle(radius=[dp(8)])
            Color(*k["text"])
            self._c_title = RoundedRectangle(radius=[dp(3)])
            Color(*k["muted"])
            self._c_line = RoundedRectangle(radius=[dp(2)])
            Color(*k["switch"])
            self._sw = RoundedRectangle(radius=[dp(6)])
            Color(1, 1, 1, 1)
            self._sw_knob = Ellipse()
            Color(*k["accent"])
            self._btn = RoundedRectangle(radius=[dp(6)])
            Color(*with_alpha(k["text"], 0.14))
            self._btn2 = RoundedRectangle(radius=[dp(6)])
            self._dots = []
            for key in ("good", "warn", "danger"):
                Color(*k[key])
                self._dots.append(Ellipse())
            # in use: tick badge
            self._tick_c = Color(*CLEAR)
            self._tick_bg = Ellipse()
        self._tick = Label(text=glyph("check"), font_name="MaterialIcons", font_size=sp(16),
                           color=CLEAR, size_hint=(None, None), size=(dp(24), dp(24)))
        self._name = Label(text=theme["label"], font_name="NunitoExtraBold", font_size=sp(14),
                           color=ui["muted"], halign="left", valign="middle",
                           size_hint=(None, None), shorten=True, shorten_from="right")
        self.add_widget(self._tick)
        self.add_widget(self._name)
        self.bind(pos=self._layout, size=self._layout, active=self._mark, focused=self._mark,
                  pressed=self._mark)
        self._layout()
        self._mark()

    def _mark(self, *_):
        ui = self.ui
        if self.active:
            ring = ui["text"]
        elif self.focused:
            ring = ui["accent"]
        else:
            ring = CLEAR
        self._ring_c.rgba = ring
        self._tick_c.rgba = ui["text"] if self.active else CLEAR
        self._tick.color = ui["bg"] if self.active else CLEAR
        self._name.color = ui["text"] if (self.active or self.focused) else ui["muted"]
        self.opacity = 0.75 if self.pressed else 1

    def _layout(self, *_):
        x, w = self.x, self.width
        top = self.y + self.height
        py = top - PREVIEW_H                          # preview bottom
        self._ring.pos, self._ring.size = (x - dp(3), py - dp(3)), (w + dp(6), PREVIEW_H + dp(6))
        self._gap.pos, self._gap.size = (x - dp(1), py - dp(1)), (w + dp(2), PREVIEW_H + dp(2))
        self._edge.pos, self._edge.size = (x, py), (w, PREVIEW_H)
        self._bg.pos, self._bg.size = (x + dp(1), py + dp(1)), (w - dp(2), PREVIEW_H - dp(2))
        pad = dp(9)
        hy = top - pad - dp(10)                       # header row
        self._h_tile.pos, self._h_tile.size = (x + pad, hy), (dp(10), dp(10))
        self._h_title.pos, self._h_title.size = (x + pad + dp(15), hy + dp(2.5)), (dp(36), dp(5))
        cx, cy = x + pad, py + pad
        cw, ch = w - 2 * pad, hy - dp(7) - cy
        for i, dot in enumerate(self._dots):           # bottom right of the card
            dot.pos = (cx + cw - dp(8) - dp(7) - (2 - i) * dp(11), cy + dp(10.5))
            dot.size = (dp(7), dp(7))
        self._card.pos, self._card.size = (cx, cy), (cw, ch)
        ctop = cy + ch
        self._c_title.pos, self._c_title.size = (cx + dp(8), ctop - dp(15)), (dp(50), dp(6))
        self._sw.pos, self._sw.size = (cx + cw - dp(8) - dp(22), ctop - dp(18)), (dp(22), dp(12))
        self._sw_knob.pos, self._sw_knob.size = (cx + cw - dp(8) - dp(10), ctop - dp(16)), (dp(8), dp(8))
        self._c_line.pos, self._c_line.size = (cx + dp(8), ctop - dp(26)), (dp(70), dp(4))
        self._btn.pos, self._btn.size = (cx + dp(8), cy + dp(8)), (dp(38), dp(12))
        self._btn2.pos, self._btn2.size = (cx + dp(51), cy + dp(8)), (dp(26), dp(12))
        tx, ty = x + w - dp(24) - dp(6), top - dp(24) - dp(6)
        self._tick_bg.pos, self._tick_bg.size = (tx, ty), (dp(24), dp(24))
        self._tick.pos = (tx, ty)
        self._name.size = (w - dp(8), dp(24))
        self._name.text_size = self._name.size
        self._name.pos = (x + dp(4), py - dp(28))


class ModeOption(KitTap, Label):
    pass


class ThemeScreenScreen(PiHomeScreen):
    """Every theme at once; tap one to use it."""

    bg_color = ColorProperty(_th.get_color(_th.BACKGROUND_PRIMARY))
    header_color = ColorProperty(_th.get_color(_th.BACKGROUND_SECONDARY))
    text_color = ColorProperty(_th.get_color(_th.TEXT_PRIMARY))
    muted_color = ColorProperty(_th.get_color(_th.TEXT_SECONDARY))
    accent_color = ColorProperty(_th.get_color(_th.ACCENT_PRIMARY))
    status_color = ColorProperty(_th.get_color(_th.TEXT_SECONDARY))

    tile_color = ColorProperty([1, 1, 1, 0.1])
    hue_color = ColorProperty([1, 1, 1, 1])
    header_glyph = StringProperty(glyph("palette"))
    active_label = StringProperty("")

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._themes = []
        self._tiles = []
        self._focus = -1

    # ── Lifecycle ──

    def on_enter(self, *args):
        super().on_enter(*args)
        super().on_config_update(CONFIG)
        self._render()

    def on_config_update(self, config):
        super().on_config_update(config)
        if self.is_open:
            self._render()

    @staticmethod
    def _dark():
        return CONFIG.get_int("theme", "dark_mode", 0) == 1

    @staticmethod
    def _active():
        return CONFIG.get("theme", "active_theme", v.DEFAULT) or v.DEFAULT

    def _ui(self):
        return {"bg": list(self.bg_color), "text": list(self.text_color),
                "muted": list(self.muted_color), "accent": list(self.accent_color)}

    # ── Drawing ──

    def _render(self):
        self.tile_color = with_alpha(hue("system"), 0.17)
        self.hue_color = hue("system", {"dark": self._dark()}, fg=True)
        self._mode_switch()
        grid = self.ids.theme_grid
        grid.clear_widgets()
        self._themes = v.load_themes(self._dark())
        ui = self._ui()
        active = self._active()
        self._tiles = []
        for theme in self._themes:
            tile = ThemeTile(theme, ui)
            tile.active = theme["name"] == active
            tile.tap_callback = lambda n=theme["name"]: self.use(n)
            grid.add_widget(tile)
            self._tiles.append(tile)
        self.active_label = v.display_name(active)
        self._focus = -1

    def _mode_switch(self):
        box = self.ids.mode_box
        box.clear_widgets()
        dark = self._dark()
        h = dp(40)
        box.padding = dp(3)
        box.spacing = dp(3)
        box.size_hint_y = None
        box.height = h
        box.pos_hint = {"center_y": 0.5}
        box.canvas.before.clear()
        with box.canvas.before:
            Color(*with_alpha(self.text_color, 0.08))
            bg = RoundedRectangle(radius=[h / 2.0])
        box.bind(pos=lambda w, p: setattr(bg, "pos", p), size=lambda w, s: setattr(bg, "size", s))
        bg.pos, bg.size = box.pos, box.size
        width = dp(6)
        for label, icon, value in (("Dark", "dark_mode", True), ("Light", "light_mode", False)):
            sel = value == dark
            opt = ModeOption(text="[font=MaterialIcons]%s[/font]  %s" % (glyph(icon), label),
                             markup=True, font_name="NunitoExtraBold", font_size=sp(14),
                             size_hint_x=None, halign="center", valign="middle",
                             color=self.bg_color if sel else self.muted_color)
            opt.texture_update()
            opt.width = opt.texture_size[0] + dp(30)
            opt.bind(size=lambda w, s: setattr(w, "text_size", s))
            with opt.canvas.before:
                Color(*(self.text_color if sel else CLEAR))
                r = RoundedRectangle(radius=[(h - dp(6)) / 2.0])
            opt.bind(pos=lambda w, p, r=r: setattr(r, "pos", p),
                     size=lambda w, s, r=r: setattr(r, "size", s))
            opt.tap_callback = lambda value=value: self.set_dark(value)
            box.add_widget(opt)
            width += opt.width + dp(3)
        box.width = width

    # ── Using a theme ──

    def use(self, name):
        previous = self._active()
        if name == previous:
            return
        try:
            v.apply_theme(name, THEME_FILE)
            CONFIG.set("theme", "active_theme", name)
        except Exception as exc:
            PIHOME_LOGGER.error("Themes: could not use '%s': %s" % (name, exc))
            toast("Could not use that theme", "error", 3)
            return
        get_app().reload_configuration()           # recolours everything, this screen too
        toast("%s is on" % v.display_name(name), "success", 6, icon="palette",
              action="Undo", event={"type": "theme_apply", "name": previous})

    def set_dark(self, dark):
        if dark == self._dark():
            return
        CONFIG.set("theme", "dark_mode", "1" if dark else "0")
        get_app().reload_configuration()

    # ── Knob: turn moves the accent ring, press uses that theme ──

    def _set_focus(self, index):
        if not self._tiles:
            return
        self._focus = index
        for i, tile in enumerate(self._tiles):
            tile.focused = i == index
        self.ids.theme_scroll.scroll_to(self._tiles[index], padding=dp(16), animate=True)

    def on_rotary_turn(self, direction, button_pressed):
        if not self._tiles:
            return True
        start = self._focus if self._focus >= 0 else max(0, v.find(self._themes, self._active()))
        self._set_focus(v.step(self._themes, start, direction))
        return True

    def on_rotary_pressed(self):
        if 0 <= self._focus < len(self._themes):
            self.use(self._themes[self._focus]["name"])
        return True

    def on_rotary_long_pressed(self):
        self.go_back()
        return True
