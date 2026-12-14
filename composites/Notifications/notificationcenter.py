import json
import os
import threading
import time
import uuid

from kivy.animation import Animation
from kivy.clock import Clock
from kivy.lang import Builder
from kivy.properties import (BooleanProperty, ColorProperty, NumericProperty,
                             StringProperty)
from kivy.uix.behaviors import ButtonBehavior
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.button import Button
from kivy.uix.floatlayout import FloatLayout

# Imported so <NetworkImage> registers in the Factory for the kv icon tile.
from components.Image.networkimage import NetworkImage  # noqa: F401
from composites.Notifications import notifview as nv
from services.audio.sfx import SFX
from theme.theme import Theme
from util.configuration import CONFIG
from util.phlog import PIHOME_LOGGER

_FILE = "cache/notifications.json"

_LEVEL_TOKENS = {
    "info":    Theme.ALERT_INFO,
    "warning": Theme.ALERT_WARNING,
    "error":   Theme.ALERT_DANGER,
    "success": Theme.ALERT_SUCCESS,
}


def level_color(n):
    th = Theme()
    return th.get_color(_LEVEL_TOKENS[nv.level_of(n)])


class PopButton(Button):
    """Pill button used in the popover (fill + ink colours set from kv)."""
    fill = ColorProperty([1, 1, 1, 0.1])
    ink = ColorProperty([1, 1, 1, 1])


class PopRow(ButtonBehavior, BoxLayout):
    """One-line row under the popover's front card. Tap brings it to the front."""
    title = StringProperty("")
    age = StringProperty("")
    tone = ColorProperty([1, 1, 1, 1])
    bg = ColorProperty([0, 0, 0, 1])
    ink = ColorProperty([1, 1, 1, 1])
    muted = ColorProperty([1, 1, 1, 0.6])
    select_cb = None

    def on_release(self):
        if self.select_cb:
            self.select_cb()


Builder.load_file("./composites/Notifications/notificationcenter.kv")


