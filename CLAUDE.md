# PiHome — Screen Creation Guide

This document is used by Claude to create new PiHome screens. PiHome is a Kivy 2.0.0 touchscreen application targeting Raspberry Pi 3+ (default resolution 800x480, configurable). Screens are discovered at runtime via manifest files — no changes to `main.py` are needed.

---

## Screen Creation Workflow

When a user asks for a new screen (e.g., "I need a screen that does X"), follow this workflow:

### Step 1: Gather Requirements

Before writing any code, ask the user these questions (skip any that are already obvious from their request):

1. **Screen name/label** — What should it be called in the app menu? (e.g., "Weather", "Stocks")
2. **Data sources** — What APIs, protocols, or data does it need? (REST API URLs, MQTT, WebSocket, local data, etc.)
3. **User-configurable settings** — What should users be able to change in the Settings panel? (API keys, refresh intervals, IP addresses, toggle features, etc.)
4. **Update frequency** — Does it need real-time updates? How often? (polling interval, push-based, on-demand)
5. **UI layout preferences** — Any specific layout ideas? (cards, lists, charts, split-panel, full-screen, etc.)
6. **Rotary encoder behavior** — Should the physical knob do anything custom? (cycle pages, scroll, adjust values, etc.)
7. **PIN protection** — Should this screen require a PIN to access?
8. **Dark/light mode** — Should it fully respect the system theme, or does it have its own visual identity?

### Step 2: Propose a Plan

Summarize the screen's structure, settings, file layout, and behavior. Get confirmation before writing code.

### Step 3: Scaffold All Files

Create the complete screen directory with all required files (see structure below).

### Step 4: Inform the User

After creating the screen, remind them to:
- Check the `glyph` (MaterialIcons name) and `category` picked for the app menu; an `icon.png`
  is only needed for a brand logo (`"iconStyle": "brand"`, square PNG, 144x144 or larger)
- Configure any required settings (API keys, etc.) in the PiHome Settings panel
- Declare any pip dependencies in the manifest's `dependencies` array (see below) —
  PiHome auto-installs missing ones at startup; no manual `pip install` needed

---

## Screen Directory Structure

Every screen lives in its own directory under `screens/`:

```
screens/
└── MyScreen/
    ├── manifest.json      # Screen metadata & settings definitions
    ├── myscreen.py        # Python class (lowercase filename)
    ├── myscreen.kv        # Kivy layout (lowercase filename)
    ├── icon.png           # Optional: image icon (brand logo, or fallback for no glyph)
    ├── audio/             # Optional: screen-specific sound effects
    │   └── example.mp3
    └── events/            # Optional: screen-specific PihomeEvent subclasses
        └── myevent.py
```

**Naming conventions:**
- Directory name: PascalCase (e.g., `MyScreen`)
- Python/KV filenames: lowercase (e.g., `myscreen.py`, `myscreen.kv`)
- Class name: PascalCase + "Screen" suffix (e.g., `MyScreenScreen`)

---

## Manifest Format (`manifest.json`)

```json
{
    "module": "MyScreen.myscreen",
    "name": "MyScreenScreen",
    "id": "_myscreen",
    "label": "My Screen",
    "settingsLabel": "My Screen",
    "settingsIndex": 50,
    "description": "Brief description of what this screen does",
    "hidden": false,
    "requires_pin": false,
    "index": 50,
    "icon": "screens/MyScreen/icon.png",
    "glyph": "widgets",
    "category": "devices",
    "settings": []
}
```

**Required fields:**
| Field | Type | Description |
|-------|------|-------------|
| `module` | string | `"<DirName>.<filename>"` — Python module path |
| `name` | string | Class name (must match the Python class exactly) |
| `id` | string | Unique ID, conventionally prefixed with `_` |
| `label` | string | Display name shown in the app menu |
| `description` | string | Brief description |
| `hidden` | bool | If `true`, hidden from the app menu |
| `requires_pin` | bool | If `true`, PIN entry required to access |
| `index` | int | Sort order where a list still uses it (the app menu is alphabetical within each group) |
| `icon` | string | Relative path from project root to icon PNG |
| `settings` | array | Settings definitions (see below) |

**Optional fields:**
| Field | Type | Description |
|-------|------|-------------|
| `settingsLabel` | string | Alternate label for Settings panel (defaults to `label`) |
| `settingsIndex` | int | Settings panel sort order (default 9999) |
| `disabled` | bool | If `true`, screen is not loaded at all |
| `dependencies` | array | pip requirement strings for this screen's extra Python packages (see below) |
| `glyph` | string | MaterialIcons name for this screen's icon everywhere: app menu, switcher, Settings tile (e.g. `"print"`, `"bolt"`). The older `settingsIcon` is still read as a fallback |
| `category` | string | App menu group and tile tint: `devices`, `media`, `plan`, `fun` or `system`. Anything else goes under "More" |
| `iconStyle` | string | `"glyph"` (default) or `"brand"`: show the `icon` image, inset on a neutral tile, untinted, in the app menu and switcher. Falls back to `glyph` if the image is missing or remote |
| `settingsSplit` | bool | Split the settings into one Settings section per `title` entry (Home uses it) |

### Icons and the app menu

The app menu (`composites/AppMenu/`, rules in the Kivy-free `appmodel.py`, tests beside it)
draws every app from its manifest, so a screen never supplies its own artwork for it:

