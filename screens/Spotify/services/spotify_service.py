"""Spotify: playback state, controls, library and covers for the screen and Home.

Declared in the Spotify manifest's ``services`` so it starts at boot, but it only
talks to Spotify while something wants it: the screen open, or a Spotify Home
widget showing. Each asks with ``want(key, fast, slow)``: how often to check
while a song plays, and while not. With nobody asking, the thread sleeps.

Personal-tier Spotify apps share one request budget per developer account, so
checks are as rare as the page allows and progress moves on locally between
them (``spview.progress_at``). A 429 backs everything off for as long as
Spotify says.

Listeners are called on the main thread, coalesced. Covers are downloaded once
to ``cache/spotify_art/`` and handed out as file paths, so Home and the screen
never fetch images themselves. Tokens are never logged.
"""

import base64
import json
import os
import threading
import time
import urllib.parse

try:
    import requests
except ImportError:          # degrade: the screen says so
    requests = None

from screens.Spotify import spview as sv
from util.configuration import CONFIG
from util.phlog import PIHOME_LOGGER

AUTH_URL = "https://accounts.spotify.com/authorize"
TOKEN_URL = "https://accounts.spotify.com/api/token"
API = "https://api.spotify.com/v1"
ART_DIR = "cache/spotify_art"
STATE_FILE = "cache/spotify_state.json"      # last speaker, granted scopes
ART_KEEP = 60
LIBRARY_MAX_AGE = 300
QUIET_S = 30 * 60             # nothing played for this long...
QUIET_EVERY = 180             # ...and Home checks only this often

NO_DEVICE = "no_device"
REAPPROVE = "reapprove"
OFFLINE = "offline"


def glow_from(r, g, b):
    """An average cover colour as a glow: its hue, never grey, always lit.
    (Averages are muddy; a near-grey cover keeps a faint tint of its hue.)"""
    import colorsys
    h, sat, _v = colorsys.rgb_to_hsv(r, g, b)
    sat = 0.0 if sat < 0.04 else max(sat, 0.5)
    return colorsys.hsv_to_rgb(h, min(sat, 0.8), 0.8 if sat else 0.45)


