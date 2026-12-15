"""Spotify: what's playing, what's next, and your music, on any speaker.

Three tabs: Playing (the cover, a seek bar, the controls and what's next),
Up next (the queue) and Library (recently played and your playlists). The
speaker pill opens Play on, to move playback to another device. With nothing
playing, Playing offers to resume on the last speaker and lists recent music.

All talking to Spotify is done by the service
(``services/spotify_service.py``), which also feeds the Home chip and panel;
``spview`` turns its state into words and ``spwidgets`` draws them. The
Playing page is built once and updated in place.

Connecting is two scans: trust PiHome's HTTPS certificate on the phone (a
small page PiHome serves, which also tells the screen step 1 is done), then
approve PiHome in Spotify, which redirects back to
``https://<pi>:8990/spotify/callback``.

Knob: turn for volume, press for play/pause, long press closes a sheet or
goes back.
"""

import threading

from kivy.clock import Clock
from kivy.lang import Builder
from kivy.metrics import dp
from kivy.properties import BooleanProperty, ColorProperty, ObjectProperty, StringProperty

from components.Sheet.sheetkit import glyph, hue, sheet_colors, with_alpha
from interface.pihomescreen import PiHomeScreen
from screens.Spotify import spview as sv
from screens.Spotify import spwidgets as sw
from screens.Spotify.services.spotify_service import NO_DEVICE, REAPPROVE, SPOTIFY
from theme.theme import Theme
from util.configuration import CONFIG
from util.helpers import toast
from util.phlog import PIHOME_LOGGER

Builder.load_file("./screens/Spotify/spotify.kv")

TABS = ("playing", "queue", "library")
TAB_LABELS = ("Playing", "Up next", "Library")
CALLBACK = "/spotify/callback"
TRUST = "/spotify/trust"
SCREEN_FAST, SCREEN_SLOW = 5, 15
VOLUME_SHOW_S = 1.6