class NotificationCenter(FloatLayout):
    """Notification center: a top-right bell badge that opens a popover stack
    (front card + one-line rows) under it. New arrivals also show the app-wide
    NOTIFICATION_BANNER (notificationbanner.py).

    Owns the notification model and its persistence (``cache/notifications.json``)
    in addition to its UI — mirrors the ``TIMER_DRAWER`` precedent. Mounted once
    into the root FloatLayout in ``main.py`` and exposed as the module-level
    singleton ``NOTIFICATION_CENTER``.
    """

    count       = NumericProperty(0)
    count_label = StringProperty("")
    panel_open  = BooleanProperty(False)

    # Animated layout drivers (KV binds to these).
    pop_t       = NumericProperty(0)     # popover reveal 0..1
    dim_opacity = NumericProperty(0)
    # Popover front card (the selected notification)
    front_title  = StringProperty("")
    front_desc   = StringProperty("")
    front_time   = StringProperty("")
    front_glyph  = StringProperty(nv.DEFAULT_GLYPH)
    front_icon   = StringProperty("")
    front_action = StringProperty("")
    front_tone   = ColorProperty([1, 1, 1, 1])
    layers       = NumericProperty(0)    # peeking layers behind the card (0-2)
    more_text    = StringProperty("")
    badge_scale = NumericProperty(1.0)   # drives the badge "pop" on reveal
    # 0..1 while the bell is shown; Home slides the weather pill left by it.
    bell_t      = NumericProperty(0)
    # 0..1 while the host hides the bell under its own top sheet (suppress()).
    suppress_t  = NumericProperty(0)
    # Same glass as the Home weather pill, so the two read as one row.
    glass_color        = ColorProperty((0.08, 0.09, 0.10, 0.55))
    glass_border_color = ColorProperty((1, 1, 1, 0.16))

    # ── palette (pulled from the active theme at init) ──────────────────────────
    bg_color     = ColorProperty(Theme().get_color(Theme().BACKGROUND_PRIMARY))
    header_color = ColorProperty(Theme().get_color(Theme().BACKGROUND_SECONDARY))
    text_color   = ColorProperty(Theme().get_color(Theme().TEXT_PRIMARY))
    muted_color  = ColorProperty(Theme().get_color(Theme().TEXT_SECONDARY))
    accent_color = ColorProperty(Theme().get_color(Theme().ACCENT_PRIMARY))
    danger_color = ColorProperty(Theme().get_color(Theme().BUTTON_DANGER))
    row_bg_color = ColorProperty(Theme().get_color(Theme().BACKGROUND_SURFACE))
    surface_color = ColorProperty(Theme().get_color(Theme().BACKGROUND_SURFACE))
    # Matches the Weather widget's card/pill surface so the bell badge is
    # visually consistent with the rest of the UI (theme-adaptive; applied in
    # _apply_theme()).
    card_color        = ColorProperty(Theme().get_color(Theme().BACKGROUND_SURFACE))
    card_border_color = ColorProperty(Theme().get_color(Theme().BACKGROUND_BORDER))

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.size_hint = (1, 1)
        self.pos = (0, 0)
        self._notifications = []          # list of notification dicts
        self._front_id = None             # popover's selected notification
        # Periodic relative-timestamp refresh; runs only while the popover is open.
        self._ts_refresh_ev = None
        # The badge stays hidden until the Home startup animation finishes
        # (signalled via on_startup_complete), then pops in.
        self._startup_done = False
        self._apply_theme()

    # ── theme ───────────────────────────────────────────────────────────────────

    def _apply_theme(self):
        th = Theme()
        self.bg_color     = th.get_color(th.BACKGROUND_PRIMARY)
        self.header_color = th.get_color(th.BACKGROUND_SECONDARY)
        self.text_color   = th.get_color(th.TEXT_PRIMARY)
        self.muted_color  = th.get_color(th.TEXT_SECONDARY)
        self.accent_color = th.get_color(th.ACCENT_PRIMARY)
        self.danger_color = th.get_color(th.BUTTON_DANGER)
        # A subtle row background derived from the raised surface.
        self.row_bg_color = th.get_color(th.BACKGROUND_SURFACE)
        # Match the Weather widget's card/pill surface + border (theme tokens,
        # so the bell badge tracks light/dark and any custom theme.ini).
        self.card_color        = th.get_color(th.BACKGROUND_PRIMARY)
        self.card_border_color = th.get_color(th.BACKGROUND_BORDER)
        self.surface_color     = th.get_color(th.BACKGROUND_SURFACE)

    def on_config_update(self, config):
        """Re-theme on a live settings/theme change (cascaded from the host
        screen's on_config_update). Rebuilds rows so existing notifications pick
        up the new palette (rows receive colors at construction)."""
        self._apply_theme()
        try:
            self._render_pop()
        except Exception:
            pass

    # ── persistence ─────────────────────────────────────────────────────────────

    def _load(self):
        if not os.path.isfile(_FILE):
            return
        try:
            with open(_FILE, "r") as f:
                data = json.load(f)
            if isinstance(data, list):
                self._notifications = data
        except Exception as e:
            PIHOME_LOGGER.error(f"NotificationCenter: load failed: {e}")
            self._notifications = []

    def _save(self):
        try:
            os.makedirs(os.path.dirname(_FILE), exist_ok=True)
            with open(_FILE, "w") as f:
                json.dump(self._notifications, f)
        except Exception as e:
            PIHOME_LOGGER.error(f"NotificationCenter: save failed: {e}")

    def on_parent(self, instance, value):
        if value is None:
            return
        self._load()
        # ids are available once the KV rule has been applied.
        Clock.schedule_once(lambda dt: self._refresh(), 0)
        # Defensive last-resort only: the badge reveal is normally driven by the
        # Home startup hook (HomeScreen._after_logo -> on_startup_complete). This
        # timer is deliberately long so it can NEVER race with / fire during the
        # ~11s logo intro; on_startup_complete is idempotent so if the hook
        # already ran this is a no-op.
        Clock.schedule_once(lambda dt: self._startup_fallback(), 30)

    # ── public API (called by NotificationEvent) ────────────────────────────────

    def add(self, notification, quiet=False):
        """Add (or update, by id) a notification. Returns its id.

        *quiet* files it without the sound and arrival banner: for a toast
        with ``keep``, where the toast itself was the arrival.

        Safe to call from any thread — UI mutation is deferred to the Kivy main
        thread via Clock (events fire on MQTT/HTTP/socket background threads).
        """
        nid = notification.get("id") or uuid.uuid4().hex
        notification["id"] = nid
        notification.setdefault("ts", time.time())
        Clock.schedule_once(lambda dt: self._add_main(notification, quiet), 0)
        return nid

    def _add_main(self, notification, quiet=False):
        nid = notification["id"]
        is_new = True
        for i, n in enumerate(self._notifications):
            if n.get("id") == nid:
                self._notifications[i] = notification     # update in place
                is_new = False
                break
        else:
            self._notifications.append(notification)

        max_active = max(1, CONFIG.get_int("notifications", "max_active", 50))
        if len(self._notifications) > max_active:
            self._notifications = self._notifications[-max_active:]

        self._save()
        if is_new:
            self._front_id = nid          # newest arrival is the popover's front
        self._refresh()

        # Audible cue + arrival banner for a genuinely new notification (not an
        # upsert/update, and not when restoring persisted notifications on launch).
        if is_new and not quiet:
            try:
                SFX.play("pop")
            except Exception as e:
                PIHOME_LOGGER.error(f"NotificationCenter: SFX play failed: {e}")
            if self._startup_done and not self.panel_open:
                try:
                    from composites.Notifications.notificationbanner import NOTIFICATION_BANNER
                    NOTIFICATION_BANNER.show(notification)
                except Exception as e:
                    PIHOME_LOGGER.error(f"NotificationCenter: banner failed: {e}")

    def get(self, nid):
        for n in self._notifications:
            if n.get("id") == nid:
                return n
        return None

    def dismiss(self, nid):
        self._notifications = [n for n in self._notifications if n.get("id") != nid]
        self._save()
        self._refresh()
        if self.count == 0 and self.panel_open:
            self.close_panel()

    def clear_all(self):
        self._notifications = []
        self._save()
        self._refresh()
        if self.panel_open:
            self.close_panel()
        try:
            from composites.Notifications.notificationbanner import NOTIFICATION_BANNER
            NOTIFICATION_BANNER.hide()
        except Exception:
            pass

    # ── UI refresh ──────────────────────────────────────────────────────────────

    def _refresh(self):
        self.count = len(self._notifications)
        self._render_pop()
        self._update_badge()

    def _render_pop(self):
        """Fill the popover's front card and rows from the model (cheap: at most
        one card and three rows)."""
        if "rows_box" not in self.ids:
            return
        front, rows, more = nv.stack_view(self._notifications, self._front_id)
        box = self.ids.rows_box
        box.clear_widgets()
        if front is None:
            self._front_id = None
            self.layers = 0
            self.more_text = ""
            return
        self._front_id = front.get("id")
        self.front_title = front.get("title", "") or ""
        self.front_desc = front.get("description", "") or ""
        self.front_time = nv.rel_time(front.get("ts"))
        self.front_glyph = nv.glyph_of(front)
        self.front_icon = front.get("icon") or ""
        self.front_action = nv.action_label(front)
        self.front_tone = level_color(front)
        self.layers = min(2, len(rows))
        self.more_text = nv.more_label(more)
        for n in rows:
            row = PopRow(title=n.get("title", "") or "", age=nv.rel_time(n.get("ts")),
                         tone=level_color(n), bg=self.card_color,
                         ink=self.text_color, muted=self.muted_color)
            # Assign callbacks AFTER construction (CLAUDE.md gotcha #11).
            row.select_cb = (lambda nid=n.get("id"): self.bring_to_front(nid))
            box.add_widget(row)

    def _refresh_timestamps(self, *_):
        """Keep relative ages ticking while the popover is open."""
        self._render_pop()

    def bring_to_front(self, nid):
        self._front_id = nid
        self._render_pop()

    def _update_badge(self):
        if "badge" not in self.ids:
            return
        self.count_label = "9+" if self.count > 9 else str(self.count)
        badge = self.ids.badge
        if self.count <= 0:
            Animation.cancel_all(badge, "opacity")
            Animation(opacity=0, d=0.2).start(badge)
            Animation.cancel_all(self, "bell_t")
            Animation(bell_t=0, t="out_cubic", d=0.3).start(self)
            return
        # Keep the badge hidden until the startup animation has finished.
        if not self._startup_done:
            Animation.cancel_all(badge, "opacity")
            badge.opacity = 0
            return
        # Pop in only when transitioning from hidden -> visible; a pure count
        # change while already visible should not re-trigger the animation.
        if badge.opacity < 1:
            self._pop_badge()

    def _pop_badge(self):
        """Reveal the badge with a scale 'pop' (overshoot via out_back)."""
        badge = self.ids.badge
        Animation.cancel_all(badge, "opacity")
        Animation.cancel_all(self, "badge_scale")
        Animation.cancel_all(self, "bell_t")
        badge.opacity = 1
        self.badge_scale = 0.0
        Animation(badge_scale=1.0, t="out_back", d=0.45).start(self)
        Animation(bell_t=1, t="out_cubic", d=0.3).start(self)

    def suppress(self, hidden):
        """Hide the bell while the host shows its own top sheet (Home's quick
        controls, weather panel, edit mode). Touch is ignored while hidden."""
        Animation.cancel_all(self, "suppress_t")
        Animation(suppress_t=1 if hidden else 0, d=0.18).start(self)

    @property
    def badge_active(self):
        return self.count > 0 and self.suppress_t < 0.5 and \
            "badge" in self.ids and self.ids.badge.opacity > 0

    def on_startup_complete(self):
        """Called once the Home startup animation has revealed the controls.

        Idempotent: only the first call reveals the badge, so the Home hook and
        the defensive fallback can't double-trigger the pop.
        """
        if self._startup_done:
            return
        self._startup_done = True
        if self.count > 0:
            self._pop_badge()

    def _startup_fallback(self):
        if not self._startup_done:
            self.on_startup_complete()

    def on_count(self, instance, value):
        self.count_label = "9+" if value > 9 else str(value)

    # ── front card actions ──────────────────────────────────────────────────────

    def act_front(self):
        """Run the front notification's event, then dismiss it."""
        n = self.get(self._front_id)
        if n is None:
            return
        self.run_action(n)

    def run_action(self, n):
        event = n.get("event")
        if event:
            threading.Thread(
                target=self._fire_event, args=(event,),
                daemon=True, name="notification-event"
            ).start()
        self.dismiss(n.get("id"))
        if self.panel_open:
            self.close_panel()

    def dismiss_front(self):
        if self._front_id is not None:
            self.dismiss(self._front_id)

    def _fire_event(self, event):
        try:
            from events.pihomeevent import PihomeEventFactory
            # execute_safe: this runs on the notification-event worker thread,
            # but events touch Kivy state — marshal onto the main thread.
            PihomeEventFactory.create_event_from_dict(event).execute_safe()
        except Exception as e:
            PIHOME_LOGGER.error(f"NotificationCenter: event fire failed: {e}")

    # ── knob (Home routes the rotary here while the popover is open) ────────────

    def knob_turn(self, direction):
        self.bring_to_front(nv.step_front(self._notifications, self._front_id, direction))

    def knob_press(self):
        n = self.get(self._front_id)
        if n is None:
            return
        if n.get("event"):
            self.run_action(n)
        else:
            self.dismiss(n.get("id"))

    # ── popover open/close ──────────────────────────────────────────────────────

    def open_panel(self, front_id=None):
        if self.count <= 0:
            return
        if front_id is not None:
            self._front_id = front_id
        self.panel_open = True
        self._render_pop()
        if self._ts_refresh_ev is None:
            self._ts_refresh_ev = Clock.schedule_interval(self._refresh_timestamps, 30)
        try:
            from composites.Notifications.notificationbanner import NOTIFICATION_BANNER
            NOTIFICATION_BANNER.hide()
        except Exception:
            pass
        Animation.cancel_all(self, "pop_t", "dim_opacity")
        Animation(pop_t=1, dim_opacity=0.22, t="out_cubic", d=0.22).start(self)

    def close_panel(self):
        self.panel_open = False
        if self._ts_refresh_ev is not None:
            self._ts_refresh_ev.cancel()
            self._ts_refresh_ev = None
        Animation.cancel_all(self, "pop_t", "dim_opacity")
        Animation(pop_t=0, dim_opacity=0, t="in_quad", d=0.16).start(self)

    def toggle_panel(self):
        if self.panel_open:
            self.close_panel()
        else:
            self.open_panel()

    # ── touch routing ───────────────────────────────────────────────────────────
    # The center is full-screen (size_hint 1,1) and sits above Home's content,
    # so it MUST pass touches through when the popover is closed, intercepting
    # only the small badge.

    def on_touch_down(self, touch):
        bell_hit = self.badge_active and self.ids.badge.collide_point(*touch.pos)
        if self.panel_open:
            if bell_hit or not self.ids.popover.collide_point(*touch.pos):
                self.close_panel()        # bell or anywhere outside closes it
                return True
            super().on_touch_down(touch)
            return True
        if bell_hit:
            self.open_panel()
            return True
        return False

    def on_touch_move(self, touch):
        if self.panel_open:
            super().on_touch_move(touch)
            return True
        return False

    def on_touch_up(self, touch):
        if self.panel_open:
            super().on_touch_up(touch)
            return True
        return False


NOTIFICATION_CENTER = NotificationCenter()
