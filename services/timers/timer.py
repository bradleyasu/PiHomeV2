import time
import threading

from events.pihomeevent import PihomeEventFactory
from util.phlog import PIHOME_LOGGER
from services.timers import timerrules


class Timer:
    """A countdown that can be paused, resumed and lengthened.

    Time is kept as a wall-clock ``deadline`` while running and as a frozen
    ``paused_left`` while paused, so pausing costs nothing and a restored timer
    picks up where it was. Listeners fire once, when the timer finishes *or* is
    cancelled; check ``cancelled`` to tell the two apart. ``on_complete`` (a
    PihomeEvent dict) runs only when it really finishes; ``event_ok`` then
    says whether it worked. ``alert`` asks for the Done screen as well: without
    it a timer with an event just runs the event. ``id`` (optional) names the
    timer, so starting one with the same id again updates it (``restart``)
    instead of adding a second.
    """

    def __init__(self, duration=0, label=None, on_complete=None, remaining=None, paused=False, alert=False,
                 id=None):
        if label is None:
            label = "{} second timer".format(duration)
        self.label = label
        self.id = str(id).strip() if id not in (None, "") else None
        self.duration = float(duration)          # the whole length, grows with add_time
        self.on_complete = on_complete
        self.alert = bool(alert)
        self.event_ok = None
        self.listeners = []
        self.timer_thread = None
        self._stop_event = threading.Event()
        self._lock = threading.Lock()
        self.is_running = False
        self.paused = bool(paused)
        self.cancelled = False
        self.finished = False
        left = self.duration if remaining is None else max(0.0, float(remaining))
        self.start_time = time.time() - (self.duration - left)
        self.deadline = time.time() + left
        self.paused_left = left
        self.elapsed_time = self.duration - left
        # Always listening: restart() may give a timer an event it didn't have.
        self.add_listener(lambda _: self.process_on_complete())

    # ── state ──

    def remaining(self):
        with self._lock:
            if self.paused:
                return max(0.0, self.paused_left)
            return max(0.0, self.deadline - time.time())

    def to_dict(self):
        return {
            "label": self.label,
            "duration": self.duration,
            "start_time": self.start_time,
            "on_complete": self.on_complete,
            "remaining": self.remaining(),
            "deadline": self.deadline,
            "paused": self.paused,
            "alert": self.alert,
            "id": self.id,
        }

    @classmethod
    def from_dict(cls, d, now=None):
        """A timer saved by ``to_dict`` (or the older format), or None when it
        would already have finished."""
        now = time.time() if now is None else now
        duration = float(d.get("duration") or 0)
        if d.get("paused"):
            left = float(d.get("remaining") or 0)
        elif d.get("deadline") is not None:
            left = float(d["deadline"]) - now
        else:                                  # older saves: start_time + duration
            left = duration - (now - float(d.get("start_time") or now))
        if left <= 0:
            return None
        return cls(duration, d.get("label"), d.get("on_complete"), remaining=left, paused=bool(d.get("paused")),
                   alert=bool(d.get("alert")), id=d.get("id"))

    # ── control ──

    def pause(self):
        with self._lock:
            if self.paused or not self.is_running:
                return
            self.paused_left = max(0.0, self.deadline - time.time())
            self.paused = True

    def resume(self):
        with self._lock:
            if not self.paused:
                return
            self.deadline = time.time() + self.paused_left
            self.paused = False

    def restart(self, duration, label, on_complete=None, alert=False):
        """Start over with new settings: the same timer, counting down from the
        new ``duration`` (running, even if it was paused)."""
        with self._lock:
            self.duration = float(duration)
            self.label = label
            self.on_complete = on_complete
            self.alert = bool(alert)
            self.event_ok = None
            self.paused = False
            self.paused_left = self.duration
            self.start_time = time.time()
            self.deadline = self.start_time + self.duration
            self.elapsed_time = 0

    def add_time(self, seconds):
        with self._lock:
            self.duration += seconds
            if self.paused:
                self.paused_left += seconds
            else:
                self.deadline += seconds

    def cancel(self):
        if not self.is_running:
            return
        self.cancelled = True
        self.stop(notify=True)

    def start(self):
        if self.is_running:
            return
        self.is_running = True
        self._stop_event.clear()
        self.timer_thread = threading.Thread(target=self.update, daemon=True, name="timer")
        self.timer_thread.start()

    def stop(self, notify=False):
        """Stop the timer, notifying listeners if asked."""
        self.elapsed_time = self.duration - self.remaining()
        self.is_running = False
        self._stop_event.set()
        if notify:
            self.notify_listeners()

    def reset(self):
        self.is_running = False
        self.paused = False
        self.elapsed_time = 0

    def update(self):
        while self.is_running:
            if not self.paused and self.remaining() <= 0:
                self.finished = True
                self.stop(notify=True)
                try:
                    timerrules.on_finished(self.label, self.duration, self.id)
                except Exception as e:
                    PIHOME_LOGGER.error(f"Timer '{self.label}': automations failed: {e}")
                break
            self._stop_event.wait(0.1)

    # ── listeners ──

    def add_listener(self, listener):
        self.listeners.append(listener)

    def remove_listener(self, listener):
        self.listeners.remove(listener)

    def notify_listeners(self):
        for listener in list(self.listeners):
            try:
                listener(self.get_elapsed_time())
            except Exception as e:
                PIHOME_LOGGER.error(f"Timer '{self.label}': listener failed: {e}")

    def get_elapsed_time(self):
        return round(self.duration - self.remaining(), 1)

    # ── on_complete ──

    def process_on_complete(self):
        if self.cancelled or self.on_complete is None:
            return
        event = self.generate_event(self.on_complete)
        if event is None:
            self.event_ok = False
            return
        try:
            # execute_safe: listeners fire from the timer's update thread, but
            # events touch Kivy state, so marshal onto the main thread.
            resp = event.execute_safe()
        except Exception as e:
            PIHOME_LOGGER.error(f"Timer '{self.label}': event failed: {e}")
            self.event_ok = False
            return
        code = resp.get("code") if isinstance(resp, dict) else None
        self.event_ok = not (isinstance(code, int) and code >= 400)

    def generate_event(self, event_json):
        if event_json is None:
            return None
        try:
            return PihomeEventFactory.create_event_from_dict(event_json)
        except Exception as e:
            PIHOME_LOGGER.error(f"Error generating event from json: {e}")
        return None
