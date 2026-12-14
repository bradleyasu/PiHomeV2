"""The app menu and the Back switcher, drawn over everything at the app root.

* The menu: a dark sheet with your recent apps (with a live status line from
  their Home widget) and every app in one grid, grouped by category. Opened by
  the Apps button on Home or a knob press there.
* The switcher: holding the Back button on any other screen opens a small card
  with Home, your recent apps and All apps.

Both take the knob while open (turn to move, press to open). What is listed,
in what order and with which icon is decided in the Kivy-free ``appmodel.py``.

This sits at the app root, which has no stencil buffer on the Pi: no
ScrollView here, and no translucent Line wider than 1 (see toast.kv).
"""

import os

from kivy.animation import Animation
from kivy.clock import Clock
from kivy.lang import Builder
from kivy.metrics import dp
from kivy.properties import (BooleanProperty, ColorProperty, ListProperty, NumericProperty,
                             ObjectProperty, StringProperty)
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.floatlayout import FloatLayout
from kivy.uix.gridlayout import GridLayout
from kivy.uix.label import Label
from kivy.uix.widget import Widget

from components.Toast.toastmodel import ascii_text, icon_glyph
from composites.AppMenu import appmodel as am
from interface.pihomescreenmanager import PIHOME_SCREEN_MANAGER
from theme.theme import Theme
from util.phlog import PIHOME_LOGGER

Builder.load_file("./composites/AppMenu/appmenu.kv")

_TONES = {
    "good": (0.659, 0.878, 0.706, 1),
    "warn": (0.941, 0.851, 0.541, 1),
    "danger": (1.0, 0.58, 0.55, 1),
    "accent": (0.941, 0.647, 0.498, 1),
}
_MUTED = (0.663, 0.631, 0.596, 1)


def _accent():
    th = Theme()
    return th.get_color(th.ACCENT_PRIMARY)


_TEXTURES = {}


def _brand_texture(path):
    """A brand icon's texture, loaded once; None if it can't be read."""
    if path in _TEXTURES:
        return _TEXTURES[path]
    tex = None
    try:
        if os.path.isfile(path):
            from kivy.core.image import Image as CoreImage
            tex = CoreImage(path).texture   # no mipmaps: GL ES 2 has none for non-power-of-two sizes
    except Exception as e:
        PIHOME_LOGGER.warn(f"AppMenu: cannot load icon {path}: {e}")
    _TEXTURES[path] = tex
    return tex


def _icon_for(entry):
    """``(glyph, texture)``: exactly one is set."""
    kind, value = am.resolve_icon(entry, icon_glyph, lambda p: _brand_texture(p) is not None)
    if kind == am.ICON_BRAND:
        return "", _brand_texture(value)
    return value, None


class _Tap:
    """Mixin: ``tap_callback`` on a tap inside the widget (grab-based)."""

    pressed = BooleanProperty(False)
    tap_callback = ObjectProperty(None, allownone=True)

    def on_touch_down(self, touch):
        if self.disabled or not self.collide_point(*touch.pos) or self.tap_callback is None:
            return super().on_touch_down(touch)
        self.pressed = True
        touch.grab(self)
        return True

    def on_touch_move(self, touch):
        return touch.grab_current is self or super().on_touch_move(touch)

    def on_touch_up(self, touch):
        if touch.grab_current is not self:
            return super().on_touch_up(touch)
        touch.ungrab(self)
        was, self.pressed = self.pressed, False
        if was and self.collide_point(*touch.pos) and self.tap_callback is not None:
            cb = self.tap_callback
            Clock.schedule_once(lambda dt: cb(), 0)
        return True


class _AppVisual:
    label = StringProperty("")
    glyph = StringProperty("")
    texture = ObjectProperty(None, allownone=True)
    hue = ColorProperty([1, 1, 1, 1])
    focused = BooleanProperty(False)
    accent_color = ColorProperty([1, 0.6, 0.4, 1])

    def set_entry(self, entry):
        self.label = ascii_text(entry.label)
        self.glyph, self.texture = _icon_for(entry)
        self.hue = am.hex_rgba(entry.hue)


class AppTile(_Tap, _AppVisual, Widget):
    locked = BooleanProperty(False)


class AppRecentCard(_Tap, _AppVisual, Widget):
    status = StringProperty("")
    status_color = ColorProperty(_MUTED)


class AppSwitcherRow(_Tap, _AppVisual, Widget):
    status = StringProperty("")
    chevron = BooleanProperty(False)
    filled = BooleanProperty(False)
    plain_icon = BooleanProperty(False)     # Home / All apps: a bare glyph, no tile


class AppMenuPill(_Tap, Widget):
    text = StringProperty("")
    glyph = StringProperty("")
    fill_color = ColorProperty([1, 0.6, 0.4, 1])
    text_color = ColorProperty([0.118, 0.102, 0.09, 1])
    focused = BooleanProperty(False)


class AppMenuHeading(Label):
    pass


class AppSwitcherCard(BoxLayout):
    pass


