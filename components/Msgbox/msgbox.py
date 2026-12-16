"""Alerts: a sheet that rises from the bottom, or news that drops in at the top.

``MSGBOX_FACTORY.show(title, message, timeout, type, buttons, on_yes, on_no)``
keeps its old signature; the new, optional keywords are ``yes_label`` and
``no_label`` (the button words), ``source`` (a small line above the title:
who sent it) and ``timeout_answer`` ("yes" / "no": what a question's timeout
counts as; by default it just closes).

Which look an alert gets, its words and its countdown come from the Kivy-free
``alertmodel``. Questions, errors and warnings are sheets, one at a time, in
order; they take the knob (turn moves between buttons, press picks, long press
closes). News that only says OK (info, success) drops in at the top without
blocking the screen; more wait behind it as "+N more".

Both live at the app root, so they draw with RoundedRectangle, Ellipse and
Labels only (no Line: see composites/TimerDrawer/timerparts.py).
"""

from collections import deque

from kivy.animation import Animation
from kivy.clock import Clock
from kivy.graphics import Color, RoundedRectangle
from kivy.metrics import dp, sp
from kivy.properties import NumericProperty
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.floatlayout import FloatLayout
from kivy.uix.label import Label
from kivy.uix.widget import Widget

from components.Msgbox import alertmodel as am
from composites.TimerDrawer.timerparts import TimerButton, TimerRing
from services.audio.sfx import SFX
from theme.theme import Theme
from util.helpers import get_app
from util.phlog import PIHOME_LOGGER

MSGBOX_TYPES = {"ERROR": am.ERROR, "WARNING": am.WARNING, "INFO": am.INFO, "SUCCESS": am.SUCCESS}
MSGBOX_BUTTONS = {"OK": am.OK, "YES_NO": am.YES_NO}

SIDE = dp(16)
RADIUS = dp(22)
BANNER_W = dp(580)


def _icon(name):
    try:
        from components.Sheet.sheetkit import glyph
        return glyph(name)
    except Exception:
        return ""


def palette():
    th = Theme()
    get = th.get_color
    bg = get(th.BACKGROUND_PRIMARY)
    accent = get(th.ACCENT_PRIMARY)
    lum = 0.2126 * accent[0] + 0.7152 * accent[1] + 0.0722 * accent[2]
    sheet = get(th.BACKGROUND_SECONDARY)
    line = get(th.BACKGROUND_BORDER)
    return {
        "text": get(th.TEXT_PRIMARY),
        "muted": get(th.TEXT_SECONDARY),
        "accent": accent,
        "on_accent": [0.12, 0.10, 0.09, 1] if lum > 0.5 else [1, 1, 1, 1],
        "sheet": [sheet[0], sheet[1], sheet[2], 1],
        "line": [line[0], line[1], line[2], 1],
        "dark": (0.2126 * bg[0] + 0.7152 * bg[1] + 0.0722 * bg[2]) < 0.5,
        "danger": get(th.ALERT_DANGER),
        "warn": get(th.ALERT_WARNING),
        "info": get(th.ALERT_INFO),
        "good": get(th.ALERT_SUCCESS),
    }


def _alpha(rgba, a):
    return [rgba[0], rgba[1], rgba[2], a]


def _text(text, color, size, extra=False, height=None, halign="left"):
    lbl = Label(text=text, color=color, font_size=sp(size), halign=halign, valign="top",
                font_name="NunitoExtraBold" if extra else "Nunito", bold=not extra,
                size_hint_y=None)
    if height is not None:
        lbl.height = height
    lbl.bind(width=lambda w, v: setattr(w, "text_size", (v, w.height)))
    return lbl


def _fit_height(lbl, width):
    """Wrap ``lbl`` to ``width`` and size it to its lines."""
    lbl.text_size = (width, None)
    lbl.texture_update()
    lbl.height = max(lbl.texture_size[1], dp(1)) if lbl.text else 0
    lbl.text_size = (width, lbl.height)


