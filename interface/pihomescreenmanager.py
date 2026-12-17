import traceback
import json
import os
import platform
from kivy.uix.screenmanager import ScreenManager
from kivy.uix.screenmanager import SlideTransition
from kivy.uix.screenmanager import SwapTransition, FadeTransition, NoTransition
from kivy.graphics import Color, Rectangle
from kivy.core.window import Window
from components.CharmWidget.charmwidget import CHARM
from components.PulseWidget.PulseWidget import PULSER
import time
from composites.PinPad.pinpad import PinPad
from composites.PinPad.pinlogic import UnlockWindow, grace_seconds
from system.rotary import ROTARY_ENCODER
from util.configuration import CONFIG
from util.phlog import PIHOME_LOGGER
from kivy.clock import Clock

_RECENTS_FILE = "cache/app_recents.json"


def _load_recents():
    try:
        with open(_RECENTS_FILE) as f:
            data = json.load(f)
        return [str(x) for x in data if isinstance(x, str)][:8]
    except (OSError, ValueError, TypeError):
        return []


def _save_recents(recents):
    try:
        os.makedirs(os.path.dirname(_RECENTS_FILE), exist_ok=True)
        with open(_RECENTS_FILE, "w") as f:
            json.dump(recents, f)
    except OSError as e:
        PIHOME_LOGGER.warn(f"Could not save recent apps: {e}")


