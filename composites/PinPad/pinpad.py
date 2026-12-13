"""The PIN gate for screens whose manifest says ``requires_pin`` (board B).

Full screen, split: on the left what is locked and the PIN dots, on the right
big keys. It checks on the last digit, has Cancel, and works with the knob
(turn moves a highlight across the keys, press presses it).

Mounted inside the current screen by ``PihomeScreenManager.goto``, which also
sends it the knob while it is up.
"""

from kivy.animation import Animation
from kivy.clock import Clock
from kivy.lang import Builder
from kivy.metrics import dp, sp
from kivy.properties import BooleanProperty, ColorProperty, NumericProperty, StringProperty
from kivy.uix.behaviors import ButtonBehavior
from kivy.uix.floatlayout import FloatLayout
from kivy.uix.label import Label
from kivy.uix.widget import Widget

from composites.PinPad.pinlogic import KEYS, OK, WRONG, PinEntry, knob_focus
from theme.theme import Theme

Builder.load_file("./composites/PinPad/pinpad.kv")

GLYPH_DELETE = ""


class PinKey(ButtonBehavior, Label):
    fill = ColorProperty([1, 1, 1, 0.07])
    under = ColorProperty([0.1, 0.1, 0.1, 1])
    accent = ColorProperty([1, 0.6, 0.4, 1])
    focused = BooleanProperty(False)
    plain = BooleanProperty(False)     # Cancel and Delete: no fill


class PinDot(Widget):
    filled = BooleanProperty(False)
    fill_color = ColorProperty([1, 0.6, 0.4, 1])
    ring_color = ColorProperty([1, 1, 1, 0.45])
    hole_color = ColorProperty([0.1, 0.1, 0.1, 1])


class PinPad(FloatLayout):
    bg_color = ColorProperty([0.09, 0.1, 0.11, 1])
    text_color = ColorProperty([1, 1, 1, 1])
    muted_color = ColorProperty([1, 1, 1, 0.65])
    accent_color = ColorProperty([1, 0.6, 0.4, 1])
    danger_color = ColorProperty([1, 0.61, 0.56, 1])
    success_color = ColorProperty([0.66, 0.88, 0.71, 1])
    divider_color = ColorProperty([1, 1, 1, 0.06])

    locked_text = StringProperty("LOCKED")
    title = StringProperty("Enter your PIN")
    state = StringProperty("idle")         # idle | wrong | ok
    shake_x = NumericProperty(0)

    def __init__(self, pin="", label="", on_enter=None, on_cancel=None, **kwargs):
        super().__init__(**kwargs)
        self.entry = PinEntry(pin)
        self._on_enter = on_enter
        self._on_cancel = on_cancel
        self._focus = None
        self._done = False
        self.locked_text = ("%s is locked" % label).upper() if label else "LOCKED"
        self._apply_theme()
        self._build()
        self.opacity = 0

    def _apply_theme(self):
        th = Theme()
        self.bg_color = list(th.get_color(th.BACKGROUND_PRIMARY))[:3] + [1]
        self.text_color = th.get_color(th.TEXT_PRIMARY)
        self.muted_color = th.get_color(th.TEXT_SECONDARY)
        self.accent_color = th.get_color(th.ACCENT_PRIMARY)
        self.danger_color = th.get_color(th.ALERT_DANGER)
        self.success_color = th.get_color(th.ALERT_SUCCESS)
        self.divider_color = list(self.text_color[:3]) + [0.08]

    def _build(self):
        ink = self.text_color
        key_fill = list(ink[:3]) + [0.08]
        grid = self.ids.key_grid
        grid.clear_widgets()
        self._keys = []
        for k in KEYS:
            if k == "cancel":
                w = PinKey(text="Cancel", font_size=sp(16), plain=True, color=self.muted_color)
            elif k == "delete":
                w = PinKey(text=GLYPH_DELETE, font_name="MaterialIcons", font_size=sp(28),
                           plain=True, color=self.muted_color)
            else:
                w = PinKey(text=k, font_size=sp(28), color=ink)
            w.fill = key_fill
            w.under = self.bg_color
            w.accent = self.accent_color
            w.bind(on_release=lambda _w, key=k: self.press(key))
            grid.add_widget(w)
            self._keys.append(w)
        dots = self.ids.dots
        dots.clear_widgets()
        self._dots = []
        for _ in range(self.entry.length):
            d = PinDot(fill_color=self.accent_color, ring_color=list(ink[:3]) + [0.45],
                       hole_color=self.bg_color)
            dots.add_widget(d)
            self._dots.append(d)

    def _refresh_dots(self, color=None):
        n = len(self.entry.code)
        for i, d in enumerate(self._dots):
            d.filled = i < n
            d.fill_color = color or self.accent_color

    # ── Showing ──

    def show(self):
        Animation(opacity=1, d=0.18).start(self)

    def _close(self, then=None):
        self._done = True

        def finish(*_):
            if self.parent is not None:
                self.parent.remove_widget(self)
        if then:
            then()
        anim = Animation(opacity=0, d=0.2)
        anim.bind(on_complete=finish)
        anim.start(self)

    # ── Keys ──

    def press(self, key):
        if self._done:
            return
        if key == "cancel":
            self._close(self._on_cancel)
            return
        if key == "delete":
            self.entry.delete()
            self.state, self.title = "idle", "Enter your PIN"
            self._refresh_dots()
            return
        result = self.entry.add(key)
        if self.state == "wrong":
            self.state, self.title = "idle", "Enter your PIN"
        self._refresh_dots()
        if result == OK:
            self.state, self.title = "ok", "Unlocked"
            self._done = True
            self._refresh_dots(self.success_color)
            Clock.schedule_once(lambda dt: self._unlock(), 0.25)
        elif result == WRONG:
            self._wrong()

    def _unlock(self):
        self._done = False
        self._close(self._on_enter)

    def _wrong(self):
        self.state, self.title = "wrong", "Not quite. Try again"
        for d in self._dots:
            d.filled = True
            d.fill_color = self.danger_color
        Animation.cancel_all(self, "shake_x")
        shake = (Animation(shake_x=dp(12), d=0.05) + Animation(shake_x=-dp(10), d=0.06)
                 + Animation(shake_x=dp(7), d=0.06) + Animation(shake_x=-dp(4), d=0.05)
                 + Animation(shake_x=0, d=0.05))
        shake.bind(on_complete=lambda *_: self._refresh_dots())
        shake.start(self)

    # ── Knob (sent here by the screen manager) ──

    def knob_turn(self, direction):
        self._focus = knob_focus(self._focus, direction)
        for i, k in enumerate(self._keys):
            k.focused = i == self._focus

    def knob_press(self):
        if self._focus is None:
            self.knob_turn(0)
            return
        self.press(KEYS[self._focus])

    # ── Touch: the gate takes every touch ──

    def on_touch_down(self, touch):
        super().on_touch_down(touch)
        return True

    def on_touch_move(self, touch):
        super().on_touch_move(touch)
        return True

    def on_touch_up(self, touch):
        super().on_touch_up(touch)
        return True
