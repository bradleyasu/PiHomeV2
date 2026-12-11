"""Home widget: the timer that finishes soonest, as a context-strip chip.

Declared in ``screens/Timers/manifest.json`` (``"widgets"``). Reads the running
timers from ``TIMER_DRAWER`` and ticks once a second, but only while the chip is
on a visible Home screen.
"""

from util.homewidgets import HomeWidgetProvider, STATUS_OK


def _clock(seconds):
    s = max(0, int(seconds + 0.999))   # round up: never show 0:00 while running
    h, rem = divmod(s, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def timer_chip(timers):
    """Map ``[(label, remaining_s, duration_s), ...]`` to a ``progress`` payload.

    Pure, unit-tested. The bar shows elapsed time, so it fills as the timer runs.
    """
    running = [t for t in timers if t[1] > 0]
    if not running:
        return {"key": "TIMERS", "percent": 0, "caption": "No timers running", "tone": "default"}
    label, remaining, duration = min(running, key=lambda t: t[1])
    pct = 0 if duration <= 0 else int(round(100 * (1 - remaining / duration)))
    caption = f"{_clock(remaining)} - {label}" if label else _clock(remaining)
    more = len(running) - 1
    key = f"TIMER +{more}" if more else "TIMER"
    return {"key": key, "percent": max(0, min(100, pct)), "caption": caption,
            "tone": "warn" if remaining <= 60 else "accent"}


class TimerWidget(HomeWidgetProvider):
    def __init__(self):
        self._tick = None

    @staticmethod
    def _timers():
        from composites.TimerDrawer.timerdrawer import TIMER_DRAWER
        out = []
        for tw in list(TIMER_DRAWER.timer_widgets):
            t = tw.timer
            if t is None or not t.is_running:
                continue
            out.append((t.label or "", t.duration - t.get_elapsed_time(), t.duration))
        return out

    def status(self):
        return STATUS_OK

    def snapshot(self):
        return timer_chip(self._timers())

    def sample(self):
        return {"key": "TIMER", "percent": 40, "caption": "4:32 - Pasta"}

    def on_visible(self):
        if self._tick is None:
            from kivy.clock import Clock
            # publish() diffs the payload, so idle seconds cost no redraw
            self._tick = Clock.schedule_interval(lambda dt: self.publish(), 1)
        self.publish()

    def on_hidden(self):
        if self._tick is not None:
            self._tick.cancel()
            self._tick = None
