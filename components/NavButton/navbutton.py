"""The top-left corner button, in place of the old hamburger.

* On Home: a glass "Apps" pill that opens the app menu (and closes it again).
* On any other screen: a Back chevron. Tap goes back (Home when there's no
  history); hold opens the switcher (Home, recent apps, All apps).

It keeps the hamburger's 40dp corner on screens, so no screen's header changes.
Drawn at the app root: Lines are width 1 only.
"""

from kivy.animation import Animation
from kivy.clock import Clock
from kivy.core.window import Window
from kivy.lang import Builder
from kivy.metrics import dp
from kivy.properties import BooleanProperty, ColorProperty, NumericProperty, StringProperty
from kivy.uix.widget import Widget

from theme.theme import Theme

Builder.load_file("./components/NavButton/navbutton.kv")

HOME_ID = "_home"
HOLD_SECONDS = 0.45
_HIT_PAD = dp(8)          # a little extra all round, for fingers


class NavButton(Widget):
    kind = StringProperty("apps")         # apps | close | back
    menu_mode = StringProperty("")        # mirrors AppMenu.mode: "" | menu | switcher
    screen = StringProperty(HOME_ID)
    pressed = NumericProperty(0)
    text_color = ColorProperty(Theme().get_color(Theme().TEXT_PRIMARY))
    _disabled = BooleanProperty(False)

    # Callbacks, set by main.py.
    on_apps = None      # open the menu
    on_close = None     # close the menu / switcher
    on_back = None      # go back
    on_hold = None      # open the switcher

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.size_hint = (None, None)
        self._hold_ev = None
        self._held = False
        self._apply_theme()
        self._place()
        self.bind(screen=self._update_kind, menu_mode=self._update_kind, parent=self._on_parent)
        Window.bind(size=lambda *_: self._place())

    def _on_parent(self, _inst, parent):
        # Follow the app layout's size: at construction the window may not have
        # its final size yet.
        if parent is not None:
            parent.bind(size=lambda *_: self._place())
        self._place()

    # Compatibility with the old Hamburger API.
    @property
    def is_open(self):
        return self.menu_mode == "menu"

    @is_open.setter
    def is_open(self, value):
        if not value:
            self.menu_mode = ""

    def _apply_theme(self):
        th = Theme()
        self.text_color = th.get_color(th.TEXT_PRIMARY)

    def on_config_update(self, config=None):
        self._apply_theme()

    def _update_kind(self, *_):
        if self.menu_mode == "menu":
            self.kind = "close"
        elif self.screen == HOME_ID and self.menu_mode != "switcher":
            self.kind = "apps"
        else:
            self.kind = "back"

    def on_kind(self, *_):
        self._place()

    def _place(self, *_):
        H = self.parent.height if self.parent is not None else Window.height
        if self.kind == "back":
            self.size = (dp(40), dp(40))
            self.pos = (dp(10), H - dp(47))
        else:
            self.size = (dp(104), dp(44))
            self.pos = (dp(16), H - dp(14) - dp(44))

    def disable(self):
        self._disabled = True
        Animation.cancel_all(self, "opacity")
        Animation(opacity=0, t="linear", d=0.15).start(self)

    def enable(self):
        self._disabled = False
        Animation.cancel_all(self, "opacity")
        Animation(opacity=1, t="linear", d=0.2).start(self)

    # ── Touch ───────────────────────────────────────────────────────────────

    def _hit(self, pos):
        x, y = pos
        return (self.x - _HIT_PAD <= x <= self.right + _HIT_PAD
                and self.y - _HIT_PAD <= y <= self.top + _HIT_PAD)

    def on_touch_down(self, touch):
        if self._disabled or self.opacity < 0.5 or not self._hit(touch.pos):
            return False
        touch.grab(self)
        self.pressed = 1
        self._held = False
        if self.kind == "back" and self.menu_mode != "switcher":
            self._hold_ev = Clock.schedule_once(self._hold, HOLD_SECONDS)
        return True

    def _hold(self, *_):
        self._hold_ev = None
        self._held = True
        self.pressed = 0
        if self.on_hold:
            self.on_hold()

    def on_touch_move(self, touch):
        return touch.grab_current is self

    def on_touch_up(self, touch):
        if touch.grab_current is not self:
            return False
        touch.ungrab(self)
        self.pressed = 0
        if self._hold_ev is not None:
            self._hold_ev.cancel()
            self._hold_ev = None
        if self._held or not self._hit(touch.pos):
            return True
        if self.menu_mode:
            cb = self.on_close
        elif self.kind == "apps":
            cb = self.on_apps
        else:
            cb = self.on_back
        if cb:
            Clock.schedule_once(lambda dt: cb(), 0)
        return True
