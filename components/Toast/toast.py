"""Toasts: dark glass pills that stack at the bottom of the screen.

``ToastStack`` is the one instance the app owns (``PiHome.toast``). Anything
that calls :func:`util.helpers.toast` or sends the ``toast`` event ends up in
:meth:`ToastStack.show`. Which toasts are on screen, and in what order, is
decided by :class:`components.Toast.toastmodel.ToastQueue`; this module only
draws it.

Placement: on Home the stack sits right-aligned just above the context strip,
clear of the clock; on every other screen it sits bottom centre. Up to three
show at once, newest in front, older ones peeking out behind it. A toast that
is already showing bumps a count ("x3") instead of stacking again. Touching the
stack dismisses the front toast.

Optional extras (all from the ``toast`` event or ``toast(..., **extras)``):
``title`` (a small key line), ``icon`` (a MaterialIcons name), ``id`` (the same
id updates that toast in place), ``progress`` (0-100 or "spin"), ``action`` +
``event`` (a button that fires the event), and ``keep`` (also file it in the
Notification Center).
"""

import threading

from kivy.animation import Animation
from kivy.clock import Clock
from kivy.core.text import Label as CoreLabel
from kivy.lang import Builder
from kivy.metrics import dp, sp
from kivy.properties import ColorProperty, NumericProperty, StringProperty, BooleanProperty
from kivy.uix.widget import Widget

from components.Toast.toastmodel import ToastQueue, ToastSpec, TONE_ICONS
from theme.theme import Theme

Builder.load_file("./components/Toast/toast.kv")

HOME_SCREEN = "_home"

PILL_H = dp(50)
TALL_H = dp(60)        # with a title line or a progress bar
FONT_SIZE = sp(14.5)
PAD_L = dp(10)         # left edge to the icon circle
ICON = dp(30)          # icon circle
GAP = dp(12)
PAD_R = dp(18)
PAD_R_ACTION = dp(8)   # an action button sits closer to the edge
ACTION_PAD = dp(14)    # inside the action button, each side
ACTION_H = dp(34)
TITLE_SIZE = sp(10.5)
ACTION_SIZE = sp(13.5)
BADGE_GAP = dp(8)
MIN_W = dp(200)
MAX_W = dp(560)        # other screens
MAX_W_HOME = dp(470)   # on Home: right-aligned, must clear the clock

EDGE = dp(16)          # from the screen edge
HOME_BOTTOM = dp(92)   # on Home: above the context strip
PEEK = dp(9)           # how far each older toast shows above the one in front
SHRINK = 0.05          # each older toast is this much narrower
BACK_OPACITY = (1.0, 0.78, 0.5)

ENTER_S = 0.28
MOVE_S = 0.22
LEAVE_S = 0.22

# The glass stays dark in both themes, like the Home chips.
GLASS = [0.11, 0.11, 0.12, 0.95]
GLASS_BORDER = [1, 1, 1, 0.10]


def tone_colors():
    """Tone colours lifted toward white so they read on the dark glass."""
    th = Theme()

    def lift(token):
        r, g, b = th.get_color(token)[:3]
        return [r + (1 - r) * 0.4, g + (1 - g) * 0.4, b + (1 - b) * 0.4, 1]

    return {
        "info": lift(th.ALERT_INFO),
        "success": lift(th.ALERT_SUCCESS),
        "warning": lift(th.ALERT_WARNING),
        "error": lift(th.ALERT_DANGER),
    }


TEXT_FONT = "NunitoSemiBold"
BADGE_FONT = "NunitoExtraBold"


def _text_width(text, font=TEXT_FONT, size=FONT_SIZE):
    label = CoreLabel(text=text, font_name=font, font_size=size)
    label.refresh()
    return label.texture.size[0] if label.texture else 0