- **Icon:** `glyph` (verify the name exists in the bundled font, gotcha #9), else
  `settingsIcon`, else the `icon` image, else a generic icon. With `"iconStyle": "brand"` the
  `icon` image is used instead (white or full-colour logo on a transparent or filled square).
- **Group and tint:** `category`. Developers pick a category, never a colour, so the menu
  stays one palette. Within a group, apps sort alphabetically by label (`index` doesn't change the menu).
- **Status line:** the Recent row and the switcher show each app's first Home widget value
  (`chip_content()`), so declaring a widget also gives the app a live status in the menu.
- **Navigation:** the corner button is *Apps* on Home and *Back* elsewhere (tap: back through
  history, `PIHOME_SCREEN_MANAGER.back()`; hold: switcher). Never draw a second Back button in a screen: to
  step back within one (close a sheet, leave a sub-page), override `handle_back()` and return
  True (Settings does). A knob press on idle Home opens the
  menu; while it is open the knob moves the focus and a press opens. Recent apps persist in
  `cache/app_recents.json`. `hidden` screens are never listed, remembered or returned to.

### Screen Dependencies (`dependencies`)

Declare any pip packages a screen needs beyond the core `requirements.txt`:

```json
"dependencies": ["zeroconf", "paho-mqtt==1.6.1"]
```

Entries are standard pip requirement specifiers (name, optional version pin/extras).
At startup PiHome scans every non-disabled manifest and **auto-installs any declared
dependency that isn't already present** (`util/dependencies.py`), so a screen is
drop-in: copy the directory in, restart, and its deps install themselves.

- Progress surfaces in the Notification Center: an "Installing dependencies"
  notification appears, then updates in place to success or failure.
- On Linux/Pi, pip runs with `--break-system-packages` automatically (omitted on macOS).
- **A restart is required to use a newly installed dependency.** A running process
  can't adopt a freshly pip-installed package (modules have already bound their
  import fallbacks, and startup-service singletons hold stale references). So after
  any successful install, a single batched "Restart required" notification appears —
  tapping it restarts PiHome (`reboot`/`restart_pihome` event). Set
  `[dependencies] auto_restart = 1` in `base.ini` to restart automatically instead
  of prompting (useful for unattended kiosks). The flow is self-terminating: after
  the restart the deps are present, so nothing reinstalls and no further prompt fires.
- Screens should still **degrade gracefully** when a dep is missing (lazy-import it
  inside methods and show a friendly message), since the install + restart happen
  after startup.
- Missing-package detection uses the *distribution* name (via `importlib.metadata`),
  so pip-name vs import-name mismatches (e.g. `paho-mqtt` → `paho.mqtt`) are fine.

### Settings Types

Settings defined here are automatically rendered in the PiHome Settings screen. No additional UI code is needed.

**Title** (section separator):
```json
{ "type": "title", "title": "Connection Settings" }
```

**String** (text input):
```json
{
    "type": "string",
    "title": "API Key",
    "desc": "Your API key from the service dashboard",
    "section": "myscreen",
    "key": "api_key"
}
```

**Numeric** (number input):
```json
{
    "type": "numeric",
    "title": "Refresh Interval",
    "desc": "How often to update data (seconds)",
    "section": "myscreen",
    "key": "refresh_interval"
}
```

**Boolean** (toggle switch):
```json
{
    "type": "bool",
    "title": "Enable Notifications",
    "desc": "Show toast notifications on updates",
    "section": "myscreen",
    "key": "notifications_enabled"
}
```

**Options** (dropdown):
```json
{
    "type": "options",
    "title": "Temperature Unit",
    "desc": "Display temperature in Fahrenheit or Celsius",
    "section": "myscreen",
    "key": "temp_unit",
    "options": ["Fahrenheit", "Celsius"]
}
```

The `section` and `key` fields map to the INI config file (`base.ini`). Use a consistent section name for your screen (e.g., `"myscreen"`).

**How Settings shows them** (`screens/Settings/`; rules in the Kivy-free `settingsmodel.py`,
tests in `screens/Settings/tests/`). Settings opens on a hub of tiles, one per screen, under
*This PiHome* and *Screens*. Each tile shows a status: **Off** when the screen's `enabled` bool
is off, the Home widget's status if the screen has one, **Not set up** when two or more text
settings are all empty, else **On** or a count. A tile opens a section page: `title` entries
become card headings, and a bool with key `enabled` becomes the switch in the page header.
Text and numbers open an edit sheet; values save to `base.ini` straight away and are applied
when the user leaves Settings. Optional hints on a setting:

| Field | On | Effect |
|-------|----|--------|
| `"keyboard": "number"` / `"ip"` / `"pin"` | string, numeric | Edit with a keypad instead of the keyboard (numeric settings get `number` already; `pin` is digits only, masked) |
| `"labels": ["Dark", "Light"]` | bool | Show as a two-way segmented control, `[on, off]`, instead of a switch |
| `"style": "swatches"` (+ `"swatches": ["#RRGGBB", ...]`) | options | Show the choices as picture tiles, one colour each (Wallpaper source uses it; the chosen tile shows the current wallpaper) |
| `"secret": true` | string | Show as asterisks. Keys like `token`, `password`, `api_key`, `access_code`, `pin` are secret without it |
| `"icon": "<name>"` | title | Icon for that section when the manifest uses `settingsSplit` |
| `"automate": true` / `false` | any | Whether automations may change it (Then: *Change a setting*, `components/ActionPicker/settingsactions.py`). Bool and options settings are offered by default, text and numbers only with `true`; secrets and `security` never |

Options with up to 4 short choices show as a segmented control; longer lists open a picker.
The hub's search button finds any setting by title, section or description (`search()`).
A Home chip that needs setup opens its screen's section directly (`request_section()`).

---

## Python Screen Class Template

```python
import threading

from kivy.clock import Clock
from kivy.lang import Builder
from kivy.properties import (
    ColorProperty, StringProperty, NumericProperty,
    BooleanProperty, ObjectProperty,
)

from interface.pihomescreen import PiHomeScreen
from theme.theme import Theme
from util.configuration import CONFIG
from util.phlog import PIHOME_LOGGER

# Load KV layout — must happen at module level, before class definition
Builder.load_file("./screens/MyScreen/myscreen.kv")


class MyScreenScreen(PiHomeScreen):
    """One-line description of this screen."""

    # ── Theme colors ──
    # These property names are recognized by on_config_update() in the base class
    # and are automatically synced to the current theme (dark/light). Derive the
    # DEFAULTS from the theme too — screens are created lazily, so a hardcoded
    # literal would paint the wrong color on first open (see gotcha #13).
    _th = Theme()
    bg_color      = ColorProperty(_th.get_color(_th.BACKGROUND_PRIMARY))
    header_color  = ColorProperty(_th.get_color(_th.BACKGROUND_SECONDARY))
    text_color    = ColorProperty(_th.get_color(_th.TEXT_PRIMARY))
    muted_color   = ColorProperty(_th.get_color(_th.TEXT_SECONDARY))
    accent_color  = ColorProperty(_th.get_color(_th.ACCENT_PRIMARY))
    status_color  = ColorProperty(_th.get_color(_th.TEXT_SECONDARY))

    # Optional derived colors (auto-calculated by the base class if defined):
    # card_color    = ColorProperty(_th.get_color(_th.BACKGROUND_SURFACE))
    # row_bg_color  = ColorProperty(_th.get_color(_th.BACKGROUND_SURFACE))
    # divider_color = ColorProperty(_th.get_color(_th.BACKGROUND_BORDER))
    # sidebar_color = ColorProperty(_th.get_color(_th.BACKGROUND_SECONDARY))

    # ── Screen-specific properties ──
    # Define StringProperty, NumericProperty, etc. here for KV bindings.
    # Example:
    # title_text = StringProperty("Hello")
    # value = NumericProperty(0)

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        # Initialize threading primitives
        self._stop_event = threading.Event()
        self._thread = None
        self._load_config()

    # ── Configuration ──

    def _load_config(self):
        """Read settings from base.ini. Called on init, enter, and config update."""
        self._api_key = CONFIG.get("myscreen", "api_key", "").strip()
        self._refresh = max(10, CONFIG.get_int("myscreen", "refresh_interval", 60))
        # For boolean settings:
        # self._enabled = CONFIG.get("myscreen", "enabled", "0").strip().lower() in ("1", "true")

    def on_config_update(self, config):
        """Called when any setting changes. Reload config and reconnect if needed."""
        old_key = self._api_key
        self._load_config()
        # If the screen is active and settings changed, restart connections
        if self.is_open and self._api_key != old_key:
            self._stop_work()
            Clock.schedule_once(lambda dt: self._start_work(), 0.5)
        # IMPORTANT: call super() LAST — it applies theme colors
        super().on_config_update(config)

    # ── Lifecycle ──

    def on_enter(self, *args):
        super().on_enter(*args)
        self._load_config()
        # Apply the theme BEFORE building any widgets — a lazily-created screen
        # may have missed the startup reload_all() (gotcha #13). Widgets built
        # after this call pick up the correct colors.
        super().on_config_update(CONFIG)
        self._start_work()

    def on_pre_leave(self, *args):
        self._stop_work()
        return super().on_pre_leave(*args)

    # ── Background work ──

    def _start_work(self):
        """Start background thread or polling."""
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(
            target=self._worker, daemon=True, name="myscreen-worker"
        )
        self._thread.start()

    def _stop_work(self):
        """Signal background thread to stop."""
        self._stop_event.set()

    def _worker(self):
        """Background thread — fetch data, push to main thread via Clock."""
        while not self._stop_event.is_set():
            try:
                # Do work here (API calls, data processing, etc.)
                data = {"example": "value"}

                # Push results to main thread for UI update
                Clock.schedule_once(lambda dt, d=data: self._apply_data(d), 0)
            except Exception as e:
                PIHOME_LOGGER.error(f"MyScreen: worker error: {e}")

            # Wait for next cycle (use Event.wait, NOT time.sleep)
            self._stop_event.wait(self._refresh)

    def _apply_data(self, data):
        """Apply fetched data to UI properties (runs on main thread)."""
        # self.title_text = data.get("example", "")
        pass

    # ── Rotary encoder (optional overrides) ──

    def on_rotary_turn(self, direction, button_pressed):
        """Called on knob turn. direction: 1 (clockwise) or -1 (counter-clockwise)."""
        # Example: cycle through pages
        # self.current_page = (self.current_page + direction) % self.total_pages
        return True  # True = consumed, False = fall through to default (volume)

    def on_rotary_pressed(self):
        """Called on short knob press."""
        # Example: refresh data
        # self._stop_work()
        # self._start_work()
        return True  # True = consumed, False = fall through to default (toggle audio)

    def on_rotary_long_pressed(self):
        """Called on long knob press (~0.7s)."""
        self.go_back()
        return True
```

### Key Patterns

**Property observers for formatted display strings:**
```python
# Avoid f-strings in KV files — they break on Python 3.12+.
# Instead, compute formatted strings in Python:
temp_value = NumericProperty(0.0)
temp_text = StringProperty("--°C")

def on_temp_value(self, inst, val):
    self.temp_text = f"{val:.1f}°C"
# Then in KV: text: root.temp_text
```

**Using the POLLER for simple API polling (alternative to threads):**
```python
from networking.poller import POLLER

def on_enter(self, *args):
    self._poll_id = POLLER.register_api(
        "https://api.example.com/data",
        interval=60,
        on_resp=self._on_data
    )
    return super().on_enter(*args)

def on_pre_leave(self, *args):
    POLLER.unregister_api(self._poll_id)
    return super().on_pre_leave(*args)

def _on_data(self, result):
    # result is the parsed JSON response
    self.some_property = result.get("value", "")
```

**Toast notifications:**
```python
from util.helpers import toast
toast("Data updated!", "info", 3)   # levels: "info", "warning", "error", "success"
```
Toasts are dark glass pills (`components/Toast/`): bottom centre, or right-aligned above the
context strip on Home. Up to 3 stack, newest in front; the same message again shows a count
(x3) instead of stacking. `toast()` is safe from any thread, `timeout=0` keeps it until tapped,
`warn`/`danger`/`done` are aliases, and text is forced to ASCII. Stacking rules live in
the Kivy-free `toastmodel.py` (tests: `components/Toast/test_toastmodel.py`).

Optional extras, on `toast()` and the `toast` event alike:
```python
toast("Print complete", "success", title="Bambu Lab", icon="print",       # MaterialIcons name
      action="View", event={"type": "app", "app": "_bambulab"},           # a button
      keep=True)                                  # also file it in the Notification Center
toast("Installing paho-mqtt", id="deps", title="2 of 3", progress=66)    # or progress="spin"
toast("Installed", "success", id="deps")          # same id: updates that toast in place
toast_dismiss("deps")                             # from util.helpers; event: toast_dismiss
```
A progress toast stays until updated or dismissed. An update without progress comes to
the front. Use a toast for "this just happened"; use a notification (or `keep`) for
anything the user must still see later. Reference: `util/dependencies.py`.

**Screen-specific sound effects:**

Screens can include custom audio by adding an `audio/` subdirectory with `.mp3`, `.wav`, or `.ogg` files. These are automatically discovered at startup and namespaced as `screendir.filename` (lowercase directory name, no extension).

```
screens/MyScreen/audio/alarm.mp3  →  key: "myscreen.alarm"
screens/MyScreen/audio/done.wav   →  key: "myscreen.done"
```

```python
from services.audio.sfx import SFX
SFX.play("myscreen.alarm")     # Play once
SFX.loop("myscreen.alarm")     # Loop until stopped
SFX.stop("myscreen.alarm")     # Stop playback
```

Global sound effects in `assets/audio/sfx/` are available without a prefix (e.g., `SFX.play("alert")`).

**Screen-specific events:**

Screens can include custom PiHome events by adding an `events/` subdirectory with `.py` files that extend `PihomeEvent`. These are automatically discovered by the event factory and become available via all entry points (MQTT, HTTP, WebSocket).

```
screens/MyScreen/events/myevent.py
```

```python
from events.pihomeevent import PihomeEvent

class MyScreenEvent(PihomeEvent):
    type = "myscreen_action"  # Prefix with screen name to avoid collisions

    def __init__(self, **kwargs):
        super().__init__()

    def execute(self):
        return {"code": 200, "body": {"status": "success", "message": "Done"}}
```

- Screen events use the same `PihomeEvent` base class and contract as global events
- No manifest changes are needed — events are discovered by class introspection (the `type` attribute)
- Global events take precedence on type conflicts (a warning is logged and the screen event is skipped)
- Prefix event types with the screen name (e.g., `myscreen_action`) to avoid collisions with global or other screen events

**Screen-specific services:**

Some screens need an always-on background service that only that screen uses (e.g. a 24/7 power monitor that polls and fires alert events even when the screen isn't open). Such a service can live **inside the screen** under a `services/` subdirectory and be declared in the manifest, so it ships and is removed together with its screen — no `main.py` changes.

```
screens/MyScreen/services/myservice.py
```

Declare it in `manifest.json` with a `services` array of module names (no `.py`):

```json
"services": ["myservice"]
```

At startup PiHome imports each declared service module (`util/screen_services.py`, `load_screen_services()`), which starts it. A service is an informal **module-level singleton** that self-starts its work in `__init__` and exports a module-level instance:

```python
class MyService:
    def __init__(self):
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True, name="myservice")
        self._thread.start()

    def shutdown(self):       # optional — called from the app's on_stop()
        self._stop.set()

MY_SERVICE = MyService()      # module-level singleton
```

- **Importing the module starts the service.** The screen and its event handlers reference the same instance by package path: `from screens.MyScreen.services.myservice import MY_SERVICE`. Because the loader imports by the **package path** (`importlib.import_module`), the loader and the screen share the **one** singleton — never load a service via `spec_from_file_location` (that creates a second instance/thread).
- **Shutdown is optional.** If the instance exposes `shutdown()` or `stop()`, the loader calls it on app exit; otherwise the `daemon=True` thread dies with the process.
- **Disabling/removing the screen removes the service** — disabled manifests are skipped, so the service never starts.
- **Degrade gracefully when a pip dependency is missing.** Declare deps in the manifest's `dependencies` array; they auto-install but require a restart, so wrap the import (`try/except`) and expose an `available` flag, since the first boot may run before the dep is present.

**User-defined automation rules — use `util/rulestore.py`, never hand-roll it:**

If your screen lets the user bind *"when X happens, fire this PiHome event"* (a printer
finishing, a power threshold, a button press), the persistence, validation, enable/disable,
cooldown, last-fired tracking, placeholder substitution and main-thread dispatch are already
written. Create one `RuleStore` and keep only your trigger detection:

```python
from util.rulestore import RuleStore

RULES = RuleStore(
    key="myscreen",                        # stable id, used by automations_list
    label="My Screen",                     # section header on the Automations screen
    path="cache/myscreen_rules.json",      # always under cache/ (gotcha #12)
    glyph="",                        # MaterialIcons codepoint for the row
    describe=lambda r: f"On {r['state']}",  # human text for the TRIGGER
    create_event="myscreen_state_alert",    # the event that creates one of these
)

# ... in your service, when the trigger actually occurs:
RULES.fire_matching("state", "FINISH", {"job": name, "progress": pct})
```

Your three management events then become one-liners over `RULES.upsert(rule, validate=...)`,
`RULES.list()` and `RULES.remove(rid)`. Do validation of your own fields in the `validate`
hook; the store already rejects a missing/malformed nested `event`.

- **Constructing a store registers it** in `util.rulestore.RULE_STORES`, which is what the
  **Automations** screen (`screens/Automations/`) and the `automations_list` event enumerate.
  Registration happens on import, so removing your screen directory simply removes its
  section — no screen imports another screen's service.
- **Rules gain `enabled` and `last_fired`** automatically, defaulted in on load, so an
  existing rules file is read unchanged.
- **Every rule may be limited to days and times** (`util/rulewindow.py`): optional `days`
  (`weekdays`/`weekends`), `hours: "between"` with `start`/`end` (typed times, may cross
  midnight). The store checks them on save, skips firing outside them (Run now still runs),
  keeps them when an update doesn't mention them, and appends them to `describe()`. The
  Automations create sheet adds the fields for every store and saves them with
  `set_window()`, so your create event needn't declare them; `rule_events()` does anyway.
  A service that polls for its trigger should skip a rule when `RULES.in_window(rule)` is
  False (PRT does). Pass `windows=False` if your rules already run at a set time (Schedule).
- **`fire()` is fire-and-forget** and safe from any thread. Use **`fire_and_wait()`** only
  when you must return the action's own response to the caller (e.g. a manual "run this now"
  over HTTP).
- **A timer a rule starts runs under the rule's id** (`rule:<store>:<rule>`, added at fire
  time unless the timer names its own `id`), so firing again restarts it instead of stacking
  a second (`RuleStore._own_timer`; the timer event updates a running timer with the same id).
