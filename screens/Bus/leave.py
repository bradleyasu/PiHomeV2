"""What you asked PRT's Home widgets to do about the next bus: a reminder to
leave, and buses you passed on ("Later bus").

``LEAVE`` is shared by every PRT widget and the ``prt_remind`` event. A reminder
watches one trip (route, direction, stop, the bus's id and time) on its own
thread, so it fires even when no PRT widget is on screen: it reads the shared
prediction cache, refreshes it at most once a minute while armed, and when it's
time to walk out shows a toast with a chime. Kivy is only touched through
``toast()`` and ``Clock``.
"""

import threading
import time

from util.phlog import PIHOME_LOGGER

CHECK_EVERY = 20             # seconds between checks while armed
REFRESH_ARMED = 60           # prediction refresh while armed
MATCH_WINDOW = 15 * 60       # the same trip, if its bus id changed, is the closest time within this
SOUND = "bus.leave"          # screens/Bus/audio/leave.wav


def find_trip(deps, armed):
    """The armed trip among a row's ``deps``: the same bus, else the nearest time.
    Pure, unit-tested."""
    for d in deps:
        if armed.get("vid") and d.get("vid") == armed["vid"]:
            return d
    near = [d for d in deps if abs(d["t"] - armed["t"]) <= MATCH_WINDOW]
    return min(near, key=lambda d: abs(d["t"] - armed["t"])) if near else None


class Leave:
    def __init__(self):
        self._lock = threading.Lock()
        self._skips = {}            # (route, time) -> True
        self.armed = None           # {"rt", "dir", "stop_id", "t", "vid", "name", "headsign", "stop", "walk"}
        self.fired = None           # the last reminder that went off ("Next bus" follows it)
        self._wake = threading.Event()
        self._thread = None
        self._listeners = []

    # ── Listeners (the widgets redraw their bell) ──

    def add_listener(self, cb):
        if cb not in self._listeners:
            self._listeners.append(cb)

    def remove_listener(self, cb):
        if cb in self._listeners:
            self._listeners.remove(cb)

    def _notify(self):
        for cb in list(self._listeners):
            try:
                cb()
            except Exception as e:
                PIHOME_LOGGER.warn(f"PRT leave: listener failed: {e}")

    # ── Later bus ──

    def skips(self):
        """(route, time) pairs passed on, forgetting the ones long gone."""
        cutoff = time.time() - 120
        with self._lock:
            for k in [k for k in self._skips if k[1] < cutoff]:
                del self._skips[k]
            return set(self._skips)

    def skip(self, row):
        """Pass on the bus *row* would catch: the widgets move to the next one."""
        if not row or not row.get("catch"):
            return False
        with self._lock:
            self._skips[(row["rt"], int(row["catch"]["t"]))] = True
        if self.is_armed_for(row):
            self.cancel()
        self._notify()
        return True

    def clear_skips(self):
        with self._lock:
            self._skips.clear()
        self._notify()

    # ── Reminder ──

    def is_armed_for(self, row):
        a = self.armed
        return bool(a and row and row.get("catch") and a["rt"] == row["rt"]
                    and a["dir"].upper() == row["dir"].upper() and abs(a["t"] - row["catch"]["t"]) < 90)

    def arm(self, row):
        """Remind me to leave for the bus *row* would catch."""
        if not row or not row.get("catch"):
            return False
        dep = row["catch"]
        self.armed = {"rt": row["rt"], "dir": row["dir"], "stop_id": row["stop_id"], "t": dep["t"],
                      "vid": dep.get("vid", ""), "name": row["name"], "headsign": row["headsign"],
                      "stop": row["stop"], "walk": row["walk"] or 0}
        PIHOME_LOGGER.info("PRT: reminder set for the %s at %s" % (row["name"], time.strftime("%H:%M", time.localtime(dep["t"]))))
        if self._thread is None or not self._thread.is_alive():
            self._thread = threading.Thread(target=self._run, daemon=True, name="prt-reminder")
            self._thread.start()
        self._wake.set()
        self._notify()
        return True

    def cancel(self):
        if self.armed:
            self.armed = None
            self._wake.set()
            self._notify()

    def _run(self):
        while self.armed:
            try:
                self._check()
            except Exception as e:
                PIHOME_LOGGER.warn(f"PRT reminder: {e}")
            self._wake.wait(CHECK_EVERY)
            self._wake.clear()

    def _check(self):
        from screens.Bus.widgets.departures_widget import context, refresh_predictions
        armed = self.armed
        if not armed:
            return
        ctx = context(all_directions=True)
        if time.time() - (ctx["ts"] or 0) > REFRESH_ARMED:
            refresh_predictions()
            ctx = context(all_directions=True)
        rows = [r for r in ctx["rows_fn"]() if r["rt"] == armed["rt"] and r["dir"].upper() == armed["dir"].upper()]
        deps = [d for r in rows if r["stop_id"] == armed["stop_id"] for d in r["deps"]] or \
               [d for r in rows for d in r["deps"]]
        trip = find_trip(deps, armed)
        now = time.time()
        if trip is None:
            if now > armed["t"] + 120:          # gone: nothing to remind about
                PIHOME_LOGGER.info("PRT: reminder for the %s ended, the bus left" % armed["name"])
                self.armed = None
                self._notify()
            return
        armed["t"], armed["vid"] = trip["t"], trip.get("vid", armed["vid"])
        if trip.get("tag"):
            armed["name"] = trip["tag"]
        leave = int((trip["t"] - now) // 60) - armed["walk"]
        if leave <= 0:
            self._fire(armed, trip)

    def _fire(self, armed, trip):
        from util.helpers import toast
        self.fired, self.armed = dict(armed), None
        when = time.strftime("%-I:%M", time.localtime(trip["t"]))
        walk = "%d min walk, " % armed["walk"] if armed["walk"] else ""
        toast("Leave now for the %s" % armed["name"], "info", 90, title="PRT - %sbus at %s" % (walk, when),
              icon="directions_bus", action="Next bus", event={"type": "prt_remind", "action": "next"})
        try:
            from kivy.clock import Clock
            from services.audio.sfx import SFX
            Clock.schedule_once(lambda _dt: SFX.play(SOUND), 0)
        except Exception as e:
            PIHOME_LOGGER.warn(f"PRT reminder: chime failed: {e}")
        self._notify()


LEAVE = Leave()
