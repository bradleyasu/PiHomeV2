"""Vestaboard: what the board says, quick messages, and Write.

The board is drawn tile by tile from the service's copy (``vb_service``),
which PiHome updates when it sends and reads back once a minute. Write opens a
sheet with a live preview; Send queues it. Quick messages are saved words with
their options: tap to show one, hold to change it.

Everything else (automations, Bluetooth buttons, HTTP) goes through the
``vestaboard_*`` events in ``events/``.

Knob: long press closes the sheet or goes back.
"""

from kivy.clock import Clock
from kivy.lang import Builder
from kivy.metrics import dp
from kivy.properties import BooleanProperty, ColorProperty, StringProperty
from kivy.uix.floatlayout import FloatLayout
from kivy.uix.widget import Widget

from components.Sheet.sheetkit import glyph, hue, label, sheet_colors, with_alpha
from interface.pihomescreen import PiHomeScreen
from screens.Vestaboard import vbmodel as m
from screens.Vestaboard import vbwidgets as w
from screens.Vestaboard.services.vb_service import VESTABOARD
from theme.theme import Theme
from util.configuration import CONFIG
from util.helpers import toast

Builder.load_file("./screens/Vestaboard/vestaboard.kv")

TICK_S = 30            # "2 min ago" and the put-back countdown