def _tile(info, c, size=dp(48)):
    tile = Widget(size_hint=(None, None), size=(size, size))
    tone = c[info["level_key"]]
    with tile.canvas.before:
        Color(*_alpha(tone, 0.18))
        shape = RoundedRectangle(radius=[size * 0.29])
    glyph = Label(text=_icon(info["glyph"]), font_name="MaterialIcons", font_size=size * 0.52,
                  color=tone, size=(size, size))
    tile.add_widget(glyph)

    def follow(*_):
        shape.pos, shape.size = tile.pos, tile.size
        glyph.center = tile.center
    tile.bind(pos=follow, size=follow)
    return tile


def _button(text, c, primary, height=dp(48)):
    b = TimerButton(text=text, size_hint=(None, None), height=height, font_size=sp(16),
                    radius=-1, font_name="NunitoExtraBold", bold=False)
    b.fill = c["accent"] if primary else _alpha(c["text"], 0.10)
    b.color = c["on_accent"] if primary else c["text"]
    b.under = c["sheet"]
    b.accent = c["text"]
    b.text_size = (None, None)
    b.texture_update()
    b.width = max(dp(96), b.texture_size[0] + dp(44))
    b.text_size = b.size
    return b


def _run(action):
    """Run an answer: a callable, or a PiHome event dict (from the alert event)."""
    if action is None:
        return
    if callable(action):
        action()
        return
    if isinstance(action, dict):
        try:
            from events.pihomeevent import PihomeEventFactory
            PihomeEventFactory.create_event_from_dict(action).execute()
        except Exception as e:
            PIHOME_LOGGER.error(f"Alert: failed to run the answer's event: {e}")


# ── The sheet ───────────────────────────────────────────────────────────────

