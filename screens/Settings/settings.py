"""Settings: a hub of sections, a page per section, and a sheet to edit a value.

Every screen's manifest ``settings`` array still drives its section (see
``settingsmodel.py`` for the optional manifest hints). Values are written to
``base.ini`` as soon as they change; leaving the screen applies them app-wide
with ``reload_configuration()``.
"""

import glob
import json
import os

from kivy.clock import Clock
from kivy.config import ConfigParser
from kivy.lang import Builder
from kivy.metrics import dp, sp
from kivy.properties import (
    BooleanProperty, ColorProperty, ListProperty, NumericProperty,
    ObjectProperty, StringProperty,
)
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.floatlayout import FloatLayout
from kivy.uix.gridlayout import GridLayout
from kivy.uix.label import Label
from kivy.uix.modalview import ModalView
from kivy.uix.widget import Widget
from kivy.utils import escape_markup, get_color_from_hex

from components.Keyboard.keyboard import PiTextInput
from components.Switch.switch import PiHomeSwitch
from components.Toast.toastmodel import ascii_text, icon_glyph
from interface.pihomescreen import PiHomeScreen
from screens.Settings import settingsmodel as sm
from theme.theme import Theme
from util.configuration import CONFIG
from util.const import CONF_FILE
from util.phlog import PIHOME_LOGGER

Builder.load_file("./screens/Settings/settings.kv")

_TILE_COLS = 4


def _field_bg(widget, colors):
    """A rounded field: faint fill and a 1px accent ring (never wider: see settings.kv)."""
    from kivy.graphics import Color, Line, RoundedRectangle
    with widget.canvas.before:
        Color(*(list(colors["text"][:3]) + [0.07]))
        fill = RoundedRectangle(radius=[dp(20)])
        Color(*colors["accent"])
        ring = Line(width=1)

    def place(*_):
        fill.pos, fill.size = widget.pos, widget.size
        ring.rounded_rectangle = [widget.x, widget.y, widget.width, widget.height, dp(20)]
    widget.bind(pos=place, size=place)
    place()


class _Tappable:
    """Mixin: calls ``tap_callback`` on a tap. Children (a switch, a segment)
    get the touch first. Grabs the touch, because a ScrollView replays a short
    tap to its children and sends the touch-up only to widgets that grabbed it;
    a drag is taken by the ScrollView and never reaches here."""

    pressed = BooleanProperty(False)
    tap_callback = ObjectProperty(None, allownone=True)

    def on_touch_down(self, touch):
        if self.disabled or not self.collide_point(*touch.pos):
            return super().on_touch_down(touch)
        # A switch toggles itself but doesn't consume the touch; it marks it.
        if super().on_touch_down(touch) or touch.ud.get("ph_control_touch"):
            return True
        if self.tap_callback is None:
            return False
        self.pressed = True
        touch.grab(self)
        return True

    def on_touch_move(self, touch):
        if touch.grab_current is self:
            return True
        return super().on_touch_move(touch)

    def on_touch_up(self, touch):
        if touch.grab_current is self:
            touch.ungrab(self)
            was = self.pressed
            self.pressed = False
            if was and self.collide_point(*touch.pos) and self.tap_callback is not None:
                cb = self.tap_callback
                Clock.schedule_once(lambda dt: cb(), 0)
            return True
        return super().on_touch_up(touch)


class SettingsTile(_Tappable, Widget):
    label = StringProperty("")
    glyph = StringProperty("")
    status = StringProperty("")
    status_color = ColorProperty([0.6, 0.6, 0.6, 1])
    text_color = ColorProperty([1, 1, 1, 1])
    tile_color = ColorProperty([1, 1, 1, 0.05])
    accent_color = ColorProperty([1, 0.6, 0.4, 1])
    focused = BooleanProperty(False)


class SettingsHeading(Label):
    pass


class SettingsCard(BoxLayout):
    card_color = ColorProperty([1, 1, 1, 0.05])


class SettingsRow(_Tappable, BoxLayout):
    title = StringProperty("")
    markup = BooleanProperty(False)
    sub = StringProperty("")
    divider = BooleanProperty(False)
    right_width = NumericProperty(dp(120))
    text_color = ColorProperty([1, 1, 1, 1])
    muted_color = ColorProperty([0.6, 0.6, 0.6, 1])
    line_color = ColorProperty([1, 1, 1, 0.07])
    accent_color = ColorProperty([1, 0.6, 0.4, 1])