class SpotifyScreen(PiHomeScreen):
    _th = Theme()
    bg_color = ColorProperty(_th.get_color(_th.BACKGROUND_PRIMARY))
    header_color = ColorProperty(_th.get_color(_th.BACKGROUND_SECONDARY))
    text_color = ColorProperty(_th.get_color(_th.TEXT_PRIMARY))
    muted_color = ColorProperty(_th.get_color(_th.TEXT_SECONDARY))
    accent_color = ColorProperty(_th.get_color(_th.ACCENT_PRIMARY))
    status_color = ColorProperty(_th.get_color(_th.TEXT_SECONDARY))

    tile_color = ColorProperty([1, 1, 1, 0.1])
    hue_color = ColorProperty([1, 1, 1, 1])
    button_fill = ColorProperty([1, 1, 1, 0.08])
    glow_color = ColorProperty([0, 0, 0, 0])
    glow_texture = ObjectProperty(None, allownone=True)
    header_glyph = StringProperty(glyph("music_note"))
    speaker_glyph = StringProperty(glyph("speaker"))
    speaker_text = StringProperty("No speaker")
    show_tabs = BooleanProperty(True)

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.tab = "playing"
        self._colors = None
        self._page = None
        self._page_kind = None
        self._sig = None
        self._playing_page = None
        self._sheet = None
        self._tick = None
        self._volume_card = None
        self._volume_hide = None
        self._show_tab = None
        self._connecting = False      # the Connect page shown on purpose (approve again)
        self._trusted = False
        self._qr = {}
        self._told_no_device = False
        Clock.schedule_once(lambda dt: self._wire(), 0)

    def _wire(self):
        self.ids.speaker_btn.tap_callback = self.open_play_on

    # ── Lifecycle ──

    def on_enter(self, *args):
        super().on_enter(*args)
        super().on_config_update(CONFIG)
        self.tab = "playing"
        self._connecting = False
        self._apply_colors()
        SPOTIFY.reload_config()
        SPOTIFY.add_listener(self._on_data)
        SPOTIFY.want("screen", SCREEN_FAST, SCREEN_SLOW)
        SPOTIFY.refresh()
        self._render(force=True)
        if self._tick is None:
            self._tick = Clock.schedule_interval(self._on_tick, 0.5)

    def on_pre_leave(self, *args):
        SPOTIFY.remove_listener(self._on_data)
        SPOTIFY.release("screen")
        if self._tick is not None:
            self._tick.cancel()
            self._tick = None
        self._close_sheet()
        self._hide_volume()
        self._stop_connect()
        return super().on_pre_leave(*args)

    def on_config_update(self, config):
        super().on_config_update(config)
        SPOTIFY.reload_config()
        if self.is_open:
            self._apply_colors()
            self._close_sheet()
            self._render(force=True)

    def _apply_colors(self):
        self._colors = c = sheet_colors(self)
        self.tile_color = with_alpha(hue("media"), 0.17)
        self.hue_color = hue("media", c, fg=True)
        self.button_fill = with_alpha(c["text"], 0.10)
        self.glow_texture = sw.glow_texture()
        self._playing_page = None          # rebuilt with the new colours
        self._build_tabs()

    def _build_tabs(self):
        holder = self.ids.tabs_holder
        holder.clear_widgets()
        seg, self._show_tab = sw.segmented(self._colors, list(TAB_LABELS), TABS.index(self.tab),
                                           lambda i: self.set_tab(TABS[i]))
        holder.add_widget(seg)

    # ── Data ──

    def _on_data(self):
        if not self.is_open:
            return
        if SPOTIFY.error == NO_DEVICE and not self._told_no_device:
            self._told_no_device = True
            SPOTIFY.error = ""
            toast("No speaker is ready. Pick one, or open Spotify on a device.", "warning", 4)
            self.open_play_on()
        elif SPOTIFY.error != NO_DEVICE:
            self._told_no_device = False
        if SPOTIFY.connected() and self._qr and not self._connecting:
            self._stop_connect()
        self._render()
        if isinstance(self._sheet, sw.PlayOnSheet):
            self._sheet.fill(SPOTIFY.devices, False)

    def _on_tick(self, _dt):
        st = SPOTIFY.state
        if self._page_kind == "playing" and self._playing_page is not None and st and st["playing"]:
            self._playing_page.tick(SPOTIFY.progress_ms())

    # ── Pages ──

    def set_tab(self, tab):
        if tab == self.tab:
            return
        self.tab = tab
        if self._show_tab:
            self._show_tab(TABS.index(tab))
        if tab == "queue":
            SPOTIFY.refresh_queue()
        elif tab == "library":
            SPOTIFY.refresh_library()
        self._render(force=True)

    def _kind(self):
        if not SPOTIFY.available:
            return "missing"
        if not SPOTIFY.configured():
            return "setup"
        if not SPOTIFY.connected() or self._connecting:
            return "connect"
        if SPOTIFY.error == REAPPROVE and SPOTIFY.state is None:
            return "connect"          # Spotify refused the saved login
        has_item = bool(SPOTIFY.state and SPOTIFY.state.get("item"))
        if self.tab == "library":
            return "library"
        if not has_item:
            return "idle"
        return "queue" if self.tab == "queue" else "playing"

    def _signature(self, kind):
        s = SPOTIFY
        art = lambda tiles: tuple(s.art_path(t.get("art_url", "")) for t in tiles)
        if kind == "queue":
            st = s.state
            return (st["item"]["uri"], st["playing"], st["shuffle"], s.art_path(st["item"]["art_url"]),
                    tuple(q["uri"] for q in s.queue), art([{"art_url": q["thumb_url"]} for q in s.queue]),
                    s.names.get(st.get("context_uri")))
        if kind == "library":
            return (tuple(t["uri"] for t in s.recent), tuple(p["uri"] for p in s.playlists),
                    art(s.recent), art(s.playlists), s.liked_total, bool(s.missing_scopes()))
        if kind == "idle":
            lp = s.last_played
            return (lp and lp["item"]["uri"], lp and s.art_path(lp["item"]["art_url"]),
                    s.last_device.get("name"), tuple(t["uri"] for t in s.recent), art(s.recent),
                    bool(s.missing_scopes()))
        if kind == "connect":
            return (self._trusted, tuple(sorted(self._qr.items())))
        return kind

    def _render(self, force=False):
        kind = self._kind()
        self.show_tabs = kind in ("playing", "queue", "library", "idle")
        self._update_header()
        self._update_glow(kind)
        if kind == "playing":
            if self._page_kind != "playing" or self._playing_page is None or force:
                if self._playing_page is None:
                    self._playing_page = sw.PlayingPage(self._colors, self._actions())
                self._set_page(self._playing_page, "playing")
            self._playing_page.update(SPOTIFY, SPOTIFY.names)
            return
        if kind == "idle":
            SPOTIFY.refresh_library()
        if kind == "connect":
            self._start_connect()
        sig = self._signature(kind)
        if not force and kind == self._page_kind and sig == self._sig:
            return
        self._sig = sig
        self._set_page(self._build(kind), kind)

    def _set_page(self, page, kind):
        body = self.ids.body
        if self._page is not page:
            body.clear_widgets()
            if page.parent is not None:
                page.parent.remove_widget(page)
            body.add_widget(page)
        self._page, self._page_kind = page, kind

    def _build(self, kind):
        c = self._colors
        if kind == "missing":
            return sw.message_page(c, "music_note", "Spotify needs one more thing",
                                   "PiHome is installing the requests package. Restart PiHome when "
                                   "it says it is done.")
        if kind == "setup":
            return sw.message_page(c, "music_note", "Add your Spotify app first",
                                   "In Settings, Spotify, add the Client ID and Client Secret from "
                                   "developer.spotify.com. Then come back here to connect.")
        if kind == "connect":
            waiting = "Waiting for you to approve..."
            return sw.connect_page(c, self._qr.get("trust", ""), self._qr.get("auth", ""), self._trusted,
                                   waiting)
        if kind == "queue":
            return sw.queue_page(c, SPOTIFY, SPOTIFY.names, self._actions())
        if kind == "library":
            return sw.library_page(c, SPOTIFY, self._play_tile, self._play_liked, self.approve_again)
        return sw.idle_page(c, SPOTIFY, self._resume, self.open_play_on, self._play_tile,
                            self.approve_again)

    def _update_header(self):
        st = SPOTIFY.state
        dev = (st or {}).get("device") or {}
        if dev.get("name"):
            self.speaker_text = dev["name"][:18]
            self.speaker_glyph = glyph(sv.DEVICE_ICONS.get(dev.get("type"), "speaker"))
        else:
            self.speaker_text = "No speaker"
            self.speaker_glyph = glyph("speaker")

    def _update_glow(self, kind):
        st = SPOTIFY.state
        item = (st or {}).get("item")
        rgb = SPOTIFY.tint(item["art_url"]) if item else None
        if rgb and kind in ("playing", "queue"):
            a = 0.34 if self._colors["dark"] else 0.22
            self.glow_color = [rgb[0], rgb[1], rgb[2], a]
        else:
            self.glow_color = [0, 0, 0, 0]

    # ── Actions ──

    def _actions(self):
        return {
            "toggle": SPOTIFY.toggle, "next": SPOTIFY.next, "previous": SPOTIFY.previous,
            "shuffle": SPOTIFY.toggle_shuffle, "repeat": SPOTIFY.cycle_repeat,
            "seek": SPOTIFY.seek, "like": self._like, "queue": lambda: self.set_tab("queue"),
        }

    def _like(self):
        if "user-library-modify" in SPOTIFY.missing_scopes():
            toast("Approve PiHome again in Library to use Liked Songs.", "info", 4)
            return
        SPOTIFY.like(not SPOTIFY.saved)

    def _play_tile(self, tile):
        if "user-modify-playback-state" in SPOTIFY.missing_scopes():
            return
        SPOTIFY.play_uri(tile["uri"], context=tile.get("context", True))
        toast("Playing " + sv_ascii(tile["title"]), "info", 2)
        self.set_tab("playing")

    def _play_liked(self):
        SPOTIFY.play_liked()
        toast("Playing your Liked Songs", "info", 2)
        self.set_tab("playing")

    def _resume(self):
        SPOTIFY.resume()

    # ── Sheets ──

    def _show_sheet(self, sheet):
        self._close_sheet()
        self._sheet = sheet
        self.ids.root_layer.add_widget(sheet)
        self._nav_button(False)

    def _close_sheet(self):
        sheet, self._sheet = self._sheet, None
        if sheet is None:
            return
        if sheet.parent is not None:
            sheet.parent.remove_widget(sheet)
        if getattr(self, "_device_poll", None) is not None:
            self._device_poll.cancel()
            self._device_poll = None
        self._nav_button(True)

    @staticmethod
    def _nav_button(show):
        try:
            from util.helpers import get_app
            btn = get_app().menu_button
            btn.enable() if show else btn.disable()
        except Exception:
            pass

    def open_play_on(self):
        if not SPOTIFY.connected():
            return
        sheet = sw.PlayOnSheet(self._colors)
        sheet.on_close = self._close_sheet
        sheet.on_pick = self._pick_device
        sheet.fill(SPOTIFY.devices, True)
        self._show_sheet(sheet)
        SPOTIFY.refresh_devices()
        self._device_poll = Clock.schedule_interval(lambda dt: SPOTIFY.refresh_devices(), 6)

    def _pick_device(self, device):
        SPOTIFY.transfer(device["id"], play=True)
        toast("Playing on " + sv_ascii(device["name"]), "info", 2)
        self._close_sheet()

    # ── Volume ──

    def _nudge_volume(self, direction):
        st = SPOTIFY.state
        dev = (st or {}).get("device") or {}
        if not st or not dev.get("id"):
            return
        if not dev.get("supports_volume") or dev.get("volume") is None:
            self._show_volume(dev, None)
            return
        vol = max(0, min(100, dev["volume"] + direction * sv.VOLUME_STEP))
        SPOTIFY.set_volume(vol)
        self._show_volume(dev, vol)

    def _show_volume(self, dev, vol):
        c = self._colors
        card = self._volume_card
        if card is None:
            card = sw.SpVolumeCard(card_color=c["sheet"], text_color=c["text"], muted_color=c["muted"],
                                   track_color=with_alpha(c["text"], 0.14), fill_color=hue("media"))
            card.pos_hint = {"center_x": 0.5, "center_y": 0.5}
            self._volume_card = card
        if card.parent is None:
            self.ids.root_layer.add_widget(card)
        card.title = (sv_ascii(dev.get("name") or "Speaker").upper() + "  VOLUME")[:34]
        if vol is None:
            card.value, card.value_text = 0, "--"
            card.hint = "This speaker sets its own volume."
        else:
            card.value = vol
            card.hint = "Turn for volume. Press to pause."
        if self._volume_hide is not None:
            self._volume_hide.cancel()
        self._volume_hide = Clock.schedule_once(lambda dt: self._hide_volume(), VOLUME_SHOW_S)

    def _hide_volume(self):
        if self._volume_hide is not None:
            self._volume_hide.cancel()
            self._volume_hide = None
        if self._volume_card is not None and self._volume_card.parent is not None:
            self._volume_card.parent.remove_widget(self._volume_card)

    # ── Connecting ──

    @staticmethod
    def _callback_base():
        """The HTTPS callback server on this Pi (the trust page lives here)."""
        from server.ssl_cert import lan_ip
        from util.const import HTTPS_CALLBACK_PORT
        return f"https://{lan_ip()}:{HTTPS_CALLBACK_PORT}"

    def _redirect(self):
        """Where Spotify sends the phone back. A configured ``redirect_uri`` wins,
        unless it names PiHome's plain HTTP port: https there can never connect
        (the phone just says it can't make a secure connection)."""
        redir = CONFIG.get("spotify", "redirect_uri", "").strip()
        if redir:
            from util.const import HTTPS_CALLBACK_PORT, SERVER_PORT
            fixed = sv.fix_redirect(redir, SERVER_PORT, HTTPS_CALLBACK_PORT)
            if fixed != redir:
                PIHOME_LOGGER.warning("Spotify: redirect_uri pointed at the plain HTTP port; "
                                      "using the HTTPS callback port instead")
            return fixed
        return self._callback_base() + CALLBACK

    def _start_connect(self):
        if self._qr:
            return
        from server.callbacks import register_callback
        register_callback(CALLBACK, self._oauth_callback)
        register_callback(TRUST, self._trust_callback)
        redirect = self._redirect()
        base = self._callback_base()
        self._redirect_uri = redirect

        def make():
            out = {}
            try:
                from services.qr.qr import QR
                out["trust"] = QR().from_url(base + TRUST, "spotify_trust_qr.png")
                out["auth"] = QR().from_url(SPOTIFY.auth_url(redirect), "spotify_auth_qr.png")
            except Exception as e:
                PIHOME_LOGGER.error(f"Spotify: QR codes failed: {e}")
            Clock.schedule_once(lambda dt: self._qr_ready(out), 0)
        self._qr = {"pending": ""}
        threading.Thread(target=make, daemon=True, name="spotify-qr").start()

    def _qr_ready(self, out):
        if not self._qr:
            return
        self._qr = out or {"failed": ""}
        if self.is_open:
            self._render()

    def _stop_connect(self):
        if not self._qr:
            return
        from server.callbacks import unregister_callback
        unregister_callback(CALLBACK)
        unregister_callback(TRUST)
        self._qr = {}

    def approve_again(self):
        """Show Connect for an account that is connected but lacks permissions."""
        self._connecting = True
        self._trusted = False
        self._stop_connect()
        self._render(force=True)

    def _trust_callback(self, params):
        """Step 1: the phone reached PiHome over HTTPS (server thread)."""
        Clock.schedule_once(lambda dt: self._set_trusted(), 0)
        return _page("PiHome is trusted", "Now scan the second code on PiHome, step 2.")

    def _set_trusted(self):
        self._trusted = True
        if self.is_open:
            self._render()

    def _oauth_callback(self, params):
        """Step 2: Spotify sent the phone back with a code (server thread)."""
        error = (params.get("error") or [None])[0]
        if error:
            PIHOME_LOGGER.warning("Spotify: approval declined")
            return _page("Not connected", "Spotify said no. Scan the code on PiHome to try again.")
        code = (params.get("code") or [None])[0]
        if not code:
            return _page("Not connected", "Spotify sent no code. Scan the code on PiHome again.")
        redirect = self._redirect_uri

        def run():
            ok = SPOTIFY.exchange(code, redirect)
            Clock.schedule_once(lambda dt: self._connected(ok), 0)
        threading.Thread(target=run, daemon=True, name="spotify-connect").start()
        return _page("Spotify connected", "You can close this tab and go back to PiHome.")

    def _connected(self, ok):
        if not ok:
            toast("Spotify did not connect. Try the code again.", "error", 4)
            return
        self._connecting = False
        self._stop_connect()
        SPOTIFY.refresh_library(force=True)
        toast("Spotify connected", "success", 3)
        if self.is_open:
            self._render(force=True)

    # ── Knob ──

    def on_rotary_turn(self, direction, button_pressed):
        if self._kind() in ("playing", "queue", "library", "idle"):
            self._nudge_volume(direction)
        return True

    def on_rotary_pressed(self):
        if self._sheet is not None:
            self._close_sheet()
            return True
        if SPOTIFY.connected():
            SPOTIFY.toggle()
        return True

    def on_rotary_long_pressed(self):
        if self._sheet is not None:
            self._close_sheet()
        else:
            self.go_back()
        return True


def sv_ascii(text):
    try:
        from util.homewidgets import ascii_text
        return ascii_text(text)
    except Exception:
        return text or ""


def _page(title, text):
    return ("<html><head><meta name='viewport' content='width=device-width,initial-scale=1'></head>"
            "<body style='font-family:sans-serif;background:#1F1C19;color:#F4EFE8;padding:32px'>"
            f"<h2 style='color:#F0A57F'>{title}</h2><p>{text}</p></body></html>")