class AlertSheet(FloatLayout):
    """A question, error or warning. Covers the app and eats every touch."""

    scrim = NumericProperty(0)

    def __init__(self, info, on_yes=None, on_no=None, **kw):
        super().__init__(**kw)
        self.info = info
        self._answers = {"yes": on_yes, "no": on_no, "ok": None}
        self._done_cb = None
        self._closing = False
        self._left = info["timeout"]
        self._tick_ev = None
        self.focus = am.initial_focus(info["buttons"])
        self._knob_used = False         # the focus ring shows once the knob turns
        c = self.c = palette()
        with self.canvas.before:
            self._scrim_color = Color(0, 0, 0, 0)
            self._scrim_rect = RoundedRectangle(radius=[0])
        self.bind(scrim=lambda *_: setattr(self._scrim_color, "a", self.scrim),
                  pos=self._follow, size=self._follow)

        card = self.card = BoxLayout(orientation="vertical", size_hint=(None, None),
                                     padding=(dp(24), dp(22), dp(24), dp(18)), spacing=dp(18))
        with card.canvas.before:
            Color(*c["line"])
            self._edge = RoundedRectangle(radius=[(RADIUS, RADIUS), (RADIUS, RADIUS), (0, 0), (0, 0)])
            Color(*c["sheet"])
            self._fill = RoundedRectangle(radius=[(RADIUS, RADIUS), (RADIUS, RADIUS), (0, 0), (0, 0)])
        card.bind(pos=self._paint_card, size=self._paint_card)

        top = BoxLayout(spacing=dp(16), size_hint_y=None)
        self._tile = _tile(info, c)
        tile_col = BoxLayout(orientation="vertical", size_hint=(None, 1), width=dp(48))
        tile_col.add_widget(self._tile)
        tile_col.add_widget(Widget())
        top.add_widget(tile_col)
        words = BoxLayout(orientation="vertical", spacing=dp(4), size_hint_y=None)
        self._kick = _text(info["kicker"], c["muted"], 11, extra=True,
                           height=dp(16) if info["kicker"] else 0)
        self._title = _text(info["title"], c["text"], 22, extra=True)
        self._msg = _text(info["message"], c["muted"], 16)
        for w in (self._kick, self._title, self._msg):
            words.add_widget(w)
        top.add_widget(words)
        self._top, self._words = top, words
        card.add_widget(top)

        foot = BoxLayout(spacing=dp(10), size_hint_y=None, height=dp(52))
        self._count = None
        if info["timeout"] > 0:
            count = BoxLayout(spacing=dp(8), size_hint_x=None, width=dp(260))
            ring = TimerRing(size_hint=(None, None), size=(dp(22), dp(22)), thickness=dp(3),
                             color=c[info["level_key"]], track=_alpha(c["text"], 0.14),
                             hole=c["sheet"], pos_hint={"center_y": 0.5})
            words_left = Label(text="", font_name="Nunito", bold=True, font_size=sp(14),
                               color=c["muted"], halign="left", valign="middle")
            words_left.bind(size=lambda w, s: setattr(w, "text_size", s))
            count.add_widget(ring)
            count.add_widget(words_left)
            foot.add_widget(count)
            self._count = (ring, words_left)
        foot.add_widget(Widget())
        self.buttons = []
        labels = info["labels"]
        for i, (answer, text) in enumerate(labels):
            b = _button(text, c, primary=(len(labels) > 1 and i == len(labels) - 1))
            b.pos_hint = {"center_y": 0.5}
            b.bind(on_release=lambda _b, a=answer: self.answer(a))
            foot.add_widget(b)
            self.buttons.append(b)
        card.add_widget(foot)
        self.add_widget(card)

    # layout

    def _follow(self, *_):
        self._scrim_rect.pos, self._scrim_rect.size = self.pos, self.size

    def _paint_card(self, *_):
        card = self.card
        self._edge.pos = (card.x - dp(1), card.y)
        self._edge.size = (card.width + dp(2), card.height + dp(1))
        self._fill.pos, self._fill.size = card.pos, card.size

    def _measure(self, width, height):
        card = self.card
        card.width = width - 2 * SIDE
        text_w = card.width - dp(48) - dp(48) - dp(16)
        _fit_height(self._title, text_w)
        _fit_height(self._msg, text_w)
        if not self.info["message"]:
            self._msg.height = 0
        self._words.height = (self._kick.height + self._title.height + self._msg.height
                              + dp(4) * 2)
        self._top.height = max(dp(48), self._words.height)
        card.height = min(height - dp(24), dp(22) + self._top.height + dp(18) + dp(52) + dp(18))
        card.x = self.x + SIDE

    # life

    def show(self, parent):
        self.size = parent.size
        self.pos = (0, 0)
        self._measure(self.width, self.height)
        self.card.y = -self.card.height
        parent.add_widget(self)
        self._show_focus()
        if self.info["level"] == am.ERROR:
            SFX.play("error")
        Animation(scrim=0.55, d=0.22).start(self)
        Animation(y=0, t="out_cubic", d=0.3).start(self.card)
        if self.info["timeout"] > 0:
            self._update_count()
            self._tick_ev = Clock.schedule_interval(self._tick, 0.25)

    def _tick(self, dt):
        self._left -= dt
        if self._left <= 0:
            self._stop_tick()
            self.answer(self.info["answer"] or None)
            return
        self._update_count()

    def _update_count(self):
        if self._count is None:
            return
        ring, words = self._count
        ring.frac = max(0.0, self._left / self.info["timeout"])
        words.text = am.countdown_text(self._left, self.info["buttons"], self.info["answer"],
                                       self.info["labels"])

    def _stop_tick(self):
        if self._tick_ev is not None:
            self._tick_ev.cancel()
            self._tick_ev = None

    def answer(self, which):
        """Close; then run ``which``'s action ("yes", "no", "ok" or None)."""
        if self._closing:
            return
        self._closing = True
        self._stop_tick()
        action = self._answers.get(which) if which else None

        def removed(*_):
            if self.parent is not None:
                self.parent.remove_widget(self)
            if self._done_cb:
                self._done_cb()
        Animation(scrim=0, d=0.2).start(self)
        anim = Animation(y=-self.card.height, t="in_cubic", d=0.22)
        anim.bind(on_complete=removed)
        anim.start(self.card)
        if action is not None:
            Clock.schedule_once(lambda dt: _run(action), 0.25)

    def dismiss(self, on_done=None):
        """Old API: close, then run ``on_done`` (callable or event dict)."""
        self._answers["_done"] = on_done
        self.answer("_done" if on_done is not None else None)

    # knob

    def _show_focus(self):
        for i, b in enumerate(self.buttons):
            b.focused = self._knob_used and i == self.focus

    def knob_turn(self, direction):
        if self._knob_used:
            self.focus = am.move_focus(self.focus, direction, len(self.buttons))
        self._knob_used = True
        self._show_focus()

    def knob_press(self):
        if self.buttons:
            self.answer(self.info["labels"][self.focus][0])

    def knob_long(self):
        self.answer(None)

    # touch

    def on_touch_down(self, touch):
        if (not self.card.collide_point(*touch.pos) and self.info["buttons"] == am.OK
                and not self._closing):
            self.answer(None)
            return True
        super().on_touch_down(touch)
        return True

    def on_touch_move(self, touch):
        super().on_touch_move(touch)
        return True

    def on_touch_up(self, touch):
        super().on_touch_up(touch)
        return True