- **Placeholders:** `substitute()` accepts named keys (`$job`, `$progress`) *and* positional
  `$1` (the older ShellEvent/Bluetooth convention). Pass `{"1": value}` for the latter.
- **Keying:** rules are keyed by `id` (auto-generated when omitted). Pass `key_fn` if your
  store needs a composite key — Bluetooth uses `device|command` so one token can be bound
  per-device with a `*` wildcard fallback.

Reference implementations: `screens/BambuLab/services/bambu_service.py` (simple state match),
`screens/EmporiumPower/services/emporia_service.py` (edge latch kept in its own state file),
`screens/BluetoothConnect/services/ble_service.py` (composite key). Tests:
`util/test_rulestore.py`.

**Where to put the store, and what the user gets:**

- **Create it in the *service* module, not the screen module.** The rules must be evaluated
  when the screen is closed — that is the entire point — and a service declared in the
  manifest's `services` array is imported at boot by `util/screen_services.py`. (A store
  defined at screen-module scope also registers at startup, since `load_screens()` imports
  every screen module eagerly, but then your trigger detection has nowhere to live.)
- **A `disabled: true` manifest skips the screen module entirely**, so its store never
  registers and its section disappears from Automations. Note screen **events** are still
  discovered for disabled screens, so gate any hardware behind an `enabled` config flag.
- **You get the Automations screen for free.** Constructing the store is the whole
  integration: listing, Run now, on/off, wait between runs, delete, *and creating rules on
  the Pi* all work with no UI code. Give `describe` some thought: `describe(rule)` is the
  sentence after "When" ("The printer finishes a print", "Whole Home goes above 3000W"). The
  Automations screen lowers only a leading article, so start with "The"/"A"/"Any" or a name.
  The "Then" line comes from `describe_action()` in `components/ActionPicker/actionmodel.py`.
  The card's icon and tint come from your screen's manifest `glyph`/`category` (the store
  records the module that built it as `owner`); pass `icon=`/`category=` to override.
- **Always set `create_event`, and describe it well: it *is* your create form.** The
  Automations create sheet (`screens/Automations/automodel.py`) calls the event's
  `to_definition()` (off the main thread) and draws one field per entry: `option` → tiles
  (a long list above 12 choices), `number`/`integer` → keypad, `string` → keyboard,
  `bool` → Yes/No, the `event` field → the shared action picker (Then step), a field named
  `cooldown` → "Wait between runs". `type` and `id` are never shown (an `id` field gets a
  generated id; an edit resends the rule's id, so stores keyed by id update in place;
  otherwise the old rule is removed after the new one saves). Make it good on a touchscreen:
  - Prefer `option` with a `{value: label}` dict over free text, built from live data when
    you have it (Power lists its circuits, Bluetooth the tokens devices have sent, HA its
    entities); fall back to `string` when there is no data yet.
  - `type_def(..., label="Circuit", unit="W", hidden=True)`: a short heading, a unit after
    numbers, and `hidden` for fields the form shouldn't ask (Bluetooth's `description`).
    `default="daily"` is the value a new form starts with (give every required option one
    when there's a sensible choice, so Next isn't waiting on a field below the fold), and
    `show_if={"at": ["time"]}` asks a field only while another holds one of those values
    (hidden fields are neither required nor sent). All are optional and dropped when unset.
  - An option with value `""` is an explicit "none of these" (Bluetooth's "Any device").
  - Option labels read after the field label: "The printer" / "Finishes a print".
- **Offer ideas with `examples=[...]`**: create payloads without `type` (e.g.
  `{"state": "FINISH", "event": {"type": "sfx", "name": "success"}}`). The Automations
  first-run screen shows them as one-tap "Add" cards, skipping ones already set up.

**Screen actions — add your screen to the "Then" step, never edit the picker:**

The action picker (`components/ActionPicker/`, used by the Automations create flow and the
Bluetooth bind sheet) offers built-in kinds (Home Assistant, Open an app, Timer, Screen, Play a
sound, Show a message). A screen adds a kind of its own from its manifest:

```json
"actions": {"provider": "actions", "label": "Speakers", "types": ["speakers_set", "speakers_scene"]}
```

`screens/MyScreen/actions.py` defines `choices()` (a list of `{"label", "verb", "glyph",
"event", "description"?, "ask"?, "name"?}`, built from live data, each `event` one of your screen's
events) and optionally `describe(event)` (a stored event of one of your `types` as a sentence,
or None). The kind's icon and tint come from the manifest's `glyph`/`category`; `label`
defaults to the screen's. `types` maps a stored event back to your kind (to reopen the picker
on it, and for its icon and sentence). Registry: `util/screenactions.py` (Kivy-free; tests in
`components/ActionPicker/tests/test_actionmodel.py`). Manifests are read once, providers are
imported on first use, and a provider that raises just offers nothing. Disabled manifests
are skipped. Keep `choices()` cheap: it runs on the main thread when the kind is opened.