class Toast(Widget):
    """One pill. Its position, size and depth are set by the stack."""

    text = StringProperty("")
    icon = StringProperty(TONE_ICONS["info"])
    count_text = StringProperty("")
    title = StringProperty("")
    action_text = StringProperty("")
    action_width = NumericProperty(0)
    progress = NumericProperty(0)          # 0..1 for a numeric progress bar
    has_progress = BooleanProperty(False)  # numeric bar shown
    spinning = BooleanProperty(False)      # any progress: a spinner replaces the icon
    spin = NumericProperty(0)              # spinner angle, degrees
    tone_color = ColorProperty([1, 1, 1, 1])
    fill_color = ColorProperty(GLASS)
    border_color = ColorProperty(GLASS_BORDER)
    text_color = ColorProperty([1, 1, 1, 1])

    frac = NumericProperty(1.0)          # timer line, 1 -> 0
    has_timer = BooleanProperty(True)
    content_alpha = NumericProperty(1.0)  # 0 while behind another toast
    text_width = NumericProperty(0)      # room left for the message

    def __init__(self, spec, tones, **kwargs):
        super().__init__(**kwargs)
        self.size_hint = (None, None)
        self.spec = spec
        self.opacity = 0
        self._running = False
        self._spin_ev = None
        self.apply(spec, tones)

    # ── content ──

    def apply(self, spec, tones):
        self.spec = spec
        self.text = spec.message
        self.title = spec.title
        self.icon = spec.glyph or TONE_ICONS.get(spec.tone, TONE_ICONS["info"])
        self.tone_color = tones.get(spec.tone, tones["info"])
        self.count_text = ("x%d" % spec.count) if spec.count > 1 else ""
        self.action_text = spec.action
        self.has_progress = isinstance(spec.progress, float)
        self.progress = (spec.progress / 100.0) if self.has_progress else 0
        self.spinning = spec.progress is not None
        self.has_timer = spec.timeout > 0 and spec.progress is None
        self._sync_spin()

    @property
    def pill_height(self):
        return TALL_H if (self.title or self.has_progress) else PILL_H

    def natural_width(self, max_w):
        fixed = PAD_L + ICON + GAP + (PAD_R_ACTION if self.action_text else PAD_R)
        if self.count_text:
            fixed += BADGE_GAP + _text_width(self.count_text, font=BADGE_FONT, size=sp(11.5)) + dp(14)
        if self.action_text:
            self.action_width = _text_width(self.action_text, font=BADGE_FONT, size=ACTION_SIZE) + 2 * ACTION_PAD
            fixed += BADGE_GAP + self.action_width
        else:
            self.action_width = 0
        text = _text_width(self.text)
        if self.title:
            text = max(text, _text_width(self.title, font=BADGE_FONT, size=TITLE_SIZE) * 1.08)
        want = fixed + text + dp(2)
        width = max(MIN_W, min(max_w, want))
        self.text_width = max(dp(40), width - fixed)
        return width

    def action_hit(self, pos):
        if not self.action_text:
            return False
        x, y = pos
        left = self.right - PAD_R_ACTION - self.action_width
        return left - dp(6) <= x <= self.right and self.y <= y <= self.top

    # ── spinner ──

    def _sync_spin(self):
        if self.spinning and self.parent is not None:
            if self._spin_ev is None:
                self._spin_ev = Clock.schedule_interval(self._turn, 1 / 30.0)
        elif self._spin_ev is not None:
            self._spin_ev.cancel()
            self._spin_ev = None

    def _turn(self, dt):
        self.spin = (self.spin + 330 * dt) % 360

    def on_parent(self, *_):
        self._sync_spin()

    # ── timer ──

    def start_timer(self, restart=False):
        """Run (or resume) the countdown; only the front toast runs one."""
        if not self.has_timer:
            return
        if restart:
            self.stop_timer()
            self.frac = 1.0
        if self._running:
            return
        # A toast that waited behind others gets at least a moment once in front.
        remaining = max(self.frac * self.spec.timeout, min(2.5, self.spec.timeout))
        self.frac = min(1.0, remaining / self.spec.timeout)
        anim = Animation(frac=0, d=remaining)
        anim.bind(on_complete=self._timer_done)
        self._running = True
        anim.start(self)

    def stop_timer(self):
        Animation.cancel_all(self, "frac")
        self._running = False

    def _timer_done(self, *_):
        if not self._running:
            return
        self._running = False
        if self.parent is not None:
            self.parent.dismiss(self.spec.key)


