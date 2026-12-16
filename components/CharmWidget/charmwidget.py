"""The quick panel: a glass card from the right edge (hold the knob, or swipe in
from the edge) with brightness, Screen off, Web control, Restart and Reboot.

It sits above every screen on the app root, so it draws with RoundedRectangle,
Rectangle and Labels only (the Pi's GL driver blacks out Lines there)."""

from kivy.uix.widget import Widget
from kivy.uix.image import Image
from kivy.uix.label import Label
from kivy.properties import NumericProperty, BooleanProperty
from kivy.graphics import Color, Rectangle, RoundedRectangle
from kivy.animation import Animation
from kivy.clock import Clock
from kivy.core.window import Window
from kivy.metrics import dp, sp

from components.Msgbox.msgbox import MSGBOX_FACTORY, MSGBOX_BUTTONS, MSGBOX_TYPES
from services.qr.qr import QR
from system.brightness import get_brightness, set_brightness
from screens.DevTools.sysinfo import get_local_ip
from theme.theme import Theme
from util.const import SERVER_PORT
from util.phlog import PIHOME_LOGGER

PANEL_W = 300
MARGIN = 12
PAD = 18
MIN_BRIGHTNESS = 5


def _icon(name):
    try:
        from components.Sheet.sheetkit import glyph
        return glyph(name)
    except Exception:
        return ""


def _alpha(rgba, a):
    return [rgba[0], rgba[1], rgba[2], a]


def quick_colors():
    th = Theme()
    get = th.get_color
    bg = get(th.BACKGROUND_PRIMARY)
    accent = get(th.ACCENT_PRIMARY)
    lum = 0.2126 * accent[0] + 0.7152 * accent[1] + 0.0722 * accent[2]
    sheet = get(th.BACKGROUND_SECONDARY)
    surface = get(th.BACKGROUND_SURFACE)
    dark = (0.2126 * bg[0] + 0.7152 * bg[1] + 0.0722 * bg[2]) < 0.5
    return {
        "panel": [sheet[0], sheet[1], sheet[2], 0.98],
        "line": _alpha(get(th.BACKGROUND_BORDER), 1),
        "surface": _alpha(surface, 1),
        "text": get(th.TEXT_PRIMARY),
        "muted": get(th.TEXT_SECONDARY),
        "accent": accent,
        "on_accent": [0.12, 0.10, 0.09, 1] if lum > 0.5 else [1, 1, 1, 1],
        "track": _alpha(get(th.TEXT_PRIMARY), 0.08 if dark else 0.10),
        "dev": [0.62, 0.82, 0.94, 1] if dark else [0.22, 0.46, 0.66, 1],
        "warn": get(th.ALERT_WARNING),
        "danger": get(th.ALERT_DANGER),
    }


def brightness_from_x(x, left, width):
    """Brightness (5-100) for a touch at x on a track from left, width wide."""
    if width <= 0:
        return MIN_BRIGHTNESS
    pct = (x - left) / float(width) * 100.0
    return int(round(max(MIN_BRIGHTNESS, min(100, pct))))


class _Text(Label):
    def __init__(self, text, color, size, extra=True, **kw):
        super().__init__(text=text, color=color, font_size=sp(size),
                         font_name="NunitoExtraBold" if extra else "Nunito", bold=not extra,
                         size_hint=(None, None), **kw)
        self.bind(texture_size=self._fit)
        self.texture_update()
        self._fit()

    def _fit(self, *_):
        self.size = self.texture_size