Two things the picker does for any action, driven by data (`actionmodel.py`):

- **Follow-ups, from your event's definition.** When an action is picked, the picker reads its
  event's `to_definition()` (off the main thread, cached). Every *optional* field of type
  `event` becomes a row under the choices ("When it ends: Nothing >"), picked with the same
  picker on a page of its own (one level deep); an optional `boolean` with a `label` becomes a
  switch ("Ring too"). So an event with `on_complete`/`on_error`/`on_yes` gets this for free:
  give those fields a `label` (`self.type_def("event", False, label="When it ends")`), and
  leave internal flags unlabelled. The sentence reads "Start a 25 min timer; when it ends, run
  the Vinyl scene" (`describe_action` names any `on_*` follow-up, `FOLLOWUP_WORDS`).
- **Custom values, declared on a choice.** `"ask": {"field": "duration", "title": "Timer
  length", "unit": "min", "scale": 60, "min": 1, "max": 1440, "label": "{n} min",
  "description": "Start a {n} min timer", "set": {"label": "{n} min timer"}}` makes a tile that
  opens a number keypad; the typed number x `scale` goes in `field`, `set` fills other keys.
  `"kind": "text"` asks for words on the keyboard instead (`max` characters, default 80), and
  `verb` replaces the tile's "Custom". `"kind": "option"` with `"options": [[value, label], ...]`
  asks for one of a few values from a list (the Change a setting kind uses it; `"show_value": true`
  puts the chosen value under the tile instead of `verb`). `"name": {"field": "label", "title": "Timer name"}` lets
  the user rename a choice: a Name row on the wall (keyboard; blank keeps the event's own
  value), an optional name field on the phone, and `match_event` keeps the name when an
  automation is reopened (every Timer tile has one, `TIMER_NAME`).
  The Timer kind's "Custom" tile (`TIMER_ASK`) and Show a
  message's "Ask a question" (`QUESTION_ASK`: a Yes / No alert whose `on_yes`/`on_no` become
  follow-up rows) are the references. Hosts pass `ask=` to the
  picker (`components/ActionPicker/keypad.py` `ask_number` for one with no editor of its own);
  without it those tiles are left out.

**One directory is the whole integration.** A screen that ships `events/` (discovered by
type), a `RuleStore` (its *When* triggers, in a `services` module, or anywhere imported at
startup when the trigger arrives as an event), an `actions` provider (its *Then* choices) and
`widgets` (Home) is usable from Automations, Bluetooth bindings, Home and every event entry
point with no change outside its directory. `screens/Speakers/` (private) does all of these.

**Event naming convention** — follow the existing trio so the API stays predictable:

| Purpose | Type | Notes |
|---------|------|-------|
| Create/update | `<screen>_<thing>_alert` | `id` optional; resending the same `id` updates |
| List | `<screen>_<thing>_alerts_list` | |
| Delete | `<screen>_<thing>_alert_remove` | 404 when the id doesn't exist |
| Test-fire (optional) | `<screen>_<thing>_test` | Very cheap, and the only way to verify a rule without waiting for the real trigger — worth adding |

Aggregated **read** across every store is already provided by the global `automations_list`
event; you don't write one. On/off, Run now and delete for any store are the global
`automation_set`, `automation_run` and `automation_remove` events (`events/webappevents.py`).

**Write the trio with `util/ruleevents.py`:** `rule_events(prefix, store_fn, fields_fn,
validate=...)` returns the create, list and remove classes (`<prefix>_alert`, `_alerts_list`,
`_alert_remove`); you declare only the trigger's fields. Assign them to module names in an
`events/` file. References: `screens/Automations/events/scheduleevents.py` (Schedule: time of
day or sunrise/sunset, `util/suntimes.py`), `events/weatherevents.py`,
`screens/Calendar/events/calendarruleevents.py`, `events/timerruleevents.py`,
`screens/Bus/events/busruleevents.py`. Keep the trigger logic pure in its own module with tests
(`schedulemodel.py`, `weatherrules.py`, `calrules.py`, `timerrules.py`, `busrules.py`,
`services/homeassistant/harules.py`). Start the `describe()` sentence with "The", "A", "An",
"Any" or "It's" so it reads after "When" ("When it's 10:00 PM on a weekday").

**Home screen widgets — declare them in the manifest, never edit Home:**

A screen can put a chip on the Home context strip (up to 4 chips along the bottom edge).
Declare it in `manifest.json` and supply values from a small provider; Home draws it with
its own templates, so the screen never sends colours, fonts or sizes:

```json
"widgets": [
    {
        "id": "myscreen.status",          // globally unique, prefixed with the screen
        "label": "My status",             // picker name + "Set up in Settings" chip label
        "description": "What it shows",
        "template": "stat",               // stat | progress | list | timeline | bars | segments | pair | track | panel
        "size": "chip",                   // optional: chip (1 of 4 slots, default) | wide (2 slots) | panel
        "provider": "widgets.status_widget",   // module under screens/MyScreen/
        "priority": 50                    // default-layout order, lower first
        // "tap": {"screen": "_other"} or {"event": {...}}; defaults to this screen's id
    }
]
```

```python
# screens/MyScreen/widgets/status_widget.py
from util.homewidgets import HomeWidgetProvider, STATUS_NEEDS_SETUP, STATUS_OK

class StatusWidget(HomeWidgetProvider):
    def status(self):        # "ok" | "needs_setup" | "offline"
        return STATUS_OK if configured() else STATUS_NEEDS_SETUP
    def snapshot(self):      # cheap, main thread: read cached service state only
        return {"key": "STATUS", "value": "42", "unit": "items", "tone": "accent"}
    def sample(self):        # fixed values for picker previews
        return {"key": "STATUS", "value": "42", "unit": "items"}
    def on_visible(self):    # placed on Home AND Home showing: subscribe / start polling
        MY_SERVICE.add_listener(self._changed); self.publish()
    def on_hidden(self):     # stop polling here
        MY_SERVICE.remove_listener(self._changed)
    def _changed(self, *_):
        self.publish()       # thread-safe; bursts coalesce, unchanged values don't redraw
```

