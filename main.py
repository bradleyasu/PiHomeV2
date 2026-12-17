import os
import sys

# The boot image, straight onto the framebuffer, before anything slow loads
# (util/fbsplash.py): it bridges the console gap until the startup card draws.
from util import fbsplash
fbsplash.show()

if sys.platform == "linux":
    os.environ["KIVY_AUDIO"] = "ffpyplayer"
os.environ["KIVY_VIDEO"] = "video_ffpyplayer"

# EmporiumPower's pyemvue logs in through AWS Cognito (pycognito -> boto3).
# Those calls need no AWS credentials, but botocore still walks its credential
# chain, ending at the EC2 metadata address (169.254.169.254), which doesn't
# exist here: every login waited on timeouts. Skip that lookup.
os.environ.setdefault("AWS_EC2_METADATA_DISABLED", "true")


# CONFIG has no Kivy dependency — safe to import before Window creation.
from util.configuration import CONFIG

# The crash marker (util/startup.py): written now, cleared after a minute running
# or on a deliberate stop. If the last start left it behind, it crashed, and the
# startup card offers Safe start. systemd stops PiHome with SIGTERM: treat that as
# deliberate, then exit as abruptly as the default handler would.
import signal
import threading
from util.startup import STARTUP, GUARD, HEALTHY_S, current_version
GUARD.begin(current_version())


def _on_sigterm(signum, frame):
    GUARD.clean_exit()
    os._exit(0)


signal.signal(signal.SIGTERM, _on_sigterm)

# All Kivy Config.set calls MUST happen before any import that triggers
# Window creation (kivy.graphics, kivy.core.window, kivy.uix, etc.).
from kivy.config import Config
Config.set('kivy', 'keyboard_mode', 'systemandmulti')
Config.set('graphics', 'verify_gl_main_thread', '0')
Config.set('graphics', 'width', str(CONFIG.get_int('window', 'width', 800)))
Config.set('graphics', 'height', str(CONFIG.get_int('window', 'height', 480)))

# Third-party DEBUG output (botocore full tracebacks, a line per Home Assistant
# websocket message) reached Kivy's stderr handler and, via systemd, grew
# pihome-error.log to gigabytes. Importing Kivy (just above) resets the root
# logger to NOTSET, so set it AFTER that import, then quiet the chattiest libs.
# Kivy's own logger keeps its log_level setting.
import logging
logging.getLogger().setLevel(logging.INFO)
for _noisy in ("botocore", "boto3", "s3transfer", "urllib3", "pycognito", "websockets"):
    logging.getLogger(_noisy).setLevel(logging.WARNING)

# Now safe to import modules that create the Window / GL context
from networking.poller import POLLER
from services.homeassistant.homeassistant import HOME_ASSISTANT
from kivy.graphics import Line
from composites.TimerDrawer.timerdrawer import TIMER_DRAWER
from composites.Notifications.notificationcenter import NOTIFICATION_CENTER
from services.taskmanager.taskmanager import TASK_MANAGER
from interface.pihomescreenmanager import PIHOME_SCREEN_MANAGER
from components.NavButton.navbutton import NavButton
from util.phlog import PIHOME_LOGGER

from server.server import SERVER
from util.const import _TASK_SCREEN, GESTURE_CHECK, GESTURE_DATABASE, GESTURE_TRIANGLE, GESTURE_W, TEMP_DIR
from handlers.PiHomeErrorHandler import PiHomeErrorHandler
from networking.mqtt import MQTT

from services.wallpaper.wallpaper import WALLPAPER_SERVICE
import sys
import kivy
import platform
from kivy.app import App
from kivy.uix.floatlayout import FloatLayout
from components.Image.networkimage import NetworkImage
from kivy.graphics import Line

from components.Toast.toast import ToastStack
from components.Keyboard.keyboard import ensure_keyboard_attached

from kivy.core.window import Window
from util.helpers import get_app, simplegesture
from kivy.metrics import dp
from kivy.base import ExceptionManager 
from kivy.clock import Clock
from kivy.core.image import Image as CoreImage
from kivy.gesture import Gesture 

# Run PiHome on Kivy 2.0.0
kivy.require('2.0.0')