class _Tile(Widget):
    """A tile: glyph square, a name and a line under it."""

    def __init__(self, icon, tone, title, sub, colors, callback, **kw):
        super().__init__(size_hint=(None, None), **kw)
        self.callback = callback
        with self.canvas:
            self._bg_color = Color(*colors["surface"])
            self._bg = RoundedRectangle(radius=[dp(18)])
            self._press_color = Color(0, 0, 0, 0)
            self._press = RoundedRectangle(radius=[dp(18)])
            Color(*_alpha(tone, 0.18))
            self._glyph_bg = RoundedRectangle(radius=[dp(11)])
        self._glyph = Label(text=_icon(icon), font_name="MaterialIcons", font_size=sp(19),
                            color=tone, size_hint=(None, None), size=(dp(36), dp(36)))
        self._title = _Text(title, colors["text"], 15)
        self._sub = _Text(sub, colors["muted"], 12, extra=False)
        for w in (self._glyph, self._title, self._sub):
            self.add_widget(w)
        self.bind(pos=self._layout, size=self._layout)

    def _layout(self, *_):
        x, y = self.pos
        self._bg.pos = self._press.pos = self.pos
        self._bg.size = self._press.size = self.size
        gp = (x + dp(14), self.top - dp(14) - dp(36))
        self._glyph_bg.pos = self._glyph.pos = gp
        self._glyph_bg.size = (dp(36), dp(36))
        self._sub.pos = (x + dp(14), y + dp(12))
        self._title.pos = (x + dp(14), self._sub.top)

    def on_touch_down(self, touch):
        if self.collide_point(*touch.pos):
            touch.grab(self)
            self._press_color.rgba = (1, 1, 1, 0.06)
            return True
        return False

    def on_touch_up(self, touch):
        if touch.grab_current is not self:
            return False
        touch.ungrab(self)
        self._press_color.rgba = (0, 0, 0, 0)
        if self.collide_point(*touch.pos) and self.callback:
            self.callback()
        return True


class _Brightness(Widget):
    """A wide pill: clay fill up to the level, a sun at the left."""

    def __init__(self, colors, on_change, **kw):
        super().__init__(size_hint=(None, None), **kw)
        self.on_change = on_change
        self.level = 50
        with self.canvas:
            Color(*colors["track"])
            self._track = RoundedRectangle(radius=[dp(26)])
            Color(*colors["accent"])
            self._fill = RoundedRectangle(radius=[dp(26)])
            Color(*_alpha(colors["on_accent"], 0.55))
            self._thumb = RoundedRectangle(radius=[dp(3)])
        self._sun = Label(text=_icon("brightness_high"), font_name="MaterialIcons", font_size=sp(22),
                          color=colors["on_accent"], size_hint=(None, None), size=(dp(52), dp(52)))
        self.add_widget(self._sun)
        self.bind(pos=self._draw, size=self._draw)

    def set_level(self, level):
        self.level = level
        self._draw()

    def _draw(self, *_):
        h = self.height
        self._track.pos, self._track.size = self.pos, self.size
        fill = max(h, self.width * self.level / 100.0)
        self._fill.pos, self._fill.size = self.pos, (fill, h)
        self._thumb.size = (dp(6), h - dp(20))
        self._thumb.pos = (self.x + fill - dp(16), self.y + dp(10))
        self._sun.pos = (self.x + dp(2), self.y + (h - self._sun.height) / 2.0)

    def _set_from(self, touch):
        level = brightness_from_x(touch.x, self.x, self.width)
        self.set_level(level)
        if self.on_change:
            self.on_change(level)

    def on_touch_down(self, touch):
        if self.collide_point(*touch.pos):
            touch.grab(self)
            self._set_from(touch)
            return True
        return False

    def on_touch_move(self, touch):
        if touch.grab_current is self:
            self._set_from(touch)
            return True
        return False

    def on_touch_up(self, touch):
        if touch.grab_current is self:
            touch.ungrab(self)
            return True
        return False


