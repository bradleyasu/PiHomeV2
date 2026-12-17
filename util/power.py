"""Restart, update, reboot and shut down: one screen for all of them.

Anything that restarts PiHome or the Pi asks here (``request``), and the
restart screen (``screens/ShutdownScreen/``) shows it in the startup card's
language: why, the steps, and for a few seconds a way out.

- ``update``: get the update, then the updater restarts PiHome on it
- ``restart``: restart PiHome (new apps to load, Dev Tools)
- ``reboot``: restart the whole Pi
- ``shutdown``: turn the Pi off

``ask=True`` (anything that didn't come from a tap on this screen: a remote
event, the nightly update) gives ``COUNTDOWN_S`` with Not now / Cancel first.

The text is pure (``plan``); tests in ``util/test_power.py``.
"""

ACTIONS = ("update", "restart", "reboot", "shutdown")
COUNTDOWN_S = 5

REASONS = {
    "apps": "New apps need a restart to finish installing.",
    "night": "Installing the update while nobody's using it.",
    "remote": "Asked for from another device.",
}

_pending = None


def plan(action, reason=""):
    """What the screen says for an action: kicker, title (with %d for the
    countdown), title_now, sub, rows [(key, label, value)], go, stop, danger."""
    why = REASONS.get(reason, reason or "")
    if action == "update":
        return {"kicker": "UPDATE", "title": "Updating in %d s", "title_now": "Getting the update",
                "sub": why or "Gets the newest version, then restarts PiHome.",
                "rows": [("get", "Get the update", "Next"), ("restart", "Restart PiHome", "Next"),
                         ("back", "Back on Home", "About 40 s")],
                "go": "Update now", "stop": "Not now", "danger": False, "brand": "Updating",
                "caption": "Leave it plugged in"}
    if action == "reboot":
        return {"kicker": "REBOOT", "title": "Rebooting in %d s", "title_now": "Rebooting the Pi",
                "sub": why or "The whole Pi restarts, not only PiHome.",
                "rows": [("stop", "Stop PiHome", "Next"), ("reboot", "Restart the Pi", "Next"),
                         ("back", "Back on Home", "About 1 min")],
                "go": "Reboot now", "stop": "Cancel", "danger": False, "brand": "Rebooting",
                "caption": "Leave it plugged in"}
    if action == "shutdown":
        return {"kicker": "SHUT DOWN", "title": "Shutting down in %d s", "title_now": "Shutting down",
                "sub": why or "PiHome stays off until you unplug it and plug it back in. "
                              "Timers and automations stop.",
                "rows": [("stop", "Stop PiHome", "Next"), ("off", "Turn off", "Next")],
                "go": "Shut down now", "stop": "Cancel", "danger": True, "brand": "Shutting down",
                "caption": "Turning off"}
    return {"kicker": "RESTART", "title": "Restarting in %d s", "title_now": "Restarting PiHome",
            "sub": why or "PiHome restarts. The Pi stays on.",
            "rows": [("restart", "Restart PiHome", "Next"), ("back", "Back on Home", "About 40 s")],
            "go": "Restart now", "stop": "Not now", "danger": False, "brand": "Restarting",
            "caption": "Leave it plugged in"}


def take():
    """The pending request, once: {"action", "reason", "ask"}. An entry with
    none (``{"type": "app", "app": "_shutdown"}``, which is how the push hook
    deploys) means what it always did: update, then restart."""
    global _pending
    req, _pending = _pending, None
    return req or {"action": "update", "reason": "", "ask": False}


def request(action, reason="", ask=True):
    """Open the restart screen for ``action``. Main thread."""
    global _pending
    if action not in ACTIONS:
        raise ValueError("Unknown action: %s" % action)
    _pending = {"action": action, "reason": reason or "", "ask": bool(ask)}
    from interface.pihomescreenmanager import PIHOME_SCREEN_MANAGER
    sm = PIHOME_SCREEN_MANAGER
    cur = sm.current_screen
    if cur is not None and cur.name == "_shutdown" and getattr(cur, "busy", False):
        return False                  # already restarting: let it finish
    if "_shutdown" not in sm.loaded_screens:
        _fallback(action)
        return True
    if cur is not None and cur.name == "_shutdown":
        cur.begin(take())
    else:
        sm.goto("_shutdown")
    return True


def request_async(action, reason="", ask=True):
    """``request`` from any thread."""
    from kivy.clock import Clock
    Clock.schedule_once(lambda dt: request(action, reason, ask), 0)


def _fallback(action):
    """No screen to show (it didn't load): do it straight away."""
    from util.phlog import PIHOME_LOGGER
    PIHOME_LOGGER.warning("Power: no restart screen, doing %s directly" % action)
    run(action)


def run(action):
    """The command itself. Returns True if it was sent."""
    import os
    import subprocess
    import sys
    on_pi = sys.platform.startswith("linux") and os.path.isdir("/run/systemd/system")
    if not on_pi:
        if action in ("restart", "update"):
            from util.helpers import get_app
            get_app().quit()
            return True
        return False
    cmd = {"reboot": ["reboot"], "shutdown": ["shutdown", "-h", "now"]}.get(action, ["systemctl", "restart", "pihome"])
    if os.geteuid() != 0:
        cmd = ["sudo"] + cmd
    subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return True
