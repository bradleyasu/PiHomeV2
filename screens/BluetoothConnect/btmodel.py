"""What the Bluetooth screen shows, worked out without Kivy or bleak.

The screen turns BLE_SERVICE snapshots into device cards, a live feed of the
commands devices send, and the bind sheet's catalogue of actions. All of that
is decided here so it can be tested headlessly (tests/test_btmodel.py).
"""

import time

# Tones the screen maps to theme colours.
TONE_OK = "ok"
TONE_WARN = "warn"
TONE_MUTED = "muted"
TONE_ACCENT = "accent"

# Which view the body shows.
VIEW_INSTALLING = "installing"
VIEW_OFF = "off"
VIEW_EMPTY = "empty"
VIEW_DEVICES = "devices"

# A feed row this recent is highlighted as "just arrived".
FRESH_SECONDS = 8


def ago(ts, now=None):
    """'just now', '12 s ago', '4 min ago', '2 h ago', '3 d ago'; '' for no time."""
    if not ts:
        return ""
    seconds = max(0, int((now if now is not None else time.time()) - ts))
    if seconds < 5:
        return "just now"
    if seconds < 60:
        return f"{seconds} s ago"
    if seconds < 3600:
        return f"{seconds // 60} min ago"
    if seconds < 86400:
        return f"{seconds // 3600} h ago"
    return f"{seconds // 86400} d ago"


def ascii_text(text):
    """Nunito has no glyphs past ASCII; anything else would draw as a box."""
    return "".join(ch if 32 <= ord(ch) < 127 else "?" for ch in str(text or ""))


# ── Header and view ─────────────────────────────────────────────────────────

def screen_state(snapshot):
    """(view, pill text, pill tone) for a service snapshot."""
    devices = snapshot.get("devices") or []
    if not snapshot.get("available"):
        return VIEW_INSTALLING, "Installing", TONE_WARN
    if not snapshot.get("enabled"):
        return VIEW_OFF, "Off", TONE_MUTED
    if snapshot.get("scanning") and not devices:
        return VIEW_EMPTY, "Looking nearby", TONE_ACCENT
    if not devices:
        return VIEW_EMPTY, "No devices yet", TONE_ACCENT
    connected = sum(1 for d in devices if d.get("connected"))
    tone = TONE_WARN if connected == 0 else TONE_OK
    return VIEW_DEVICES, f"{connected} of {len(devices)} connected", tone


# ── Device cards ────────────────────────────────────────────────────────────

def friendly_error(text):
    """Plain words for the BlueZ / bleak errors a card can show."""
    text = ascii_text(text).strip()
    low = text.lower()
    if not text:
        return ""
    if "inprogress" in low or "in progress" in low:
        return "Connecting..."
    if "timed out" in low or "timeout" in low:
        return "Not answering, retrying"
    if "abort" in low or "error.failed" in low or "not connected" in low:
        return "Couldn't connect, retrying"
    if text.startswith("[org.bluez.Error."):
        # "[org.bluez.Error.X] Message" -> "Message"
        text = text.split("]", 1)[-1].strip() or text
    return text[:60]


def device_card(device, now=None):
    """Name, state line, tone and detail line for one paired device."""
    name = ascii_text(device.get("name") or "BLE device")
    error = friendly_error(device.get("error") or "")
    last = device.get("last_command") or ""
    last_ts = device.get("last_command_ts") or 0
    seen = device.get("last_seen") or 0

    if device.get("connected"):
        state, tone = "Connected", TONE_OK
        if error:
            # Connected but held back, e.g. waiting for the pair-key answer.
            state, tone = error, TONE_WARN
        if last:
            sub = f"Last: {ascii_text(last)}, {ago(last_ts, now)}"
        else:
            sub = "No buttons pressed yet"
    else:
        state, tone = (error or "Not connected, retrying"), TONE_WARN
        sub = f"Last seen {ago(seen, now)}" if seen else "Never connected"
    return {
        "name": name,
        "address": device.get("address", ""),
        "state": state,
        "tone": tone,
        "sub": sub,
        "connected": bool(device.get("connected")),
    }


# ── Bindings ────────────────────────────────────────────────────────────────