# ── News at the top ─────────────────────────────────────────────────────────

class AlertBanner(FloatLayout):
    """News that only says OK. Only its card takes touches."""

    def __init__(self, info, **kw):
        super().__init__(size_hint=(None, None), **kw)
        self.info = info
        self._done_cb = None
        self._closing = False
        self._timeout_ev = None
        c = self.c = palette()
        card = self.card = BoxLayout(spacing=dp(14), size_hint=(None, None),
                                     padding=(dp(14), dp(12), dp(12), dp(12)))
        with card.canvas.before:
            Color(0, 0, 0, 0.30)
            self._shadow = RoundedRectangle(radius=[dp(26)])
            Color(*c["line"])
            self._edge = RoundedRectangle(radius=[dp(27)])
            Color(*_alpha(c["sheet"], 0.98))
            self._fill = RoundedRectangle(radius=[dp(26)])
        card.bind(pos=self._paint, size=self._paint)

        tile = _tile(info, c)
        tile.pos_hint = {"center_y": 0.5}
        card.add_widget(tile)
        words = BoxLayout(orientation="vertical", spacing=dp(2))
        self._title = _text(info["title"], c["text"], 18, extra=True)
        self._msg = _text(info["message"], c["muted"], 14)
        words.add_widget(self._title)
        words.add_widget(self._msg)
        self._words = words
        card.add_widget(words)
        self.ok = _button(info["labels"][0][1], c, primary=False)
        self.ok.pos_hint = {"center_y": 0.5}
        self.ok.bind(on_release=lambda *_: self.close())
        card.add_widget(self.ok)
        self.add_widget(card)

        self.more = Label(text="", font_name="NunitoExtraBold", font_size=sp(13), color=c["muted"],
                          size_hint=(None, None), height=dp(26), halign="center", valign="middle")
        with self.more.canvas.before:
            self._more_color = Color(*_alpha(c["line"], 0))
            self._more_fill = RoundedRectangle(radius=[dp(13)])
        self.more.bind(pos=self._paint_more, size=self._paint_more)
        self.more.bind(size=lambda w, s: setattr(w, "text_size", s))
        self.add_widget(self.more)

    def _paint(self, *_):
        card = self.card
        self._shadow.pos, self._shadow.size = (card.x, card.y - dp(5)), card.size
        self._edge.pos = (card.x - dp(1), card.y - dp(1))
        self._edge.size = (card.width + dp(2), card.height + dp(2))
        self._fill.pos, self._fill.size = card.pos, card.size

    def _paint_more(self, *_):
        self._more_fill.pos, self._more_fill.size = self.more.pos, self.more.size

    def set_waiting(self, waiting):
        self.more.text = am.more_text(waiting)
        self._more_color.a = 1 if waiting else 0
        self.more.texture_update()
        self.more.width = self.more.texture_size[0] + dp(26) if waiting else 0
        self.more.center_x = self.card.center_x

    def show(self, parent):
        width = min(BANNER_W, parent.width - 2 * SIDE)
        card = self.card
        card.width = width
        text_w = width - dp(14) - dp(48) - dp(14) - dp(14) - self.ok.width - dp(12)
        _fit_height(self._title, text_w)
        self._msg.text = self.info["message"]
        _fit_height(self._msg, text_w)
        self._msg.height = min(self._msg.height, sp(14) * 2.6)
        self._words.size_hint_y = None
        self._words.height = self._title.height + self._msg.height + dp(2)
        card.height = max(dp(72), self._words.height + dp(24))
        self.size = (width, card.height + dp(40))
        self.x = (parent.width - width) / 2.0
        top = parent.height - dp(8)
        self._shown_y = top - self.height
        self.y = parent.height + dp(6)
        card.pos = (self.x, self.y + dp(40))
        self.bind(pos=self._place)
        parent.add_widget(self)
        self._place()
        Animation(y=self._shown_y, t="out_cubic", d=0.3).start(self)
        if self.info["timeout"] > 0:
            self._timeout_ev = Clock.schedule_once(lambda dt: self.close(), self.info["timeout"])

    def _place(self, *_):
        self.card.pos = (self.x, self.y + dp(40))
        self.more.y = self.y + dp(6)
        self.more.center_x = self.card.center_x

    def close(self, *_):
        if self._closing:
            return
        self._closing = True
        if self._timeout_ev is not None:
            self._timeout_ev.cancel()
            self._timeout_ev = None

        def removed(*_):
            if self.parent is not None:
                self.parent.remove_widget(self)
            if self._done_cb:
                self._done_cb()
        anim = Animation(y=(self.parent.height if self.parent else self.y) + dp(6), t="in_cubic",
                         d=0.22)
        anim.bind(on_complete=removed)
        anim.start(self)

    def dismiss(self, on_done=None):
        self.close()
        if on_done is not None:
            Clock.schedule_once(lambda dt: _run(on_done), 0.25)

    def on_touch_down(self, touch):
        if self.card.collide_point(*touch.pos):
            super().on_touch_down(touch)
            return True
        return False

    def on_touch_move(self, touch):
        if self.card.collide_point(*touch.pos):
            super().on_touch_move(touch)
            return True
        return False

    def on_touch_up(self, touch):
        if self.card.collide_point(*touch.pos):
            super().on_touch_up(touch)
            return True
        return False