class SpotifyService:
    def __init__(self):
        self.available = requests is not None
        self._lock = threading.RLock()
        self._token_lock = threading.Lock()
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._listeners = []
        self._notify_pending = False
        self._wants = {}                  # key -> (fast, slow) seconds

        self._access = None
        self._expires = 0.0
        self._cid = self._csec = self._rtok = ""
        self._granted = ""
        self._backoff_until = 0.0
        self._refused = None              # a refresh token Spotify turned down

        # What the pages read (main thread reads, worker writes under _lock)
        self.state = None
        self.fetched_at = 0.0
        self.queue = []
        self.saved = None                 # current song in Liked Songs? None: unknown
        self.names = {}                   # context URI -> name (and URI#art -> image)
        self.devices = []
        self.recent = []
        self.playlists = []
        self.liked_total = None
        self.error = ""
        self.last_device = {}
        self._paused_since = None
        self._last_item = None
        self._library_at = 0.0
        self._queue_at = 0.0
        self._art = {}                    # url -> local path ("" while downloading)
        self._tints = {}                  # url -> (r, g, b) 0..1, a cover's mood
        self.last_played = None           # {item, context, when} for Nothing playing
        self._pending_volume = None

        self._load_state()
        self.reload_config()
        self._thread = threading.Thread(target=self._run, daemon=True, name="spotify")
        self._thread.start()

    # ── Config and saved state ──

    def reload_config(self):
        cid = CONFIG.get("spotify", "client_id", "").strip()
        csec = CONFIG.get("spotify", "client_secret", "").strip()
        rtok = CONFIG.get("spotify", "refresh_token", "").strip()
        with self._lock:
            if (cid, csec, rtok) != (self._cid, self._csec, self._rtok):
                self._access, self._expires = None, 0.0
            self._cid, self._csec, self._rtok = cid, csec, rtok
        self._wake.set()

    def configured(self):
        return bool(self._cid and self._csec)

    def connected(self):
        """Configured with a login Spotify hasn't refused (a refused one is not
        retried: the screen shows Connect until a new one is saved)."""
        return self.configured() and bool(self._rtok) and self._rtok != self._refused

    def missing_scopes(self):
        return sv.scopes_missing(self._granted)

    def _load_state(self):
        try:
            with open(STATE_FILE) as f:
                data = json.load(f)
            self.last_device = data.get("last_device") or {}
            self._granted = data.get("granted") or ""
        except (OSError, ValueError):
            pass

    def _save_state(self):
        try:
            os.makedirs(os.path.dirname(STATE_FILE), exist_ok=True)
            with open(STATE_FILE, "w") as f:
                json.dump({"last_device": self.last_device, "granted": self._granted}, f)
        except OSError as e:
            PIHOME_LOGGER.warning(f"Spotify: could not save state: {e}")

    # ── Demand ──

    def want(self, key, fast, slow):
        """Check every ``fast`` seconds while a song plays, ``slow`` otherwise."""
        with self._lock:
            self._wants[key] = (fast, slow)
        self._wake.set()

    def release(self, key):
        with self._lock:
            self._wants.pop(key, None)

    def wanted(self):
        return bool(self._wants)

    def _interval(self):
        with self._lock:
            if not self._wants:
                return None
            playing = bool(self.state and self.state.get("playing"))
            every = min((f if playing else s) for f, s in self._wants.values())
            # Long quiet and only Home watching: check rarely (one shared budget).
            if not playing and "screen" not in self._wants and self.idle_seconds() > QUIET_S:
                every = max(every, QUIET_EVERY)
            return every

    def refresh(self, delay=0.0):
        """Check again soon (after a command, or when a page opens)."""
        if delay <= 0:
            self._wake.set()
        else:
            threading.Timer(delay, self._wake.set).start()

    # ── Listeners ──

    def add_listener(self, cb):
        if cb not in self._listeners:
            self._listeners.append(cb)

    def remove_listener(self, cb):
        if cb in self._listeners:
            self._listeners.remove(cb)

    def _notify(self):
        if self._notify_pending:
            return
        self._notify_pending = True
        try:
            from kivy.clock import Clock
            Clock.schedule_once(self._deliver, 0)
        except Exception:
            self._deliver()

    def _deliver(self, *_):
        self._notify_pending = False
        for cb in list(self._listeners):
            try:
                cb()
            except Exception as e:
                PIHOME_LOGGER.error(f"Spotify: listener failed: {e}")

    # ── Reading state ──

    def progress_ms(self):
        return sv.progress_at(self.state, self.fetched_at, time.monotonic())

    def idle_seconds(self):
        if self.state and self.state.get("playing"):
            return 0
        if self._paused_since is None:
            return 0
        return time.monotonic() - self._paused_since

    def art_path(self, url):
        """The local file for a cover URL, or "" (downloading, or none)."""
        if not url:
            return ""
        path = self._art.get(url)
        if path is None:
            self._art[url] = ""
            threading.Thread(target=self._download, args=(url,), daemon=True).start()
            return ""
        return path

    def tint(self, url):
        """A cover's average colour, lifted to read as a glow; None until known."""
        return self._tints.get(url)

    @staticmethod
    def _tint_of(path):
        try:
            from PIL import Image
            with Image.open(path) as im:
                small = im.convert("RGB").resize((12, 12))
                px = list(small.getdata())
        except Exception:
            return None
        n = float(len(px)) or 1.0
        r, g, b = (sum(p[i] for p in px) / n / 255.0 for i in range(3))
        return glow_from(r, g, b)

    # ── The worker ──

    def _run(self):
        while not self._stop.is_set():
            interval = self._interval()
            if interval is None or not self.connected() or not self.available:
                self._wake.wait()
                self._wake.clear()
                continue
            wait = self._backoff_until - time.monotonic()
            if wait > 0:
                self._wake.wait(wait)
                self._wake.clear()
                continue
            try:
                self._poll()
            except Exception as e:
                PIHOME_LOGGER.error(f"Spotify: check failed: {e}")
            self._wake.wait(self._interval() or 60)
            self._wake.clear()

    def _poll(self):
        code, data = self._api("get", "/me/player", params={"additional_types": "episode"})
        if code is None:
            return
        if code in (200, 204):
            state = sv.parse_state(data) if code == 200 else None
            changed = self._apply(state)
            if changed:
                self._after_song_change()
            elif "screen" in self._wants and time.monotonic() - self._queue_at > 45:
                self._fetch_queue()
            self._notify()

    def _apply(self, state):
        """Store a fresh state; True when the song changed."""
        with self._lock:
            prev = self.state
            self.state, self.fetched_at = state, time.monotonic()
            if self.error in (OFFLINE, NO_DEVICE) and state:
                self.error = ""
            if state and state["playing"]:
                self._paused_since = None
            elif self._paused_since is None:
                self._paused_since = time.monotonic()
            dev = (state or {}).get("device") or {}
            if dev.get("id") and dev.get("id") != self.last_device.get("id"):
                self.last_device = {"id": dev["id"], "name": dev.get("name") or "Speaker"}
                self._save_state()
            item = (state or {}).get("item")
            key = item["uri"] if item else None
            changed = key != self._last_item
            self._last_item = key
        if item and item.get("art_url"):
            self.art_path(item["art_url"])
        return changed or (prev is None) != (state is None)

    def _after_song_change(self):
        state = self.state
        self.saved = None
        if not state or not state.get("item"):
            self.queue = []
            return
        self._fetch_queue()
        uri = state.get("context_uri")
        if state.get("context_type") == "playlist" and uri and uri not in self.names:
            self._lookup_playlist(uri)
        item = state["item"]
        if item["kind"] == "track" and "user-library-read" not in self.missing_scopes():
            code, data = self._api("get", "/me/library/contains", params={"uris": item["uri"]})
            if code == 200 and isinstance(data, list) and data:
                self.saved = bool(data[0])

    def _fetch_queue(self):
        self._queue_at = time.monotonic()
        code, data = self._api("get", "/me/player/queue")
        if code == 200:
            self.queue = sv.parse_queue(data)
            for q in self.queue[:6]:
                self.art_path(q["thumb_url"])

    def _lookup_playlist(self, uri):
        _kind, pid = sv.uri_id(uri)
        if not pid:
            return
        code, data = self._api("get", "/playlists/" + pid, params={"fields": "name,images"})
        if code == 200 and isinstance(data, dict):
            self.names[uri] = data.get("name") or ""
            self.names[uri + "#art"] = sv.pick_image(data.get("images"), 200)

    # ── HTTP ──

    def _token(self):
        with self._token_lock:
            if self._access and time.monotonic() < self._expires - 60:
                return self._access
            if not self.connected():
                return None
            b64 = base64.b64encode(f"{self._cid}:{self._csec}".encode()).decode()
            try:
                r = requests.post(TOKEN_URL, data={"grant_type": "refresh_token",
                                                   "refresh_token": self._rtok},
                                  headers={"Authorization": f"Basic {b64}"}, timeout=10)
            except Exception as e:
                self.error = OFFLINE
                PIHOME_LOGGER.warning(f"Spotify: token refresh failed: {e}")
                return None
            if r.status_code != 200:
                PIHOME_LOGGER.error(f"Spotify: token refresh refused ({r.status_code})")
                if r.status_code in (400, 401):
                    self.error = REAPPROVE
                    self._refused = self._rtok
                    self._notify()
                return None
            data = r.json()
            self._take_tokens(data)
            return self._access

    def _take_tokens(self, data):
        self._refused = None
        self._access = data.get("access_token")
        self._expires = time.monotonic() + int(data.get("expires_in") or 3600)
        scope = data.get("scope") or ""
        if scope and scope != self._granted:
            self._granted = scope
            self._save_state()
        rtok = data.get("refresh_token")
        if rtok and rtok != self._rtok:
            self._rtok = rtok
            CONFIG.set("spotify", "refresh_token", rtok)
        if self.error == REAPPROVE and not self.missing_scopes():
            self.error = ""

    def _api(self, method, path, params=None, body=None, retry=True):
        """(status, json-or-None); status None when not sent (no token, offline)."""
        if not self.available:
            return None, None
        if time.monotonic() < self._backoff_until:
            return None, None
        token = self._token()
        if not token:
            return None, None
        try:
            r = requests.request(method.upper(), API + path, params=params, json=body,
                                 headers={"Authorization": f"Bearer {token}"}, timeout=8)
        except Exception as e:
            if self.error != OFFLINE:
                PIHOME_LOGGER.warning(f"Spotify: {method.upper()} {path} failed: {e}")
            self.error = OFFLINE
            self._notify()
            return None, None
        code = r.status_code
        if code == 401 and retry:
            self._access = None
            return self._api(method, path, params, body, retry=False)
        if code == 429:
            try:
                wait = int(r.headers.get("Retry-After") or 30)
            except ValueError:
                wait = 30
            self._backoff_until = time.monotonic() + min(max(wait, 5), 3600)
            PIHOME_LOGGER.warning(f"Spotify: rate limited, waiting {wait}s")
            return code, None
        try:
            data = r.json() if r.content else None
        except ValueError:
            data = None
        if code == 403 and "scope" in json.dumps(data or {}).lower():
            self.error = REAPPROVE
        elif code == 404 and "device" in json.dumps(data or {}).lower():
            self.error = NO_DEVICE
        elif code >= 400:
            PIHOME_LOGGER.warning(f"Spotify: {method.upper()} {path} -> {code}")
        return code, data

    def _download(self, url):
        path = os.path.join(ART_DIR, sv.safe_name(url) + ".jpg")
        try:
            if not os.path.exists(path):
                os.makedirs(ART_DIR, exist_ok=True)
                r = requests.get(url, timeout=10)
                if r.status_code != 200 or len(r.content) > 2_000_000:
                    self._art.pop(url, None)
                    return
                tmp = path + ".part"
                with open(tmp, "wb") as f:
                    f.write(r.content)
                os.replace(tmp, path)
                self._prune_art()
            self._tints[url] = self._tint_of(path)
            self._art[url] = path
            self._notify()
        except Exception as e:
            self._art.pop(url, None)
            PIHOME_LOGGER.warning(f"Spotify: cover download failed: {e}")

    @staticmethod
    def _prune_art():
        try:
            files = sorted((os.path.join(ART_DIR, n) for n in os.listdir(ART_DIR)),
                           key=os.path.getmtime)
            for p in files[:-ART_KEEP]:
                os.remove(p)
        except OSError:
            pass

    # ── Commands (any thread; each runs off the main thread) ──

    def _command(self, fn, *args):
        def run():
            try:
                fn(*args)
            except Exception as e:
                PIHOME_LOGGER.error(f"Spotify: command failed: {e}")
            self._notify()
            self.refresh(0.4)
            self.refresh(1.5)
        threading.Thread(target=run, daemon=True, name="spotify-cmd").start()

    def _optimistic(self, **changes):
        with self._lock:
            if not self.state:
                return
            st = dict(self.state)
            if "playing" in changes:
                st["progress_ms"] = sv.progress_at(self.state, self.fetched_at, time.monotonic())
                self.fetched_at = time.monotonic()
            st.update(changes)
            self.state = st
        self._notify()

    def _player(self, method, path, params=None, body=None):
        code, _ = self._api(method, "/me/player" + path, params=params, body=body)
        if code == 404 and self.error == NO_DEVICE:
            self._notify()
        return code

    def toggle(self):
        playing = bool(self.state and self.state.get("playing"))
        if self.state:
            self._optimistic(playing=not playing)
        if playing:
            self._command(self._player, "put", "/pause")
        elif self.state and self.state.get("device", {}).get("id"):
            self._command(self._player, "put", "/play")
        else:
            self.resume()

    def next(self):
        self._command(self._player, "post", "/next")

    def previous(self):
        self._command(self._player, "post", "/previous")

    def seek(self, ms):
        self._optimistic(progress_ms=int(ms))
        self.fetched_at = time.monotonic()
        self._command(self._player, "put", "/seek", {"position_ms": int(ms)})

    def toggle_shuffle(self):
        on = not (self.state or {}).get("shuffle")
        self._optimistic(shuffle=on)
        self._command(self._player, "put", "/shuffle", {"state": "true" if on else "false"})

    def cycle_repeat(self):
        mode = sv.REPEAT_NEXT[(self.state or {}).get("repeat", "off")]
        self._optimistic(repeat=mode)
        self._command(self._player, "put", "/repeat", {"state": mode})

    def set_volume(self, volume):
        """Coalesced: a fast knob sends only the latest value."""
        volume = max(0, min(100, int(volume)))
        with self._lock:
            if self.state and self.state.get("device"):
                dev = dict(self.state["device"], volume=volume)
                self.state = dict(self.state, device=dev)
            first = self._pending_volume is None
            self._pending_volume = volume
        self._notify()
        if first:
            threading.Timer(0.25, self._send_volume).start()

    def _send_volume(self):
        with self._lock:
            volume, self._pending_volume = self._pending_volume, None
        if volume is not None:
            self._player("put", "/volume", {"volume_percent": volume})

    def volume(self):
        dev = (self.state or {}).get("device") or {}
        return dev.get("volume")

    def transfer(self, device_id, play=True):
        def run():
            code = self._player("put", "", body={"device_ids": [device_id], "play": bool(play)})
            if code in (200, 202, 204):
                self.error = ""
        self._command(run)

    def resume(self):
        """Play again on the last speaker (from Nothing playing)."""
        dev = self.last_device.get("id")
        if dev:
            self.transfer(dev, play=True)
        else:
            self.error = NO_DEVICE
            self._notify()

    def _target_device(self):
        dev = ((self.state or {}).get("device") or {}).get("id") or self.last_device.get("id")
        return {"device_id": dev} if dev else None

    def play_uri(self, uri, context=True):
        """Play a playlist, album or artist (context) or one song."""
        body = {"context_uri": uri} if context else {"uris": [uri]}
        self._command(self._player, "put", "/play", self._target_device(), body)

    def play_liked(self):
        def run():
            code, data = self._api("get", "/me/tracks", params={"limit": 50})
            uris = [((i or {}).get("track") or {}).get("uri") for i in (data or {}).get("items") or []]
            uris = [u for u in uris if u]
            if code == 200 and uris:
                self._player("put", "/play", self._target_device(), {"uris": uris})
        self._command(run)

    def like(self, on):
        item = (self.state or {}).get("item")
        if not item or item["kind"] != "track":
            return
        self.saved = bool(on)
        self._notify()

        def run():
            code, _ = self._api("put" if on else "delete", "/me/library", params={"uris": item["uri"]})
            if code is not None and code >= 400:
                self.saved = not on
        self._command(run)

    # ── Pages that ask for more ──

    def refresh_devices(self):
        def run():
            code, data = self._api("get", "/me/player/devices")
            if code == 200:
                self.devices = sv.parse_devices(data)
        self._command(run)

    def refresh_queue(self):
        self._command(self._fetch_queue)

    def refresh_library(self, force=False):
        if not force and time.monotonic() - self._library_at < LIBRARY_MAX_AGE and self.recent:
            return
        self._library_at = time.monotonic()

        def run():
            code, data = self._api("get", "/me/player/recently-played", params={"limit": 40})
            if code == 200:
                for uri in sv.playlist_ids(data)[:6]:
                    if uri not in self.names:
                        self._lookup_playlist(uri)
                self.recent = sv.parse_recent(data, self.names)
                self.last_played = sv.last_played(data, self.names)
                if self.last_played:
                    self.art_path(self.last_played["item"]["art_url"])
            code, data = self._api("get", "/me/playlists", params={"limit": 20})
            if code == 200:
                self.playlists = sv.parse_playlists(data)
            code, data = self._api("get", "/me/tracks", params={"limit": 1})
            if code == 200 and isinstance(data, dict):
                self.liked_total = data.get("total")
            for t in (self.recent + self.playlists)[:16]:
                self.art_path(t["art_url"])
        self._command(run)

    # ── Connecting ──

    def auth_url(self, redirect):
        return AUTH_URL + "?" + urllib.parse.urlencode({
            "response_type": "code", "client_id": self._cid,
            "scope": " ".join(sv.SCOPES), "redirect_uri": redirect})

    def exchange(self, code, redirect):
        """Swap the code Spotify sent back for tokens (any thread)."""
        b64 = base64.b64encode(f"{self._cid}:{self._csec}".encode()).decode()
        try:
            r = requests.post(TOKEN_URL, data={"grant_type": "authorization_code", "code": code,
                                               "redirect_uri": redirect},
                              headers={"Authorization": f"Basic {b64}"}, timeout=10)
        except Exception as e:
            PIHOME_LOGGER.error(f"Spotify: connecting failed: {e}")
            return False
        if r.status_code != 200:
            PIHOME_LOGGER.error(f"Spotify: connecting refused ({r.status_code})")
            return False
        with self._token_lock:
            self._take_tokens(r.json())
        self.error = ""
        PIHOME_LOGGER.info("Spotify: connected")
        self._notify()
        self._wake.set()
        return True

    def shutdown(self):
        self._stop.set()
        self._wake.set()


SPOTIFY = SpotifyService()