class _Panel(Widget):
    """The card itself; children placed by hand (it never resizes)."""

    def __init__(self, charm, colors, **kw):
        super().__init__(size_hint=(None, None), **kw)
        c = colors
        with self.canvas.before:
            Color(0, 0, 0, 0.30)
            self._shadow = RoundedRectangle(radius=[dp(26)])
            Color(*c["line"])
            self._edge = RoundedRectangle(radius=[dp(24)])
            Color(*c["panel"])
            self._bg = RoundedRectangle(radius=[dp(24)])
            Color(*c["surface"])
            self._card = RoundedRectangle(radius=[dp(18)])
        self.title = _Text("Quick", c["text"], 20)
        self.where = _Text("", c["muted"], 13, extra=False)
        self.kick = _Text("BRIGHTNESS", c["muted"], 11)
        self.pct = _Text("50%", c["text"], 13)
        self.hint = _Text("Turn the knob to change it, press to close", c["muted"], 12, extra=False)
        self.slider = _Brightness(c, charm._set_level)
        inner = PANEL_W - 2 * PAD
        tile_w = (inner - 10) / 2.0
        self.tiles = [
            _Tile("dark_mode", c["dev"], "Screen off", "Tap to wake", c, charm._action_screen_off),
            _Tile("qr_code", c["dev"], "Web control", "Scan with a phone", c, charm._action_show_qr),
            _Tile("restart_alt", c["warn"], "Restart", "PiHome only", c, charm._action_restart_pihome),
            _Tile("power_settings_new", c["danger"], "Reboot", "The whole Pi", c, charm._action_reboot),
        ]
        for t in self.tiles:
            t.size = (dp(tile_w), dp(104))
        self.slider.size = (dp(inner - 28), dp(52))
        for w in [self.title, self.where, self.kick, self.pct, self.hint, self.slider] + self.tiles:
            self.add_widget(w)
        self.bind(pos=self._layout, size=self._layout)

    def _layout(self, *_):
        x, y, w, h = self.x, self.y, self.width, self.height
        self._shadow.pos, self._shadow.size = (x - dp(2), y - dp(6)), (w + dp(4), h + dp(4))
        self._edge.pos, self._edge.size = self.pos, self.size
        self._bg.pos, self._bg.size = (x + dp(1), y + dp(1)), (w - dp(2), h - dp(2))
        left = x + dp(PAD)
        top = self.top - dp(PAD)
        self.title.pos = (left, top - self.title.height)
        self.where.pos = (self.right - dp(PAD) - self.where.width, self.title.y + dp(3))
        top = self.title.y - dp(14)
        card_h = dp(14 + 16 + 10 + 52 + 10 + 16 + 14)
        self._card.pos, self._card.size = (left, top - card_h), (w - 2 * dp(PAD), card_h)
        ix = left + dp(14)
        self.kick.pos = (ix, top - dp(14) - self.kick.height)
        self.pct.pos = (self._card.pos[0] + self._card.size[0] - dp(14) - self.pct.width,
                        top - dp(14) - self.pct.height + dp(1))
        self.slider.pos = (ix, self.kick.y - dp(10) - self.slider.height)
        self.hint.pos = (ix, self.slider.y - dp(10) - self.hint.height)
        top = top - card_h - dp(14)
        for i, t in enumerate(self.tiles):
            col, row = i % 2, i // 2
            t.pos = (left + col * (t.width + dp(10)), top - (row + 1) * t.height - row * dp(10))


