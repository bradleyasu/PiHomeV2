# PiHome

**A home hub that isn't watching you.**

PiHome is an open-source home hub for the Raspberry Pi and the official 7" touchscreen. It does what an Echo Show or Nest Hub does (the time, the weather, your lights, music, calendar and automations) without a microphone, a camera, a big tech account or a cloud. Everything runs on the Pi in your house, and nothing reports back.

![The PiHome case, with the Home screen on its display](.github/images/case.jpg "PiHome")

[pihome.io](https://pihome.io) · [Install](#installation) · [Build your own app](#screens)

## Why PiHome

- **No microphone, no camera.** It listens to taps and an optional knob, nothing else.
- **No account, no cloud.** It talks to your devices on your network, not to a data center. Your settings stay in a file on the Pi.
- **Yours to change.** Every app is one folder. Add your own, remove the ones you don't want, or talk to PiHome over HTTP, WebSocket or MQTT.

## What it does

| | |
|---|---|
| ![Home: the time over the wallpaper, with live widgets along the bottom](.github/images/home.png "Home") | ![Apps: recent apps, then every app by group](.github/images/apps.png "Apps") |
| **Home.** The time, the weather and up to four live widgets from your apps, over a rotating wallpaper. | **Apps.** Every app on one screen, grouped, with your recent ones on top. The knob moves through them. |
| ![Power: what is using power now, today's cost and the bill so far](.github/images/power.png "Power") | ![Automations: ideas to add with one tap](.github/images/automations.png "Automations") |
| **Power.** What's running and what it costs, from an Emporia Vue monitor. | **Automations.** "When this happens, do that", set up on the screen in a few taps. No code, no YAML. |
| ![A five minute timer being set](.github/images/timers.png "Timers") | ![A game of Hex in progress](.github/images/hex.png "Hex") |
| **Timers.** Turn the knob, press to start. Name them, run several, start one from an automation. | **Hex.** A board game for two, or against PiHome. |

### Apps

| Group | Apps |
|-------|------|
| **Devices** | Home Assistant, LIFX, Nanoleaf, Bambu Lab printers, Power (Emporia Vue), Pi-hole, Vestaboard, Bluetooth (your own BLE hardware) |
| **Music** | Spotify, AirPlay (via shairport-sync) |
| **Your day** | Calendar (any iCal feed), Weather, Timers, Tasks, Transit and PRT buses, Whiteboard |
| **Fun** | Hex, Battleship, Cocktails |
| **System** | Settings, Themes, Automations, Dev Tools, and Updates |

Apps are turned on and set up in **Settings**, on the screen. Many of them can also put a live widget on Home and offer triggers and actions to Automations.

### Also built in

- **Automations** from the Pi itself: time of day, sunrise and sunset, weather, calendar events, timers, Home Assistant states, AirPlay, the printer, power use, buses and Bluetooth buttons. Each can play a sound, show a message or question, start a timer, open an app, change a setting, or control Home Assistant and your devices.
- **Updates that look after themselves.** PiHome checks GitHub, installs updates at night (or when you say), and goes back to the last good version if an update doesn't start.
- **Notifications and toasts**, a quick panel, dark and light themes, and an on-screen keyboard.
- **A web app** for your phone, and an **HTTP, WebSocket and MQTT API** so Home Assistant, scripts or anything on your network can send PiHome events.
- **An optional rotary encoder** (the knob) for volume, moving through menus and each app's own controls.

## Requirements

- [Raspberry Pi 3B+ or newer](https://www.raspberrypi.com/products/) (a Pi 4 or 5 is quicker)
- [Official 7" touchscreen](https://www.raspberrypi.com/products/raspberry-pi-touch-display/) (800x480)
- [Raspberry Pi OS Lite](https://www.raspberrypi.com/software/) (no desktop needed)
- A network connection (Wi-Fi or Ethernet)
- Optional: a rotary encoder for the knob, and a DAC for better sound

## Installation

1. Flash Raspberry Pi OS Lite, with Wi-Fi and SSH set in the Imager.
2. Run the installer on the Pi:

```bash
curl -sSL https://pihome.io/install | bash
```

3. Open **Settings** on the screen, turn on the apps you want and add their keys.

The installer sets up everything PiHome needs and runs it as a systemd service that starts on every boot. It takes about twenty minutes on a Pi 3.

### Installer Options

```bash
# Skip AirPlay (shairport-sync)
curl -sSL https://pihome.io/install | bash -s -- --skip-airplay

# Or run install.sh directly
sudo ./setup/install.sh --help
sudo ./setup/install.sh --verbose        # Show command output
sudo ./setup/install.sh --skip-airplay   # Skip AirPlay support
sudo ./setup/install.sh --clean          # Start fresh (ignore previous progress)
```

### Service Management

```bash
sudo systemctl restart pihome    # Restart PiHome
sudo systemctl status pihome     # Check status
tail -f /usr/local/PiHome/pihome.log  # View live logs
```

### Updating

PiHome updates itself. Choose how in **Settings > Updates**:

- **Install updates:** *Automatically at night* (between 3 and 4 AM, when nobody has touched the screen for half an hour), *Ask me*, or *Off*.
- **Follow:** *Releases* (tagged versions, the default for new installs) or *Latest* (every change on `master`).

An update stops PiHome, installs the new version (and any new Python packages), and starts it again. If the new version doesn't start properly within a few minutes, PiHome goes back to the version that worked and skips that update. The result is shown on the screen the next time PiHome starts, and logged in `cache/update.log`.

To update right away, use **Update** in Dev Tools, or send the `update` event:

```bash
curl -X POST http://pihome:8989 -d '{"type": "update", "action": "install"}'
```

## Configuration

Everything is set on the screen in **Settings**, and saved in `base.ini` on the Pi. You can also edit `base.ini` directly; each app keeps its settings in its own section (`[weather]`, `[homeassistant]`, `[spotify]` and so on), described by the `settings` in its manifest. A few that aren't tied to one app:

| Section | Purpose |
|---------|---------|
| `[window]` | Display resolution (default 800x480) |
| `[security]` | PIN for Settings and other protected screens |
| `[theme]` | Dark or light |
| `[wallpaper]` | Source (Wallhaven, custom URLs, the PiHome CDN) and search terms |
| `[mqtt]` | Broker host, port, credentials and topic |
| `[updates]` | When to install updates, and which to follow |
| `[dependencies]` | `auto_restart = 1` restarts by itself after an app's packages install |
| `[logging]` | Log level and output path |

## Screens

Every app in PiHome is a screen: one directory under `screens/` with a `manifest.json`, found and loaded at startup. No changes to `main.py` are needed, and removing the directory removes the app, its settings, its Home widgets and its automations. [CLAUDE.md](CLAUDE.md) is the full guide (written so Claude can build a screen with you), including Home widgets, automation triggers and actions.

### Creating a Custom Screen

1. Create a directory under `screens/` (e.g., `screens/MyScreen/`)
2. Add a `manifest.json` file
3. Create your Python module and Kivy layout file
4. Optionally add an `audio/` subdirectory with `.mp3`, `.wav`, or `.ogg` sound effects (auto-discovered as `myscreen.<filename>`)
5. Optionally add an `events/` subdirectory with custom `PihomeEvent` subclasses (auto-discovered and available via MQTT, HTTP, and WebSocket)
6. Optionally add a `services/` subdirectory for always-on background work, and list the module names in the manifest's `services` array

#### manifest.json

```json
{
    "module": "MyScreen.myscreen",
    "name": "MyScreenClass",
    "id": "my_screen",
    "label": "My Screen",
    "description": "A custom screen",
    "glyph": "widgets",
    "category": "devices",
    "hidden": false,
    "disabled": false,
    "requires_pin": false,
    "index": 20,
    "settings": [
        {
            "type": "title",
            "title": "My Screen Settings"
        },
        {
            "type": "string",
            "title": "API Key",
            "desc": "Your API key for the service",
            "section": "myscreen",
            "key": "api_key"
        },
        {
            "type": "bool",
            "title": "Enable Feature",
            "desc": "Toggle this feature on or off",
            "section": "myscreen",
            "key": "feature_enabled"
        },
        {
            "type": "options",
            "title": "Display Mode",
            "desc": "Choose how content is displayed",
            "section": "myscreen",
            "key": "display_mode",
            "options": ["Compact", "Full", "Minimal"]
        }
    ]
}
```

**Manifest Fields:**

| Field | Required | Description |
|-------|----------|-------------|
| `module` | Yes | Import path relative to `screens/` (e.g., `MyScreen.myscreen`) |
| `name` | Yes | Class name to instantiate (must match your Python class) |
| `id` | Yes | Unique screen identifier |
| `label` | Yes | Display name in the app menu |
| `description` | No | Metadata description |
| `icon` | No | Image path, used for brand logos (`"iconStyle": "brand"`) or when there is no `glyph` |
| `glyph` | No | MaterialIcons name for the app's icon in the app menu, switcher and Settings (e.g. `"bolt"`) |
| `category` | No | App menu group and tile colour: `devices`, `media`, `plan`, `fun` or `system` |
| `hidden` | No | If `true`, the screen loads but doesn't appear in the app menu (default: `false`) |
| `disabled` | No | If `true`, the screen is not loaded at all (default: `false`) |
| `requires_pin` | No | If `true`, PIN entry is required to access the screen (default: `false`) |
| `index` | No | Sort order where a list still uses it (the app menu is alphabetical within each group) |
| `settingsLabel` | No | Override the label shown in the Settings screen |
| `settingsIndex` | No | Sort order in the Settings screen (default: `9999`) |
| `settings` | No | Array of setting definitions (see below) |
| `dependencies` | No | Array of pip requirement strings this screen needs (e.g. `["bleak>=0.22.3"]`). Missing ones are installed automatically at startup; a restart is required to use them |
| `services` | No | Array of module names under `services/` to start at boot (e.g. `["ble_service"]`). Use for work that must run even when the screen is closed |
| `widgets` | No | Live widgets this screen offers for Home (see CLAUDE.md) |
| `actions` | No | Actions this screen adds to the "Then" step of Automations (see CLAUDE.md) |

**Setting Types:**

| Type | Description |
|------|-------------|
| `title` | Section header (no config value) |
| `string` | Text input |
| `numeric` | Number input |
| `bool` | Toggle switch (stored as `0`/`1`) |
| `options` | Dropdown with predefined choices |

Each setting (except `title`) requires `section` and `key` fields that map to the INI config file.

#### Python Screen

```python
from interface.pihomescreen import PiHomeScreen
from util.configuration import CONFIG
from kivy.clock import Clock

class MyScreenClass(PiHomeScreen):

    def on_enter(self, *args):
        super().on_enter(*args)
        # Called when screen becomes active
        # Start connections, polling, etc.

    def on_pre_leave(self, *args):
        super().on_pre_leave(*args)
        # Called before screen exits
        # Stop connections, clean up

    def on_config_update(self, config):
        # Called when settings change
        api_key = CONFIG.get("myscreen", "api_key", "")
        # Apply new settings...
        super().on_config_update(config)

    def on_rotary_turn(self, direction, button_pressed):
        """Handle rotary encoder turn.

        Args:
            direction: 1 (clockwise) or -1 (counter-clockwise)
            button_pressed: True if the button is held while turning

        Returns:
            True if handled, False to propagate to default behavior (volume)
        """
        return True

    def on_rotary_pressed(self):
        """Handle short press. Return True if handled."""
        return True

    def on_rotary_long_pressed(self):
        """Handle long press. Return True if handled."""
        self.go_back()
        return True
```

**PiHomeScreen Base Class:**

| Method / Property | Description |
|-------------------|-------------|
| `on_enter(*args)` | Screen becomes active |
| `on_pre_leave(*args)` | Screen is about to exit |
| `on_config_update(config)` | Settings were changed |
| `show()` | Navigate to this screen |
| `go_back()` | Navigate to previous screen |
| `on_rotary_turn(direction, pressed)` | Rotary encoder turned (default: volume) |
| `on_rotary_pressed()` | Short press (default: play/pause) |
| `on_rotary_long_pressed()` | Long press (default: stop audio) |
| `on_gesture(gesture_name)` | Touch gesture recognized |
| `is_open` | `True` when screen is displayed |
| `locked` | When `True`, prevents navigation away |
| `bg_color`, `text_color`, `accent_color`, etc. | Theme colors (auto-updated) |

**Key Patterns:**

- Use `threading.Thread(daemon=True)` with `threading.Event()` for background work
- Push UI updates from threads via `Clock.schedule_once(lambda dt: ..., 0)`
- Start connections in `on_enter()`, stop them in `on_pre_leave()`
- Always call `super().on_config_update(config)` at the end of your override

## Events

Events are the core action system in PiHome. They can be triggered via MQTT messages, HTTP webhooks, WebSocket messages, or composed within other events.

### Sending Events

**Via MQTT** - Publish a JSON message to your configured MQTT topic:
```json
{"type": "display", "title": "Hello", "message": "World", "image": "https://example.com/img.png"}
```

**Via HTTP POST** - Send to `http://<pihome-ip>:8989`:
```json
{"type": "display", "title": "Hello", "message": "World", "image": "https://example.com/img.png"}
```

Or wrapped in a webhook envelope:
```json
{"webhook": {"type": "display", "title": "Hello", "message": "World", "image": "https://example.com/img.png"}}
```

**Via WebSocket** - Connect to `ws://<pihome-ip>:8765` and send the same JSON format.

### Event Reference

#### display

Show a fullscreen message with an image.

```json
{
    "type": "display",
    "title": "Package Delivered",
    "message": "Your package has arrived at the front door",
    "image": "https://example.com/package.png",
    "background": [0.2, 0.2, 0.2, 1.0],
    "timeout": 30
}
```

| Field | Required | Description |
|-------|----------|-------------|
| `title` | Yes | Heading text |
| `message` | Yes | Body text |
| `image` | Yes | Image URL |
| `background` | No | RGBA color list or hex string |
| `timeout` | No | Auto-dismiss after N seconds |

#### image

Display a fullscreen image.

```json
{
    "type": "image",
    "image": "https://example.com/photo.jpg",
    "timeout": 60,
    "reload_interval": 10
}
```

| Field | Required | Description |
|-------|----------|-------------|
| `image` | Yes | Image URL |
| `timeout` | No | Auto-dismiss after N seconds |
| `reload_interval` | No | Refresh the image every N seconds |

#### alert

Show a message box with buttons.

```json
{
    "type": "alert",
    "title": "Confirm Action",
    "message": "Are you sure you want to proceed?",
    "timeout": 30,
    "level": 1,
    "buttons": 1,
    "on_yes": {"type": "homeassistant", "entity_id": "switch.garage", "method": "set", "state": "turn_on"},
    "on_no": {"type": "toast", "label": "Cancelled"}
}
```

| Field | Required | Description |
|-------|----------|-------------|
| `title` | Yes | Alert heading |
| `message` | Yes | Alert body |
| `timeout` | Yes | Auto-dismiss after N seconds |
| `level` | No | 0=Error, 1=Warning, 2=Info, 3=Success |
| `buttons` | No | 0=OK only, 1=Yes/No |
| `on_yes` | No | Event to fire on "Yes" (when `buttons: 1`) |
| `on_no` | No | Event to fire on "No" (when `buttons: 1`) |

#### app

Navigate to a screen.

```json
{
    "type": "app",
    "app": "_bambulab"
}
```

| Field | Required | Description |
|-------|----------|-------------|
| `app` | Yes | Screen ID (the `id` field from its manifest) |

#### audio

Control audio playback.

```json
{
    "type": "audio",
    "action": "play_url",
    "value": "https://example.com/stream.mp3"
}
```

| Field | Required | Description |
|-------|----------|-------------|
| `action` | Yes | One of: `play_url`, `play`, `stop`, `volume`, `next`, `prev`, `previous`, `clear_queue`, `save_url`, `save`, `save_current` |
| `value` | No | Parameter for the action (URL, volume level, etc.) |

#### timer

Create a countdown timer.

```json
{
    "type": "timer",
    "label": "Pizza Timer",
    "duration": 900,
    "on_complete": {"type": "alert", "title": "Timer Done", "message": "Pizza is ready!", "timeout": 60}
}
```

| Field | Required | Description |
|-------|----------|-------------|
| `label` | Yes | Timer display name |
| `duration` | Yes | Duration in seconds |
| `on_complete` | No | Event to fire when timer expires |

#### task

Create a scheduled or event-triggered task.

```json
{
    "type": "task",
    "name": "Water the Plants",
    "description": "The garden needs watering",
    "priority": 2,
    "start_time": "03/15/2026 07:00",
    "repeat_days": 1,
    "on_confirm": {"type": "toast", "label": "Task completed!"},
    "background_image": "https://example.com/plants.jpg"
}
```

| Field | Required | Description |
|-------|----------|-------------|
| `name` | Yes | Task display name |
| `description` | Yes | Task details |
| `priority` | Yes | 1=Low, 2=Medium, 3=High (higher = more persistent notifications) |
| `start_time` | No* | `MM/DD/YYYY HH:MM` or delta format: `delta:2 hours`, `delta:3 days` |
| `state_id` | No* | Home Assistant entity ID to trigger on state change |
| `trigger_state` | No | Specific state value that triggers (used with `state_id`) |
| `is_passive` | No | If `true`, don't show popup notification (default: `false`) |
| `repeat_days` | No | Repeat every N days (0 = no repeat) |
| `on_run` | No | Event to fire when task starts |
| `on_confirm` | No | Event to fire when user confirms |
| `on_cancel` | No | Event to fire when user cancels |
| `background_image` | No | Image URL for task display |

\* Either `start_time` or `state_id` is required.

#### homeassistant

Interact with Home Assistant entities.

```json
{
    "type": "homeassistant",
    "entity_id": "light.living_room",
    "method": "set",
    "state": "turn_on",
    "data": "{\"brightness\": 255}"
}
```

| Field | Required | Description |
|-------|----------|-------------|
| `entity_id` | Yes | HA entity ID (e.g., `light.living_room`) |
| `method` | Yes | `set` (call service / set state) or `get` (read state) |
| `state` | No | Service to call (e.g., `turn_on`, `turn_off`) or state to set |
| `data` | No | JSON string of additional service data |

#### hareact

Register a persistent Home Assistant state-change listener that fires a PiHome event.

```json
{
    "type": "hareact",
    "entity_id": "binary_sensor.front_door",
    "state": "on",
    "action": {"type": "display", "title": "Door Opened", "message": "Front door was opened", "image": "https://example.com/door.png", "timeout": 15}
}
```

| Field | Required | Description |
|-------|----------|-------------|
| `entity_id` | Yes | HA entity to watch |
| `action` | Yes | PiHome event to execute when triggered |
| `state` | No | Specific state to react to (omit for any change) |

Returns a `listener_id` that can be used with `remove_hareact` to unregister. Listeners persist across restarts.

#### remove_hareact

Remove a registered HA state-change listener.

```json
{
    "type": "remove_hareact",
    "id": "listener-uuid-here"
}
```

#### command

Execute a registered system command.

```json
{
    "type": "command",
    "execute": "update"
}
```

Available commands: `update`, `soften` (brightness 10%), `brighten` (brightness 100%)

#### shell

Execute a shell command asynchronously.

```json
{
    "type": "shell",
    "command": "curl",
    "args": "-s https://api.example.com/data",
    "on_complete": {"type": "toast", "label": "Result: $1"},
    "on_error": {"type": "alert", "title": "Error", "message": "Command failed: $1", "timeout": 10}
}
```

| Field | Required | Description |
|-------|----------|-------------|
| `command` | Yes | Executable to run |
| `args` | No | Command arguments |
| `on_complete` | No | Event to fire on success (`$1` = stdout) |
| `on_error` | No | Event to fire on failure (`$1` = stdout) |

#### sfx

Play a sound effect.

```json
{
    "type": "sfx",
    "name": "notification",
    "state": "play",
    "loop": false
}
```

| Field | Required | Description |
|-------|----------|-------------|
| `name` | Yes | Sound effect name (use `introspect` to list available) |
| `state` | No | `play` or `stop` (default: `play`) |
| `loop` | No | Loop the sound (default: `false`) |

**Sound effect sources:**

Global sound effects are loaded from `assets/audio/sfx/` and keyed by filename (e.g., `alert.mp3` → `"alert"`).

Screens can also bundle their own sound effects by adding an `audio/` subdirectory. Screen-specific sounds are namespaced as `screendir.filename` (lowercase directory name, no extension):

```
screens/MyScreen/audio/alarm.mp3  →  "myscreen.alarm"
screens/MyScreen/audio/done.wav   →  "myscreen.done"
```

Supported formats: `.mp3`, `.wav`, `.ogg`

#### wallpaper

Control the wallpaper service.

```json
{
    "type": "wallpaper",
    "action": "shuffle"
}
```

| Field | Required | Description |
|-------|----------|-------------|
| `action` | Yes | `shuffle` (next wallpaper) or `ban` (block a URL) |
| `value` | No | URL to ban (required when action is `ban`) |

#### multi

Execute multiple events in sequence.

```json
{
    "type": "multi",
    "events": [
        {"type": "sfx", "name": "notification"},
        {"type": "display", "title": "Alert", "message": "Multiple things happened", "image": "https://example.com/img.png", "timeout": 10}
    ]
}
```

#### delete

Delete an entity (currently supports tasks).

```json
{
    "type": "delete",
    "entity": "task",
    "id": "task-id-here"
}
```

#### acktask

Acknowledge the currently active task.

```json
{
    "type": "acktask",
    "confirm": true
}
```

#### status

Get system status (primarily used via `GET /status`).

```json
{
    "type": "status",
    "depth": "advanced"
}
```

Returns wallpaper, weather, audio, timers, screens, and tasks data. With `depth: "advanced"`, also includes CPU temperature and saved radio stations.

#### introspect

Discover available events and their schemas.

```json
{
    "type": "introspect"
}
```

Or for a specific event:

```json
{
    "type": "introspect",
    "event": "task"
}
```

## Creating Custom Events

Events can live in two places:

1. **Global events** in the `events/` directory — available to all of PiHome
2. **Screen-specific events** in `screens/<ScreenName>/events/` — bundled with a custom screen

Both locations are automatically discovered by the event factory. Each event is a Python file that extends `PihomeEvent`:

```python
from events.pihomeevent import PihomeEvent

class MyCustomEvent(PihomeEvent):
    type = "my_custom"

    def __init__(self, **kwargs):
        self.message = kwargs.get("message", "")

    def execute(self):
        # Do something...
        return {
            "code": 200,
            "body": {"status": "success", "message": self.message}
        }
```

Once added, events can be triggered via MQTT, HTTP, or WebSocket using `{"type": "my_custom", "message": "hello"}`.

**Screen-specific events** allow screen developers to keep their events co-located with their screen code. For example, a BambuLab screen might include a custom event:

```
screens/BambuLab/events/pauseprintevent.py  →  type: "bambulab_pause"
```

To avoid type collisions, screen developers should prefix their event types with the screen name (e.g., `bambulab_pause` instead of `pause`). If a screen event's type conflicts with a global event, the global event takes precedence and a warning is logged.

## API Endpoints

PiHome runs three servers:

| Server | Port | Protocol | Purpose |
|--------|------|----------|---------|
| HTTP | 8989 | HTTP | Main API and web interface |
| WebSocket | 8765 | WS | Real-time event communication |
| Callback | 8990 | HTTPS | OAuth redirects (Spotify, etc.) |

### HTTP API

**`GET /status`** - Full system status (weather, audio, screens, tasks, timers, wallpaper)

**`GET /status/<service>`** - Status for a specific service (e.g., `/status/weather`, `/status/audio`)

**`POST /`** - Execute an event:
```bash
curl -X POST http://pihome:8989 \
  -H "Content-Type: application/json" \
  -d '{"type": "display", "title": "Hello", "message": "From curl!", "image": "https://example.com/img.png"}'
```

**`GET /`** - Web interface (PWA)

### WebSocket API

Connect to `ws://<pihome-ip>:8765` and send JSON event payloads:

```javascript
const ws = new WebSocket("ws://pihome:8765");
ws.send(JSON.stringify({type: "status", depth: "advanced"}));
```

### MQTT

Publish JSON event payloads to your configured MQTT topic. Configure the broker in Settings or `base.ini` under `[mqtt]`.

## Bluetooth (Custom Hardware)

The **Bluetooth** screen lets you build your own hardware - a button box, a knob, a motion sensor, a doorbell - and have it fire PiHome events over Bluetooth Low Energy. No PiHome code changes are needed: you pair the device on the touchscreen, then bind the command tokens it sends to any PiHome event.

PiHome is the BLE **central**; your board is the **peripheral**. Anything that can act as a BLE peripheral works, but the reference target is an **Arduino Nano 33 BLE** or **Nano 33 BLE Sense** running the **ArduinoBLE** library.

The link is held by a background service, so your hardware keeps working no matter which screen PiHome is showing - or whether the screen is open at all.

**Setup:**

1. Enable the integration in Settings -> Bluetooth Connect (it is off by default and the radio is never touched until you turn it on)
2. Flash the sketch below to your board
3. Open the Bluetooth screen, tap **SCAN**, and tap your device to pair it
4. Watch the **Recent Commands** panel to see the tokens your sketch sends
5. Bind those tokens to events (see below)

### GATT Contract

Your sketch and PiHome must agree on these UUIDs. They are the defaults; you can change all four under Settings -> Bluetooth Connect if you want your devices isolated from another PiHome install.

| Role | UUID | Properties |
|------|------|------------|
| PiHome Service | `87e85cbe-0094-417b-963b-aa888c375c36` | Advertised by your device |
| TX (device -> PiHome) | `eb96a621-c93b-4cca-b6c3-d79215350f65` | Notify |
| RX (PiHome -> device) | `6f7bf96c-3b16-4032-af4d-2fb9631cfdd1` | Write |
| Info (friendly name) | `5e29bcac-6f3f-4971-8dc5-65aa536e1792` | Read (optional) |

### Wire Protocol

Newline-terminated UTF-8 text in both directions. Keep each line short: a BLE notification carries only `MTU - 3` bytes, and ArduinoBLE's default MTU of 23 leaves **20 usable bytes**. PiHome reassembles fragments, so a long line still arrives intact - but one line per `writeValue()` is the reliable pattern.

A line is either a bare token or a `token:value` pair:

```
button_a          -> command "button_a", no value
dial:80           -> command "dial", value "80"
temp=21.5         -> command "temp", value "21.5"
```

Command tokens are lowercased and trimmed, so casing in your sketch does not have to match the binding. Repeats of the same token from the same device inside the debounce window (250 ms by default) are ignored, so a bouncing button fires once.

### Binding Commands to Events

A token does nothing until you bind it. Bindings are managed with the `bluetooth_bind` event over HTTP, MQTT, or WebSocket, and persist in `cache/bluetooth_bindings.json`.

```bash
curl -X POST http://pihome:8989 \
  -H "Content-Type: application/json" \
  -d '{"type": "bluetooth_bind",
       "command": "button_a",
       "description": "Desk button",
       "event": {"type": "app", "app": "_home"}}'
```

Any `$1` in the bound event is replaced with the value the device sent - the same convention `shell` uses - so a physical knob sending `dial:80` can drive a real setting:

```bash
curl -X POST http://pihome:8989 \
  -H "Content-Type: application/json" \
  -d '{"type": "bluetooth_bind",
       "command": "dial",
       "event": {"type": "brightness", "level": "$1"}}'
```

You can test a binding with no hardware connected at all, which is the fastest way to get the event right before you start soldering:

```bash
curl -X POST http://pihome:8989 -H "Content-Type: application/json" \
  -d '{"type": "bluetooth_command", "command": "button_a"}'
```

**Bluetooth Events:**

| Type | Description |
|------|-------------|
| `bluetooth_bind` | Bind a command token to a PiHome event. Fields: `command`, `event`, optional `device`, `description` |
| `bluetooth_unbind` | Remove a binding. Fields: `command`, optional `device` |
| `bluetooth_bindings_list` | List all bindings |
| `bluetooth_command` | Fire a binding manually, as if the device had sent it. Fields: `command`, optional `value`, `device` |
| `bluetooth_devices_list` | List paired devices with live connection state |
| `bluetooth_forget` | Un-pair a device. Fields: `address` |
| `bluetooth_send` | Send a line of text to a connected device, e.g. to light an LED. Fields: `text`, optional `address` |

Omit `device` on a binding to accept the token from any paired device; set it to a device address to scope the binding to one piece of hardware.

### Arduino Sketch

A complete Nano 33 BLE / Nano 33 BLE Sense sketch: one button that sends `button_a`, and an LED that PiHome can drive with `bluetooth_send`. Requires the **Arduino Mbed OS Nano Boards** core and the **ArduinoBLE** library (1.3.0 or newer).

```cpp
#include <ArduinoBLE.h>

// ── The PiHome GATT contract - must match Settings > Bluetooth Connect ──
#define PIHOME_SERVICE_UUID "87e85cbe-0094-417b-963b-aa888c375c36"
#define PIHOME_TX_UUID      "eb96a621-c93b-4cca-b6c3-d79215350f65"
#define PIHOME_RX_UUID      "6f7bf96c-3b16-4032-af4d-2fb9631cfdd1"
#define PIHOME_INFO_UUID    "5e29bcac-6f3f-4971-8dc5-65aa536e1792"

const char* DEVICE_NAME = "PiHome Remote";
const char* PAIR_KEY    = "";      // leave blank unless set in PiHome Settings
const int   BUTTON_PIN  = 2;       // button to GND, uses the internal pull-up

BLEService              pihomeService(PIHOME_SERVICE_UUID);
BLECharacteristic       txChar(PIHOME_TX_UUID, BLERead | BLENotify, 32);
BLECharacteristic       rxChar(PIHOME_RX_UUID, BLEWrite | BLEWriteWithoutResponse, 32);
BLEStringCharacteristic infoChar(PIHOME_INFO_UUID, BLERead, 24);

bool          authed    = false;
int           lastState = HIGH;
unsigned long lastEdge  = 0;
char          rxLine[64];
uint8_t       rxLen = 0;

// Send one command line to PiHome.
void sendCommand(const char* line) {
  if (!txChar.subscribed()) return;              // PiHome is not listening yet
  if (PAIR_KEY[0] != '\0' && !authed) return;    // waiting on the pair key
  char buf[24];
  int n = snprintf(buf, sizeof(buf), "%s\n", line);
  txChar.writeValue((const uint8_t*)buf, n);
  BLE.poll();                                    // let the notification go out
}

// Handle one complete line sent by PiHome.
void handleLine(char* line) {
  if (strncmp(line, "AUTH ", 5) == 0) {
    if (strcmp(line + 5, PAIR_KEY) == 0) {
      authed = true;
      txChar.writeValue((const uint8_t*)"AUTH ok\n", 8);
    }
    return;
  }
  if (strcmp(line, "led:on")  == 0) digitalWrite(LED_BUILTIN, HIGH);
  if (strcmp(line, "led:off") == 0) digitalWrite(LED_BUILTIN, LOW);
}

// PiHome chunks its writes to 20 bytes, so buffer until a newline arrives.
void onRxWritten(BLEDevice central, BLECharacteristic ch) {
  const uint8_t* data = ch.value();
  int len = ch.valueLength();
  for (int i = 0; i < len; i++) {
    char c = (char)data[i];
    if (c == '\n' || c == '\r') {
      if (rxLen > 0) { rxLine[rxLen] = '\0'; handleLine(rxLine); rxLen = 0; }
    } else if (rxLen < sizeof(rxLine) - 1) {
      rxLine[rxLen++] = c;
    }
  }
}

void onDisconnected(BLEDevice central) {
  authed = false;
  rxLen  = 0;
  BLE.advertise();          // ArduinoBLE stops advertising while connected
}

void setup() {
  pinMode(LED_BUILTIN, OUTPUT);
  pinMode(BUTTON_PIN, INPUT_PULLUP);

  if (!BLE.begin()) {
    while (1);              // radio failed to start
  }

  infoChar.writeValue(DEVICE_NAME);
  pihomeService.addCharacteristic(txChar);
  pihomeService.addCharacteristic(rxChar);
  pihomeService.addCharacteristic(infoChar);
  BLE.addService(pihomeService);

  rxChar.setEventHandler(BLEWritten, onRxWritten);
  BLE.setEventHandler(BLEDisconnected, onDisconnected);

  // A 128-bit service UUID uses 18 of the 31 advertising bytes, so the name
  // must go in the scan response. Putting both in the advertising packet
  // overflows it and the device never shows up in a scan.
  BLEAdvertisingData advData;
  advData.setAdvertisedService(pihomeService);
  BLE.setAdvertisingData(advData);

  BLEAdvertisingData scanData;
  scanData.setLocalName(DEVICE_NAME);
  BLE.setScanResponseData(scanData);

  BLE.advertise();
}

void loop() {
  BLE.poll();

  int state = digitalRead(BUTTON_PIN);
  if (state != lastState && millis() - lastEdge > 50) {
    lastEdge  = millis();
    lastState = state;
    if (state == LOW) {
      sendCommand("button_a");
    }
  }
}
```

To add more controls, call `sendCommand()` with a new token and bind it - for example `sendCommand("button_b")`, or a value form built with `snprintf`:

```cpp
char msg[24];
snprintf(msg, sizeof(msg), "dial:%d", value);
sendCommand(msg);
```

### Security

Be deliberate about what you bind. BLE traffic here is **unencrypted and unauthenticated**:

- PiHome only accepts commands from devices you explicitly paired on the touchscreen - an unpaired device that connects is ignored
- The optional **Pair Key** is a shared word PiHome writes on connect and expects the device to answer with `AUTH ok`. It is sent in the clear over the air, so it guards against accidental or casual connections, not a determined attacker. Keep it under 14 characters so it arrives in a single write
- Changing the service UUID on both sides is a practical way to keep your devices from being found at all
- Devices cannot send arbitrary event JSON. They can only trigger tokens you have bound, so a binding is the complete list of what a device is allowed to do

Treat a BLE token like a physical wall switch: do not bind one to something you would not want a guest to be able to press.

### Troubleshooting

- **The device never appears in a scan.** Almost always the advertising packet overflowed - the friendly name must go in the scan response, not alongside the 128-bit UUID (see the sketch). Devices found but not advertising the PiHome service are shown dimmed in the scan dialog to help you spot this
- **Paired but never connects.** Check the sketch is still advertising after a disconnect, and that the TX characteristic UUID matches
- **Commands never arrive.** Make sure your sketch ends each line with `\n` and guards on `txChar.subscribed()`
- **Nothing works on first boot.** The `bleak` package installs automatically at startup, but a **restart is required** before it can be used. The screen says so when this is the case
- **On the Pi, powering the radio is automatic.** The installer installs `bluez` and starts `bluetooth.service`, but deliberately leaves the radio off - most installs never use it, and on a Pi 3 the Bluetooth radio shares its antenna with WiFi. The moment you switch **Enabled** on in Settings, PiHome unblocks and powers the adapter itself, retrying a few times in case it beat `bluetoothd` to the punch at boot. It does this on every start, so it survives reboots without editing any system config. If PiHome is not running as root it cannot do this, and the screen will tell you to run `bluetoothctl power on` yourself
- **No adapter found at all on the Pi.** If `bluetoothctl list` prints nothing, look for `dtoverlay=disable-bt` in `/boot/firmware/config.txt` (or `/boot/config.txt` on older releases) - it is sometimes added to free the hardware serial port, and with it present there is no adapter and this screen cannot work. The installer warns about this at install time
- **On macOS**, grant Bluetooth permission to the app running PiHome under System Settings -> Privacy & Security -> Bluetooth, or scans silently return nothing
- **Device addresses differ per host.** macOS reports a per-host CoreBluetooth UUID rather than a MAC address, so a `cache/bluetooth_devices.json` written on a Mac will not match on the Pi. Re-pair on each machine
- **Keep it to a few devices.** A Pi 3 shares one radio between WiFi and Bluetooth; more than about 4 concurrent links costs you throughput and dropped notifications. The **Max Devices** setting caps this at 4

## Rotary Encoder (Optional)

PiHome supports an optional rotary encoder for physical controls. Each screen can override the default behavior.

**Default behavior:**
- **Turn** - Volume up/down
- **Press** - Play/pause audio
- **Long press** - Stop audio and clear playlist

**GPIO Wiring:**

| Encoder Pin | Raspberry Pi GPIO |
|-------------|-------------------|
| DT (A) | GPIO 17 |
| CLK (B) | GPIO 22 |
| SW (Button) | GPIO 27 |
| + | 3.3V |
| GND | GND |

On non-Pi systems (macOS), keyboard keys simulate the encoder: Up/Down arrows for turn, Spacebar for press.

## 3D Printed Case

![The printed PiHome case](.github/images/3d_print.png "3D Print")

PiHome includes 3D printable case files in the `3dprint/` directory:

- `Frame.3mf` - Main housing
- `BackCover.3mf` - Rear enclosure
- `IO_Cover.3mf` - Port access panel
- `USB_Cover.3mf` - USB port cover
- `Stand.3mf` - Desktop stand
- `Knob.3mf` - Rotary encoder knob

Case design adapted from the [plexamp-pi](https://github.com/ardenpm/plexamp-pi) project by Paul Arden. You don't need the case: PiHome runs on any Pi with the official touchscreen.

## Project Structure

```
pihome/
├── main.py                  # Application entry point
├── base.ini                 # Configuration file
├── theme.ini                # Theme color definitions
├── requirements.txt         # Python dependencies
├── screens/                 # App screens (manifest-driven discovery)
│   ├── Home/
│   ├── BambuLab/
│   ├── Settings/
│   └── ...
├── events/                  # Global event types (auto-discovered)
│   │                        # Screens can also have events/ subdirectories
├── services/                # Background services
│   ├── audio/               # Sound effects
│   ├── homeassistant/       # Home Assistant integration
│   ├── wallpaper/           # Wallpaper rotation
│   ├── weather/             # Weather polling
│   ├── taskmanager/         # Task scheduling
│   └── timers/              # Countdown timers
├── interface/               # Base classes (PiHomeScreen, ScreenManager)
├── server/                  # HTTP, WebSocket, and callback servers
├── networking/              # MQTT client, API poller
├── theme/                   # Theme system
├── system/                  # Hardware (rotary encoder, brightness)
├── web/                     # Web interface (PWA)
├── setup/                   # Installation scripts and systemd service
└── 3dprint/                 # 3D printable case files
```

## Contributing

This is a hobby project. Python is not my primary language, so coding style may vary. Issues and pull requests are welcome.

## License

Open source. See repository for license details.
