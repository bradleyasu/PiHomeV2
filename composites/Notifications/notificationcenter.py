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
from kivy.uix.label import Label
from kivy.uix.scrollview import ScrollView
from kivy.uix.widget import Widget
from kivy.graphics import Color, RoundedRectangle
from kivy.metrics import dp, sp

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


def _fill(widget, rgba, radius, edge=None):
    """A rounded fill (and optional 1dp edge) that follows the widget."""
    with widget.canvas.before:
        if edge is not None:
            Color(*edge)
            outer = RoundedRectangle(radius=[radius])
        else:
            outer = None
        color = Color(*rgba)
        inner = RoundedRectangle(radius=[radius - (dp(1) if edge is not None else 0)])

    def follow(*_):
        if outer is not None:
            outer.pos, outer.size = widget.pos, widget.size
            inner.pos = (widget.x + dp(1), widget.y + dp(1))
            inner.size = (widget.width - dp(2), widget.height - dp(2))
        else:
            inner.pos, inner.size = widget.pos, widget.size
    widget.bind(pos=follow, size=follow)
    follow()
    return color


def _text(text, color, size, extra=False, **kw):
    kw.setdefault("halign", "left")
    kw.setdefault("valign", "middle")
    return Label(text=text, color=color, font_size=sp(size),
                 font_name="NunitoExtraBold" if extra else "Nunito", bold=not extra, **kw)


def _one_line(lbl):
    lbl.shorten = True
    lbl.shorten_from = "right"
    lbl.bind(size=lambda w, sz: setattr(w, "text_size", sz))
    return lbl


def _tile(n, size=40):
    """The level's glyph on its tint, or the notification's own icon image."""
    tone = level_color(n)
    box = FloatLayout(size_hint=(None, None), size=(dp(size), dp(size)))
    with box.canvas.before:
        Color(tone[0], tone[1], tone[2], 0.18)
        bg = RoundedRectangle(radius=[dp(12)])
    def follow(*_):
        bg.pos, bg.size = box.pos, box.size
    box.bind(pos=follow, size=follow)
    follow()
    icon = n.get("icon") or ""
    if icon:
        box.add_widget(NetworkImage(url=icon, size_hint=(None, None), size=(dp(size - 12), dp(size - 12)),
                                    pos_hint={"center_x": 0.5, "center_y": 0.5}))
    else:
        box.add_widget(Label(text=nv.glyph_of(n), font_name="MaterialIcons", font_size=sp(21),
                             color=tone, size_hint=(1, 1), pos_hint={"x": 0, "y": 0}))
    return box


class _Tap(ButtonBehavior):
    tap_cb = None

    def on_release(self):
        if self.tap_cb:
            self.tap_cb()


class NotifRow(_Tap, BoxLayout):
    """A closed notification: tile, title, one line, age. Tap opens it."""

    def __init__(self, n, colors, **kw):
        super().__init__(size_hint_y=None, height=dp(62), padding=(dp(11), 0, dp(12), 0),
                         spacing=dp(12), **kw)
        self._bg = _fill(self, colors["surface"], dp(16))
        tile = _tile(n)
        tile.pos_hint = {"center_y": 0.5}
        self.add_widget(tile)
        col = BoxLayout(orientation="vertical", padding=(0, dp(11)))
        col.add_widget(_one_line(_text(n.get("title", "") or "", colors["text"], 15, extra=True)))
        desc = n.get("description", "") or ""
        if desc:
            col.add_widget(_one_line(_text(desc.replace("\n", " "), colors["muted"], 13)))
        self.add_widget(col)
        age = _text(nv.rel_time(n.get("ts")), colors["muted"], 12, size_hint_x=None)
        age.texture_update()
        age.width = age.texture_size[0]
        self.add_widget(age)

    def on_state(self, inst, value):
        self._bg.a = 0.7 if value == "down" else 1