# ── Factory ─────────────────────────────────────────────────────────────────

class MsgboxFactory:
    """One sheet and one banner at a time; the rest wait in order."""

    def __init__(self):
        self._sheets = deque()
        self._banners = deque()
        self._sheet = None
        self._banner = None
        self.msgbox = None          # the last one shown (old accessor)

    @property
    def active_sheet(self):
        """The sheet on screen, which takes the knob, or None."""
        sheet = self._sheet
        return sheet if sheet is not None and not sheet._closing else None

    def show(self, title, message, timeout=0, type=am.INFO, buttons=am.OK, on_yes=None,
             on_no=None, yes_label=None, no_label=None, source=None, timeout_answer=None):
        """Show an alert, or queue it behind the one showing. Returns the
        widget when shown now, None when queued."""
        info = am.normalize(title, message, timeout, type, buttons, yes_label, no_label, source,
                            timeout_answer)
        entry = {"info": info, "on_yes": on_yes, "on_no": on_no}
        if info["style"] == am.BANNER:
            if self._banner is None:
                return self._show_banner(entry)
            self._banners.append(entry)
            self._banner.set_waiting(len(self._banners))
            return None
        if self._sheet is None:
            return self._show_sheet(entry)
        self._sheets.append(entry)
        return None

    def _root(self):
        return get_app().layout

    def _show_sheet(self, entry):
        box = AlertSheet(entry["info"], entry["on_yes"], entry["on_no"])
        box._done_cb = self._sheet_done
        self._sheet = self.msgbox = box
        box.show(self._root())
        return box

    def _sheet_done(self):
        self._sheet = None
        if self._sheets:
            nxt = self._sheets.popleft()
            Clock.schedule_once(lambda dt: self._show_sheet(nxt), 0.12)

    def _show_banner(self, entry):
        box = AlertBanner(entry["info"])
        box._done_cb = self._banner_done
        self._banner = self.msgbox = box
        box.show(self._root())
        box.set_waiting(len(self._banners))
        return box

    def _banner_done(self):
        self._banner = None
        if self._banners:
            nxt = self._banners.popleft()
            Clock.schedule_once(lambda dt: self._show_banner(nxt), 0.1)


MSGBOX_FACTORY = MsgboxFactory()