class AppMenu(FloatLayout):
    """The menu and the switcher. ``mode`` is "" (closed), "menu" or "switcher"."""

    mode = StringProperty("")
    shade = NumericProperty(0.0)       # 0..1: background fade
    accent_color = ColorProperty(_accent())
    rows = ListProperty([])

    def __init__(self, screens, **kwargs):
        super().__init__(**kwargs)
        self.screens = screens
        self.size_hint = (1, 1)          # follows the app layout, whatever the window does
        self.opacity = 0
        self._entries = {}
        self._menu_entries = []
        self._focus = -1
        self._focusables = []
        self._build_entries()
        self._build()
        self.bind(size=self._relayout, pos=self._relayout)

    # ── Data ────────────────────────────────────────────────────────────────

    def _build_entries(self):
        found = am.load_entries()
        entries = {}
        for app_id, screen in self.screens.items():
            entry = found.get(app_id) or am.AppEntry(app_id, getattr(screen, "label", app_id),
                                                     icon=getattr(screen, "icon", "") or "")
            entry.hidden = bool(getattr(screen, "is_hidden", entry.hidden))
            entry.requires_pin = bool(getattr(screen, "requires_pin", entry.requires_pin))
            entries[app_id] = entry
        self._entries = entries
        self._menu_entries = am.menu_entries(list(entries.values()))

    def _status(self, entry):
        """``(text, rgba)`` for an app's status line, from its Home widget."""
        try:
            from util.homewidgets import HOME_WIDGETS, chip_content
            widgets = [(e.id, e.screen_dir, e.size, e.priority) for e in HOME_WIDGETS.list()]
            wid = am.status_widget(widgets, entry.screen_dir)
            if wid is None:
                return "", _MUTED
            status, payload = HOME_WIDGETS.read(wid)
            w = HOME_WIDGETS.get(wid)
            line = am.status_line(chip_content(w.template, status, payload or {}, w.label))
        except Exception as e:
            PIHOME_LOGGER.warn(f"AppMenu: status for {entry.id} failed: {e}")
            return "", _MUTED
        if line is None:
            return "", _MUTED
        text, tone = line
        return text, _TONES.get(tone, _MUTED)

    def _recents(self, limit):
        current = PIHOME_SCREEN_MANAGER.current
        return am.recent_entries(getattr(PIHOME_SCREEN_MANAGER, "recents", []), self._entries,
                                 current=current, limit=limit)

    # ── Layout ──────────────────────────────────────────────────────────────

    def _build(self):
        self.clear_widgets()

        sheet = BoxLayout(orientation="vertical", size_hint=(None, None),
                          padding=(dp(16), dp(72), dp(16), dp(34)), spacing=dp(8))
        self._recent_heading = AppMenuHeading(text="RECENT")
        self._recent_row = GridLayout(cols=4, spacing=dp(10), size_hint_y=None, height=dp(60))
        self._all_heading = AppMenuHeading(text="ALL APPS", height=dp(26), padding=(dp(4), 0, 0, 0))
        cols = am.grid_columns(len(self._menu_entries))
        self._grid = GridLayout(cols=cols, size_hint_y=None, row_force_default=True,
                                row_default_height=dp(72), spacing=(0, dp(8)))
        self._grid.bind(minimum_height=self._grid.setter("height"))
        self._tiles = []
        for entry in self._menu_entries:
            tile = AppTile(size_hint_y=None, height=dp(72))
            tile.set_entry(entry)
            tile.locked = entry.requires_pin
            tile.tap_callback = lambda e=entry: self.open_app(e.id)
            self._grid.add_widget(tile)
            self._tiles.append(tile)
        for w in (self._recent_heading, self._recent_row, self._all_heading, self._grid, Widget()):
            sheet.add_widget(w)
        self._sheet = sheet
        self.add_widget(sheet)

        self._home_pill = AppMenuPill(text="Home", glyph=icon_glyph("home"), size_hint=(None, None))
        self._home_pill.size = (dp(104), dp(44))
        self._home_pill.tap_callback = lambda: self.open_app(am.HOME_ID)
        self.add_widget(self._home_pill)

        self._hint = Label(text="Knob: turn to move - press to open", font_name="NunitoSemiBold",
                           font_size=dp(12), color=_MUTED, size_hint=(None, None), height=dp(20))
        self.add_widget(self._hint)

        self._switcher = AppSwitcherCard(size_hint=(None, None), width=dp(300))
        self._switcher.opacity = 0
        self._relayout()

    def _relayout(self, *_):
        x, y = self.pos
        W, H = self.size
        self._sheet.pos = (x, y)
        self._sheet.size = (W, H)
        self._home_pill.pos = (x + W - dp(16) - self._home_pill.width, y + H - dp(14) - dp(44))
        self._hint.pos = (x, y + dp(8))
        self._hint.width = W
        self._switcher.pos = (x + dp(10), y + H - dp(58) - self._switcher.height)

    def _fill_recents(self):
        self._recent_row.clear_widgets()
        self._cards = []
        recents = self._recents(4)
        show = bool(recents)
        self._recent_heading.opacity = 1 if show else 0
        self._recent_heading.height = dp(16) if show else 0
        self._recent_row.height = dp(60) if show else 0
        for entry in recents:
            card = AppRecentCard(size_hint_y=None, height=dp(60))
            card.set_entry(entry)
            card.status, card.status_color = self._status(entry)
            card.tap_callback = lambda e=entry: self.open_app(e.id)
            self._recent_row.add_widget(card)
            self._cards.append(card)

    def _fill_switcher(self):
        box = self._switcher
        box.clear_widgets()
        rows = []
        home = AppSwitcherRow(label="Home", glyph=icon_glyph("home"), filled=True, plain_icon=True,
                              size_hint_y=None, height=dp(48))
        home.hue = self.accent_color
        home.tap_callback = lambda: self.open_app(am.HOME_ID)
        box.add_widget(home)
        rows.append(home)
        recents = self._recents(4)
        if recents:
            box.add_widget(AppMenuHeading(text="RECENT", height=dp(26), padding=(dp(12), 0, 0, 0)))
        for entry in recents:
            row = AppSwitcherRow(size_hint_y=None, height=dp(46))
            row.set_entry(entry)
            row.status = self._status(entry)[0]
            row.tap_callback = lambda e=entry: self.open_app(e.id)
            box.add_widget(row)
            rows.append(row)
        apps = AppSwitcherRow(label="All apps", glyph=icon_glyph("apps"), chevron=True, plain_icon=True,
                              size_hint_y=None, height=dp(50))
        apps.hue = _MUTED
        apps.tap_callback = self.show_menu
        box.add_widget(apps)
        rows.append(apps)
        box.height = sum(c.height for c in box.children) + dp(16)
        self._relayout()
        self._rows = rows

    # ── Open / close ────────────────────────────────────────────────────────

    @property
    def is_active(self):
        return bool(self.mode)

    def show(self, by_knob=False):
        self.show_menu(by_knob=by_knob)

    def show_menu(self, by_knob=False):
        self.accent_color = _accent()
        if self._switcher.parent is not None:
            self.remove_widget(self._switcher)
        self._sheet.opacity = self._home_pill.opacity = self._hint.opacity = 1
        self._fill_recents()
        self._focusables = list(self._cards) + list(self._tiles)
        self._open("menu", 0 if by_knob else -1)

    def show_switcher(self):
        self.accent_color = _accent()
        self._sheet.opacity = self._home_pill.opacity = self._hint.opacity = 0
        self._fill_switcher()
        if self._switcher.parent is None:
            self.add_widget(self._switcher)
        self._switcher.opacity = 1
        self._focusables = list(self._rows)
        self._open("switcher", -1)

    def _open(self, mode, focus):
        self.mode = mode
        for w in self._focusables:
            w.accent_color = self.accent_color
        self._set_focus(focus)
        Animation.cancel_all(self)
        Animation(opacity=1, d=0.14, t="out_quad").start(self)
        self._notify_button()

    def dismiss(self, *_):
        if not self.mode:
            return
        self.mode = ""
        Animation.cancel_all(self)
        Animation(opacity=0, d=0.12, t="in_quad").start(self)
        self._notify_button()

    hide = dismiss

    def _notify_button(self):
        try:
            from util.helpers import get_app
            app = get_app()
            app.app_menu_open = self.mode == "menu"
            app.menu_button.menu_mode = self.mode
        except Exception:
            pass

    def open_app(self, app_id):
        if not self.mode:
            return
        self.dismiss()
        if app_id == PIHOME_SCREEN_MANAGER.current:
            return
        Clock.schedule_once(lambda dt: PIHOME_SCREEN_MANAGER.goto(app_id), 0.1)

    # ── Knob ────────────────────────────────────────────────────────────────

    def _set_focus(self, index):
        self._focus = index
        for i, w in enumerate(self._focusables):
            w.focused = (i == index)

    def knob_turn(self, direction):
        n = len(self._focusables)
        if not n:
            return
        if self._focus < 0:
            self._set_focus(0 if direction > 0 else n - 1)
        else:
            self._set_focus((self._focus + direction) % n)

    def knob_press(self):
        if 0 <= self._focus < len(self._focusables):
            cb = self._focusables[self._focus].tap_callback
            if cb is not None:
                cb()
        else:
            self.dismiss()

    # ── Touch: everything is ours while open; a tap outside closes ──────────

    def on_touch_down(self, touch):
        if not self.mode:
            return False
        if super().on_touch_down(touch):
            return True
        if self.mode == "switcher" and not self._switcher.collide_point(*touch.pos):
            touch.ud["appmenu_outside"] = True
        return True

    def on_touch_move(self, touch):
        if not self.mode:
            return False
        super().on_touch_move(touch)
        return True

    def on_touch_up(self, touch):
        if not self.mode:
            return False
        super().on_touch_up(touch)
        if touch.ud.get("appmenu_outside"):
            self.dismiss()
        return True