class PiHomeScreenManager(ScreenManager):
    screens_loaded = False
    loaded_screens = {}
    app_menu = None

    def __init__(self, **kwargs):
        super(PiHomeScreenManager, self).__init__(**kwargs)

        # Three canvas layers: stretched backdrop, dim overlay, centered image
        with self.canvas.before:
            Color(1, 1, 1, 1)
            self.bg_stretch_rect = Rectangle(pos=self.pos, size=self.size)
            self.bg_dim_color = Color(0, 0, 0, 0)  # alpha controlled at runtime
            self.bg_dim_rect = Rectangle(pos=self.pos, size=self.size)
            Color(1, 1, 1, 1)
            self.bg_main_rect = Rectangle(pos=self.pos, size=self.size)

        self.bind(pos=self._update_bg, size=self._update_bg)

        self._bg_texture = None
        self._bg_allow_stretch = True

        self.rotary_encoder = ROTARY_ENCODER
        if self.rotary_encoder.is_initialized:
            self.rotary_encoder.button_callback = lambda long_press: Clock.schedule_once(lambda dt, lp=long_press: self._rotary_pressed(lp), 0)
            self.rotary_encoder.update_callback = lambda direction, pressed: Clock.schedule_once(lambda dt, d=direction, p=pressed: self._rotary_handler(d, p), 0)
            self.rotary_encoder.button_on_down_callback = lambda: Clock.schedule_once(lambda dt: self._rotary_on_down(), 0)

        # Keyboard bindings for local development (macOS / non-Pi)
        # Up/Down arrows simulate rotary turn; Space simulates rotary press
        if platform.system() != 'Linux':
            Window.bind(on_key_down=self._on_key_down)

        # Where Back goes, and the app menu's Recent row (composites/AppMenu/appmodel.py).
        self.nav_history = []
        self.recents = _load_recents()
        self._nav_prev = None
        self._nav_going_back = False
        self.bind(current=self._on_nav)

    def _nav_valid(self):
        return {k for k, s in self.loaded_screens.items() if not getattr(s, "is_hidden", False)}

    def _on_nav(self, _inst, current):
        from composites.AppMenu import appmodel
        prev, self._nav_prev = self._nav_prev, current
        valid = self._nav_valid()
        if not self._nav_going_back:
            self.nav_history = appmodel.push_history(self.nav_history, prev, current, valid)
        recents = appmodel.push_recent(self.recents, current, valid)
        if recents != self.recents:
            self.recents = recents
            _save_recents(recents)

    def back(self):
        """Go to the previous screen (Back in the corner); Home when there is none.
        The current screen may handle Back itself first (``handle_back()``), to close
        a sheet or step back from a page within it."""
        from composites.AppMenu import appmodel
        handler = getattr(self.current_screen, "handle_back", None)
        try:
            if handler is not None and handler():
                return
        except Exception as e:
            PIHOME_LOGGER.error("back: {} handle_back failed: {}".format(self.current, e))
        target, self.nav_history = appmodel.pop_back(self.nav_history, self.current, self._nav_valid())
        if target not in self.loaded_screens:
            target = appmodel.HOME_ID
        self._nav_going_back = True
        try:
            self.goto(target)
        finally:
            self._nav_going_back = False
    
    def _on_key_down(self, window, key, scancode, codepoint, modifier):
        """Simulate rotary encoder via keyboard for local testing."""
        if key == 273:    # Up arrow  → clockwise turn
            self._rotary_handler(1, False)
        elif key == 274:  # Down arrow → counter-clockwise turn
            self._rotary_handler(-1, False)
        elif key == 32:   # Spacebar  → encoder press
            self._rotary_on_down()
            self._rotary_pressed(long_press=False)
        elif key == 108:  # L key → long press (opens charm)
            self._rotary_pressed(long_press=True)

    def _update_bg(self, *args):
        """Update background rectangles to match widget size/position"""
        self.bg_stretch_rect.pos = self.pos
        self.bg_stretch_rect.size = self.size
        self.bg_dim_rect.pos = self.pos
        self.bg_dim_rect.size = self.size
        if not self._bg_allow_stretch and self._bg_texture:
            self._apply_pillarbox_geometry(self._bg_texture)
        else:
            self.bg_main_rect.pos = self.pos
            self.bg_main_rect.size = self.size

    def _apply_pillarbox_geometry(self, texture):
        """Compute centered fit-to-height rect using only texture metadata — no pixel readback."""
        tw = texture.width
        th = texture.height
        sw, sh = self.size
        scale = sh / th
        scaled_w = tw * scale
        x = self.pos[0] + (sw - scaled_w) / 2.0
        self.bg_main_rect.pos = (x, self.pos[1])
        self.bg_main_rect.size = (scaled_w, sh)

    def set_background_texture(self, texture, allow_stretch=True):
        """Set the background texture.

        allow_stretch=True: image fills screen.
        allow_stretch=False: stretched+dimmed backdrop with centered fit-to-height image on top.
        """
        if not texture:
            return
        self._bg_texture = texture
        self._bg_allow_stretch = allow_stretch
        self.bg_stretch_rect.texture = texture
        self.bg_main_rect.texture = texture
        if allow_stretch:
            self.bg_dim_color.a = 0
            self.bg_main_rect.pos = self.pos
            self.bg_main_rect.size = self.size
        else:
            self.bg_dim_color.a = 0.5
            self._apply_pillarbox_geometry(texture)


    _pinpad = None
    _unlock_window = UnlockWindow()

    def _nav_overlay(self):
        """The open app menu or switcher, which takes the knob while it is up."""
        menu = self.app_menu
        if menu is not None and getattr(menu, "is_active", False):
            return menu
        return None

    @staticmethod
    def _alert_sheet():
        """An alert sheet on screen takes the knob (components/Msgbox)."""
        try:
            from components.Msgbox.msgbox import MSGBOX_FACTORY
            return MSGBOX_FACTORY.active_sheet
        except Exception:
            return None

    def _rotary_handler(self, direction, pressed):
        if CHARM._qr_overlay is not None:
            CHARM._dismiss_qr_overlay()   # the QR card or Screen off: any knob use wakes
            return
        if self._pinpad is not None:
            self._pinpad.knob_turn(direction)
            return
        alert = self._alert_sheet()
        if alert is not None:
            alert.knob_turn(direction)
            return
        overlay = self._nav_overlay()
        if overlay is not None and not CHARM.is_open:
            overlay.knob_turn(direction)
            return
        if CHARM.is_open:
            CHARM.adjust_brightness(direction * 5)
            return
        try:
            self.current_screen.on_rotary_turn(direction, pressed)
        except AttributeError:
            PIHOME_LOGGER.error("No on_rotary_turn method found in current screen")

    def _rotary_on_down(self):
        if CHARM.is_open or CHARM._qr_overlay is not None:
            return
        try:
            if not self.current_screen.disable_rotary_press_animation:
                PULSER.burst()
            self.current_screen.on_rotary_down()
        except AttributeError:
            PIHOME_LOGGER.error("No on_rotary_down method found in current screen")

    def _rotary_pressed(self, long_press=False):
        if CHARM._qr_overlay is not None:
            CHARM._dismiss_qr_overlay()
            return
        if CHARM.is_open:
            if not long_press:
                CHARM.close()
            return
        if self._pinpad is not None:
            if not long_press:
                self._pinpad.knob_press()
            return
        alert = self._alert_sheet()
        if alert is not None:
            alert.knob_long() if long_press else alert.knob_press()
            return
        overlay = self._nav_overlay()
        if overlay is not None and not long_press:
            overlay.knob_press()
            return
        try:
            if long_press:
                CHARM.toggle()
            else:
                self.current_screen.on_rotary_pressed()
        except AttributeError:
            PIHOME_LOGGER.error("No on_rotary_pressed method found in current screen")
    
    def reload_all(self):
        PIHOME_LOGGER.info("Reloading all screens")
        for screen in self.screens:
            screen.on_config_update(CONFIG)
        

    def goto(self, screen_name, pin_verified = False):
        # A restart (an update deploying, a new dependency) must not wait on a
        # PIN prompt someone walked away from: the prompt locks the screen, and
        # the lock would refuse the shutdown screen forever.
        if screen_name == "_shutdown" and self._pinpad is not None:
            PIHOME_LOGGER.info("Closing the PIN prompt for a restart.")
            self._pinpad._close(self._pinpad._on_cancel)

        # make sure screen isn't locked (and that there is a current screen)
        if self.current_screen and self.current_screen.locked:
            PIHOME_LOGGER.info("Screen is locked, cannot change screens.")
            return

        # if self.transition.direction == "up":
        #     self.transition.direction = "down"
        # else:
        #     self.transition.direction = "up"
        
        target = self.loaded_screens.get(screen_name)
        if target is None:
            # Not loaded: it didn't start, or this is a Safe start.
            PIHOME_LOGGER.warn("Screen {} isn't loaded".format(screen_name))
            return
        if target.requires_pin and not pin_verified:
            if self._pinpad is not None:
                return
            pin = CONFIG.get('security', 'pin', '').strip()
            if not pin:
                # No PIN set: nothing to check (the old pad let an empty entry through).
                self.current = screen_name
                return
            if self._unlock_window.unlocked(pin, time.monotonic()):
                self.current = screen_name
                return
            host = self.current_screen

            def unlock():
                self._pinpad = None
                host.locked = False
                grace = grace_seconds(CONFIG.get('security', 'stay_unlocked', 'Off'))
                self._unlock_window.start(pin, grace, time.monotonic())
                self.goto(screen_name, True)

            def cancel():
                self._pinpad = None
                host.locked = False

            self._pinpad = PinPad(pin=pin, label=getattr(target, 'label', ''),
                                  on_enter=unlock, on_cancel=cancel)
            host.add_widget(self._pinpad)
            self._pinpad.show()
            # Keep the screen (and the menu) put until the PIN is in or cancelled.
            host.locked = True
        else:
            self.current = screen_name

        ### TODO Add pin check here - replace goto_screen in main.py
        # self.current = screen_name

    def on_parent(self, base_widget, parent):
        if parent is None or self._load_started:
            return
        self._load_started = True
        self._menu_parent = parent
        # Load the apps one a frame, after the first frame is drawn: the startup
        # card (composites/Startup/) is on screen from the start and shows them
        # loading, instead of the console until everything has.
        Clock.schedule_once(lambda dt: self._begin_load(), 0.1)

    _load_started = False

    def _manifest_paths(self):
        paths = []
        for root, dirs, files in os.walk("./screens/"):
            for file in files:
                if file == "manifest.json":
                    paths.append(os.path.join(root, file))
        return paths

    def _begin_load(self):
        from util.startup import STARTUP, GUARD
        GUARD.note_step("loading apps")
        STARTUP.running("apps", "Loading")
        self._pending_manifests = [m for m in self._manifest_paths() if self._will_load(m, GUARD.safe)]
        self._load_failed = []
        self._load_total = len(self._pending_manifests)
        Clock.schedule_once(self._load_next, 0)

    def _load_next(self, dt):
        from util.startup import STARTUP
        if self._pending_manifests:
            self._load_one(self._pending_manifests.pop(0), self._load_failed)
            done = self._load_total - len(self._pending_manifests)
            STARTUP.running("apps", "%d of %d" % (done, self._load_total))
            # Not 0: Kivy reruns 0-delay callbacks up to 20 times in one frame,
            # and the card should draw between apps.
            Clock.schedule_once(self._load_next, 0.01)
        else:
            self._finish_load(self._load_failed)
            self._after_load()

    @staticmethod
    def _will_load(manifest_path, safe):
        """False for a disabled app, or one Safe start leaves out (so the
        card's "4 of 30" counts only what loads). Unreadable: let it try."""
        from util.startup import SAFE_SCREENS
        try:
            with open(manifest_path) as f:
                meta = json.load(f)
        except Exception:
            return True
        if meta.get("disabled"):
            return False
        return not safe or meta.get("id") in SAFE_SCREENS

    def _load_one(self, manifest_path, failed):
        """Load one app; a broken one is left out (noted in ``failed``). Home and
        the task screen are needed: if either fails, PiHome stops, leaving the
        crash marker with the error for the next start to show."""
        from util.startup import GUARD, SAFE_SCREENS
        try:
            self._load_screen(manifest_path, SAFE_SCREENS if GUARD.safe else None)
        except Exception as e:
            try:
                with open(manifest_path) as f:
                    meta = json.load(f)
            except Exception:
                meta = {}
            if meta.get("id") in ("_home", "_task"):
                GUARD.record_error(traceback.format_exc())
                PIHOME_LOGGER.error("[ PihomeScreenManager ] {} didn't load, stopping: {}\n{}".format(
                    meta.get("id"), e, traceback.format_exc()))
                os._exit(1)
            label = str(meta.get("label") or os.path.basename(os.path.dirname(manifest_path)))
            failed.append((label, "{}: {}".format(type(e).__name__, e)))
            PIHOME_LOGGER.error("[ PihomeScreenManager ] {} didn't load: {}\n{}".format(
                label, e, traceback.format_exc()))

    def _finish_load(self, failed):
        from util.startup import STARTUP, GUARD, apps_value
        # sort the screens by their index
        self.loaded_screens = {k: v for k, v in sorted(self.loaded_screens.items(), key=lambda item: item[1].app_index)}
        value = apps_value(len(self.loaded_screens), [f[0] for f in failed])
        if GUARD.safe:
            value = "Built-in only, Safe start"
        if failed:
            STARTUP.failed("apps", value, "; ".join("{}: {}".format(*f) for f in failed))
        else:
            STARTUP.done("apps", value)
        # goto the first screen in the loaded screens list
        self.goto(list(self.loaded_screens.keys())[0])
        self.screens_loaded = True

    def _after_load(self):
        """The App menu, the overlays, and whatever the app waited on."""
        parent = self._menu_parent
        from composites.AppMenu.appmenu import AppMenu
        self.app_menu = AppMenu(self.loaded_screens)
        Clock.schedule_once(lambda dt: self._add_overlay(parent, self.app_menu, below_top=True), 1)
        Clock.schedule_once(lambda dt: self._add_overlay(parent, PULSER), 2)
        Clock.schedule_once(lambda dt: self._add_overlay(parent, CHARM), 2)
        try:
            from util.helpers import get_app
            app = get_app()
            if app is not None and hasattr(app, "on_screens_loaded"):
                app.on_screens_loaded()
        except Exception as e:
            PIHOME_LOGGER.error("[ PihomeScreenManager ] after loading: {}\n{}".format(e, traceback.format_exc()))

    @staticmethod
    def _add_overlay(parent, widget, below_top=False):
        """Add as before the startup card existed: the App menu just under the
        corner button, the others on top. The card stays above all while up."""
        from util.helpers import get_app
        app = get_app()
        card = getattr(app, "startup_card", None)
        if card is not None and card.parent is not parent:
            card = None
        kids = [w for w in parent.children if w is not card]
        if below_top:
            btn = getattr(app, "menu_button", None)
            pos = kids.index(btn) + 1 if btn in kids else 1
        else:
            pos = 0
        parent.add_widget(widget, index=pos + (1 if card is not None else 0))

    def load_screens(self):
        """Load every app at once (the start loads them one a frame instead,
        see on_parent). Each lives in screens/<Name>/ with a manifest.json."""
        if self.screens_loaded:
            return
        from util.startup import STARTUP, GUARD
        GUARD.note_step("loading apps")
        STARTUP.running("apps", "Loading")
        failed = []
        for path in self._manifest_paths():
            self._load_one(path, failed)
        self._finish_load(failed)

    def _load_screen(self, manifest_path, only=None):
        """Import and add the one screen a manifest names (unless it's disabled,
        or ``only`` is a set of ids and this isn't one: Safe start)."""
        with open(manifest_path, "r") as manifest:
            # read the manifest file
            metadata = json.load(manifest)
            # load the screen
            screen_module = metadata["module"]
            screen_label = metadata["label"]
            screen_name = metadata["name"]
            screen_id = metadata["id"]
            screen_hidden = metadata["hidden"]
            screen_requires_pin = metadata["requires_pin"]
            screen_icon = None
            if "icon" in metadata:
                screen_icon = metadata["icon"]

            # if there is an index, use it
            if "index" in metadata:
                index = metadata["index"]
            else:
                index = 9999

            # ensure the screen is not disabled
            if "disabled" in metadata and metadata["disabled"]:
                return
            if only is not None and screen_id not in only:
                return

            # dynamically import the class from the module
            module = __import__("screens.{}".format(screen_module), fromlist=[screen_module])
            screen = getattr(module, screen_name)(name=screen_id, label=screen_label, is_hidden=screen_hidden, requires_pin=screen_requires_pin)
            screen.app_index = index
            if screen_icon:
                screen.icon = screen_icon
            self.add_widget(screen)
            self.loaded_screens[screen_id] = screen
            PIHOME_LOGGER.info("[ PihomeScreenManager ] Loaded screen: {}".format(screen_id))


PIHOME_SCREEN_MANAGER = PiHomeScreenManager(transition=NoTransition())