# Hide Cursor
Window.show_cursor = platform.system() == 'Darwin'
Window.keyboard_anim_args = {"d":.2,"t":"linear"}
Window.softinput_mode = 'below_target'

class PiHome(App):

    app_menu_open = False
    web_conf = None
    _last_bg_path = None

    def __init__(self, **kwargs):
        super(PiHome, self).__init__(**kwargs)
        
        self.layout = FloatLayout()

        self.height = CONFIG.get_int('window', 'height', 480)
        self.width = CONFIG.get_int('window', 'width', 800)
        self.toast = ToastStack(app_layout=self.layout)

        self.menu_button = NavButton()

        # Flag to indicate the application is running
        self.is_running = True


    def setup(self):
        """
        Setup default windowing positions and initialize 
        application Screens
        """
        Window.size = (self.width, self.height)

        POLLER.register_api("https://cdn.pihome.io/conf.json", 60 * 2, self.update_conf)
        Clock.schedule_interval(lambda _: self._run(), 1)

        # Connect to home assistant
        HOME_ASSISTANT.connect()

        # Add a custom error handler for pihome
        ExceptionManager.add_handler(PiHomeErrorHandler())

    # the root widget
    def build(self):
        self.setup()
        self.layout.size = (self.width, self.height)
        self.layout.size_hint = (1,1)
        self.layout.pos = (0,0)


        self.layout.bind(on_touch_down=lambda _, touch:self.on_touch_down(touch))
        self.layout.bind(on_touch_up=lambda _, touch:self.on_touch_up(touch))
        self.layout.bind(on_touch_move=lambda _, touch:self.on_touch_move(touch))


        # The corner button: Apps on Home, Back elsewhere (hold: switcher).
        btn = self.menu_button
        btn.on_apps = lambda: self.set_app_menu_open(True)
        btn.on_close = lambda: self.set_app_menu_open(False)
        btn.on_back = PIHOME_SCREEN_MANAGER.back
        btn.on_hold = self.show_app_switcher
        PIHOME_SCREEN_MANAGER.bind(current=lambda _i, name: setattr(btn, "screen", name))
        
        # Load default background into ScreenManager canvas
        try:
            from kivy.core.image import Image as CoreImage
            default_bg = "./assets/images/default_background.jpg"
            if os.path.exists(default_bg):
                texture = CoreImage(default_bg, keep_data=True).texture
                PIHOME_SCREEN_MANAGER.set_background_texture(texture, bool(WALLPAPER_SERVICE.allow_stretch))
        except Exception as e:
            PIHOME_LOGGER.error(f"Failed to load default background: {e}")

        self.layout.add_widget(PIHOME_SCREEN_MANAGER)
        self.layout.add_widget(TIMER_DRAWER)
        # NOTIFICATION_CENTER is mounted INSIDE HomeScreen (see screens/Home/home.py),
        # not at the app root — its ScrollView only renders correctly within a
        # Screen's stencil-buffered Fbo on the Pi.
        self.layout.add_widget(self.menu_button)

        # The startup card, on top, in the very first frame: the apps load
        # behind it one a frame (PihomeScreenManager.on_parent), then
        # on_screens_loaded starts what needs them.
        from composites.Startup.startupcard import attach_root
        self.startup_card = attach_root(self.layout)

        return self.layout

    def on_screens_loaded(self):
        """Every app is loaded: the task manager, then the background work
        on_start held back (unless the crash card is still asking)."""
        TASK_MANAGER.start(PIHOME_SCREEN_MANAGER.loaded_screens[_TASK_SCREEN])
        self._start_updates()
        pending = getattr(self, "_pending_background", None)
        if pending is not None:
            self._pending_background = None
            Clock.schedule_once(lambda dt: self.start_background(safe=pending), 0.01)
    
    def _start_updates(self):
        """Update checks (Safe start too: that's how a fix arrives), and what
        the updater did last time, once."""
        try:
            from util.updates import UPDATES
            UPDATES.start()
            notice = UPDATES.take_result_notice()
            if notice:
                title, text, level = notice
                from util.helpers import toast
                toast(text, level, 15, title=title, icon="system_update", keep=True)
        except Exception as e:
            PIHOME_LOGGER.error("Updates didn't start: {}".format(e))

    def _healthy(self):
        """A minute in: the start went fine. Tell the crash guard and the updater."""
        GUARD.healthy()
        try:
            from util.updates import UPDATES
            UPDATES.report_health(GUARD.safe)
        except Exception as e:
            PIHOME_LOGGER.error("Updates: couldn't report health: {}".format(e))

    def reload_configuration(self):
        PIHOME_LOGGER.info("Configuration changes detected. Reloading services...")
        # Re-read base.ini into memory — Kivy's SettingsPanel wrote to it externally
        CONFIG.reload()
        # Restart wallpaper service so it picks up new source/stretch settings
        WALLPAPER_SERVICE.restart()
        # Notify all screens so they can react to config changes
        PIHOME_SCREEN_MANAGER.reload_all()
        # App-root composites aren't under a screen, so reload_all()'s per-screen
        # cascade can't reach them — refresh their theme explicitly.
        for w in (TIMER_DRAWER, getattr(self, "menu_button", None)):
            if w is None:
                continue
            try:
                if hasattr(w, "on_config_update"):
                    w.on_config_update(CONFIG)
                elif hasattr(w, "_apply_theme"):
                    w._apply_theme()
            except Exception as e:
                PIHOME_LOGGER.error(f"App-root theme refresh failed: {e}")
        PIHOME_LOGGER.info("Configuration reload complete.")

    def restart(self):
        """
        Clean kivy widgets and restart the application
        """
        self.root.clear_widgets()
        self.stop()
        return PiHome().run()

    def get_size(self):
        return (self.width, self.height)

    
    # def goto_screen(self, screen, pin_required = True):
    #     """
    #     Navigate to a specific screen.  If the PIN is required to access the
    #     screen, the pin pad will be displayed prompting the user to enter PIN
    #     """
    #     if self.manager.transition.direction == "down":
    #         self.manager.transition.direction = "up"
    #     else:
    #         self.manager.transition.direction = "down"
    #     pin_required = pin_required and self.screens[screen].requires_pin
    #     if pin_required:
    #         self.show_pinpad()
    #         self.pinpad.on_enter = lambda *args: self.goto_screen(screen, False)
    #     else:
    #         self.remove_pinpad()
    #         self.manager.current = screen
        
    #     if (screen == _SETTINGS_SCREEN):
    #         self.menu_button.opacity = 0
    #     else:
    #         self.menu_button.opacity = 1

    def set_app_menu_open(self, open, by_knob=False):
        menu = PIHOME_SCREEN_MANAGER.app_menu
        if menu is None:
            return
        if open:
            menu.show_menu(by_knob=by_knob)
        else:
            menu.dismiss()
        self.app_menu_open = menu.mode == "menu"

    def show_app_switcher(self):
        menu = PIHOME_SCREEN_MANAGER.app_menu
        if menu is not None:
            menu.show_switcher()

    def toggle_app_menu(self):
        self.set_app_menu_open(not self.app_menu_open)

    def on_touch_down(self, touch):
        # start collecting points in touch.ud
        # create a line to display the points
        userdata = touch.ud
        userdata['line'] = Line(points=(touch.x, touch.y))
        return False 

    def on_touch_up(self, touch):
        if 'line' not in touch.ud:
            return
        g = simplegesture('', list(zip(touch.ud['line'].points[::2], touch.ud['line'].points[1::2])))

        # User Input Gesture
        # print(self.gdb.gesture_to_str(g))
        # print(GESTURE_DATABASE.gesture_to_str(g))
        
        # print match scores between all known gestures
        # print("check:", g.get_score(GESTURE_CHECK))

        # use database to find the more alike gesture, if any
        g2 = GESTURE_DATABASE.find(g, minscore=0.70)
        # print(g2)
        if g2:
            if g2[1] == GESTURE_CHECK:
                pass
                # self.set_app_menu_open(not self.app_menu_open)
            elif g2[1] == GESTURE_TRIANGLE:
                # goto_screen(_DEVTOOLS_SCREEN)
                pass
            elif g2[1] == GESTURE_W:
                # self.wallpaper_service.shuffle()
                pass
            

    def on_touch_move(self, touch):
        # store points of the touch movement
        try:
            touch.ud['line'].points += [touch.x, touch.y]
            return False 
        except (KeyError) as e:
            pass

    def get_screen_shot(self):
        """
        Get a screenshot of the current screen
        """
        Window.screenshot(name=TEMP_DIR + "/screenshot.png")


    """
    Quit PiHome and clean up resources
    """
    def quit(self):
        self.is_running = False
        PIHOME_LOGGER.info("Quit requested - initiating shutdown...")
        # on_stop() will handle all cleanup
        get_app().stop()
        sys.exit("PiHome Terminated")

    def show_toast(self, label, level = "info", timeout = None, **extras):
        """Show a toast (components/Toast). Safe from any thread."""
        if self.toast is None:
            PIHOME_LOGGER.warn("Failed to show toast: {}".format(label))
            return False
        return self.toast.show(label, level=level, timeout=timeout, **extras)


    def update_conf(self, json):
        # TODO validate json
        # important
        self.web_conf = json

    def _run(self):
        # Update background texture from wallpaper service
        try:
            wallpaper_path = WALLPAPER_SERVICE.current
            allow_stretch = bool(WALLPAPER_SERVICE.allow_stretch)
            if wallpaper_path and wallpaper_path != "":
                # Skip if nothing changed — avoids redundant texture re-uploads
                # and prevents Kivy canvas no-ops from the same cached Texture object
                if wallpaper_path == self._last_bg_path:
                    return
                from kivy.core.image import Image as CoreImage
                from kivy.loader import Loader
                if wallpaper_path.startswith('http'):
                    proxyimg = Loader.image(wallpaper_path)
                    if proxyimg.loaded:
                        PIHOME_SCREEN_MANAGER.set_background_texture(proxyimg.texture, allow_stretch)
                        self._last_bg_path = wallpaper_path
                    else:
                        captured_path = wallpaper_path
                        def on_img_load(instance):
                            PIHOME_SCREEN_MANAGER.set_background_texture(instance.texture, allow_stretch)
                            self._last_bg_path = captured_path
                        proxyimg.bind(on_load=on_img_load)
                else:
                    if os.path.exists(wallpaper_path):
                        # nocache=True forces a fresh texture upload so that revisiting a
                        # previously-seen wallpaper doesn't silently return the old cached
                        # Texture object (which Kivy treats as a no-op on rect.texture =)
                        texture = CoreImage(wallpaper_path, keep_data=True, nocache=True).texture
                        PIHOME_SCREEN_MANAGER.set_background_texture(texture, allow_stretch)
                        self._last_bg_path = wallpaper_path
        except Exception as e:
            PIHOME_LOGGER.debug(f"Background update: {e}")

    
    def _reload_background(self):
        """
        Schedules a texture update on the Kivy main thread.  Safe to call from
        GPIO interrupt callbacks, background worker threads, or POLLER callbacks.
        Any Loader/CoreImage work is intentionally deferred into _run() so it
        always executes on the main thread.
        """
        Clock.schedule_once(lambda _: self._run(), 0)

    def on_start(self):
        """
        When application has started, do the following:
         - Setup MQTT Services
         - If in debug mode, setup Profiler
        """
        self._init_mqtt()

        # Re-apply saved onboard LED state (sysfs does not persist across reboot)
        from system.leds import set_leds
        leds_on = CONFIG.get("devtools", "leds_enabled", "1").strip().lower() in ("1", "true")
        set_leds(leds_on)

        # Make temporary dir
        if not os.path.exists(TEMP_DIR):
            os.makedirs(TEMP_DIR)
        # self.profile = cProfile.Profile()
        # self.profile.enable()
        SERVER.start_server()

        # Detect and install any missing per-screen pip dependencies declared in
        # screen manifests. Non-blocking (runs on its own daemon thread) and
        # reports progress via the Notification Center.
        from util.dependencies import ensure_screen_dependencies
        ensure_screen_dependencies()

        self._check_network()
        Clock.schedule_once(lambda dt: self._healthy(), HEALTHY_S)

        # After a crash, the startup card asks first: Safe start or normal
        # (it calls start_background). Otherwise start everything now.
        self._background_started = False
        if GUARD.safe:
            self.start_background(safe=True)
        elif GUARD.crashed:
            STARTUP.running("services", "After you choose")
            STARTUP.running("widgets", "After you choose")
        else:
            self.start_background()

    def start_background(self, safe=False):
        """Screen services, then Home widgets. ``safe``: skip both (Safe start),
        so a broken app can't take PiHome down again; MQTT and the HTTP server,
        which updates arrive through, are already running."""
        if getattr(self, "_background_started", False):
            return
        if not PIHOME_SCREEN_MANAGER.screens_loaded:
            self._pending_background = safe      # on_screens_loaded runs it
            return
        self._background_started = True
        GUARD.safe = safe
        if safe:
            STARTUP.skipped("services", "Off, Safe start")
            STARTUP.skipped("widgets", "Off, Safe start")
            PIHOME_LOGGER.warn("Safe start: screen services and Home widgets are off until the next restart")
            return

        # Discover and start any per-screen background services declared in
        # screen manifests (screens/<Name>/services/). Always-on at boot,
        # independent of whether the user navigates to the owning screen.
        from util.screen_services import load_screen_services
        GUARD.note_step("starting background services")
        STARTUP.running("services", "Starting")
        result = load_screen_services() or {"started": [], "failed": []}
        started, failed = len(result["started"]), result["failed"]
        if failed:
            names = [f[0] for f in failed]
            STARTUP.failed("services", "%d running, %s didn't start" % (started, names[0] if len(names) == 1 else "%d" % len(names)),
                           "; ".join("%s: %s" % f for f in failed))
        else:
            STARTUP.done("services", "%d running" % started)
        # The widgets next frame, so the card shows each step.
        Clock.schedule_once(lambda dt: self._load_widgets(), 0.01)

    def _load_widgets(self):
        # Register the Home-screen widgets screens declare in their manifests
        # ("widgets"). After services, so providers share their started singletons.
        from util.homewidgets import load_home_widgets
        GUARD.note_step("loading Home widgets")
        STARTUP.running("widgets", "Loading")
        STARTUP.done("widgets", "%d ready" % len(load_home_widgets()))
        GUARD.note_step("running")

    def _check_network(self):
        """The Network row: this Pi's address, or no network (retried by the card)."""
        def check():
            from util.helpers import local_ip
            try:
                STARTUP.done("network", local_ip())
            except Exception as e:
                STARTUP.failed("network", "No network", str(e), retry=check)
        STARTUP.running("network", "Checking")
        threading.Thread(target=check, daemon=True, name="startup-network").start()

    def _init_mqtt(self):
        h = CONFIG.get('mqtt', 'host', "")
        u = CONFIG.get('mqtt', 'user_id', "")
        p = CONFIG.get('mqtt', 'password', "")
        f = CONFIG.get('mqtt', 'feed', "pihome")
        port = CONFIG.get_int('mqtt', 'port', 8883)
        if u != "" and h != "" and p != "":
            self.mqtt = MQTT(host=h, port=port, feed = f, user=u, password=p)
 

    def on_stop(self):
        PIHOME_LOGGER.info("=================================== PIHOME SHUTDOWN ===================================")
        GUARD.clean_exit()
        try:
            from util.updates import UPDATES
            UPDATES.shutdown()
        except Exception:
            pass
        # Set shutdown flags and let daemon threads die automatically
        try:
            TIMER_DRAWER.shutdown()
        except:
            pass
        try:
            TASK_MANAGER.is_running = False
        except:
            pass
        try:
            HOME_ASSISTANT.is_shutting_down = True
        except:
            pass
        try:
            if hasattr(self, 'mqtt') and self.mqtt:
                self.mqtt.client.loop_stop()
        except:
            pass
        try:
            SERVER.shutting_down = True
            if SERVER.httpd:
                SERVER.httpd.shutdown()
        except:
            pass
        try:
            from util.screen_services import shutdown_screen_services
            shutdown_screen_services()
        except:
            pass
    #     self.profile.disable()
    #     self.profile.dump_stats('pihome.profile')
    #     self.profile.print_stats()

# Start PiHome. An exception that ends it is kept with the crash marker, so the
# next start can say what went wrong.
app = PiHome()
try:
    app.run()
except KeyboardInterrupt:
    GUARD.clean_exit()
    raise
except Exception:
    import traceback
    GUARD.record_error(traceback.format_exc())
    raise
# PiHome().run()

