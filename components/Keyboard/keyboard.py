"""
components/Keyboard/keyboard.py

Sleek custom on-screen keyboard for PiHome touchscreen.

Usage:
    from components.Keyboard.keyboard import PiTextInput

    Replace any TextInput in .kv with PiTextInput — the keyboard appears
    automatically when the field is tapped.

    Call ensure_keyboard_attached() once at app start (e.g. in main.py build())
    to add the keyboard widget to the root Window.
"""

from kivy.core.window import Window
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.textinput import TextInput
from kivy.uix.label import Label
from kivy.uix.widget import Widget
from kivy.graphics import Color, RoundedRectangle, Rectangle
from kivy.properties import ObjectProperty, BooleanProperty, StringProperty
from kivy.animation import Animation
from kivy.metrics import dp, sp
from kivy.clock import Clock
from theme.theme import Theme
import platform

_IS_PI = platform.system() != 'Darwin'


# ── Key layout ──────────────────────────────────────────────────────────────
# Each key is (key, weight). Special keys are words; "" is half a key of space.

SHIFT, BACK, NUMS, SYMS, LETTERS, SPACE, ACTION = "shift", "back", "123", "#+=", "ABC", "space", "action"
_SPECIAL = {SHIFT, BACK, NUMS, SYMS, LETTERS, SPACE, ACTION}

_LETTERS = [
    [(c, 1) for c in "qwertyuiop"],
    [("", 0.5)] + [(c, 1) for c in "asdfghjkl"] + [("", 0.5)],
    [(SHIFT, 1.45)] + [(c, 1) for c in "zxcvbnm"] + [(BACK, 1.45)],
    [(NUMS, 1.6), (",", 1), (SPACE, 4.6), (".", 1), (ACTION, 2.2)],
]
_NUMBERS = [
    [(c, 1) for c in "1234567890"],
    [(c, 1) for c in "-/:;()$&@\""],
    [(SYMS, 1.45)] + [(c, 1) for c in ".,?!'%"] + [(BACK, 1.45)],
    [(LETTERS, 1.6), (",", 1), (SPACE, 4.6), (".", 1), (ACTION, 2.2)],
]
_SYMBOLS = [
    [(c, 1) for c in "[]{}#%^*+="],
    [(c, 1) for c in "_\\|~<>`@$&"],
    [(NUMS, 1.45)] + [(c, 1) for c in ".,?!'\""] + [(BACK, 1.45)],
    [(LETTERS, 1.6), (",", 1), (SPACE, 4.6), (".", 1), (ACTION, 2.2)],
]

ROW_H, GAP, PAD, FIELD_H = 46, 6, 12, 46
KB_H = PAD + FIELD_H + 3 + 4 * (ROW_H + 7) + 10       # 284
REPEAT_DELAY, REPEAT_EVERY = 0.45, 0.07
CAPS_TAP = 0.35            # two taps on shift this close together lock capitals


def _icon(name):
    try:
        from components.Sheet.sheetkit import glyph
        return glyph(name)
    except Exception:
        return ""


def _mix(a, b, t):
    return [a[i] + (b[i] - a[i]) * t for i in range(3)] + [1.0]


def keyboard_colors():
    """The keyboard's palette from the theme (light and dark)."""
    th = Theme()
    get = th.get_color
    bg = get(th.BACKGROUND_PRIMARY)
    sheet = list(get(th.BACKGROUND_SECONDARY)[:3]) + [1.0]
    text = get(th.TEXT_PRIMARY)
    accent = get(th.ACCENT_PRIMARY)
    dark = (0.2126 * bg[0] + 0.7152 * bg[1] + 0.0722 * bg[2]) < 0.5
    lum = 0.2126 * accent[0] + 0.7152 * accent[1] + 0.0722 * accent[2]
    line = list(get(th.BACKGROUND_BORDER)[:3]) + [1.0]
    return {
        "sheet": sheet, "line": line, "text": text, "muted": get(th.TEXT_SECONDARY),
        "accent": accent, "on_accent": [0.12, 0.10, 0.09, 1] if lum > 0.5 else [1, 1, 1, 1],
        "key": _mix(sheet, text, 0.12) if dark else _mix(sheet, (1, 1, 1), 0.85),
        "special": _mix(sheet, text, 0.04) if dark else _mix(sheet, text, 0.08),
        "field": list(bg[:3]) + [1.0] if dark else [1, 1, 1, 1],
        "soft": list(text[:3]) + [0.10],
    }