class ToastStack(Widget):
    """Owns the toasts on screen. Mounted on the app's root layout while any show."""

    def __init__(self, app_layout=None, **kwargs):
        super().__init__(**kwargs)
        self.size_hint = (None, None)
        self.size = (0, 0)
        self.queue = ToastQueue()
        self.toasts = {}          # spec.key -> Toast
        self._layout = app_layout
        self._tones = tone_colors()
        self._watching = False
        self._touch = None

    # ── public ──

    def show(self, message, level="info", timeout=None, **extras):
        """Show a toast. Safe from any thread; returns True once scheduled.

        *extras*: title, icon, id, progress, action, event, keep (see the module doc).
        """
        if threading.current_thread() is not threading.main_thread():
            Clock.schedule_once(lambda dt: self._show(message, level, timeout, extras), 0)
        else:
            self._show(message, level, timeout, extras)
        return True

    def dismiss_id(self, toast_id):
        """Dismiss the toast shown with this id. False when none is showing."""
        spec = self.queue.find(toast_id)
        return self.dismiss(spec.key) if spec is not None else False

    def ids_showing(self):
        return [s.id for s in self.queue.items if s.id]

    def dismiss(self, key=None):
        """Dismiss one toast (the front one when *key* is None)."""
        if key is None:
            front = self.queue.front
            if front is None:
                return False
            key = front.key
        if not self.queue.remove(key):
            return False
        toast = self.toasts.pop(key, None)
        if toast is not None:
            self._leave(toast)
        self._arrange()
        return True

    def clear(self):
        for spec in list(self.queue.items):
            self.dismiss(spec.key)

    # ── internals ──

    def _show(self, message, level, timeout, extras=None):
        extras = {k: v for k, v in (extras or {}).items()
                  if k in ("title", "icon", "id", "progress", "action", "event", "keep")}
        spec = ToastSpec(message, level, timeout, **extras)
        if not spec.message:
            return
        self._tones = tone_colors()
        self._mount()
        shown, dropped = self.queue.push(spec)
        for old in dropped:
            toast = self.toasts.pop(old.key, None)
            if toast is not None:
                self._leave(toast)
        if spec.keep and (shown is spec or shown.id):
            self._file(shown)
        if shown is spec:
            toast = Toast(spec, self._tones)
            self.toasts[spec.key] = toast
            self.add_widget(toast, index=len(self.children))   # drawn behind the rest
            self._arrange(entering=toast)
        else:
            toast = self.toasts[shown.key]
            toast.apply(shown, self._tones)
            toast.stop_timer()
            toast.frac = 1.0
            self._arrange()

    def _file(self, spec):
        """``keep``: also file the toast in the Notification Center, quietly."""
        try:
            from composites.Notifications.notificationcenter import NOTIFICATION_CENTER
            NOTIFICATION_CENTER.add({
                "id": ("toast-" + spec.id) if spec.id else None,
                "title": spec.title.title() if spec.title else spec.message,
                "description": spec.message if spec.title else "",
                "level": spec.tone,
                "event": spec.event,
                "action": spec.action or None,
            }, quiet=True)
        except Exception as e:
            from util.phlog import PIHOME_LOGGER
            PIHOME_LOGGER.error("Toast: could not keep it in the Notification Center: {}".format(e))

    def _run_action(self, spec):
        event = spec.event
        self.dismiss(spec.key)
        if not event:
            return

        def fire():
            try:
                from events.pihomeevent import PihomeEventFactory
                PihomeEventFactory.create_event_from_dict(dict(event)).execute_safe()
            except Exception as e:
                from util.phlog import PIHOME_LOGGER
                PIHOME_LOGGER.error("Toast: action event failed: {}".format(e))

        threading.Thread(target=fire, daemon=True, name="toast-action").start()

    def _mount(self):
        layout = self._layout
        if layout is None:
            from util.helpers import get_app
            layout = get_app().layout
            self._layout = layout
        if self.parent is None:
            layout.add_widget(self)
        elif layout.children and layout.children[0] is not self:
            # Something was mounted above us since: come back on top.
            layout.remove_widget(self)
            layout.add_widget(self)
        if not self._watching:
            try:
                from interface.pihomescreenmanager import PIHOME_SCREEN_MANAGER
                PIHOME_SCREEN_MANAGER.bind(current=lambda *_: self._arrange())
            except Exception:
                pass
            self._watching = True

    def _unmount(self):
        if self.parent is not None and not self.queue.items and not self.children:
            self.parent.remove_widget(self)

    def _on_home(self):
        try:
            from interface.pihomescreenmanager import PIHOME_SCREEN_MANAGER
            return PIHOME_SCREEN_MANAGER.current == HOME_SCREEN
        except Exception:
            return False

    def _anchor(self):
        """(x_of(width), bottom, max_width) for the current screen."""
        screen_w = self._layout.width if self._layout is not None else dp(800)
        if self._on_home():
            return (lambda w: screen_w - EDGE - w), HOME_BOTTOM, MAX_W_HOME
        return (lambda w: (screen_w - w) / 2.0), EDGE, min(MAX_W, screen_w - 2 * EDGE)

    def _arrange(self, entering=None):
        if not self.queue.items:
            return
        x_of, bottom, max_w = self._anchor()
        front_w = None
        for depth, spec in enumerate(self.queue.items):
            toast = self.toasts.get(spec.key)
            if toast is None:
                continue
            natural = toast.natural_width(max_w)
            if depth == 0:
                front_w, front_h = natural, toast.pill_height
                width, height = natural, front_h
            else:
                scale = 1 - SHRINK * depth
                width, height = front_w * scale, front_h * scale
            target = dict(
                x=x_of(width),
                y=bottom + PEEK * depth + (front_h - height),
                width=width,
                height=height,
                opacity=BACK_OPACITY[min(depth, len(BACK_OPACITY) - 1)],
                content_alpha=1.0 if depth == 0 else 0.0,
            )
            # Draw order: the front toast last (on top)
            self.remove_widget(toast)
            self.add_widget(toast, index=depth)
            Animation.cancel_all(toast, "x", "y", "width", "height", "opacity", "content_alpha")
            if toast is entering:
                toast.pos = (target["x"], target["y"] - dp(16))
                toast.size = (target["width"], target["height"])
                toast.content_alpha = target["content_alpha"]
                Animation(t="out_cubic", d=ENTER_S, **target).start(toast)
            else:
                Animation(t="out_cubic", d=MOVE_S, **target).start(toast)
            if depth == 0:
                toast.start_timer(restart=toast is entering)
            else:
                toast.stop_timer()

    def _leave(self, toast):
        toast.stop_timer()
        toast.spinning = False
        toast._sync_spin()
        Animation.cancel_all(toast)
        anim = Animation(opacity=0, y=toast.y - dp(10), t="out_cubic", d=LEAVE_S)
        anim.bind(on_complete=lambda *_: self._remove(toast))
        anim.start(toast)

    def _remove(self, toast):
        if toast.parent is self:
            self.remove_widget(toast)
        self._unmount()

    # ── touch: anywhere on the stack dismisses the front toast ──

    def _hit(self, touch):
        return any(t.collide_point(*touch.pos) for t in self.toasts.values())

    def on_touch_down(self, touch):
        if self.queue.items and self._hit(touch):
            touch.grab(self)
            self._touch = touch.uid
            return True
        return False

    def on_touch_move(self, touch):
        return touch.grab_current is self

    def on_touch_up(self, touch):
        if touch.grab_current is self:
            touch.ungrab(self)
            if self._touch == touch.uid:
                self._touch = None
                front = self.queue.front
                toast = self.toasts.get(front.key) if front else None
                if toast is not None and front.action and toast.action_hit(touch.pos):
                    self._run_action(front)
                else:
                    self.dismiss()
            return True
        return False