class SettingsValue(BoxLayout):
    text = StringProperty("")
    color = ColorProperty([0.6, 0.6, 0.6, 1])
    chev_color = ColorProperty([0.5, 0.5, 0.5, 1])
    chevron = BooleanProperty(True)


class SettingsSegment(_Tappable, Label):
    selected = BooleanProperty(False)
    accent_color = ColorProperty([1, 0.6, 0.4, 1])
    sel_text_color = ColorProperty([0.12, 0.1, 0.09, 1])
    off_color = ColorProperty([0.6, 0.6, 0.6, 1])


class SettingsSegmented(BoxLayout):
    track_color = ColorProperty([1, 1, 1, 0.07])

    def __init__(self, options, value, colors, on_pick, **kwargs):
        super().__init__(**kwargs)
        self._on_pick = on_pick
        self._cells = []
        for opt in options:
            cell = SettingsSegment(text=ascii_text(opt), selected=(opt == value),
                                   accent_color=colors["accent"], off_color=colors["muted"],
                                   sel_text_color=colors["on_accent"])
            cell.tap_callback = lambda o=opt: self.pick(o)
            self._cells.append((opt, cell))
            self.add_widget(cell)
        self.track_color = list(colors["text"][:3]) + [0.07]

    def pick(self, opt):
        for o, cell in self._cells:
            cell.selected = (o == opt)
        self._on_pick(opt)


class SettingsSwatches(BoxLayout):
    """A titled block of picture tiles, one per option, inside a card."""
    title = StringProperty("")
    sub = StringProperty("")
    divider = BooleanProperty(False)
    text_color = ColorProperty([1, 1, 1, 1])
    muted_color = ColorProperty([0.6, 0.6, 0.6, 1])
    line_color = ColorProperty([1, 1, 1, 0.07])


class SettingsSwatch(_Tappable, Widget):
    label = StringProperty("")
    selected = BooleanProperty(False)
    tint = ColorProperty([0.3, 0.3, 0.3, 1])
    texture = ObjectProperty(None, allownone=True)
    tex_coords = ListProperty([0, 0, 1, 0, 1, 1, 0, 1])
    accent_color = ColorProperty([1, 0.6, 0.4, 1])
    text_color = ColorProperty([1, 1, 1, 1])
    muted_color = ColorProperty([0.6, 0.6, 0.6, 1])

    def on_texture(self, *_):
        self._cover()

    def on_size(self, *_):
        self._cover()

    def _cover(self):
        """Crop the picture to fill the tile (like CSS background-size: cover)."""
        tex = self.texture
        w, h = self.width, max(1.0, self.height - dp(24))
        if tex is None or not tex.width or not tex.height or not w:
            return
        tr, br = tex.width / float(tex.height), w / float(h)
        if tr > br:      # picture wider than the tile: trim the sides
            f = br / tr
            u0, u1, v0, v1 = (1 - f) / 2, (1 + f) / 2, 0, 1
        else:            # taller: trim top and bottom
            f = tr / br
            u0, u1, v0, v1 = 0, 1, (1 - f) / 2, (1 + f) / 2
        # Texture rows may be stored top-down; Kivy's tex_coords handle the flip.
        base = tex.tex_coords
        flip = base[1] > base[5]
        if flip:
            v0, v1 = 1 - v1, 1 - v0
            self.tex_coords = [u0, v1, u1, v1, u1, v0, u0, v0]
        else:
            self.tex_coords = [u0, v0, u1, v0, u1, v1, u0, v1]


class SettingsIconButton(_Tappable, Widget):
    glyph = StringProperty("")
    font = StringProperty("MaterialIcons")
    font_size = NumericProperty(sp(22))
    radius = NumericProperty(-1)            # -1: fully round
    fill_color = ColorProperty([1, 1, 1, 0.08])
    text_color = ColorProperty([1, 1, 1, 1])


class SettingsButton(_Tappable, Label):
    fill_color = ColorProperty([1, 1, 1, 0.08])
    label_color = ColorProperty([1, 1, 1, 1])


# ─────────────────────────────────────────────────────────────────────────────
# Edit sheet
# ─────────────────────────────────────────────────────────────────────────────