def find_binding(bindings, command, address=None):
    """The binding a command resolves to: this device's first, then any device's."""
    command = str(command or "").strip().lower()
    exact = wildcard = None
    for rule in bindings or []:
        if str(rule.get("command", "")).lower() != command:
            continue
        device = rule.get("device")
        if device and address and device == address:
            exact = rule
        elif not device:
            wildcard = rule
    return exact or wildcard


def describe_action(binding):
    """Short text for what a binding does."""
    if not binding:
        return "Not bound"
    text = (binding.get("description") or "").strip()
    if text:
        return ascii_text(text)
    event = binding.get("event") or {}
    etype = event.get("type", "?")
    for key in ("message", "label", "app", "entity_id", "name", "level"):
        value = event.get(key)
        if value not in (None, ""):
            return ascii_text(f"{etype}: {value}")
    return ascii_text(str(etype))


def feed_rows(recent, bindings, now=None, limit=25):
    """Rows for the live feed, newest first."""
    now = now if now is not None else time.time()
    rows = []
    for entry in (recent or [])[:limit]:
        command = str(entry.get("command") or "")
        value = entry.get("value")
        address = entry.get("address")
        result = str(entry.get("result") or "")
        binding = find_binding(bindings, command, address)
        token = command if value is None else f"{command} {value}"

        if result.startswith("ignored"):
            action, tone, unbound = "Ignored: no pair-key answer yet", TONE_WARN, False
        elif binding is None:
            action, tone, unbound = "Not bound", TONE_MUTED, True
        elif binding.get("enabled") is False or result == "disabled":
            action, tone, unbound = describe_action(binding) + " (off)", TONE_MUTED, False
        else:
            action, tone, unbound = describe_action(binding), "", False

        rows.append({
            "token": ascii_text(token)[:18],
            "command": command,
            "value": value,
            "address": address,
            "device": ascii_text(entry.get("name") or "BLE device"),
            "action": action,
            "tone": tone,
            "unbound": unbound,
            "bound": binding is not None,
            "meta": f"{ascii_text(entry.get('name') or 'BLE device')} - {ago(entry.get('ts'), now)}",
            "fresh": (now - (entry.get("ts") or 0)) < FRESH_SECONDS,
        })
    return rows


# ── The bind sheet's catalogue ──────────────────────────────────────────────
# Shared with the Automations screen: see components/ActionPicker/actionmodel.py.

from components.ActionPicker.actionmodel import (  # noqa: E402,F401
    BRIGHTNESS_LEVELS, KIND_APP, KIND_HA, KIND_MESSAGE, KIND_SCREEN, KIND_SOUND,
    KIND_TIMER, KINDS, TIMER_MINUTES, app_choices, choice as _choice, empty_hint,
    ha_choices, index_of_event, kind_of_event, question_choice, screen_choices, sound_choices,
    timer_choices,
)


def message_choices(command, device_name):
    who = ascii_text(device_name or "Bluetooth")
    token = ascii_text(command)
    return [
        _choice(f"{who}: {token}", "Toast with the button name", "chat_bubble",
                {"type": "toast", "message": f"{who}: {token}", "level": "info",
                 "timeout": 4}, f"Show '{token}'"),
        _choice(f"{who}: the value", "Toast with the number it sends", "chat_bubble",
                {"type": "toast", "message": f"{who}: $1", "level": "info",
                 "timeout": 4}, "Show the value"),
    ]


# ── Pairing ─────────────────────────────────────────────────────────────────

def signal_bars(rssi):
    """0-3 bars from an advertisement's RSSI (dBm)."""
    try:
        rssi = int(rssi)
    except (TypeError, ValueError):
        return 0
    if rssi >= -65:
        return 3
    if rssi >= -80:
        return 2
    return 1


def split_found(found):
    """(PiHome devices, others), strongest signal first, paired ones dropped."""
    fresh = [d for d in (found or {}).values() if not d.get("paired")]
    fresh.sort(key=lambda d: -(d.get("rssi") if isinstance(d.get("rssi"), int) else -999))
    return ([d for d in fresh if d.get("compatible")],
            [d for d in fresh if not d.get("compatible")])
