"""What the Spotify screen and its Home widgets show, from Web API responses.

Kivy-free and pure, so it is unit-tested (``tests/test_view.py``). The service
(``services/spotify_service.py``) fetches; this module turns each response into
plain dicts, and those into the words and payloads the pages and Home draw.

All text is ASCII where it is ours: the screen's font (Nunito) has no en dash,
bullet or ellipsis. Song and artist names are passed through as Spotify sends
them; Home forces its own text to ASCII.
"""

import re

SCOPES = (
    "user-read-currently-playing",
    "user-read-playback-state",
    "user-modify-playback-state",
    "user-read-recently-played",
    "playlist-read-private",
    "user-library-read",
    "user-library-modify",
)
# Granted by PiHome before the redesign; a token with only these still plays.
BASIC_SCOPES = SCOPES[:3]

REPEAT_NEXT = {"off": "context", "context": "track", "track": "off"}
VOLUME_STEP = 5

DEVICE_ICONS = {
    "computer": "computer", "smartphone": "smartphone", "tablet": "smartphone",
    "speaker": "speaker", "tv": "tv", "avr": "speaker_group", "stb": "tv",
    "audiodongle": "cast", "castvideo": "cast", "castaudio": "cast",
    "automobile": "directions_car", "gameconsole": "tv",
}
DEVICE_KINDS = {
    "computer": "Computer", "smartphone": "Phone", "tablet": "Tablet", "speaker": "Speaker",
    "tv": "TV", "avr": "Receiver", "stb": "TV box", "audiodongle": "Cast device",
    "castvideo": "Cast device", "castaudio": "Cast device", "automobile": "Car",
    "gameconsole": "Game console",
}
LEAD_COLORS = ("#F0A57F", "#E9C78A", "#A8E0B4", "#C9B6F2", "#9FD0F0", "#E9A5C9")


# ── Small helpers ───────────────────────────────────────────────────────────

