"""Arrival banner (home concepts board K4).

A new notification slides a banner down at the top left for a few seconds, on
any screen, then it folds back into the bell. Tap the banner to open the
notification popover on Home; tap Open to run the notification's action; swipe
up to dismiss it early (the notification stays in the bell).

Mounted at the app root (like the toast) rather than inside Home, so it shows
on every screen. It holds no ScrollView, so the Pi's root-level stencil issue
(see main.py) does not apply.
"""

from kivy.animation import Animation
from kivy.app import App
from kivy.clock import Clock
from kivy.lang import Builder
from kivy.metrics import dp
from kivy.properties import ColorProperty, NumericProperty, StringProperty
from kivy.uix.floatlayout import FloatLayout

from composites.Notifications import notifview as nv
from composites.Notifications.notificationcenter import level_color  # registers PopButton
from theme.theme import Theme
from util.phlog import PIHOME_LOGGER

Builder.load_file("./composites/Notifications/notificationbanner.kv")

SHOW_SECONDS = 6.0


class NotificationBanner(FloatLayout):
    show_t = NumericProperty(0)       # slide/fade 0..1
    progress = NumericProperty(1)     # countdown line, 1 -> 0
    title = StringProperty("")
    desc = StringProperty("")
    glyph = StringProperty(nv.DEFAULT_GLYPH)
    icon = StringProperty("")
    action = StringProperty("")
    tone = ColorProperty([1, 1, 1, 1])

    _th = Theme()
    card_color = ColorProperty(_th.get_color(_th.BACKGROUND_PRIMARY))
    text_color = ColorProperty(_th.get_color(_th.TEXT_PRIMARY))
    muted_color = ColorProperty(_th.get_color(_th.TEXT_SECONDARY))
    accent_color = ColorProperty(_th.get_color(_th.ACCENT_PRIMARY))

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.size_hint = (None, None)
        self._nid = None
        self._hide_ev = None
        self._touch_start = None

    def _apply_theme(self):
        th = Theme()
        self.card_color = th.get_color(th.BACKGROUND_PRIMARY)
        self.text_color = th.get_color(th.TEXT_PRIMARY)
        self.muted_color = th.get_color(th.TEXT_SECONDARY)
        self.accent_color = th.get_color(th.ACCENT_PRIMARY)

    # ── show / hide ─────────────────────────────────────────────────────────────

    def show(self, n):
        app = App.get_running_app()
        layout = getattr(app, "layout", None)
        if layout is None:
            return
        self._apply_theme()
        self._nid = n.get("id")
        self.title = n.get("title", "") or ""
        self.desc = n.get("description", "") or ""
        self.glyph = nv.glyph_of(n)
        self.icon = n.get("icon") or ""
        self.action = nv.action_label(n)
        self.tone = level_color(n)
        # Topmost: (re)add as the root layout's last child.
        if self.parent is not None:
            self.parent.remove_widget(self)
        layout.add_widget(self)
        Animation.cancel_all(self)
        Animation(show_t=1, t="out_cubic", d=0.28).start(self)
        self.progress = 1
        Animation(progress=0, d=SHOW_SECONDS).start(self)
        if self._hide_ev is not None:
            self._hide_ev.cancel()
        self._hide_ev = Clock.schedule_once(lambda dt: self.hide(), SHOW_SECONDS)

    def hide(self):
        if self._hide_ev is not None:
            self._hide_ev.cancel()
            self._hide_ev = None
        if self.parent is None:
            return
        Animation.cancel_all(self)
        anim = Animation(show_t=0, t="in_quad", d=0.2)
        anim.bind(on_complete=lambda *_: self._detach())
        anim.start(self)

    def _detach(self):
        if self.show_t == 0 and self.parent is not None:
            self.parent.remove_widget(self)

    # ── actions ─────────────────────────────────────────────────────────────────

    def _center(self):
        from composites.Notifications.notificationcenter import NOTIFICATION_CENTER
        return NOTIFICATION_CENTER

    def do_action(self):
        nc = self._center()
        n = nc.get(self._nid)
        self.hide()
        if n is not None:
            nc.run_action(n)

    def open_in_home(self):
        """Banner body tapped: show this notification at the front of the popover."""
        nid = self._nid
        self.hide()
        try:
            from interface.pihomescreenmanager import PIHOME_SCREEN_MANAGER
            delay = 0
            if PIHOME_SCREEN_MANAGER.current != "_home":
                PIHOME_SCREEN_MANAGER.goto("_home")
                delay = 0.6           # let the transition finish first
            Clock.schedule_once(lambda dt: self._center().open_panel(nid), delay)
        except Exception as e:
            PIHOME_LOGGER.error(f"NotificationBanner: open failed: {e}")

    # ── touch: tap = open, swipe up = dismiss, Open button = action ─────────────

    def on_touch_down(self, touch):
        if self.show_t < 0.5 or not self.collide_point(*touch.pos):
            return False
        if self.ids.open_btn.opacity > 0 and self.ids.open_btn.collide_point(*touch.pos):
            return super().on_touch_down(touch)
        touch.grab(self)
        self._touch_start = touch.pos
        return True

    def on_touch_move(self, touch):
        if touch.grab_current is self:
            if self._touch_start and touch.y - self._touch_start[1] > dp(16):
                self._touch_start = None      # swiped up: dismiss, no tap
                self.hide()
            return True
        return super().on_touch_move(touch)

    def on_touch_up(self, touch):
        if touch.grab_current is self:
            touch.ungrab(self)
            if self._touch_start is not None:
                self._touch_start = None
                self.open_in_home()
            return True
        return super().on_touch_up(touch)


NOTIFICATION_BANNER = NotificationBanner()