- Payloads: `stat` = `key`, `value`, `unit`?; `progress` = `key`, `percent`, `caption`?;
  `list` = `key`, `rows` (first row shown; string or `{"label","value"}`), `empty`?.
  Graphic templates (all fall back to `value`/`empty` as text when there's nothing to draw):
  `timeline` = `key`, `marks` (`[{"at", "label"?, "color"? "#RRGGBB", "tone"?}]`, up to 12),
  `range` (`[start, end]` in the marks' units, default `[0, 60]`), `shade`? (track shaded up
  to this value), `ticks`? (divisions, default 4), `note`? (dim, right of the key; hidden on
  narrow chips) · `bars` = `key`, `bars` (values oldest first, newest highlighted, zero
  baseline, up to 48), `value`/`unit` shown bold right of the key · `segments` = `key`,
  `value`, `total` (≤12), `done`, `active`? (the next segment half lit) · `pair` (use with
  `"size": "wide"`) = `halves`: exactly two `{"key", "lead"?, "value", "sub"?}` drawn side by
  side, each with its own key (PRT: the next bus each way), plus `value` as the fallback text.
  `track` (use with `"size": "wide"`) = `key`, `lead`?, `note`? (bold, right of the key),
  `track` (`{"stops": 2..8, "at": position}`, as a panel's track: dots leading to yours, the
  last, with the vehicle at `at`), plus `value` as the fallback text when there's no position
  (PRT's Stop by stop chip, `screens/Bus/widgets/track_widget.py`).
- **Size:** `"size": "wide"` takes two of the four slots, for templates that need room
  (a timeline or bars). The layout counts slots, so a wide widget that doesn't fit is
  skipped on Home, refused by `home_widget_add` (409), and shown as "Needs 2 slots" in the
  picker. Several widgets from one screen each need their own
  provider module (one provider per module); subclass the first and swap the pure payload
  function, as `screens/Bus/widgets/timeline_widget.py` does.
  `tone` ∈ `default|accent|good|warn|danger`. Text is forced to ASCII (Nunito).
- **Optional extras** (any template; leave them out and the chip is unchanged; bad values
  are dropped, never an error; parsed in `chip_content()`):
  `lead` = `{"text", "color": "#RRGGBB"}`, a short tag before the value (≤4 chars, e.g. a bus
  route; the only place a payload sends a colour, and only for an identity colour: a route's
  brand, a filament spool's colour) ·
  `ring` = `{"frac": 0..1, "text"}`, a ring left of the text (≤3 chars inside) ·
  `progress` + `"style": "ring"` draws the percent as that ring instead of the bottom bar ·
  `spark` = recent values, oldest first (thinned to 48), with `spark_label` (e.g. `"1 hr"`).
- **Peek:** send `rows` (`[{"label", "value", "lead"?}]` or strings, up to 6 shown) and a
  long-press opens the chip in place with those rows and an "Open <screen>" button; without
  `rows`, long-press runs the declared `tap` as before. `list` widgets get it for free.
  `actions` (`[{"id", "icon", "label"?, "primary"?}]`, up to 3, `icon` a MaterialIcons name) adds
  round buttons left of Open (the button then reads just "Open"), or, with a `label`, labelled
  buttons on a row of their own above Open (Pi-hole: Pause 5 min / Turn off / Turn on); a press
  calls the provider's `on_action(action_id)` on the main thread
  (return True if handled) and the peek stays open, redrawn from your next `publish()`. An
  unknown icon drops that button. Use them for the one or two things worth doing without
  opening the screen (Spotify: previous, play/pause, next).
  References: `screens/Bus/widgets/departures_widget.py` (lead + ring + rows),
  `screens/EmporiumPower/widgets/power_widget.py` (spark + rows; history kept by its service),
  `screens/BambuLab/widgets/print_widget.py` (ring-style progress; also the printer panel,
  the wide finish timeline and the filament chip whose peek lists every spool).
  Graphic templates: `screens/Bus/widgets/timeline_widget.py` (wide timeline),
  `screens/EmporiumPower/widgets/history_widget.py` (wide bars),
  `screens/BambuLab/widgets/layers_widget.py` (segments),
  `screens/Calendar/widgets/today_widget.py` (timeline in a chip).
- **Panel:** `"size": "panel"` + `"template": "panel"` (always together) is a larger card on
  the wallpaper under the weather pill, one per layout mode, outside the strip's slots.
  There is no default panel; adding one replaces the mode's current panel. Payload:
  `key`, `badge`? (`{"text", "tone"}`, e.g. Live), `hero`? (≤5 chars, big: "12", "8:12") + `hero_unit`?,
  `lead`?, `title`, `subtitle`?, `track`? (`{"stops": 2..8, "at": position, "left", "right"}`:
  dots leading to yours, the last; `at` places the vehicle between them), `rows`? (up to 3:
  `{"lead"?, "label", "value", "sub"?}`), `art`? (a **local** `.jpg`/`.png` path, a cover drawn
  64dp square left of the title; never a URL, so download it in your service and cache it under
  `cache/`), `progress`? (0..1, a thin bar under the title: a song, a print),
  `map`? (a small map above the title: `{"lines": [{"points": [[x, y], ...], "color"?}],
  "marks": [{"at": [x, y], "kind": "stop"|"place"|"vehicle", "color"?, "label"?, "dim"?}]}` in
  any flat units with y up, e.g. longitude x cos(latitude) and latitude; Home fits it to the
  card keeping its shape. Crop it to what matters: PRT's map panel sends only the stretch from
  the bus to your stop),
  marks of kind `"dot"` are filled dots sized to the map's scale (a stone about a unit
  across; no `color`: a faint pinprick), up to 200 of them besides the 30 other marks, for
  drawing a small grid such as a game board (`screens/HexGame/hexmodel.py` `board_map`),
  `actions`? (up to 3 buttons in a row along the bottom, the same shape as a chip's peek
  `actions` plus an optional `label` (≤14 chars): labelled ones share the width, icon-only
  ones are round, `primary` fills with the key colour; a press calls `on_action(id)`, never
  in edit mode. Use them for the few things worth one tap from Home, like scenes), `empty`?,
  `hide`? (`true`: nothing worth showing now,
  so Home leaves the wallpaper bare until a payload without it; still drawn in edit mode, and
  setup/offline statuses always show. The printer panel hides while the printer is off). Drawn by
  `composites/ContextStrip/homepanel.py`, driven by the ContextStrip like a chip (visibility,
  ticks, taps, edit mode). Reference: `screens/Bus/widgets/panel_widget.py` (it also
  fetches live positions for one route, once a minute, only while visible);
  `screens/Spotify/widgets/panel_widget.py` (art + progress);
  `screens/Bus/widgets/map_widget.py` (map) and `leaveby_widget.py` (labelled actions);
  `screens/HomeAssistantScreen/widgets/` (thermostat chip + panel and hot water from Home
  Assistant states, payloads in `composites/HomeAssistant/climatemodel.py`: presses show a
  guessed state at once, shared by chip and panel, and Cooler/Warmer runs are sent as one call).
- Keep the mapping from service state to payload a **pure function** and unit-test it
  (`screens/BambuLab/widgets/print_widget.py` + `tests/test_widget.py`).
- Import the screen's service **lazily inside methods** (`_service()`), and only poll in
  `on_visible` — a widget not on screen must cost nothing (Transit's API budget depends on it).
- **Rate-limited APIs:** Home is visible most of the day, so never poll like the screen does.
  Recompute from cached data on a cheap tick and fetch rarely, sharing the screen's cache and
  budget — see `screens/Transit/widgets/departures_widget.py` (`should_fetch`, `shared_guard()`).
- Loaded at startup by `util/homewidgets.py` `load_home_widgets()` after services; disabled
  manifests are skipped. A provider that raises shows as "Offline" and never breaks Home.
- Placement: `services/homelayout/homelayout.py` (`HOME_LAYOUT`) owns `cache/home_layout.json`;
  with no file, the first 4 registered widgets by `priority` that don't need setup are shown.
  Users edit it on the touchscreen (long-press empty wallpaper -> edit mode -> picker) or via
  the `home_widgets_list`, `home_layout_get`, `home_widget_add`/`_remove`/`_move` and
  `home_layout_mode` events (`events/homelayoutevents.py`). Layouts are per mode
  (default/morning/evening/night, scheduled). A screen never writes the layout itself.
- `sample()` is what the picker shows, so make it realistic and fully populated.
- References: `screens/Calendar/widgets/next_event.py` (list),
  `screens/BambuLab/widgets/print_widget.py` (progress),
  `screens/EmporiumPower/widgets/power_widget.py` (stat).

**Boolean config values** are stored as strings in `base.ini`:
```python
enabled = CONFIG.get("section", "key", "0").strip().lower() in ("1", "true")
```

---

## KV Layout Template

```kv
#:kivy 2.0.0
#:import dp kivy.metrics.dp
#:import sp kivy.metrics.sp

<MyScreenScreen>:
    canvas.before:
        Color:
            rgba: root.bg_color
        Rectangle:
            size: self.size
            pos: self.pos

    BoxLayout:
        orientation: "vertical"
        size_hint: 1, 1

        # ── Header ──────────────────────────────────────────────────────
        BoxLayout:
            orientation: "horizontal"
            size_hint_y: None
            height: dp(44)
            padding: dp(54), 0, dp(10), 0
            spacing: dp(8)
            canvas.before:
                Color:
                    rgba: root.header_color
                Rectangle:
                    size: self.size
                    pos: self.pos
                # Subtle bottom border
                Color:
                    rgba: 1, 1, 1, 0.06
                Rectangle:
                    size: self.width, dp(1)
                    pos: self.x, self.y

            # Screen icon (MaterialIcons)
            Label:
                text: "\ue88a"
                font_name: "MaterialIcons"
                font_size: sp(20)
                color: root.accent_color
                size_hint_x: None
                width: dp(26)
                halign: "center"
                valign: "middle"

            # Screen title
            Label:
                text: "MY SCREEN"
                font_name: "Nunito"
                font_size: sp(12)
                bold: True
                color: root.text_color
                size_hint_x: None
                width: self.texture_size[0]
                halign: "left"
                valign: "middle"
                text_size: self.size

            # Spacer
            Widget:

            # Optional: status indicator dot
            Widget:
                size_hint: None, None
                size: dp(8), dp(8)
                pos_hint: {"center_y": 0.5}
                canvas:
                    Color:
                        rgba: root.status_color
                    Ellipse:
                        pos: self.pos
                        size: self.size

        # ── Body ────────────────────────────────────────────────────────
        BoxLayout:
            orientation: "vertical"
            padding: dp(16)
            spacing: dp(8)

            Label:
                text: "Screen content goes here"
                font_name: "Nunito"
                font_size: sp(16)
                color: root.text_color
                halign: "center"
                valign: "middle"
                text_size: self.size
```

### KV Rules

1. **Always start with** `#:kivy 2.0.0` and import `dp`/`sp`
2. **NO f-strings in KV** — use pre-computed `StringProperty` values from Python
3. **Header left padding: `dp(54)`** — clears the corner Back button (40dp at the top-left, drawn by `components/NavButton/` over every screen but Home)
4. **Use `dp()` for all sizes/positions**, `sp()` for all font sizes
5. **Fonts:** `Nunito` (body text), `MaterialIcons` (icon glyphs), `ArialUnicode` (extended characters)
   - **Watch non-ASCII punctuation in text strings.** `Nunito` only covers basic Latin/ASCII. Any non-ASCII character — including punctuation that *looks* harmless inside a sentence — renders as a **tofu square (□)** in a `Nunito` label. This applies to Python message/`StringProperty` strings too, not just KV. Common offenders: arrows `→ ← ↑ ↓`, em/en dashes `— –`, bullets `•`, check/cross `✓ ✗ ×`, degree `°`, ellipsis `…`, curly quotes `" " ' '`.
   - **Fix:** use plain ASCII (`->`, `-`, `*`, `x`, `deg`, `...`, straight quotes) for body text, OR set that label's `font_name: "ArialUnicode"` if you genuinely need the symbol, OR use a real `MaterialIcons` glyph (with `font_name: "MaterialIcons"`) when it's an icon.
6. **Background colors** — use `canvas.before` with `Color` + `Rectangle`, not widget `background_color`
7. **Text alignment** — `halign`/`valign` require `text_size: self.size` to take effect
   - **NEVER combine `text_size: self.size` with `width: self.texture_size[0]` on the same Label.** This is circular: the width depends on the texture, but the texture is constrained by `text_size` (the width). The width collapses to ~one character, so the text **wraps vertically (one letter per line) and runs off-screen** — this is the #1 cause of broken header/title bars.
   - **For a fixed-size label** (header titles, value readouts, toolbar labels): set an explicit `size_hint_x: None` + `width: dp(N)` AND `text_size: self.size`. This is the proven pattern in existing headers (e.g. `screens/DevTools/devtools.kv`: `width: dp(80)` + `text_size: self.size`).
   - **For a label that must hug its text width** (auto-size): use `size_hint_x: None` + `width: self.texture_size[0]` and **omit `text_size`** (do not set it). The label then sizes to the glyphs; `halign` is moot because the box already hugs the text.
8. **Reference screen properties** with `root.property_name`

### Common UI Patterns

**Divider line:**
```kv
Widget:
    size_hint_y: None
    height: dp(1)
    canvas:
        Color:
            rgba: 1, 1, 1, 0.07
        Rectangle:
            size: self.size
            pos: self.pos
```

**Scrollable content:**
```kv
ScrollView:
    do_scroll_x: False
    bar_width: dp(3)
    bar_color: root.accent_color
    scroll_type: ['bars', 'content']

    BoxLayout:
        orientation: 'vertical'
        size_hint_y: None
        height: self.minimum_height
        spacing: dp(4)
        # Children go here
```

**Card with rounded corners:**
```kv
BoxLayout:
    orientation: "vertical"
    padding: dp(12)
    canvas.before:
        Color:
            rgba: root.card_color
        RoundedRectangle:
            size: self.size
            pos: self.pos
            radius: [dp(8)]
```

**Conditional visibility (hide/show):**
```kv
BoxLayout:
    opacity: 1 if root.show_section else 0
    disabled: not root.show_section
    # Note: opacity 0 still takes space. For true removal, manage in Python.
```

**MaterialIcons** — use Unicode codepoints. Find icons at fonts.google.com/icons, then use the codepoint:
```kv
Label:
    text: "\ue88a"
    font_name: "MaterialIcons"
```

---

## Theme System

Screens automatically support dark/light mode via standard `ColorProperty` names. The base class `on_config_update()` maps these property names to theme tokens:

| Property | Theme Token | Purpose |
|----------|-------------|---------|
| `bg_color` | `BACKGROUND_PRIMARY` | Main background |
| `header_color` | `BACKGROUND_SECONDARY` | Header/toolbar background |
| `surface_color` | `BACKGROUND_SURFACE` | Raised surface (cards, rows) |
| `border_color` | `BACKGROUND_BORDER` | Hairlines, dividers |
| `text_color` | `TEXT_PRIMARY` | Primary text |
| `muted_color` | `TEXT_SECONDARY` | Secondary/dimmed text |
| `accent_color` | `ACCENT_PRIMARY` | Accent highlights |
| `status_color` | `TEXT_SECONDARY` | Status indicators |

**Derived colors** (auto-calculated if the property exists on your class):
| Property | Derivation |
|----------|------------|
| `card_color` | `BACKGROUND_SURFACE` RGB at alpha 1.0 |
| `sidebar_color` | `BACKGROUND_SECONDARY` |
| `divider_color` | `BACKGROUND_BORDER` RGB at alpha 1.0 |
| `row_bg_color` | `BACKGROUND_SURFACE` RGB with 0.70 alpha |

Elevation uses the explicit `BACKGROUND_SURFACE`/`BACKGROUND_BORDER` tokens rather than
multiplying `header_color` — multiplying only elevates correctly on dark backgrounds, so
the old approach broke light mode.

`on_config_update()` also **cascades to every descendant** (`self.walk(restrict=True)`),
calling each widget's `on_config_update(config)` if it has one, else its `_apply_theme()`.
So a custom composite only has to define one of those hooks to be re-themed for free — see
`composites/Notifications/notificationcenter.py` or `composites/Weather/weatherwidget.py`.

Widgets you build dynamically and hand colors to at construction (list rows, chips) capture
those values and are *not* updated by the cascade unless they define a hook. The usual fix is
to rebuild them in your screen's `on_config_update` — see `_rebuild_rows()` in
`composites/Notifications/notificationcenter.py`.

**Theme the screen on first entry — don't rely on literal `ColorProperty` defaults.**
**`reload_all()` never runs at startup.** Screens *are* constructed eagerly
(`PihomeScreenManager.load_screens()` imports every module and instantiates every class at
boot), but nothing themes them afterwards: `reload_all()` is only called from
`reload_configuration()` on a settings change, and from the theme/settings/DevTools events —
all user-triggered. So a screen keeps whatever its `ColorProperty` defaults were until the
user changes a setting or the theme. If your `ColorProperty` defaults are hardcoded literals, the
screen paints those wrong colors on first open and only snaps to the real theme after some
*later* `reload_all()` fires (e.g. the user visits Settings and comes back). The fix is two
parts, both required:

1. **Derive the defaults from the theme** at class scope, so even the first frame is correct:
   ```python
   from theme.theme import Theme
   _th = Theme()
   bg_color     = ColorProperty(_th.get_color(_th.BACKGROUND_PRIMARY))
   accent_color = ColorProperty(_th.get_color(_th.ACCENT_PRIMARY))
   # ...one line per standard color
   ```
2. **Apply the theme in `on_enter`** before you build/render any widgets, so a freshly
   created screen themes itself immediately instead of waiting for a future `reload_all()`:
   ```python
   def on_enter(self, *args):
       super().on_enter(*args)
       super().on_config_update(CONFIG)   # applies theme colors to self + children
       self._render()                      # build widgets AFTER colors are correct
   ```
   (`from util.configuration import CONFIG`.) If you build child widgets dynamically and pass
   them `color=self.text_color` etc., they must be built *after* this call or they'll capture
   the stale default. **Calendar (`screens/Calendar/calendar.py`) is the reference** — see its
   class-scope defaults and its `on_enter`. `screens/Automations/automations.py` follows the
   same shape, as do BambuLab and EmporiumPower.

**For custom colors beyond the standard set:**
```python
from theme.theme import Theme

def on_config_update(self, config):
    th = Theme()
    self.danger_color = th.get_color(th.ALERT_DANGER)
    self.success_color = th.get_color(th.ALERT_SUCCESS)
    super().on_config_update(config)
```

**Available theme tokens** (the full set — see `theme/theme.py`):
- Backgrounds: `BACKGROUND_PRIMARY`, `BACKGROUND_SECONDARY`, `BACKGROUND_SURFACE`, `BACKGROUND_BORDER`
- Colors: `COLOR_PRIMARY`, `COLOR_SECONDARY`
- Accent: `ACCENT_PRIMARY`
- Text: `TEXT_PRIMARY`, `TEXT_SECONDARY`, `TEXT_DANGER`, `TEXT_SUCCESS`
- Buttons: `BUTTON_PRIMARY`, `BUTTON_SECONDARY`, `BUTTON_DANGER`, `BUTTON_SUCCESS`,
  `BUTTON_PRIMARY_ACCENT`, `BUTTON_SECONDARY_ACCENT`, `BUTTON_PRIMARY_TEXT`, `BUTTON_SECONDARY_TEXT`
- Alerts: `ALERT_DANGER`, `ALERT_WARNING`, `ALERT_INFO`, `ALERT_SUCCESS`
- Switch: `SWITCH_ACTIVE`, `SWITCH_INACTIVE`

Some screens may have their own brand identity (e.g., BambuLab uses a specific green accent). This is fine — not every screen must use the standard theme accent, but backgrounds and text should still respect dark/light mode when possible.

---

## Available Components

Reusable widgets in the `components/` directory:

| Component | Import | Purpose |
|-----------|--------|---------|
| `PiTextInput` | `from components.Keyboard.keyboard import PiTextInput` | Text input with on-screen virtual keyboard (use instead of Kivy `TextInput` for touch/Pi). Optional `kb_label` (field name shown above the keys, "Message") and `kb_action` (word on the main key, "Send"; default Done). The main key fires `on_text_validate` on a one-line field |
| `CircleButton` | `from components.Button.circlebutton import CircleButton` | Circular icon button with ripple animation |
| `NetworkImage` | `from components.Image.networkimage import NetworkImage` | Image widget that loads from a URL |
| `Toast` | `from util.helpers import toast` | Notification popup: `toast("msg", "info", 3)` |
| `PiHomeSwitch` | `from components.Switch.switch import PiHomeSwitch` | Toggle switch. `PiHomeSwitch(size=(dp(46), dp(26)), on_change=cb)` — `on_change` is consumed by `__init__`, so it is safe as a kwarg (unlike `on_*` properties, gotcha #11) |
| `NumberStepper` | `from components.NumberStepper.numberstepper import NumberStepper` | Increment/decrement number input. `NumberStepper(on_change=cb, value=1, min_val=0, max_val=30, unit="d")` |
| `DatePicker` | `from components.DatePicker.datepicker import DatePicker` | Date selection widget |
| `Empty` | `from components.Empty.empty import Empty` | Empty-state placeholder: `Empty(icon="⊘", message="...", subtitle="...")`. Its icon Label uses `ArialUnicode`, so pass a Unicode symbol, **not** a MaterialIcons codepoint |
| `Msgbox` | `from components.Msgbox.msgbox import MSGBOX_FACTORY, MSGBOX_TYPES, MSGBOX_BUTTONS` | Alerts: `MSGBOX_FACTORY.show(title=..., message=..., type=MSGBOX_TYPES["WARNING"], buttons=MSGBOX_BUTTONS["YES_NO"], on_yes=cb)`, optional `yes_label`/`no_label` (button words), `source` (line above the title; rule stores fill it in), `timeout_answer` ("yes"/"no"). Questions, errors and warnings rise as a sheet that takes the knob; OK-only info/success drops in at the top without blocking. Rules in the Kivy-free `alertmodel.py` (tests beside it) |
| `Slider` | `from components.Slider.haslider import HASlider` / `from components.Slider.slidecontrol import SlideControl` | Custom slider controls |
| Sheet kit | `from components.Sheet.sheetkit import KitButton, KitSheet, sheet_colors, ...` | The design language's pieces: pill buttons, circle buttons, glyph tiles, choice tiles, and a sheet that rises from the bottom. `sheet_colors(screen)` gives the palette; hide the NavButton while a sheet is open (see `screens/Automations/automations.py` `_show_sheet`) |
| `ActionPicker` | `from components.ActionPicker.actionpicker import ActionPicker` | The "Then" half of any automation (HA toggle, open app, timer, screen, sound, message, plus screen actions). Choices from `actioncatalog.build(kind)`; follow-up rows and custom values (see "Screen actions"); used by the Bluetooth bind sheet and the Automations create flow |

Verify an import before relying on this table — `components/VideoPlayer/` is currently empty
despite the directory existing.

---

## Performance Constraints

PiHome must run on Raspberry Pi 3+ (quad-core ARM, 1GB RAM). Keep these rules in mind:

- **Never block the main thread** — all network calls, file I/O, and heavy computation must run in background threads
- **Use `threading.Event.wait(interval)`** instead of `time.sleep()` — this allows clean shutdown
- **Use daemon threads** (`daemon=True`) so they don't prevent app exit
- **Minimize texture/image allocations** — reuse `Texture` objects when possible (see BambuLab camera pattern)
- **Be mindful of polling frequency** — don't poll faster than needed (60s is a good default for most APIs)
- **Avoid unnecessary widget rebuilds** — use property bindings instead of clearing and recreating widgets

---

## Anti-Patterns and Gotchas

1. **No f-strings in KV files** — Kivy's parser breaks on Python 3.12+. Use `StringProperty` computed in Python instead.
2. **`super().on_config_update(config)` must be called LAST — inside your `on_config_update` override** — it applies theme colors, which should happen after your custom config logic. This is *not* in tension with calling it **early inside `on_enter`** (gotcha #13): there you are deliberately invoking the base class's theming pass up front, before any widgets are built.
3. **`super().on_enter()` and `super().on_pre_leave()` must be called** — they manage `is_open` state and screen tracking.
4. **Always stop threads in `on_pre_leave`** — failing to do so causes resource leaks and stale UI updates.
5. **Lambda variable capture** — use default args: `lambda dt, x=x: func(x)`, NOT `lambda dt: func(x)`.
6. **Boolean configs are strings** — check with `.strip().lower() in ("1", "true")`.
7. **Don't use `time.sleep()` in threads** — use `self._stop_event.wait(seconds)` for interruptible waits.
8. **`text_size: self.size`** is required in KV for `halign`/`valign` to work on Labels.
9. **MaterialIcons** Always make sure that icons are used correctly and fonts are not mixed. Attempting to reference a MaterialIcon from a label with a different font will not work. Also **verify the codepoint actually exists in the bundled font** before using it — a missing glyph renders as a tofu square (□). Check with:
   ```bash
   venv/bin/python -c "from fontTools.ttLib import TTFont; f=TTFont('theme/fonts/MaterialIcons-Regular.ttf'); g=f.getBestCmap().get(0xe3e7); print('present' if g else 'MISSING')"
   ```
   **Then verify what actually landed in the file.** Pasting a raw glyph character into a
   source file can silently write an *empty string* — the icon just never appears, with no
   error anywhere. Prefer the `""` escape form, and audit a whole directory with:
   ```bash
   venv/bin/python -c "
   import glob,re
   from fontTools.ttLib import TTFont
   cmap=TTFont('theme/fonts/MaterialIcons-Regular.ttf').getBestCmap()
   for p in glob.glob('screens/MyScreen/*.py')+glob.glob('screens/MyScreen/*.kv'):
       s=open(p,encoding='utf-8').read()
       for m in re.finditer(r'text: \"\"|glyph=\"\"', s): print('EMPTY icon string in',p)
       for ch in s:
           if 0xE000<=ord(ch)<=0xF8FF and not cmap.get(ord(ch)):
               print('MISSING glyph U+%04X in %s'%(ord(ch),p))"
   ```
10. **Disabled / full-screen widgets swallow touches** — Kivy's `Widget.on_touch_down` returns `True` (consuming the event) for any **`disabled`** widget the touch collides with. So a `disabled`, full-screen overlay (e.g. an empty/error-state `Label` left on top with default `size_hint: (1, 1)`) silently eats **every** touch beneath it — scrolling and taps appear completely dead even though the widgets below are fine. For hidden overlays, toggle `opacity` only (do **not** also set `disabled`), size the overlay to its content, or remove it from the tree when inactive. Remember the **last child of a `FloatLayout` is topmost**, so overlays sit above everything.
11. **Never pass an `on_*` custom-callback property in a widget's constructor** — Kivy's `EventDispatcher.__init__` treats **any** kwarg starting with `on_` as an *event binding* (`self.bind(on_x=...)`), NOT as setting a property value. So `MyRow(on_pressed=cb)` binds `cb` to the `on_pressed` property-change event and leaves `self.on_pressed == None` — your tap/select callback silently never fires. **Assign it after construction instead:** `row = MyRow(...); row.on_pressed = cb`. (This is why existing tappable rows like `Cocktail`'s `DrinkListItem` set `on_pressed` post-construction.) Tip: avoid naming a plain callback property `on_*` at all — but if you do, never set it via kwarg.
12. **Write persistent files to `cache/`, never the project root.** Any file a screen persists across launches — JSON state, response caches, **auth tokens / secrets** — goes in the shared `cache/` directory (relative to cwd, e.g. `_FILE = "cache/myscreen_state.json"`), matching `cocktail_cache.json`, `ha_favorites.json`, `favorite_events.json`. This directory is **gitignored** (`/cache/`), so writing secrets anywhere else (like next to `base.ini` in the root) risks committing them. Before searching for *where* to put a persistent file, grep existing screens (`grep -rn "cache/" --include="*.py"`) instead of assuming. Call `os.makedirs(os.path.dirname(path), exist_ok=True)` before writing so a fresh checkout works. (Small per-screen save files in the screen's own dir, like HexGame's `game_state.json`, also exist — but use `cache/` for caches, tokens, and shared/secret state.)
13. **Screens paint un-themed until the first settings change** — `reload_all()` is never called at startup (only from `reload_configuration()` and the theme/settings/DevTools events), so hardcoded literal `ColorProperty` defaults show until a *later* theme refresh (e.g. visiting Settings) fixes them. Derive defaults from `Theme()` and apply the theme in `on_enter` (build dynamic child widgets only after). See **Theme System → "Theme the screen on first entry"** for the full pattern.
14. **`PiTextInput` doesn't theme its own background — white-on-white in dark mode.** `PiTextInput._apply_theme()` sets only the text/cursor/hint colors; the app-wide `<PiTextInput>` rule strips the default 9-patch image, so the field falls back to a solid **white** `background_color`. Always set the background yourself: clear `background_normal`/`background_active` (`= ""`) and paint a theme-driven fill, e.g. `ti.background_color = list(self.text_color[:3]) + [0.10]` (a faint panel that works in both modes), matching `screens/Settings/settings.kv`. Add a little `padding` too.

---

## Startup

Home's first entry shows the startup card (`composites/Startup/`): each step from
`util/startup.py` `STARTUP` (network, Home Assistant, apps, background services, Home widgets,
weather) and Home as soon as they've finished (25 s at most), never a fixed delay. A step that
failed is explained with Try again / Go on; after an update, the commit titles since the last
start show once ("Area: what changed" reads best) and go to Notifications.

- **An app that raises while loading is left out**, not fatal (`load_screens`); Home and the
  task screen still raise. Opening a screen that isn't loaded does nothing.
- **Crash marker:** `GUARD` writes `cache/startup_guard.json` at start and removes it after a
  minute, on SIGTERM or on a clean stop; an exception out of `app.run()` is saved with it. Found
  at the next start = that start crashed: after one, the card asks before starting background
  work; after two in a row, PiHome starts in **Safe start** (only `SAFE_SCREENS`, no screen
  services, no Home widgets; MQTT and the HTTP server, which updates come through, still run).
- A new always-on step reports with `STARTUP.running/done/failed/skipped(key, value)` from any
  thread; add its key to `STEPS` and a sentence to `IMPACT`.
- **Order:** `util/fbsplash.py` writes the boot image (`setup/splash.png`) to the framebuffer as
  `main.py` starts, so the console never shows; the card is added in `build()`, so it is the first
  frame; the apps then load one a frame behind it (`PihomeScreenManager.on_parent`), and
  `on_screens_loaded()` starts the task manager, screen services and Home widgets. Code that runs
  at startup must not assume a screen is loaded (`goto` of one that isn't does nothing).
- The card's 25 s limit counts from when the apps finish loading (a Pi 3 takes ~20 s for them).

## Updates, restart, reboot, shut down

- **One screen for all of them:** `util/power.py` `request(action, reason, ask)` with `update`,
  `restart`, `reboot` or `shutdown` opens the restart screen (`screens/ShutdownScreen/`, the
  startup card run backwards). `ask=True` (anything not tapped on this device) counts down 5 s
  with Not now / Cancel. Never run `systemctl restart`, `reboot` or `git pull` yourself; events:
  `reboot` (`action`: reboot/shutdown/restart_pihome) and `update` (install/check/...).
- **Checking:** `util/updates.py` `UPDATES` runs `git fetch` 90 s after start and every 6 h, and
  compares with the channel: `latest` (the upstream branch) or `releases` (newest `v*` tag).
  Settings > Updates: *Install updates* (Automatically at night, 3-4 AM after 30 min without a
  touch / Ask me / Off) and *Follow*. Existing installs default to Latest; `setup/install.sh`
  sets Releases for new ones. Dev Tools' version card shows the status; its Update opens the screen.
- **Installing:** the screen writes `cache/update_request.json` and starts the `pihome-update`
  systemd unit (written by the app, runs `util/updaterun.py`: standard library only, never
  imports PiHome). It refuses local edits to tracked files, fast-forwards, installs
  `requirements.txt` if it changed, restarts PiHome and waits for `cache/update_health.json`
  (written a minute into a start). No word in 7 min, or a Safe start: it goes back to the last
  good commit, skips that version and clears the crash marker. The outcome
  (`cache/update_result.json`) is shown once at the next start; log in `cache/update.log`.
  Tests: `util/test_updaterun.py` (real throwaway git repos), `util/test_updates.py`.

## Verifying a Screen

Use `venv/bin/python` for every check — the system `python3` has no Kivy.

The Kivy GUI cannot run **truly headless** (SDL2 needs a real display + OpenGL; the `dummy`
video driver has no GL, and attempting it aborts with "Unable to get a Window"). But on a Mac
with a real display attached, a normal windowed run works fine, so a screen *can* be rendered
and screenshotted automatically.

**Without opening a window:**

- **Syntax:** `venv/bin/python -m py_compile screens/<Dir>/*.py`
- **Manifest:** validate it is parseable JSON.
- **KV parse + widget registration + imports:** `venv/bin/python -c "import screens.<Dir>.<file>; print('OK')"`.
  Catches KV syntax errors, bad sibling imports, and unregistered custom widgets.
- **Pure logic:** keep parsing/state/formatting in a Kivy-free module and unit-test it
  (`screens/BambuLab/bambustate.py` + `tests/test_core.py`, `screens/BluetoothConnect/protocol.py`,
  `screens/Calendar/calstore.py`, `util/rulestore.py`).

**Render smoke test** (catches layout errors, missing `ids`, bad row construction — things an
import check cannot):

```python
app.sm.current = "_myscreen"      # REQUIRED: nothing is drawn if the screen isn't current
Clock.schedule_once(lambda dt: self.screen.on_enter(), 0.3)
Clock.schedule_once(self._shot, 2.5)          # let layout settle before capturing
...
Window.screenshot(name="/tmp/shot.png")       # writes /tmp/shot0001.png (it appends a counter)
```

A **black screenshot means nothing was being drawn** — almost always a screen that was added
to the `ScreenManager` but never made `current`, not a capture problem. Also print
`widget.size`/`pos` for a few children: on a Retina Mac the window is 2x (1600x960 for the
800x480 layout), so `dp()` values appear doubled.

Leave real interaction testing (touch, rotary, hardware) to the user on the Pi.

---

## Reference: Existing Screens

Use these as examples when building new screens:

- **BambuLab** (`screens/BambuLab/`) — Full-featured: always-on service + MQTT (status *and* commands), camera streaming, rule store, print history in `cache/`. Pages chosen by a Kivy-free view model (`bambuview.py`, tests in `tests/test_view.py`); widgets built once per page shape and updated in place (`bambuwidgets.py`), sheets from `components/Sheet`
- **EmporiumPower** (`screens/EmporiumPower/`) — Always-on service with hourly/daily totals, costs and per-circuit run tracking; Now / Today / History tabs and a circuit sheet built from a Kivy-free view model (`powerview.py`, tests in `tests/test_view.py`) and `powerwidgets.py` (bar and spark charts); five Home widgets including a panel and a bill progress chip; a "finishes running" automation
- **Calendar** (`screens/Calendar/`) — **the theming reference** (theme-derived defaults + `on_enter`), service/pure-logic/screen split, headless tests. Agenda / Week / Month from a Kivy-free view model (`calview.py`, tests in `tests/test_view.py`) drawn by `calwidgets.py`; per-event reminders shown by the hidden `screens/CalendarReminder/` card; a QR code that opens an add form on a phone (`addpage.py`: a one-time token, and the secret address travels in a form POST, never a logged URL; `server/callbacks.py` passes posted forms to registered callbacks)
- **Automations** (`screens/Automations/`) — the design language end to end: card grid, detail and create sheets built on `components/Sheet`, a form generated from event definitions (`automodel.py`, tests beside it), Msgbox confirm, first-run ideas
- **TaskManagerScreen** (`screens/TaskManagerScreen/`) — persisted list with custom row widget + delete confirm
- **Home** (`screens/Home/`) — Animations, gestures, multiple widgets, wallpaper management
- **Spotify** (`screens/Spotify/`) — Playing / Up next / Library from a Kivy-free view model (`spview.py`, tests in `tests/test_view.py`) drawn by `spwidgets.py`; an always-on service that polls only while the screen or a Home widget wants it (`want(key, fast, slow)`), caches covers under `cache/spotify_art/` and backs off on 429s; a Play on sheet for speakers; two-scan QR connect (trust PiHome's certificate, then approve in Spotify); a Home chip whose peek has previous/pause/next `actions`, and a Now playing panel with `art`
- **Vestaboard** (`screens/Vestaboard/`) — a device on the LAN (local API, enablement token traded once for a key kept in `cache/`); text laid out on tiles by a Kivy-free model (`vbmodel.py`, tests in `tests/test_model.py`); one send queue in its service (latest wins, timed messages put the board back); events, a Then provider with a text `ask`, a "changed from the app" When trigger, a chip and a panel with quick-message actions
- **HexGame** (`screens/HexGame/`) — a board game in the design language: Kivy-free game, store and payloads (`hexmodel.py`, one `HEX` store in `cache/` shared by the screen, a chip and a board panel), a computer player on a thread (`hexai.py`), aim-then-place with the knob, a New game sheet, and a "A game of Hex ends" automation (`hexrules.py`); tests in `tests/test_model.py`
- **ShaderTest** (`screens/ShaderTest/`) — GLSL shader usage
- **Cocktail** (`screens/Cocktail/`) — API-driven search, dynamic UI construction
- **Settings** (`screens/Settings/`) — Config panel rendering from manifests

---

## Quick Reference: File Paths

| Resource | Path |
|----------|------|
| Base screen class | `interface/pihomescreen.py` |
| Screen manager | `interface/pihomescreenmanager.py` |
| Theme system | `theme/theme.py` |
| Color definitions | `theme/color.py` |
| Configuration | `util/configuration.py` |
| Logger | `util/phlog.py` |
| Helpers (toast, get_app) | `util/helpers.py` |
| Poller | `networking/poller.py` |
| Virtual keyboard | `components/Keyboard/keyboard.py` |
| Modal / confirm dialog | `components/Msgbox/msgbox.py` |
| Event base class & factory | `events/pihomeevent.py` |
| Thread marshalling (`run_on_main_thread`) | `util/helpers.py` |
| Automation rule store | `util/rulestore.py` |
| Rule store create/list/remove events | `util/ruleevents.py` |
| Home Assistant and AirPlay automations | `services/homeassistant/harules.py`, `services/airplay/airplayrules.py` |
| Screen service loader | `util/screen_services.py` |
| Startup steps, crash marker, Safe start, what's new | `util/startup.py` (drawn by `composites/Startup/startupcard.py`) |
| Screen dependency auto-install | `util/dependencies.py` |
| Main app | `main.py` |
| Persistent state / cache / token files | `cache/` (project root, gitignored) |