class CharmWidget(Widget):
    """The quick panel. Public: open(), close(), toggle(), is_open,
    adjust_brightness(delta) (the knob), _qr_overlay / _dismiss_qr_overlay()
    (whatever full-screen layer it is showing: the QR card or Screen off)."""

    _scrim_alpha = NumericProperty(0.0)
    _slide = NumericProperty(0.0)       # 0 = hidden past the right edge, 1 = open
    is_open = BooleanProperty(False)

    EDGE_ZONE = dp(5)          # right-edge touch zone for swipe-to-open
    SWIPE_THRESHOLD = dp(40)

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.size_hint = (None, None)
        self.size = Window.size
        self.pos = (0, 0)
        self._visible = False
        self._edge_swipe_touch = None
        self._overlay = None
        self._overlay_kind = None
        self._before_off = None
        self._brightness = get_brightness()
        with self.canvas.before:
            self._scrim_color = Color(0, 0, 0, 0)
            self._scrim = Rectangle(pos=(0, 0), size=Window.size)
        self.panel = None
        self._colors = None
        self._build()
        self.bind(_scrim_alpha=lambda *_: setattr(self._scrim_color, "a", self._scrim_alpha))
        self.bind(_slide=self._place)
        Window.bind(size=self._on_window_resize)

    # ── building ──

    def _build(self):
        colors = quick_colors()
        if self.panel is not None and colors == self._colors:
            return
        self._colors = colors
        if self.panel is not None:
            self.remove_widget(self.panel)
        self.panel = _Panel(self, colors)
        self.add_widget(self.panel)
        self._size_panel()

    def _size_panel(self):
        w, h = Window.size
        self.panel.size = (dp(PANEL_W), h - 2 * dp(MARGIN))
        self._place()

    def _place(self, *_):
        w = Window.size[0]
        open_x = w - dp(MARGIN) - self.panel.width
        hidden_x = w + dp(8)
        self.panel.pos = (hidden_x + (open_x - hidden_x) * self._slide, dp(MARGIN))

    def _on_window_resize(self, _win, size):
        self.size = size
        self._scrim.size = size
        self._size_panel()

    def update_theme(self):
        self._build()
        self._show_level()

    # ── brightness ──

    def _show_level(self):
        level = int(round(self._brightness))
        self.panel.pct.text = "{}%".format(level)
        self.panel.slider.set_level(level)
        self.panel._layout()

    def _set_level(self, level):
        self._brightness = level
        set_brightness(int(level))
        self._show_level()

    def adjust_brightness(self, delta):
        """Called from a knob turn while the panel is open."""
        self._set_level(max(MIN_BRIGHTNESS, min(100, self._brightness + delta)))

    # ── open / close ──

    def toggle(self):
        self.close() if self.is_open else self.open()

    def open(self):
        if self.is_open:
            return
        self._build()
        self.size = Window.size
        self._scrim.size = Window.size
        self._size_panel()
        self.is_open = True
        self._visible = True
        self._brightness = get_brightness()
        self.panel.where.text = "PiHome  -  {}".format(get_local_ip())
        self._show_level()
        if self.parent is not None:
            # Stay on top of anything added to the root since.
            parent = self.parent
            parent.remove_widget(self)
            parent.add_widget(self)
        Animation.cancel_all(self)
        Animation(_slide=1.0, _scrim_alpha=0.38, t="out_cubic", d=0.25).start(self)

    def close(self):
        if not self.is_open:
            return
        self.is_open = False
        Animation.cancel_all(self)
        anim = Animation(_slide=0.0, _scrim_alpha=0.0, t="in_cubic", d=0.2)
        anim.bind(on_complete=lambda *_: setattr(self, "_visible", False))
        anim.start(self)

    # ── touches ──

    def on_touch_down(self, touch):
        if not self._visible:
            if touch.x >= Window.size[0] - self.EDGE_ZONE:
                self._edge_swipe_touch = touch.uid
                touch.ud["charm_edge_ox"] = touch.x
                return True
            return False
        if self.panel.collide_point(*touch.pos):
            for child in self.panel.children:
                if child.on_touch_down(touch):
                    return True
            return True
        self.close()
        return True

    def on_touch_move(self, touch):
        if self._edge_swipe_touch == touch.uid:
            ox = touch.ud.get("charm_edge_ox", touch.x)
            if ox - touch.x >= self.SWIPE_THRESHOLD:
                self._edge_swipe_touch = None
                self.open()
            return True
        if self._visible:
            return super().on_touch_move(touch) or True
        return False

    def on_touch_up(self, touch):
        if self._edge_swipe_touch == touch.uid:
            self._edge_swipe_touch = None
            return True
        if self._visible:
            super().on_touch_up(touch)
            return True
        return False

    # ── full-screen layers (QR, Screen off) ──

    @property
    def _qr_overlay(self):
        return self._overlay

    def _add_overlay(self, overlay, kind):
        self._dismiss_qr_overlay()
        self._overlay, self._overlay_kind = overlay, kind
        parent = self.parent
        if parent is not None:
            parent.add_widget(overlay)

    def _dismiss_qr_overlay(self):
        overlay, kind = self._overlay, self._overlay_kind
        if overlay is None:
            return
        self._overlay = self._overlay_kind = None
        if overlay.parent:
            overlay.parent.remove_widget(overlay)
        if kind == "off" and self._before_off is not None:
            self._brightness = self._before_off
            set_brightness(int(self._before_off))
            self._before_off = None

    # ── actions ──

    def _action_screen_off(self):
        self.close()

        def go(dt):
            self._before_off = max(MIN_BRIGHTNESS, int(self._brightness))
            layer = _Layer()
            with layer.canvas:
                Color(0, 0, 0, 1)
                Rectangle(pos=(0, 0), size=Window.size)
            layer.on_tap = self._dismiss_qr_overlay
            self._add_overlay(layer, "off")
            set_brightness(0)
        Clock.schedule_once(go, 0.25)

    def _action_show_qr(self):
        self.close()
        Clock.schedule_once(lambda dt: self._show_qr_overlay(), 0.25)

    def _show_qr_overlay(self):
        if self._overlay is not None:
            return
        url = "http://{}:{}".format(get_local_ip(), SERVER_PORT)
        try:
            qr_path = QR().from_url(url, filename="charm_qr.png")
        except Exception as e:
            PIHOME_LOGGER.error("CharmWidget: QR generation failed: {}".format(e))
            return
        c = self._colors
        W, H = Window.size
        cw, ch = dp(320), dp(372)
        cx, cy = (W - cw) / 2.0, (H - ch) / 2.0
        layer = _Layer()
        with layer.canvas:
            Color(0, 0, 0, 0.55)
            Rectangle(pos=(0, 0), size=(W, H))
            Color(*c["line"])
            RoundedRectangle(pos=(cx, cy), size=(cw, ch), radius=[dp(24)])
            Color(*_alpha(c["panel"], 1))
            RoundedRectangle(pos=(cx + dp(1), cy + dp(1)), size=(cw - dp(2), ch - dp(2)), radius=[dp(23)])
            Color(1, 1, 1, 1)
            RoundedRectangle(pos=(cx + (cw - dp(212)) / 2.0, cy + dp(74)), size=(dp(212), dp(212)),
                             radius=[dp(16)])
        title = _Text("Control from a phone", c["text"], 20)
        sub = _Text("Scan with the phone's camera", c["muted"], 13, extra=False)
        link = _Text(url, c["accent"], 14)
        hint = _Text("Tap anywhere to close", c["muted"], 12, extra=False)
        title.pos = (cx + (cw - title.width) / 2.0, cy + ch - dp(22) - title.height)
        sub.pos = (cx + (cw - sub.width) / 2.0, title.y - sub.height)
        link.pos = (cx + (cw - link.width) / 2.0, cy + dp(42))
        hint.pos = (cx + (cw - hint.width) / 2.0, cy + dp(18))
        img = Image(source=qr_path, size_hint=(None, None), size=(dp(196), dp(196)),
                    pos=(cx + (cw - dp(196)) / 2.0, cy + dp(82)), allow_stretch=True, keep_ratio=True)
        for w in (img, title, sub, link, hint):
            layer.add_widget(w)
        layer.on_tap = self._dismiss_qr_overlay
        self._add_overlay(layer, "qr")

    def _action_restart_pihome(self):
        self.close()

        def do_restart():
            from interface.pihomescreenmanager import PIHOME_SCREEN_MANAGER
            PIHOME_LOGGER.info("CharmWidget: Restarting PiHome")
            PIHOME_SCREEN_MANAGER.goto("_shutdown")

        MSGBOX_FACTORY.show("Restart PiHome?", "The app closes and opens again. It takes about a minute.",
                            0, MSGBOX_TYPES["WARNING"], MSGBOX_BUTTONS["YES_NO"],
                            on_yes=do_restart, yes_label="Restart", no_label="Cancel")

    def _action_reboot(self):
        self.close()

        def do_reboot():
            import subprocess
            PIHOME_LOGGER.info("CharmWidget: Rebooting system")
            try:
                subprocess.Popen(["sudo", "reboot"], stdout=subprocess.DEVNULL,
                                 stderr=subprocess.DEVNULL)
            except Exception as e:
                PIHOME_LOGGER.error("CharmWidget: Reboot failed: {}".format(e))

        MSGBOX_FACTORY.show("Reboot the Pi?", "The whole Pi restarts and PiHome comes back on its own. "
                            "It takes a couple of minutes.",
                            0, MSGBOX_TYPES["ERROR"], MSGBOX_BUTTONS["YES_NO"],
                            on_yes=do_reboot, yes_label="Reboot", no_label="Cancel")


class _Layer(Widget):
    """A full-window layer that eats every touch and closes on a tap."""

    def __init__(self, **kw):
        super().__init__(size_hint=(None, None), size=Window.size, pos=(0, 0), **kw)
        self.on_tap = None

    def on_touch_down(self, touch):
        return True

    def on_touch_move(self, touch):
        return True

    def on_touch_up(self, touch):
        if self.on_tap:
            Clock.schedule_once(lambda dt: self.on_tap(), 0)
        return True


CHARM = CharmWidget()
