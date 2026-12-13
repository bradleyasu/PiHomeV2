"""Starting a timer from Home when none is running (boards T and U).

``HomeTimerStart`` is the round glass button beside the weather pill; Home
shows it while no timer runs, if the Timers settings allow it right now.
Tapping it opens ``TimerStartPanel``: past timers to start again, quick
minutes, and New timer (the Timers screen). The knob works in it: turn moves
the focus, press starts the focused one.

Both are drawn inside the Home screen, not at the app root.
"""

from kivy.animation import Animation
from kivy.lang import Builder
from kivy.metrics import dp, sp
from kivy.properties import BooleanProperty, ColorProperty, NumericProperty, StringProperty
from kivy.uix.behaviors import ButtonBehavior
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.floatlayout import FloatLayout
from kivy.uix.gridlayout import GridLayout
from kivy.uix.label import Label
from kivy.uix.widget import Widget

from composites.TimerDrawer.timerparts import INK, TimerButton
from services.timers import timerview as tv
from theme.theme import Theme
from util.phlog import PIHOME_LOGGER

Builder.load_file("./composites/TimerDrawer/homestart.kv")

RECENT_MAX = 3
PANEL_W = 340


def start_button_allowed():
    from util.configuration import CONFIG
    return tv.start_button_visible(CONFIG.get("timers", "home_button", ""),
                                   CONFIG.get("timers", "home_button_hours", ""))


class HomeTimerStart(ButtonBehavior, Widget):
    """The idle button: glass circle, timer glyph."""
    shown = BooleanProperty(False)
    active = BooleanProperty(False)     # its panel is open
    pressed_t = NumericProperty(0)

    def on_state(self, _inst, state):
        Animation.cancel_all(self, "pressed_t")
        Animation(pressed_t=1 if state == "down" else 0, d=0.08).start(self)


class TsStartRow(ButtonBehavior, BoxLayout):
    """A past timer: name, its length, a small play disc."""
    name = StringProperty("")
    length = StringProperty("")
    fill = ColorProperty([1, 1, 1, 0.07])
    under = ColorProperty([0.1, 0.1, 0.1, 1])
    text_color = ColorProperty([1, 1, 1, 1])
    muted_color = ColorProperty([1, 1, 1, 0.7])
    accent = ColorProperty([1, 0.6, 0.4, 1])
    focused = BooleanProperty(False)


class TimerStartPanel(FloatLayout):
    bg_color = ColorProperty([0.1, 0.1, 0.1, 0.96])
    text_color = ColorProperty([1, 1, 1, 1])
    muted_color = ColorProperty([1, 1, 1, 0.65])
    accent_color = ColorProperty([1, 0.6, 0.4, 1])
    card_right = NumericProperty(0)
    card_top = NumericProperty(0)

    def __init__(self, right, top, on_close=None, **kwargs):
        super().__init__(**kwargs)
        self._on_close = on_close
        self._items = []          # (widget, action) in knob order
        self._focus = -1
        self._closing = False
        self.card_right, self.card_top = right, top
        self._apply_theme()
        self._build()
        self.opacity = 0
        Animation(opacity=1, d=0.15).start(self)

    def _apply_theme(self):
        th = Theme()
        bg = th.get_color(th.BACKGROUND_PRIMARY)
        self.bg_color = [bg[0], bg[1], bg[2], 0.97]
        self.text_color = th.get_color(th.TEXT_PRIMARY)
        self.muted_color = th.get_color(th.TEXT_SECONDARY)
        self.accent_color = th.get_color(th.ACCENT_PRIMARY)

    # ── Contents ──

    def _label(self, text):
        return Label(text=text, font_name="Nunito", bold=True, font_size=sp(11),
                     color=self.muted_color, size_hint_y=None, height=dp(18),
                     halign="left", valign="middle", padding=(dp(4), 0))

    def _build(self):
        box = self.ids.card_box
        box.clear_widgets()
        self._items = []
        under = self.bg_color[:3] + [1]
        try:
            from services.timers.recents import TIMER_RECENTS
            recent = TIMER_RECENTS.items()[:RECENT_MAX]
        except Exception as e:
            PIHOME_LOGGER.error(f"TimerStartPanel: no recents: {e}")
            recent = []
        if recent:
            lbl = self._label("AGAIN")
            lbl.bind(size=lambda w, s: setattr(w, "text_size", s))
            box.add_widget(lbl)
            for r in recent:
                row = TsStartRow(name=r["label"], length=tv.clock(r["seconds"]), under=under,
                                 text_color=self.text_color, muted_color=self.muted_color,
                                 accent=self.accent_color)
                secs, name = r["seconds"], r["label"]
                row.bind(on_release=lambda *_, s=secs, n=name: self._start(s, n))
                box.add_widget(row)
                self._items.append((row, lambda s=secs, n=name: self._start(s, n)))
        lbl = self._label("QUICK, IN MINUTES")
        lbl.bind(size=lambda w, s: setattr(w, "text_size", s))
        box.add_widget(lbl)
        grid = GridLayout(cols=len(tv.HOME_QUICK), spacing=dp(6), size_hint_y=None, height=dp(48))
        for secs in tv.HOME_QUICK:
            b = TimerButton(text=str(secs // 60), font_size=sp(18), radius=dp(14), under=under,
                            accent=self.accent_color, color=self.text_color)
            b.bind(on_release=lambda *_, s=secs: self._start(s, tv.auto_label(s)))
            grid.add_widget(b)
            self._items.append((b, lambda s=secs: self._start(s, tv.auto_label(s))))
        box.add_widget(grid)
        new = TimerButton(text="[font=MaterialIcons][/font]  New timer", font_size=sp(15),
                          size_hint_y=None, height=dp(48), fill=self.accent_color, color=INK,
                          under=under, accent=self.text_color)
        new.bind(on_release=lambda *_: self._new())
        box.add_widget(new)
        self._items.append((new, self._new))

    # ── Actions ──

    def _start(self, seconds, label):
        from composites.TimerDrawer.timerdrawer import TIMER_DRAWER
        TIMER_DRAWER.create_timer(seconds, label)
        self.close()

    def _new(self):
        from composites.TimerDrawer.timerdrawer import TIMER_DRAWER
        self.close(animate=False)
        TIMER_DRAWER.open_new_timer()

    def close(self, animate=True):
        if self._closing:
            return
        self._closing = True
        if not animate:
            self._finish()
            return
        anim = Animation(opacity=0, d=0.12)
        anim.bind(on_complete=lambda *_: self._finish())
        anim.start(self)

    def _finish(self):
        cb, self._on_close = self._on_close, None
        if cb:
            cb()

    # ── Touch and knob ──

    def on_touch_down(self, touch):
        if self.ids.card.collide_point(*touch.pos):
            super().on_touch_down(touch)
        else:
            self.close()
        return True

    def on_touch_move(self, touch):
        super().on_touch_move(touch)
        return True

    def on_touch_up(self, touch):
        super().on_touch_up(touch)
        return True

    def knob_turn(self, direction):
        if not self._items:
            return
        n = len(self._items)
        self._focus = 0 if self._focus < 0 else max(0, min(n - 1, self._focus + direction))
        for i, (w, _a) in enumerate(self._items):
            w.focused = i == self._focus

    def knob_press(self):
        if 0 <= self._focus < len(self._items):
            self._items[self._focus][1]()
        else:
            self.knob_turn(1)