class NotifCard(BoxLayout):
    """The open notification: who sent it, title, the whole message, buttons."""

    def __init__(self, n, colors, on_action, on_dismiss, **kw):
        super().__init__(orientation="vertical", size_hint_y=None, padding=dp(12), spacing=dp(12),
                         **kw)
        self.bind(minimum_height=self.setter("height"))
        _fill(self, colors["surface"], dp(18))
        top = BoxLayout(size_hint_y=None, spacing=dp(12))
        tile = _tile(n)
        tile.pos_hint = {"top": 1}
        top.add_widget(tile)
        col = BoxLayout(orientation="vertical", size_hint_y=None, spacing=dp(2))
        col.bind(minimum_height=col.setter("height"))
        kick = nv.kicker_of(n)
        age = _text(nv.rel_time(n.get("ts")), colors["muted"], 12, size_hint_x=None)
        age.texture_update()
        age.width = age.texture_size[0]
        title = _text(n.get("title", "") or "", colors["text"], 16, extra=True, size_hint_y=None,
                      max_lines=2, valign="top")
        desc = _text(n.get("description", "") or "", colors["muted"], 13, size_hint_y=None,
                     max_lines=3, valign="top")
        for lbl in (title, desc):
            lbl.bind(width=lambda w, v: setattr(w, "text_size", (v, None)),
                     texture_size=lambda w, ts: setattr(w, "height", ts[1] if w.text else 0))
        if kick:
            # Who sent it, with the age, above the title.
            head = BoxLayout(size_hint_y=None, height=dp(16), spacing=dp(8))
            head.add_widget(_one_line(_text(kick, colors["muted"], 11, extra=True)))
            head.add_widget(age)
            col.add_widget(head)
            col.add_widget(title)
        else:
            # No sender: the age sits on the title's line.
            row = BoxLayout(size_hint_y=None, spacing=dp(8))
            row.add_widget(title)
            age.size_hint_y = None
            age.height = dp(22)
            age.pos_hint = {"top": 1}
            row.add_widget(age)
            title.bind(height=row.setter("height"))
            col.add_widget(row)
        if desc.text:
            col.add_widget(desc)
        top.add_widget(col)
        col.bind(height=lambda w, h: setattr(top, "height", max(dp(40), h)))
        top.height = dp(40)
        self.add_widget(top)

        buttons = BoxLayout(size_hint_y=None, height=dp(40), spacing=dp(8))
        buttons.add_widget(Widget())
        dismiss = PopButton(text="Dismiss", fill=colors["soft"], ink=colors["text"],
                            size_hint_x=None, width=dp(100), font_name="NunitoExtraBold")
        dismiss.bind(on_release=lambda *_: on_dismiss())
        buttons.add_widget(dismiss)
        label = nv.action_label(n)
        if label:
            act = PopButton(text=label, fill=colors["accent"], ink=colors["on_accent"],
                            size_hint_x=None, font_name="NunitoExtraBold")
            act.texture_update()
            act.width = max(dp(84), act.texture_size[0] + dp(36))
            act.bind(on_release=lambda *_: on_action())
            buttons.add_widget(act)
        self.add_widget(buttons)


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
        self._front_id = None             # the open (selected) notification
        self._show_all = False            # "Show N earlier" tapped
        self._fit_pop = None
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

    def _colors(self):
        th = Theme()
        accent = th.get_color(th.ACCENT_PRIMARY)
        lum = 0.2126 * accent[0] + 0.7152 * accent[1] + 0.0722 * accent[2]
        text = th.get_color(th.TEXT_PRIMARY)
        sheet = th.get_color(th.BACKGROUND_SECONDARY)
        surface = th.get_color(th.BACKGROUND_SURFACE)
        line = th.get_color(th.BACKGROUND_BORDER)
        return {
            "panel": [sheet[0], sheet[1], sheet[2], 0.98],
            "line": [line[0], line[1], line[2], 1],
            "surface": [surface[0], surface[1], surface[2], 1],
            "text": text, "muted": th.get_color(th.TEXT_SECONDARY),
            "accent": accent,
            "on_accent": [0.12, 0.10, 0.09, 1] if lum > 0.5 else [1, 1, 1, 1],
            "soft": [text[0], text[1], text[2], 0.10],
        }

    def _render_pop(self):
        """Fill the panel from the model: header, the open notification, rows,
        and "Show N earlier" while some are folded away."""
        if "popover" not in self.ids:
            return
        pop = self.ids.popover
        if self._fit_pop is not None:
            pop.unbind(pos=self._fit_pop, width=self._fit_pop)
            self._fit_pop = None
        pop.clear_widgets()
        pop.canvas.before.clear()
        items, hidden = nv.list_view(self._notifications, self._front_id, self._show_all)
        if not items:
            self._front_id = None
            return
        self._front_id = next(n.get("id") for n, opened in items if opened)
        c = self._colors()
        _fill(pop, c["panel"], dp(24), edge=c["line"])

        box = BoxLayout(orientation="vertical", padding=dp(14), spacing=dp(8),
                        size_hint=(None, None))
        head = BoxLayout(size_hint_y=None, height=dp(36), spacing=dp(8), padding=(dp(6), 0, 0, 0))
        title = _text("Notifications", c["text"], 19, extra=True, size_hint_x=None)
        title.texture_update()
        title.width = title.texture_size[0]
        head.add_widget(title)
        chip = FloatLayout(size_hint=(None, None), height=dp(22), pos_hint={"center_y": 0.5})
        _fill(chip, c["accent"], dp(11))
        n_lbl = _text(str(self.count), c["on_accent"], 12, extra=True, halign="center",
                      pos_hint={"x": 0, "y": 0})
        n_lbl.texture_update()
        chip.width = max(dp(22), n_lbl.texture_size[0] + dp(14))
        chip.add_widget(n_lbl)
        n_lbl.bind(size=lambda w, sz: setattr(w, "text_size", sz))
        head.add_widget(chip)
        head.add_widget(Widget())
        clear = PopButton(text="Clear all", fill=c["soft"], ink=c["text"], font_name="NunitoExtraBold",
                          font_size=sp(13), size_hint=(None, None), size=(dp(92), dp(36)))
        clear.bind(on_release=lambda *_: self.clear_all())
        head.add_widget(clear)
        box.add_widget(head)

        rows = BoxLayout(orientation="vertical", spacing=dp(8), size_hint_y=None)
        rows.bind(minimum_height=rows.setter("height"))
        for n, opened in items:
            nid = n.get("id")
            if opened:
                rows.add_widget(NotifCard(n, c, on_action=lambda n=n: self.run_action(n),
                                          on_dismiss=lambda nid=nid: self.dismiss(nid)))
            else:
                row = NotifRow(n, c)
                row.tap_cb = (lambda nid=nid: self.bring_to_front(nid))
                rows.add_widget(row)
        scroll = ScrollView(do_scroll_x=False, bar_width=dp(3), bar_color=c["muted"],
                            size_hint_y=None, effect_cls="ScrollEffect")
        scroll.add_widget(rows)
        box.add_widget(scroll)
        more = nv.earlier_label(hidden)
        if more:
            earlier = PopButton(text=more, fill=[0, 0, 0, 0], ink=c["muted"], font_name="NunitoExtraBold",
                                size_hint_y=None, height=dp(40))
            earlier.bind(on_release=lambda *_: self.show_earlier())
            box.add_widget(earlier)
        pop.add_widget(box)

        def fit(*_):
            room = self.height - dp(62) - dp(16) - dp(14) * 2 - dp(36) - dp(8) - \
                (dp(48) if more else 0)
            scroll.height = min(rows.height, max(dp(62), room))
            total = dp(14) * 2 + dp(36) + dp(8) + scroll.height + (dp(48) if more else 0)
            if pop.height != total:
                pop.height = total
            box.size = (pop.width, total)
            box.pos = pop.pos
            # Keep the open one in view (a knob turn can move it down the list).
            for child in rows.children:
                if isinstance(child, NotifCard) and rows.height > scroll.height:
                    Clock.schedule_once(lambda dt, w=child: scroll.scroll_to(w, padding=dp(8),
                                                                              animate=False), 0)
        rows.bind(height=fit)
        pop.bind(pos=fit, width=fit)
        self._fit_pop = fit
        fit()

    def show_earlier(self):
        self._show_all = True
        self._render_pop()

    def _refresh_timestamps(self, *_):
        """Keep relative ages ticking while the panel is open."""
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
        self._front_id = front_id         # None: the newest is open
        self._show_all = False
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
        self._show_all = False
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