def fmt_ms(ms):
    """3:07, or 1:02:09 past an hour. Negative or missing reads 0:00."""
    try:
        s = max(0, int(ms or 0) // 1000)
    except (TypeError, ValueError):
        s = 0
    h, rem = divmod(s, 3600)
    m, sec = divmod(rem, 60)
    return "{}:{:02d}:{:02d}".format(h, m, sec) if h else "{}:{:02d}".format(m, sec)


def pick_image(images, want=300):
    """The smallest image at least ``want`` px wide, else the largest; its URL."""
    good = [i for i in images or [] if isinstance(i, dict) and i.get("url")]
    if not good:
        return ""
    sized = sorted(good, key=lambda i: i.get("width") or 0)
    for img in sized:
        if (img.get("width") or 0) >= want:
            return img["url"]
    return sized[-1]["url"]


def uri_id(uri):
    """spotify:playlist:ABC -> ("playlist", "ABC"); anything else -> ("", "")."""
    parts = (uri or "").split(":")
    if len(parts) >= 3 and parts[0] == "spotify":
        return parts[-2], parts[-1]
    return "", ""


def fix_redirect(url, http_port=8989, https_port=8990):
    """A redirect URI that asks for https on PiHome's plain HTTP port, moved to
    the HTTPS callback port. Anything else is returned unchanged."""
    import urllib.parse
    try:
        parts = urllib.parse.urlsplit(url)
        port = parts.port
    except ValueError:
        return url
    if parts.scheme == "https" and port == http_port:
        host = parts.hostname or ""
        return urllib.parse.urlunsplit(parts._replace(netloc=f"{host}:{https_port}"))
    return url


def scopes_missing(granted):
    """The scopes PiHome asks for that a token's ``scope`` string lacks.
    An empty string means unknown (an old token): nothing is reported."""
    if not granted:
        return []
    have = set(granted.split())
    return [s for s in SCOPES if s not in have]


# ── Playback state ──────────────────────────────────────────────────────────

def parse_item(item):
    """A track or episode as {id, uri, title, artist, album, art_url, duration_ms, kind}."""
    if not isinstance(item, dict) or not item.get("name"):
        return None
    kind = item.get("type") or "track"
    if kind == "episode":
        show = item.get("show") or {}
        artist = show.get("name") or ""
        album = show.get("publisher") or ""
        images = item.get("images") or show.get("images") or []
    else:
        artist = ", ".join(a.get("name", "") for a in item.get("artists") or [] if a.get("name"))
        album_obj = item.get("album") or {}
        album = album_obj.get("name") or ""
        images = album_obj.get("images") or []
    return {"id": item.get("id") or "", "uri": item.get("uri") or "", "title": item["name"],
            "artist": artist, "album": album, "art_url": pick_image(images, 300),
            "thumb_url": pick_image(images, 64), "duration_ms": int(item.get("duration_ms") or 0),
            "kind": kind}


def parse_state(data):
    """GET /me/player -> a state dict, or None when nothing is playing anywhere."""
    if not isinstance(data, dict):
        return None
    item = parse_item(data.get("item"))
    device = data.get("device") or {}
    ctx = data.get("context") or {}
    if item is None and not device:
        return None
    vol = device.get("volume_percent")
    return {
        "playing": bool(data.get("is_playing")),
        "item": item,
        "progress_ms": int(data.get("progress_ms") or 0),
        "shuffle": bool(data.get("shuffle_state")),
        "repeat": data.get("repeat_state") if data.get("repeat_state") in REPEAT_NEXT else "off",
        "device": {"id": device.get("id") or "", "name": device.get("name") or "",
                   "type": (device.get("type") or "").lower(),
                   "volume": int(vol) if isinstance(vol, (int, float)) else None,
                   "supports_volume": bool(device.get("supports_volume", vol is not None))},
        "context_uri": ctx.get("uri") or "",
        "context_type": ctx.get("type") or "",
        "ad": data.get("currently_playing_type") == "ad",
    }


def progress_at(state, fetched_at, now):
    """The position now, moved on from the last fetch while playing (ms)."""
    if not state or not state.get("item"):
        return 0
    ms = state["progress_ms"]
    if state["playing"]:
        ms += int(max(0.0, now - fetched_at) * 1000)
    return min(ms, state["item"]["duration_ms"] or ms)


def context_line(state, names):
    """The kicker over the title: where this song is playing from.
    ``names`` maps a context URI to its name (playlists are looked up)."""
    if not state or not state.get("item"):
        return ""
    kind, uri = state.get("context_type"), state.get("context_uri")
    name = names.get(uri, "") if uri else ""
    if kind == "playlist":
        return ("FROM YOUR PLAYLIST  -  " + name.upper()) if name else "FROM A PLAYLIST"
    if kind == "album":
        return "FROM THE ALBUM"
    if kind == "artist":
        return "FROM THE ARTIST  -  " + state["item"]["artist"].split(",")[0].upper()
    if kind == "collection":
        return "FROM YOUR LIKED SONGS"
    if kind == "show" or state["item"]["kind"] == "episode":
        return "PODCAST"
    return "NOW PLAYING"


def play_icon(state):
    return "pause" if state and state.get("playing") else "play_arrow"


def repeat_icon(mode):
    return "repeat_one" if mode == "track" else "repeat"


# ── Queue, devices, library ─────────────────────────────────────────────────

def parse_queue(data, limit=20):
    """GET /me/player/queue -> the songs after this one."""
    out = []
    for raw in (data or {}).get("queue") or []:
        item = parse_item(raw)
        if item:
            out.append(item)
        if len(out) >= limit:
            break
    return out


def parse_devices(data):
    """GET /me/player/devices -> devices, the active one first."""
    out = []
    for d in (data or {}).get("devices") or []:
        if not isinstance(d, dict) or not d.get("id"):
            continue
        kind = (d.get("type") or "").lower()
        vol = d.get("volume_percent")
        out.append({"id": d["id"], "name": d.get("name") or "Speaker",
                    "kind": DEVICE_KINDS.get(kind, "Speaker"),
                    "icon": DEVICE_ICONS.get(kind, "speaker"),
                    "active": bool(d.get("is_active")),
                    "restricted": bool(d.get("is_restricted")),
                    "volume": int(vol) if isinstance(vol, (int, float)) else None,
                    "supports_volume": bool(d.get("supports_volume", vol is not None))})
    out.sort(key=lambda d: (not d["active"], d["name"].lower()))
    return out


def _playlist_total(p):
    for key in ("items", "tracks"):          # "tracks" was renamed "items" in 2026
        obj = p.get(key)
        if isinstance(obj, dict) and isinstance(obj.get("total"), int):
            return obj["total"]
    return None


def parse_playlists(data):
    out = []
    for p in (data or {}).get("items") or []:
        if not isinstance(p, dict) or not p.get("uri"):
            continue
        n = _playlist_total(p)
        out.append({"uri": p["uri"], "title": p.get("name") or "Playlist",
                    "sub": "{} song{}".format(n, "" if n == 1 else "s") if n is not None else "Playlist",
                    "art_url": pick_image(p.get("images"), 200)})
    return out


def parse_recent(data, names, limit=6):
    """GET /me/player/recently-played -> "Jump back in": one tile per playlist,
    album or artist played from (newest first), else per song."""
    out, seen = [], set()
    for entry in (data or {}).get("items") or []:
        track = entry.get("track") if isinstance(entry, dict) else None
        item = parse_item(track)
        if not item:
            continue
        ctx = entry.get("context") or {}
        uri, kind = ctx.get("uri") or "", ctx.get("type") or ""
        if kind == "playlist" and uri:
            tile = {"uri": uri, "title": names.get(uri) or "Playlist", "sub": "Playlist",
                    "art_url": names.get(uri + "#art") or item["art_url"], "context": True}
        elif kind == "album" and uri:
            tile = {"uri": uri, "title": item["album"] or item["title"],
                    "sub": "Album  -  " + item["artist"], "art_url": item["art_url"], "context": True}
        elif kind == "artist" and uri:
            tile = {"uri": uri, "title": item["artist"].split(",")[0], "sub": "Artist",
                    "art_url": item["art_url"], "context": True}
        else:
            tile = {"uri": item["uri"], "title": item["title"], "sub": item["artist"],
                    "art_url": item["art_url"], "context": False}
        if tile["uri"] in seen:
            continue
        seen.add(tile["uri"])
        out.append(tile)
        if len(out) >= limit:
            break
    return out


def when_text(played_at, now):
    """An ISO time from Spotify (UTC) as "today, 9:40 PM", "last night, 9:40 PM",
    "yesterday, 2:05 PM" or "Mon 2:05 PM". ``now`` is an aware local datetime."""
    from datetime import datetime, timedelta
    try:
        t = datetime.fromisoformat(played_at.replace("Z", "+00:00")).astimezone(now.tzinfo)
    except (AttributeError, ValueError, TypeError):
        return ""
    clock = t.strftime("%I:%M %p").lstrip("0")
    days = (now.date() - t.date()).days
    if days <= 0:
        return "today, " + clock
    if days == 1:
        return ("last night, " if t.hour >= 18 else "yesterday, ") + clock
    if days < 7:
        return t.strftime("%a ") + clock
    return t.strftime("%b ") + str(t.day)


def last_played(data, names, now=None):
    """The newest recently-played song: {item, context, context_uri, when}."""
    from datetime import datetime
    for entry in (data or {}).get("items") or []:
        item = parse_item((entry or {}).get("track"))
        if not item:
            continue
        ctx = entry.get("context") or {}
        uri = ctx.get("uri") or ""
        kind = ctx.get("type") or ""
        if kind == "playlist":
            context = names.get(uri) or "A playlist"
        elif kind == "album":
            context = item["album"]
        elif kind == "artist":
            context = item["artist"].split(",")[0]
        else:
            context = item["album"]
        now = now or datetime.now().astimezone()
        return {"item": item, "context": context, "context_uri": uri if kind else "",
                "when": when_text(entry.get("played_at") or "", now)}
    return None


def playlist_ids(data):
    """The playlist URIs a recently-played response names (to look up their names)."""
    out = []
    for entry in (data or {}).get("items") or []:
        ctx = (entry or {}).get("context") or {}
        if ctx.get("type") == "playlist" and ctx.get("uri") and ctx["uri"] not in out:
            out.append(ctx["uri"])
    return out


# ── Home ────────────────────────────────────────────────────────────────────

IDLE_HIDE_S = 20 * 60        # a paused song leaves the panel after this long


def _lead(i, text):
    return {"text": text, "color": LEAD_COLORS[i % len(LEAD_COLORS)]}


def next_rows(queue, n):
    rows = []
    for i, item in enumerate(queue[:n]):
        rows.append({"lead": _lead(i + 1, "Next" if i == 0 else ("Then" if n <= 2 else str(i + 1))),
                     "label": item["title"], "value": item["artist"]})
    return rows


def chip_payload(state, queue, progress_ms, device_name=""):
    """``progress`` chip: the song and how far through it; the peek lists what's
    next and has previous, play/pause and next buttons."""
    item = state.get("item") if state else None
    if not item:
        return {"key": "SPOTIFY", "percent": 0, "caption": "Nothing playing", "tone": "default"}
    pct = 100.0 * progress_ms / item["duration_ms"] if item["duration_ms"] else 0
    rows = [{"lead": _lead(0, "Now"), "label": item["title"], "value": item["artist"]}]
    rows += [{"lead": _lead(i + 1, "Next" if i == 0 else str(i + 1)), "label": q["title"],
              "value": q["artist"]} for i, q in enumerate(queue[:5])]
    return {
        "key": "PLAYING" if state["playing"] else "PAUSED",
        "percent": round(pct, 1),
        "caption": item["title"],
        "tone": "accent" if state["playing"] else "default",
        "rows": rows,
        "actions": [{"id": "previous", "icon": "skip_previous"},
                    {"id": "toggle", "icon": play_icon(state), "primary": True},
                    {"id": "next", "icon": "skip_next"}],
    }


def panel_payload(state, queue, progress_ms, art_path, idle_s=0):
    """``panel``: cover, title, artist, progress and the next two songs. Hides
    when nothing is playing, or a song has sat paused a while."""
    item = state.get("item") if state else None
    if not item:
        return {"key": "NOW PLAYING", "title": "Nothing playing", "hide": True}
    out = {"key": "NOW PLAYING" if state["playing"] else "PAUSED",
           "title": item["title"], "subtitle": item["artist"],
           "progress": round(progress_ms / float(item["duration_ms"]), 3) if item["duration_ms"] else 0,
           "rows": next_rows(queue, 2)}
    if art_path:
        out["art"] = art_path
    name = (state.get("device") or {}).get("name") or ""
    if name:
        out["badge"] = {"text": name[:12], "tone": "good" if state["playing"] else "default"}
    if not state["playing"] and idle_s >= IDLE_HIDE_S:
        out["hide"] = True
    return out


SAMPLE_CHIP = {"key": "PLAYING", "percent": 41, "caption": "Low Tide Radio",
               "rows": [{"lead": _lead(0, "Now"), "label": "Low Tide Radio", "value": "Marlow & the Lanterns"},
                        {"lead": _lead(1, "Next"), "label": "Copper Sky", "value": "Juniper Vale"},
                        {"lead": _lead(2, "2"), "label": "Northbound", "value": "Kestrel Hart"}],
               "actions": [{"id": "previous", "icon": "skip_previous"},
                           {"id": "toggle", "icon": "pause", "primary": True},
                           {"id": "next", "icon": "skip_next"}]}
SAMPLE_PANEL = {"key": "NOW PLAYING", "title": "Low Tide Radio", "subtitle": "Marlow & the Lanterns",
                "progress": 0.41, "badge": {"text": "Living Room", "tone": "good"},
                "rows": [{"lead": _lead(1, "Next"), "label": "Copper Sky", "value": "Juniper Vale"},
                         {"lead": _lead(2, "Then"), "label": "Northbound", "value": "Kestrel Hart"}]}


def safe_name(url):
    """A cache file name for an image URL (its last path part, letters and digits)."""
    tail = (url or "").rstrip("/").split("/")[-1]
    return re.sub(r"[^A-Za-z0-9]", "", tail)[:64] or "art"