def _round_fill(widget, rgba, radius):
    with widget.canvas.before:
        color = Color(*rgba)
        shape = RoundedRectangle(radius=[radius])

    def follow(*_):
        shape.pos, shape.size = widget.pos, widget.size
    widget.bind(pos=follow, size=follow)
    follow()
    return color, shape


class _Key(Widget):
    """One key: a rounded tile with a letter, an icon or a word."""

    def __init__(self, key, weight, keyboard, colors, label="", **kw):
        super().__init__(size_hint=(weight, 1), **kw)
        self.key = key
        self._kb = keyboard
        self._repeat = None
        c = colors
        if key == ACTION:
            fill, fg = c["accent"], c["on_accent"]
        elif key in (SHIFT, BACK, NUMS, SYMS, LETTERS):
            fill, fg = c["special"], c["text"]
        else:
            fill, fg = c["key"], c["text"]
        self._fill = fill
        self._color, _ = _round_fill(self, fill, dp(12))
        with self.canvas.before:
            self._press_color = Color(0, 0, 0, 0)
            self._press_rect = RoundedRectangle(radius=[dp(12)])
        self.bind(pos=self._follow, size=self._follow)

        box = BoxLayout(spacing=dp(6))
        self._box = box
        if key in (SHIFT, BACK):
            self.glyph = Label(text=_icon("arrow_upward" if key == SHIFT else "backspace"),
                               font_name="MaterialIcons", font_size=sp(21), color=fg,
                               size_hint_x=None, width=dp(26))
            box.add_widget(self.glyph)
        elif key == ACTION:
            icon = {"send": "send", "search": "search"}.get(label.lower(), "")
            if icon:
                g = Label(text=_icon(icon), font_name="MaterialIcons", font_size=sp(18), color=fg,
                          size_hint_x=None, width=dp(20))
                box.add_widget(g)
            box.add_widget(self._word(label, fg, 15))
        elif key == SPACE:
            box.add_widget(self._word("space", c["muted"], 13, extra=False))
        elif key in (NUMS, SYMS, LETTERS):
            box.add_widget(self._word(key, fg, 15))
        else:
            box.add_widget(self._word(label or key, fg, 20))
        self.add_widget(box)

    @staticmethod
    def _word(text, color, size, extra=True):
        lbl = Label(text=text, color=color, font_size=sp(size),
                    font_name="NunitoExtraBold" if extra else "Nunito", bold=not extra,
                    size_hint_x=None)
        lbl.texture_update()
        lbl.width = lbl.texture_size[0]
        return lbl

    def _follow(self, *_):
        self._press_rect.pos, self._press_rect.size = self.pos, self.size
        box = self._box
        box.size_hint = (None, None)
        box.height = self.height
        box.width = sum(ch.width for ch in box.children) + box.spacing * max(0, len(box.children) - 1)
        box.center = self.center

    def set_lit(self, on):
        """Shift held on: the key shows it."""
        self._color.rgba = self._kb.colors["text"] if on else self._fill
        if hasattr(self, "glyph"):
            self.glyph.color = self._kb.colors["sheet"] if on else self._kb.colors["text"]

    def on_touch_down(self, touch):
        if not self.collide_point(*touch.pos):
            return False
        touch.grab(self)
        self._press_color.a = 0.18
        if self.key == BACK:
            self._kb.press(BACK)
            self._repeat = Clock.schedule_once(self._start_repeat, REPEAT_DELAY)
        return True

    def _start_repeat(self, dt):
        self._repeat = Clock.schedule_interval(lambda dt: self._kb.press(BACK), REPEAT_EVERY)

    def on_touch_move(self, touch):
        return touch.grab_current is self

    def on_touch_up(self, touch):
        if touch.grab_current is not self:
            return False
        touch.ungrab(self)
        self._press_color.a = 0
        if self._repeat is not None:
            self._repeat.cancel()
            self._repeat = None
        elif self.key != BACK and self.collide_point(*touch.pos):
            self._kb.press(self.key)
        return True