class SettingsSheet(FloatLayout):
    """Edits one value. Mounted inside the Settings screen (never the app root)."""

    kicker = StringProperty("")
    heading = StringProperty("")
    help = StringProperty("")
    keypad = StringProperty("")             # "", "number", "ip"
    compact = BooleanProperty(False)        # typing: Save/Cancel sit beside the field
    pad_width = NumericProperty(dp(290))
    card_size = ListProperty([dp(768), dp(200)])
    card_pos = ListProperty([dp(16), dp(264)])
    card_color = ColorProperty([0.16, 0.15, 0.14, 1])
    text_color = ColorProperty([1, 1, 1, 1])
    muted_color = ColorProperty([0.6, 0.6, 0.6, 1])
    accent_color = ColorProperty([1, 0.6, 0.4, 1])
    value = StringProperty("")

    def __init__(self, section, setting, raw, colors, on_save, on_close, **kwargs):
        super().__init__(**kwargs)
        self.setting = setting
        self._on_save = on_save
        self._on_close = on_close
        self.kicker = ascii_text(section.label).upper()
        self.heading = ascii_text(setting.title)
        self.help = ascii_text(setting.desc)
        self.keypad = setting.keypad
        self.card_color = colors["sheet"]
        self.text_color = colors["text"]
        self.muted_color = colors["muted"]
        self.accent_color = colors["accent"]
        self.value = raw or ""
        self._input = None
        self._display = None
        self.bind(size=self._place)
        self._place()

        btn_fill = list(colors["text"][:3]) + [0.08]
        self.ids.cancel_btn.fill_color = btn_fill
        self.ids.cancel_btn.label_color = colors["text"]
        self.ids.cancel_btn.tap_callback = self.cancel
        self.ids.save_btn.fill_color = colors["accent"]
        self.ids.save_btn.label_color = colors["on_accent"]
        self.ids.save_btn.tap_callback = self.save

        self._build_field(colors)

    def _build_field(self, colors):
        box = self.ids.field_box
        if self.keypad:
            self._display = Label(text=self.value, font_name="NunitoExtraBold", font_size=sp(24),
                                  color=colors["text"], halign="left", valign="middle",
                                  padding=[dp(16), 0])
            self._display.bind(size=lambda w, s: setattr(w, "text_size", s))
            box.add_widget(self._display)
            self.bind(value=self._show_value)
            self._show_value()
            self._build_keypad(colors)
        else:
            ti = PiTextInput(text=self.value, multiline=False, font_size=sp(17),
                             padding=[dp(14), dp(16)], write_tab=False)
            ti.background_normal = ""
            ti.background_active = ""
            ti.background_color = [0, 0, 0, 0]
            ti.foreground_color = colors["text"]
            ti.cursor_color = colors["accent"]
            ti.bind(on_text_validate=lambda *_: self.save())
            ti.kb_label = self.heading
            ti.kb_action = "Save"
            box.add_widget(ti)
            self._input = ti
            self._inline_buttons()
            Clock.schedule_once(lambda dt: setattr(ti, "focus", True), 0.15)

    def _inline_buttons(self):
        """Typing: Save/Cancel move beside the field so the card stays short."""
        self.compact = True
        for btn in (self.ids.cancel_btn, self.ids.save_btn):
            btn.parent.remove_widget(btn)
            btn.size_hint = (1, 1)
            self.ids.inline_btns.add_widget(btn)
        # The spacer and the emptied button row would still take a gap each,
        # pushing the heading up against the card's top edge.
        for w in (self.ids.bottom_spacer, self.ids.bottom_row):
            if w.parent is not None:
                w.parent.remove_widget(w)
        self._place()

    def _place(self, *_):
        w, h = self.size
        if self.keypad:
            self.card_size = [w - dp(32), h - dp(56)]
            self.card_pos = [dp(16), dp(16)]
        else:
            # Short, at the top: the on-screen keyboard takes the bottom ~270dp.
            lines = max(1, min(3, len(self.help) // 95 + 1)) if self.help else 0
            # padding + kicker + heading + field + 3 gaps + the help (>= 18dp a line)
            ch = dp(36) + dp(14) + dp(30) + dp(56) + dp(10) * 3 + dp(18) * lines
            self.card_size = [w - dp(32), ch]
            self.card_pos = [dp(16), h - dp(12) - ch]

    def _show_value(self, *_):
        shown = "*" * len(self.value) if self.setting.secret else self.value
        self._display.text = shown + "|"

    def _build_keypad(self, colors):
        grid = self.ids.keypad
        # On the number pad "." types a minus sign into an empty field (for
        # latitude and longitude); see press(). A PIN pad has no "." at all.
        keys = list("123456789") + [".", "0", "back"]
        for k in keys:
            if k == "." and self.keypad == "pin":
                grid.add_widget(Widget())
                continue
            btn = SettingsIconButton(size_hint=(1, 1), radius=dp(14))
            btn.fill_color = list(colors["text"][:3]) + [0.08]
            btn.text_color = colors["text"]
            if k == "back":
                btn.glyph = ""
            else:
                btn.glyph = k
                btn.font = "NunitoExtraBold"
                btn.font_size = sp(21)
            btn.tap_callback = lambda k=k: self.press(k)
            grid.add_widget(btn)

    def press(self, key):
        if key == "back":
            self.value = self.value[:-1]
            return
        if key == "." and self.keypad == "number" and self.value == "":
            self.value = "-"
            return
        if sm.keypad_accepts(self.keypad, self.value, key):
            self.value += key

    def current(self):
        return self._input.text if self._input is not None else self.value

    def save(self):
        if self._input is not None:
            self._input.focus = False
        self._on_save(self.current().strip())

    def cancel(self):
        if self._input is not None:
            self._input.focus = False
        self._on_close()

    def on_touch_down(self, touch):
        # Modal: swallow touches outside the card; a tap on the scrim cancels.
        if not self.ids.card.collide_point(*touch.pos):
            touch.ud["settings_scrim"] = True
            return True
        super().on_touch_down(touch)
        return True

    def on_touch_up(self, touch):
        if touch.ud.get("settings_scrim") and not self.ids.card.collide_point(*touch.pos):
            self.cancel()
            return True
        super().on_touch_up(touch)
        return True

    def on_touch_move(self, touch):
        super().on_touch_move(touch)
        return True


# ─────────────────────────────────────────────────────────────────────────────
# Options picker for lists too long for a segmented control
# ─────────────────────────────────────────────────────────────────────────────

class OptionsPicker(SettingsSheet):
    """A sheet listing every choice; tapping one saves it."""

    def __init__(self, section, setting, raw, colors, on_save, on_close, **kwargs):
        self._options = list(setting.options)
        self._picked = sm.option_value(setting, raw)
        super().__init__(section, setting, raw, colors, on_save, on_close, **kwargs)
        # Choosing saves, so Cancel is the only button and gets the whole row.
        save = self.ids.save_btn
        save.parent.remove_widget(save)
        save.tap_callback = None

    def _build_field(self, colors):
        box = self.ids.field_box
        box.canvas.before.clear()
        box.orientation = "vertical"
        box.height = dp(46) * len(self._options)
        for opt in self._options:
            row = SettingsRow(title=ascii_text(opt), right_width=dp(30),
                              text_color=colors["text"], muted_color=colors["muted"],
                              accent_color=colors["accent"], line_color=colors["line"])
            row.height = dp(46)
            if opt == self._picked:
                row.ids.right.add_widget(Label(text="\ue5ca", font_name="MaterialIcons", font_size=sp(20),
                                               color=colors["accent"], size_hint=(None, None), size=(dp(24), dp(24))))
            row.tap_callback = lambda o=opt: self._on_save(o)
            box.add_widget(row)

    def _place(self, *_):
        w, h = self.size
        ch = min(h - dp(32), dp(210) + dp(46) * len(getattr(self, "_options", [])))
        self.card_size = [min(self._content_width(), w - dp(32)), ch]
        self.card_pos = [(w - self.card_size[0]) / 2.0, (h - ch) / 2.0]

    def _content_width(self):
        """Just wide enough for the heading and the longest choice (300-420dp)."""
        if getattr(self, "_fit_width", None):
            return self._fit_width
        from kivy.core.text import Label as CoreLabel

        def measure(text, font, size):
            lbl = CoreLabel(text=text, font_name=font, font_size=size)
            lbl.refresh()
            return lbl.texture.size[0] if lbl.texture else 0

        title = measure(self.heading, "NunitoExtraBold", sp(21))
        longest = max([measure(ascii_text(o), "NunitoSemiBold", sp(14.5)) for o in self._options] or [0])
        # row: 14 padding + text + 10 gap + 30 check + 12 padding
        inner = max(title, longest + dp(66))
        self._fit_width = max(dp(300), min(dp(420), inner + dp(44)))
        return self._fit_width

    def _build_keypad(self, colors):
        pass


# ─────────────────────────────────────────────────────────────────────────────
# Main Settings Screen
# ─────────────────────────────────────────────────────────────────────────────

class SettingsScreen(PiHomeScreen):

    _th = Theme()
    bg_color = ColorProperty(_th.get_color(_th.BACKGROUND_PRIMARY))
    header_color = ColorProperty(_th.get_color(_th.BACKGROUND_SECONDARY))
    surface_color = ColorProperty(_th.get_color(_th.BACKGROUND_SURFACE))
    border_color = ColorProperty(_th.get_color(_th.BACKGROUND_BORDER))
    text_color = ColorProperty(_th.get_color(_th.TEXT_PRIMARY))
    muted_color = ColorProperty(_th.get_color(_th.TEXT_SECONDARY))
    accent_color = ColorProperty(_th.get_color(_th.ACCENT_PRIMARY))

    page_title = StringProperty("Settings")
    page_glyph = StringProperty("")
    searching = BooleanProperty(False)

    def __init__(self, callback=None, **kwargs):
        super().__init__(**kwargs)
        self.callback = callback
        self.config = ConfigParser()
        self.config.read(CONF_FILE)
        self.sections = sm.sections_from_manifests(self._manifests())
        for sec in self.sections:
            for s in sec.settings:
                self.config.adddefaultsection(s.section)
                self.config.setdefault(s.section, s.key, "")
        self._current = None          # the open Section, or None on the hub
        self._tiles = []
        self._focus = 0
        self._sheet = None
        self._dirty = False
        self._pending = None          # screen dir to open on the next entry
        Clock.schedule_once(lambda dt: self._wire(), 0)

    @staticmethod
    def _manifests():
        out = []
        for path in sorted(glob.glob("./screens/*/manifest.json")):
            try:
                with open(path) as f:
                    out.append((os.path.basename(os.path.dirname(path)), json.load(f)))
            except Exception as e:
                PIHOME_LOGGER.error("Settings: bad manifest {}: {}".format(path, e))
        return out

    def _wire(self):
        self.show_hub()

    # ── colours ───────────────────────────────────────────────────────────────

    def _colors(self):
        th = Theme()
        text = list(self.text_color)
        surface = th.get_color(th.BACKGROUND_SURFACE)
        border = th.get_color(th.BACKGROUND_BORDER)
        accent = list(self.accent_color)
        lum = 0.2126 * accent[0] + 0.7152 * accent[1] + 0.0722 * accent[2]
        sheet = th.get_color(th.BACKGROUND_SECONDARY)
        return {
            "text": text,
            "muted": list(self.muted_color),
            "accent": accent,
            "on_accent": [0.12, 0.1, 0.09, 1] if lum > 0.5 else [1, 1, 1, 1],
            "card": [surface[0], surface[1], surface[2], 1.0],
            "line": [border[0], border[1], border[2], 1.0],
            "sheet": [sheet[0], sheet[1], sheet[2], 1.0],
            "good": th.get_color(th.ALERT_SUCCESS),
            "warn": th.get_color(th.ALERT_WARNING),
        }

    # ── config ────────────────────────────────────────────────────────────────

    def _get(self, section, key):
        try:
            return self.config.get(section, key) if self.config.has_option(section, key) else ""
        except Exception:
            return ""

    def _set(self, setting, value):
        """Write one value now; re-read first so values written at runtime survive."""
        try:
            self.config.read(CONF_FILE)
            self.config.adddefaultsection(setting.section)
            self.config.set(setting.section, setting.key, value)
            self.config.write()
            self._dirty = True
        except Exception as e:
            PIHOME_LOGGER.error("Settings: could not save {}.{}: {}".format(setting.section, setting.key, e))

    # ── hub ───────────────────────────────────────────────────────────────────

    def show_hub(self):
        self.close_sheet()
        self._end_search()
        self._current = None
        self.page_title = "Settings"
        self.page_glyph = ""
        right = self.ids.header_right
        right.clear_widgets()
        colors = self._colors()
        find = SettingsIconButton(glyph=icon_glyph("search"), pos_hint={"center_y": 0.5},
                                  fill_color=list(colors["text"][:3]) + [0.08],
                                  text_color=colors["text"])
        find.tap_callback = self.show_search
        right.add_widget(find)
        body = self.ids.body
        body.clear_widgets()
        statuses = self._widget_status()
        self._tiles = []
        groups = []
        for sec in self.sections:
            if not groups or groups[-1][0] != sec.group:
                groups.append((sec.group, []))
            groups[-1][1].append(sec)
        for name, secs in groups:
            body.add_widget(SettingsHeading(text=name.upper(), color=colors["accent"]))
            grid = GridLayout(cols=_TILE_COLS, spacing=dp(10), size_hint_y=None)
            grid.bind(minimum_height=grid.setter("height"))
            for sec in secs:
                text, tone = sm.section_status(sec, self._get, statuses)
                tile = SettingsTile(
                    label=ascii_text(sec.label), glyph=icon_glyph(sec.icon) or icon_glyph("settings"),
                    status=text, status_color=colors.get(tone, colors["muted"]) if tone != "muted" else colors["muted"],
                    text_color=colors["text"], tile_color=colors["card"], accent_color=colors["accent"])
                tile.tap_callback = lambda s=sec: self.open_section(s)
                grid.add_widget(tile)
                self._tiles.append(tile)
            body.add_widget(grid)
        self._focus = min(self._focus, max(0, len(self._tiles) - 1))
        self.ids.scroll.scroll_y = 1

    def _widget_status(self):
        try:
            from util.homewidgets import HOME_WIDGETS
            return HOME_WIDGETS.status_of
        except Exception:
            return None

    def _set_focus(self, index):
        if not self._tiles:
            return
        self._focus = index % len(self._tiles)
        for i, tile in enumerate(self._tiles):
            tile.focused = (i == self._focus)
        self.ids.scroll.scroll_to(self._tiles[self._focus], padding=dp(30), animate=True)

    # ── a section ─────────────────────────────────────────────────────────────

    def open_section(self, section):
        self.close_sheet()
        self._current = section
        self.page_title = ascii_text(section.label)
        self.page_glyph = icon_glyph(section.icon) or icon_glyph("settings")
        colors = self._colors()

        # The section's own Enabled switch lives in the header
        right = self.ids.header_right
        right.clear_widgets()
        enable = section.enable_switch
        if enable is not None:
            right.add_widget(Label(text="Enabled", font_name="NunitoExtraBold", font_size=sp(13.5),
                                   color=colors["muted"], size_hint_x=None, width=dp(64)))
            sw = PiHomeSwitch(size=(dp(46), dp(26)), size_hint=(None, None), pos_hint={"center_y": 0.5})
            sw.set_state(sm.is_true(self._get(enable.section, enable.key)), animate=False)
            sw.on_change = lambda v, s=enable: self._set(s, "1" if v else "0")
            right.add_widget(sw)

        body = self.ids.body
        body.clear_widgets()
        for group in section.groups:
            settings = [s for s in group.settings if s is not enable]
            if not settings:
                continue
            if group.title:
                body.add_widget(SettingsHeading(text=ascii_text(group.title).upper(), color=colors["accent"]))
            card = SettingsCard(card_color=colors["card"])
            for i, s in enumerate(settings):
                card.add_widget(self._row(section, s, colors, divider=i > 0))
            body.add_widget(card)
        self.ids.scroll.scroll_y = 1

    def _row(self, section, setting, colors, divider):
        raw = self._get(setting.section, setting.key)
        row = SettingsRow(title=ascii_text(setting.title), divider=divider,
                          text_color=colors["text"], muted_color=colors["muted"],
                          line_color=colors["line"], accent_color=colors["accent"])
        right = row.ids.right
        if setting.style == "swatches":
            return self._swatches(setting, raw, colors, divider)
        labels = setting.bool_labels
        if labels:
            row.sub = ascii_text(setting.desc)
            seg = SettingsSegmented(labels, labels[0] if sm.is_true(raw) else labels[1], colors,
                                    lambda v, s=setting, on=labels[0]: self._set(s, "1" if v == on else "0"))
            row.right_width = seg.width or dp(160)
            seg.bind(width=lambda w, v: setattr(row, "right_width", v))
            right.add_widget(seg)
        elif setting.type == "bool":
            row.sub = ascii_text(setting.desc)
            sw = PiHomeSwitch(size=(dp(46), dp(26)), size_hint=(None, None))
            sw.set_state(sm.is_true(raw), animate=False)
            sw.on_change = lambda v, s=setting: self._set(s, "1" if v else "0")
            row.right_width = dp(50)
            right.add_widget(sw)
            row.tap_callback = lambda: sw.set_state(not sw.enabled, notify=True)
        elif setting.segmented:
            row.sub = ascii_text(setting.desc)
            seg = SettingsSegmented(setting.options, sm.option_value(setting, raw), colors,
                                    lambda v, s=setting: self._set(s, v))
            row.right_width = seg.width or dp(200)
            seg.bind(width=lambda w, v: setattr(row, "right_width", v))
            right.add_widget(seg)
        else:
            if setting.type == "options":
                text = sm.option_value(setting, raw)
            else:
                text = sm.display_value(setting, raw)
            if setting.type == "numeric" and not str(raw or "").strip():
                text = "Default"
            val = SettingsValue(text=ascii_text(text), color=colors["muted"],
                                chev_color=list(colors["muted"][:3]) + [0.7])
            row.right_width = dp(260)
            right.add_widget(val)
            row.tap_callback = lambda s=setting: self.edit(section, s)
        return row

    def _swatches(self, setting, raw, colors, divider):
        """An options setting drawn as picture tiles. The chosen one shows the
        current wallpaper when there is one to show."""
        current = sm.option_value(setting, raw)
        block = SettingsSwatches(title=ascii_text(setting.title), sub=ascii_text(setting.desc),
                                 divider=divider, text_color=colors["text"],
                                 muted_color=colors["muted"], line_color=colors["line"])
        tints = setting.swatch_colors
        tiles = []

        def pick(opt):
            for o, t in tiles:
                t.selected = (o == opt)
            self._set(setting, opt)

        for i, opt in enumerate(setting.options):
            tint = get_color_from_hex(tints[i]) if tints[i] else list(colors["text"][:3]) + [0.10]
            tile = SettingsSwatch(label=ascii_text(opt), selected=(opt == current), tint=tint,
                                  accent_color=colors["accent"], text_color=colors["text"],
                                  muted_color=colors["muted"])
            tile.tap_callback = lambda o=opt: pick(o)
            tiles.append((opt, tile))
            block.ids.grid.add_widget(tile)
            if opt == current:
                self._wallpaper_into(tile)
        return block

    def _wallpaper_into(self, tile):
        try:
            from services.wallpaper.wallpaper import WALLPAPER_SERVICE
            src = getattr(WALLPAPER_SERVICE, "current", "") or ""
        except Exception:
            src = ""
        if not src:
            return
        from kivy.loader import Loader
        try:
            proxy = Loader.image(src)
        except Exception as e:
            PIHOME_LOGGER.warn("Settings: wallpaper preview failed: {}".format(e))
            return
        tile._proxy = proxy           # keep the loader's proxy alive

        def loaded(*_):
            tex = proxy.texture
            if tex is not None and proxy.loaded:
                tile.texture = tex
        proxy.bind(on_load=loaded)
        loaded()

    # ── edit sheet ────────────────────────────────────────────────────────────

    def edit(self, section, setting):
        self.close_sheet()
        raw = self._get(setting.section, setting.key)
        cls = OptionsPicker if setting.type == "options" else SettingsSheet
        sheet = cls(section, setting, raw, self._colors(),
                    on_save=lambda v, s=setting: self._save_from_sheet(s, v),
                    on_close=self.close_sheet,
                    size_hint=(1, 1), pos_hint={"x": 0, "y": 0})
        self._sheet = sheet
        self.ids.stage.add_widget(sheet)

    def _save_from_sheet(self, setting, value):
        self._set(setting, value)
        self.close_sheet()
        y = self.ids.scroll.scroll_y
        if self.searching:
            self._show_results()
        elif self._current is not None:
            self.open_section(self._current)
        self.ids.scroll.scroll_y = y

    # ── search ────────────────────────────────────────────────────────────────

    def show_search(self):
        """Swap the header for a search field; results list as rows."""
        self.close_sheet()
        self._current = None
        self.searching = True
        self.page_title = ""
        self.page_glyph = ""
        colors = self._colors()
        right = self.ids.header_right
        right.clear_widgets()
        box = BoxLayout(spacing=dp(6), padding=[dp(14), 0, dp(4), 0])
        _field_bg(box, colors)
        box.add_widget(Label(text=icon_glyph("search"), font_name="MaterialIcons", font_size=sp(19),
                             color=colors["muted"], size_hint_x=None, width=dp(22)))
        ti = PiTextInput(multiline=False, font_size=sp(16), hint_text="Search settings",
                         padding=[dp(4), dp(10)], write_tab=False, kb_action="Search")
        ti.background_normal = ""
        ti.background_active = ""
        ti.background_color = [0, 0, 0, 0]
        ti.foreground_color = colors["text"]
        ti.cursor_color = colors["accent"]
        ti.hint_text_color = list(colors["muted"][:3]) + [0.8]
        ti.bind(text=lambda *_: self._show_results())
        box.add_widget(ti)
        right.add_widget(box)
        cancel = SettingsButton(text="Cancel", size_hint=(None, None), size=(dp(76), dp(40)),
                                pos_hint={"center_y": 0.5}, font_size=sp(14))
        cancel.fill_color = [0, 0, 0, 0]
        cancel.label_color = colors["accent"]
        cancel.tap_callback = self.show_hub
        right.add_widget(cancel)
        self._search_input = ti
        # Room to scroll every result above the on-screen keyboard
        self.ids.body.padding = [dp(16), 0, dp(16), dp(280)]
        self._show_results()
        Clock.schedule_once(lambda dt: setattr(ti, "focus", True), 0.1)

    def _end_search(self):
        if not self.searching:
            return
        ti = getattr(self, "_search_input", None)
        if ti is not None:
            ti.focus = False
        self._search_input = None
        self.searching = False
        self.ids.body.padding = [dp(16), 0, dp(16), dp(16)]

    def _show_results(self):
        ti = getattr(self, "_search_input", None)
        query = ti.text if ti is not None else ""
        colors = self._colors()
        body = self.ids.body
        body.clear_widgets()
        if not query.strip():
            body.add_widget(SettingsHeading(text="TYPE TO FIND ANY SETTING", color=colors["muted"]))
            return
        found = sm.search(self.sections, query, limit=20)
        count = "1 SETTING" if len(found) == 1 else "{} SETTINGS".format(len(found))
        body.add_widget(SettingsHeading(text=count if found else "NO SETTINGS MATCH",
                                        color=colors["accent"] if found else colors["muted"]))
        if not found:
            return
        card = SettingsCard(card_color=colors["card"])
        muted = "#%02x%02x%02x" % tuple(int(c * 255) for c in colors["muted"][:3])
        for i, (sec, setting) in enumerate(found):
            row = self._row(sec, setting, colors, divider=i > 0)
            if isinstance(row, SettingsRow):
                row.markup = True
                row.title = "{}  [size={}][color={}]in {}[/color][/size]".format(
                    escape_markup(ascii_text(setting.title)), int(sp(12)), muted,
                    escape_markup(ascii_text(sec.label)))
                row.sub = ""
            card.add_widget(row)
        body.add_widget(card)

    def close_sheet(self):
        if self._sheet is not None:
            if self._sheet.parent is not None:
                self._sheet.parent.remove_widget(self._sheet)
            self._sheet = None

    # ── navigation ────────────────────────────────────────────────────────────

    def handle_back(self):
        """The corner Back: close the sheet, leave search or a page for the hub.
        On the hub, False: the screen manager goes back to the previous screen."""
        if self._sheet is not None:
            self.close_sheet()
        elif self.searching:
            self.show_hub()
        elif self._current is not None:
            sec = self._current
            self.show_hub()
            if sec in self.sections:
                idx = [i for i, s in enumerate(self.sections) if s is sec]
                if idx:
                    self._focus = idx[0]
        else:
            return False
        return True

    def _back(self):
        if not self.handle_back():
            self.go_back()

    def request_section(self, screen_dir):
        """Open the section for *screen_dir* (a screen's directory) on the next
        entry, e.g. from a Home chip that says "Set up in Settings"."""
        self._pending = screen_dir

    def on_enter(self, *args):
        super().on_enter(*args)
        super().on_config_update(CONFIG)
        self.config.read(CONF_FILE)
        self._dirty = False
        pending, self._pending = self._pending, None
        if self.ids:
            self.show_hub()
            target = next((sec for sec in self.sections
                           if pending and (sec.id == pending or sec.id.startswith(pending + ":"))), None)
            if target is not None:
                self.open_section(target)

    def on_pre_leave(self, *args):
        self.close_sheet()
        self._end_search()
        if self._dirty:
            self._dirty = False
            # Apply everything changed here: CONFIG reload, theme, wallpaper,
            # on_config_update on every screen.
            from util.helpers import get_app
            Clock.schedule_once(lambda dt: get_app().reload_configuration(), 0)
        return super().on_pre_leave(*args)

    def on_config_update(self, config):
        super().on_config_update(config)

    # ── knob ──────────────────────────────────────────────────────────────────

    def on_rotary_turn(self, direction, button_pressed):
        if self._sheet is not None:
            return True
        if self._current is None:
            if not any(t.focused for t in self._tiles):
                self._set_focus(self._focus)
            else:
                self._set_focus(self._focus + direction)
        else:
            sv = self.ids.scroll
            step = dp(60) / max(1, sv.children[0].height - sv.height) if sv.children else 0.1
            sv.scroll_y = min(1, max(0, sv.scroll_y - direction * step))
        return True

    def on_rotary_pressed(self):
        if self._sheet is not None:
            self._sheet.save()
        elif self._current is None and self._tiles and any(t.focused for t in self._tiles):
            self.open_section(self.sections[self._focus])
        return True

    def on_rotary_long_pressed(self):
        self._back()
        return True

    # ── kept for compatibility ────────────────────────────────────────────────

    def _save_and_close(self):
        self.go_back()

    def updated(self, section, key, value):
        pass

    def closed(self, settings):
        pass