class VestaboardScreen(PiHomeScreen):
    _th = Theme()
    bg_color = ColorProperty(_th.get_color(_th.BACKGROUND_PRIMARY))
    header_color = ColorProperty(_th.get_color(_th.BACKGROUND_SECONDARY))
    text_color = ColorProperty(_th.get_color(_th.TEXT_PRIMARY))
    muted_color = ColorProperty(_th.get_color(_th.TEXT_SECONDARY))
    accent_color = ColorProperty(_th.get_color(_th.ACCENT_PRIMARY))
    status_color = ColorProperty(_th.get_color(_th.TEXT_SECONDARY))

    tile_color = ColorProperty([1, 1, 1, 0.1])
    hue_color = ColorProperty([1, 1, 1, 1])
    on_accent = ColorProperty([0.12, 0.1, 0.09, 1])
    status_fill = ColorProperty([1, 1, 1, 0.08])
    status_fg = ColorProperty([1, 1, 1, 1])
    header_glyph = StringProperty(glyph("dashboard"))
    write_glyph = StringProperty(glyph("edit"))
    status_glyph = StringProperty("")
    status_text = StringProperty("")
    ready = BooleanProperty(False)

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._c = None
        self._sig = None
        self._sheet = None
        self._board = None
        self._line = None
        self._tick = None
        Clock.schedule_once(lambda dt: self._wire(), 0)

    def _wire(self):
        self.ids.status_btn.tap_callback = self._status_tap
        self.ids.write_btn.tap_callback = lambda: self.open_write(None)

    # ── Lifecycle ──

    def on_enter(self, *args):
        super().on_enter(*args)
        super().on_config_update(CONFIG)
        VESTABOARD.reload_config()
        self._apply_colors()
        VESTABOARD.add_listener(self._on_data)
        VESTABOARD.refresh()
        self._tick = Clock.schedule_interval(lambda dt: self._update_line(), TICK_S)
        self._render(force=True)

    def on_pre_leave(self, *args):
        VESTABOARD.remove_listener(self._on_data)
        if self._tick is not None:
            self._tick.cancel()
            self._tick = None
        self._close_sheet()
        return super().on_pre_leave(*args)

    def on_config_update(self, config):
        super().on_config_update(config)
        VESTABOARD.reload_config()
        if self.is_open:
            self._apply_colors()
            self._close_sheet()
            self._render(force=True)

    def _apply_colors(self):
        self._c = c = sheet_colors(self)
        self.tile_color = with_alpha(hue("devices"), 0.17)
        self.hue_color = hue("devices", c, fg=True)
        self.on_accent = c["on_accent"]

    # ── Drawing ──

    def _on_data(self):
        if self.is_open:
            self._render()

    def _update_header(self):
        svc, c = VESTABOARD, self._c
        self.ready = svc.ready()
        later = svc.restore_in()
        if not svc.configured():
            self.status_text, self.status_glyph = "", ""
        elif svc.busy():
            self.status_text, self.status_glyph = "Sending", glyph("sync")
            self.status_fill, self.status_fg = with_alpha(hue("devices"), 0.16), hue("devices", c, fg=True)
        elif svc.error:
            self.status_text, self.status_glyph = svc.error, glyph("error_outline")
            self.status_fill, self.status_fg = with_alpha(c["warn"], 0.16), c["warn"]
        elif later > 0:
            self.status_text = "Puts back in %d min" % max(1, round(later / 60.0))
            self.status_glyph = glyph("undo")
            self.status_fill, self.status_fg = with_alpha(c["text"], 0.08), c["text"]
        elif not svc.ready():
            self.status_text, self.status_glyph = "Connecting", glyph("sync")
            self.status_fill, self.status_fg = with_alpha(c["text"], 0.08), c["muted"]
        else:
            self.status_text, self.status_glyph = "", ""

    def _update_line(self):
        if self._line is not None:
            svc = VESTABOARD
            self._line.text = (m.status_line(svc.source, svc.at) if svc.at
                               else "Reading the board..." if svc.ready() else "")
        self._update_header()

    def _render(self, force=False):
        if self._c is None:
            return
        self._update_header()
        svc = VESTABOARD
        sig = repr((svc.configured(), svc.setup_hint(), svc.grid, svc.white_board, svc.rows, svc.cols,
                    [(q["id"], q["name"]) for q in svc.quick]))
        if sig == self._sig and not force:
            self._update_line()
            return
        self._sig = sig
        body = self.ids.body
        body.clear_widgets()
        self._board = self._line = None
        c = self._c
        if not svc.configured():
            holder = FloatLayout()
            holder.add_widget(w.empty_card(c, svc.setup_hint(), self._open_settings))
            body.add_widget(holder)
            return
        board = w.BoardView(grid=svc.grid or m.blank(svc.rows, svc.cols), white=svc.white_board)
        self._board = board
        body.add_widget(board)
        self._line = label("", c, size=13.5, color="muted", bold=True, halign="center",
                           size_hint_y=None, height=dp(22))
        body.add_widget(self._line)
        self._update_line()
        body.add_widget(Widget(size_hint_y=None, height=dp(4)))
        kick = label("QUICK MESSAGES" + ("   -   HOLD ONE TO CHANGE IT" if svc.quick else ""), c,
                     size=11.5, color="muted", extra=True, size_hint_y=None, height=dp(18))
        body.add_widget(kick)
        body.add_widget(w.quick_row(c, svc.quick, self._show_quick, self.open_write, self._clear,
                                    lambda: self.open_write(None)))

    # ── Actions ──

    def _show_quick(self, q):
        if VESTABOARD.show(q) is not None:
            toast("Sending " + q["name"], "info", 2)

    def _clear(self):
        VESTABOARD.clear()
        toast("Clearing the board", "info", 2)

    def _status_tap(self):
        if VESTABOARD.restore_in() > 0 and VESTABOARD.restore():
            toast("Putting back what was there", "info", 2)

    def _open_settings(self):
        try:
            from interface.pihomescreenmanager import PIHOME_SCREEN_MANAGER
            from util.const import _SETTINGS_SCREEN
            settings = PIHOME_SCREEN_MANAGER.loaded_screens.get(_SETTINGS_SCREEN)
            if settings is not None and hasattr(settings, "request_section"):
                settings.request_section("Vestaboard")
            PIHOME_SCREEN_MANAGER.goto(_SETTINGS_SCREEN)
        except Exception:
            pass

    # ── Sheets ──

    def _show_sheet(self, sheet):
        self._close_sheet()
        self._sheet = sheet
        sheet.on_close = self._close_sheet
        self.ids.root_layer.add_widget(sheet)
        self._nav_button(False)

    def _close_sheet(self):
        sheet, self._sheet = self._sheet, None
        if sheet is None:
            return
        if sheet.parent is not None:
            sheet.parent.remove_widget(sheet)
        self._nav_button(True)

    def handle_back(self):
        if self._sheet is not None:
            self._close_sheet()
            return True
        return False

    @staticmethod
    def _nav_button(show):
        try:
            from util.helpers import get_app
            btn = get_app().menu_button
            btn.enable() if show else btn.disable()
        except Exception:
            pass

    def open_write(self, quick):
        if not VESTABOARD.configured():
            return
        svc = VESTABOARD
        sheet = w.WriteSheet(self._c, svc.rows, svc.cols, svc.white_board, quick)
        self._show_sheet(sheet)
        sheet.on_send = self._send
        sheet.on_save = self._save_quick
        sheet.on_delete = self._delete_quick

    def _send(self, spec):
        if VESTABOARD.show(spec) is None:
            return
        self._close_sheet()
        toast("Sending it to the board", "info", 2)

    def _save_quick(self, spec, qid):
        q = VESTABOARD.save_quick(spec, qid)
        if q is None:
            toast("Couldn't save it (%d quick messages at most)" % m.MAX_QUICK, "warning", 3)
            return
        self._close_sheet()
        toast("Saved " + q["name"], "success", 2)

    def _delete_quick(self, qid):
        from components.Msgbox.msgbox import MSGBOX_BUTTONS, MSGBOX_FACTORY, MSGBOX_TYPES
        q = next((x for x in VESTABOARD.quick if x["id"] == qid), None)

        def yes(*_):
            VESTABOARD.delete_quick(qid)
            self._close_sheet()
        MSGBOX_FACTORY.show(title="Delete quick message?",
                            message="Delete " + (q["name"] if q else "it") + "?",
                            type=MSGBOX_TYPES["WARNING"], buttons=MSGBOX_BUTTONS["YES_NO"], on_yes=yes)

    # ── Knob ──

    def on_rotary_turn(self, direction, button_pressed):
        return True

    def on_rotary_pressed(self):
        return True

    def on_rotary_long_pressed(self):
        if self._sheet is not None:
            self._close_sheet()
        else:
            self.go_back()
        return True