class _Spacer(Widget):
    pass


# ── PiHomeKeyboard ──────────────────────────────────────────────────────────

class PiHomeKeyboard(BoxLayout):
    """The on-screen keyboard: a sheet from the bottom with the field being
    typed in at the top (its name, the text, a caret, Clear) and a main key that
    says what it does (``kb_action`` on the field: Send, Save, Done...).

    Drawn with RoundedRectangle and Labels only: it lives on the Window, where
    the Pi's GL driver has blacked out the screen for Line instructions."""

    target = ObjectProperty(None, allownone=True)
    shifted = BooleanProperty(False)
    nums = BooleanProperty(False)       # kept for callers; the page is ``page``

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.orientation = "vertical"
        self.size_hint = (1, None)
        self.height = dp(KB_H)
        self._kb_height = self.height
        self.y = -self.height
        self.opacity = 0
        self.padding = [dp(PAD), dp(PAD), dp(PAD), dp(10)]
        self.spacing = dp(7)
        self.page = "abc"
        self.caps = False
        self._last_shift = 0
        self._blink = None
        self._sig = None
        self.colors = keyboard_colors()
        self.keys = []
        self._build()
        self.bind(pos=self._paint, size=self._paint)

    # ── building ──

    def _build(self):
        c = self.colors
        self.canvas.before.clear()
        self.clear_widgets()
        r = dp(22)
        corners = [(r, r), (r, r), (0, 0), (0, 0)]
        with self.canvas.before:
            Color(*c["line"])
            self._edge = RoundedRectangle(radius=corners)
            Color(*c["sheet"])
            self._bg = RoundedRectangle(radius=corners)
        self._paint()

        top = BoxLayout(size_hint_y=None, height=dp(FIELD_H) + dp(3), spacing=dp(10),
                        padding=(0, 0, 0, dp(3)))
        field = Widget()
        self._field = field
        _round_fill(field, c["line"], dp(23))
        inner = Widget()
        _round_fill(inner, c["field"], dp(22))
        field.add_widget(inner)
        self._field_inner = inner
        self._kicker = Label(font_name="NunitoExtraBold", font_size=sp(11), color=c["muted"],
                             size_hint=(None, None))
        self._text = Label(font_name="NunitoExtraBold", font_size=sp(17), color=c["text"],
                           size_hint=(None, None), halign="left", valign="middle")
        self._caret = Widget(size_hint=(None, None), size=(dp(2), dp(22)))
        _round_fill(self._caret, c["accent"], dp(1))
        self._clear = _Round(_icon("close"), c, dp(32), sp(15))
        self._clear.on_tap = self._clear_text
        for w in (self._kicker, self._text, self._caret, self._clear):
            field.add_widget(w)
        field.bind(pos=self._layout_field, size=self._layout_field)
        top.add_widget(field)
        hide = _Round(_icon("keyboard_arrow_down"), c, dp(46), sp(24))
        hide.on_tap = self._done_hide
        hide.size_hint = (None, None)
        top.add_widget(hide)
        self.add_widget(top)

        self._rows = BoxLayout(orientation="vertical", spacing=dp(7))
        self.add_widget(self._rows)
        self._build_rows()

    def _paint(self, *_):
        self._edge.pos = (self.x, self.y)
        self._edge.size = (self.width, self.height + dp(1))
        self._bg.pos = (self.x + dp(1), self.y)
        self._bg.size = (self.width - dp(2), self.height)

    def _layout_field(self, *_):
        f = self._field
        self._field_inner.pos = (f.x + dp(1), f.y + dp(1))
        self._field_inner.size = (f.width - dp(2), f.height - dp(2))
        x = f.x + dp(18)
        self._kicker.texture_update()
        self._kicker.size = self._kicker.texture_size if self._kicker.text else (0, 0)
        self._kicker.pos = (x, f.center_y - self._kicker.height / 2.0)
        if self._kicker.text:
            x += self._kicker.width + dp(10)
        self._clear.pos = (f.right - dp(8) - self._clear.width, f.center_y - self._clear.height / 2.0)
        room = max(dp(20), self._clear.x - dp(14) - x)
        lbl = self._text
        typed = bool(self.target is not None and self.target.text)
        lbl.shorten = False
        lbl.text_size = (None, None)
        lbl.texture_update()
        natural = lbl.texture_size[0]
        lbl.height = f.height
        if natural > room:
            # Too long: keep the end you're typing at (or the start of a hint).
            lbl.shorten, lbl.shorten_from = True, ("left" if typed else "right")
            lbl.width = room
        else:
            lbl.width = natural + dp(2)
        lbl.text_size = (lbl.width, f.height)
        lbl.pos = (x, f.y)
        self._caret.pos = ((x + lbl.width + dp(2)) if typed else x - dp(1),
                           f.center_y - self._caret.height / 2.0)
        if not typed:
            lbl.pos = (x + dp(4), f.y)
        self._clear.opacity = 1 if typed else 0

    def _rows_for_page(self):
        return {"abc": _LETTERS, "123": _NUMBERS, "#+=": _SYMBOLS}[self.page]

    def _build_rows(self):
        self._rows.clear_widgets()
        self.keys = []
        action = self._action_label()
        upper = self.shifted or self.caps
        for row in self._rows_for_page():
            box = BoxLayout(spacing=dp(GAP))
            for key, weight in row:
                if key == "":
                    box.add_widget(_Spacer(size_hint=(weight, 1)))
                    continue
                label = action if key == ACTION else (key.upper() if upper and len(key) == 1 else key)
                k = _Key(key, weight, self, self.colors, label=label)
                if key == SHIFT:
                    k.set_lit(self.shifted or self.caps)
                box.add_widget(k)
                self.keys.append(k)
            self._rows.add_widget(box)

    def _action_label(self):
        t = self.target
        word = (getattr(t, "kb_action", "") or "").strip() if t is not None else ""
        return word or "Done"

    # ── field ──

    def _sync_preview(self, instance, text):
        t = self.target
        if t is None:
            return
        if text:
            shown = "*" * len(text) if getattr(t, "password", False) else text.replace("\n", " ")
            self._text.text = shown
            self._text.color = self.colors["text"]
        else:
            self._text.text = getattr(t, "hint_text", "") or ""
            self._text.color = self.colors["muted"]
        self._layout_field()

    def _clear_text(self):
        if self.target is not None:
            self.target.text = ""

    def _blink_caret(self, dt):
        self._caret.opacity = 0 if self._caret.opacity else 1

    # ── public ──

    def show(self, target):
        # Unfocus the previous target so only one field is active at a time.
        # (Kivy's normal focus exclusivity relies on _bind_keyboard which
        # PiTextInput suppresses on Pi.)
        if self.target is not None and self.target is not target:
            self.target.unbind(text=self._sync_preview)
            self.target.focus = False
        if self.target is not target:
            self.page, self.caps = "abc", False
            self.shifted = False
        self.target = target
        colors = keyboard_colors()
        sig = (repr(colors), self._action_label(), self.page)
        if colors != self.colors or sig != self._sig:
            self.colors = colors
            self._build()
        self._sig = sig
        label = (getattr(target, "kb_label", "") or "").strip().upper()
        self._kicker.text = label
        target.bind(text=self._sync_preview)
        self._sync_preview(target, target.text)
        if self._blink is None:
            self._blink = Clock.schedule_interval(self._blink_caret, 0.55)
        # Re-add to Window each time so we are always the topmost widget
        if self.parent:
            self.parent.remove_widget(self)
        Window.add_widget(self)
        self.opacity = 1
        Animation.cancel_all(self, "y")
        Animation(y=0, d=0.2, t="out_cubic").start(self)

    def hide(self):
        if self.target is not None:
            self.target.unbind(text=self._sync_preview)
        if self._blink is not None:
            self._blink.cancel()
            self._blink = None
        Animation.cancel_all(self, "y")
        anim = Animation(y=-self._kb_height, d=0.18, t="in_cubic")
        anim.bind(on_complete=lambda *_: setattr(self, "opacity", 0))
        anim.start(self)
        self.target = None

    def _done_hide(self):
        widget = self.target
        self.hide()
        if widget is not None:
            widget.focus = False

    # ── kivy property observers ──

    def on_shifted(self, *_):
        self._build_rows()

    def on_nums(self, *_):
        self.page = "123" if self.nums else "abc"
        self._build_rows()

    def on_touch_down(self, touch):
        # The keyboard eats touches on itself, so a tap between keys doesn't
        # reach (and unfocus) whatever is under it.
        if self.opacity and self.collide_point(*touch.pos):
            super().on_touch_down(touch)
            return True
        return False

    # ── keys ──

    def press(self, key):
        widget = self.target
        if key == BACK:
            if widget:
                if widget.selection_text:
                    widget.delete_selection()
                else:
                    widget.do_backspace()
        elif key == SPACE:
            if widget:
                widget.insert_text(" ")
        elif key == SHIFT:
            now = Clock.get_time()
            if self.shifted and now - self._last_shift < CAPS_TAP:
                self.caps, self.shifted = True, True
            elif self.caps:
                self.caps, self.shifted = False, False
            else:
                self.shifted = not self.shifted
            self._last_shift = now
            self._build_rows()
        elif key in (NUMS, SYMS, LETTERS):
            self.page = {NUMS: "123", SYMS: "#+=", LETTERS: "abc"}[key]
            self.shifted = self.caps = False
            self._build_rows()
        elif key == ACTION:
            self.page, self.shifted, self.caps = "abc", False, False
            self.hide()
            if widget:
                if not widget.multiline:
                    widget.dispatch("on_text_validate")
                widget.focus = False
        else:
            if widget:
                widget.insert_text(key.upper() if (self.shifted or self.caps) else key)
            if self.shifted and not self.caps:
                self.shifted = False

    # Old name, kept for anything that called it.
    _press = press


class _Round(Widget):
    """A round icon button (Clear, hide)."""

    def __init__(self, text, colors, size, font, **kw):
        super().__init__(size_hint=(None, None), size=(size, size), **kw)
        self.on_tap = None
        self._color, _ = _round_fill(self, colors["soft"], size / 2.0)
        self._lbl = Label(text=text, font_name="MaterialIcons", font_size=font, color=colors["text"],
                          size=(size, size))
        self.add_widget(self._lbl)
        self.bind(pos=lambda *_: setattr(self._lbl, "pos", self.pos))

    def on_touch_down(self, touch):
        if self.opacity and self.collide_point(*touch.pos):
            touch.grab(self)
            return True
        return False

    def on_touch_up(self, touch):
        if touch.grab_current is not self:
            return False
        touch.ungrab(self)
        if self.collide_point(*touch.pos) and self.on_tap:
            self.on_tap()
        return True


# ── PiTextInput ───────────────────────────────────────────────────────────────

class PiTextInput(TextInput):
    """
    Drop-in replacement for TextInput that shows PiHomeKeyboard on focus
    on the Pi touchscreen.  On macOS the native/system keyboard is used
    normally so physical-keyboard debugging is unaffected.
    """

    _active_input = None   # class-level ref to the currently focused instance

    # When True, remote (phone) entry masks the field on the phone and the
    # field's existing value is never echoed back in the status payload.
    secure = BooleanProperty(False)

    # Optional, for the on-screen keyboard: the field's name, shown small before
    # the text ("MESSAGE"), and the word on its main key ("Send"; default Done).
    # The main key fires on_text_validate on a one-line field, as Enter does.
    kb_label = StringProperty("")
    kb_action = StringProperty("")

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._apply_theme()

    def _apply_theme(self):
        """Theme-aware text/cursor colors so fields are readable in light and
        dark. Instance-level KV (e.g. a row binding foreground_color to a theme
        property) still overrides this."""
        th = Theme()
        self.foreground_color = th.get_color(th.TEXT_PRIMARY)
        self.cursor_color = th.get_color(th.ACCENT_PRIMARY)
        self.hint_text_color = th.get_color(th.TEXT_SECONDARY)

    def on_config_update(self, config=None):
        self._apply_theme()

    def _bind_keyboard(self):
        if _IS_PI:
            return   # suppress Kivy's keyboard on Pi
        super()._bind_keyboard()

    def _unbind_keyboard(self):
        if _IS_PI:
            return
        super()._unbind_keyboard()

    def on_focus(self, instance, value):
        from util.remote_input import REMOTE_INPUT
        if value:
            # Unfocus the previously active PiTextInput so only one field
            # is active at a time.  _bind_keyboard is suppressed on Pi so
            # Kivy can't enforce this for us.
            prev = PiTextInput._active_input
            if prev is not None and prev is not self and prev.focus:
                prev.focus = False
            PiTextInput._active_input = self
            # Publish focus so the phone web client can offer remote entry.
            REMOTE_INPUT.set_focus(self)
            if not _IS_PI:
                return   # macOS uses Kivy's native keyboard
            Clock.schedule_once(lambda dt: _get_keyboard().show(self), 0)
        else:
            if PiTextInput._active_input is self:
                PiTextInput._active_input = None
            REMOTE_INPUT.clear_focus(self)
            if not _IS_PI:
                return
            Clock.schedule_once(self._maybe_hide, 0.06)

    def on_touch_up(self, touch):
        result = super().on_touch_up(touch)
        if _IS_PI and self.collide_point(*touch.pos) and self.focus:
            # Field was already focused — on_focus won't fire again,
            # so show the keyboard explicitly on each tap.
            Clock.schedule_once(lambda dt: _get_keyboard().show(self), 0)
        return result

    def _maybe_hide(self, dt):
        kb = _get_keyboard()
        if kb.target is self:
            kb.hide()


# ── Singleton management ──────────────────────────────────────────────────────

_keyboard_instance: PiHomeKeyboard = None


def _get_keyboard() -> PiHomeKeyboard:
    global _keyboard_instance
    if _keyboard_instance is None:
        _keyboard_instance = PiHomeKeyboard()
        # Defer adding to Window until after the current frame so that
        # build() has returned its root widget first (z-order matters).
        # show() may already have added it in the meantime (first use).
        Clock.schedule_once(_attach_keyboard, 0)
    return _keyboard_instance


def _attach_keyboard(dt):
    if _keyboard_instance is not None and _keyboard_instance.parent is None:
        Window.add_widget(_keyboard_instance)


def ensure_keyboard_attached():
    """
    No-op kept for API compatibility — lazy creation on first show() is
    sufficient and avoids z-order / dp-metric issues at startup.
    """
    pass
