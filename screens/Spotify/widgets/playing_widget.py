"""Home widget: what Spotify is playing, as a chip with a progress bar.

Declared in ``screens/Spotify/manifest.json`` as ``spotify.playing``. Holding
the chip opens a peek with what's next and previous, play/pause and next
buttons (``actions`` -> ``on_action``). Reads the Spotify service's cached
state; asks it to check Spotify only while the chip is showing, and rarely
then (Personal-tier apps share one request budget).
"""

from util.homewidgets import HomeWidgetProvider, STATUS_NEEDS_SETUP, STATUS_OK

HOME_FAST, HOME_SLOW = 10, 60     # seconds between checks: playing, not
TICK_S = 5                        # progress redraw while playing


def _service():
    from screens.Spotify.services.spotify_service import SPOTIFY
    return SPOTIFY


class PlayingWidget(HomeWidgetProvider):
    kind = "chip"

    def __init__(self):
        self._tick = None
        self._listening = False

    def status(self):
        # Needs setup (Settings) only without an app; connecting happens on the
        # Spotify screen, which a tap opens.
        return STATUS_OK if _service().configured() else STATUS_NEEDS_SETUP

    def snapshot(self):
        from screens.Spotify import spview as sv
        svc = _service()
        if not svc.connected():
            if self.kind == "panel":
                return {"key": "SPOTIFY", "title": "Not connected", "hide": True}
            return {"key": "SPOTIFY", "percent": 0, "caption": "Tap to connect"}
        state, queue, ms = svc.state, svc.queue, svc.progress_ms()
        if self.kind == "panel":
            item = (state or {}).get("item")
            art = svc.art_path(item["art_url"]) if item else ""
            return sv.panel_payload(state, queue, ms, art, svc.idle_seconds())
        return sv.chip_payload(state, queue, ms)

    def sample(self):
        from screens.Spotify import spview as sv
        return dict(sv.SAMPLE_PANEL if self.kind == "panel" else sv.SAMPLE_CHIP)

    def on_visible(self):
        from kivy.clock import Clock
        svc = _service()
        svc.want("home." + self.kind, HOME_FAST, HOME_SLOW)
        if not self._listening:
            svc.add_listener(self.publish)
            self._listening = True
        if self._tick is None:
            self._tick = Clock.schedule_interval(self._on_tick, TICK_S)
        self.publish()

    def on_hidden(self):
        svc = _service()
        svc.release("home." + self.kind)
        if self._listening:
            svc.remove_listener(self.publish)
            self._listening = False
        if self._tick is not None:
            self._tick.cancel()
            self._tick = None

    def _on_tick(self, _dt):
        state = _service().state
        if state and state.get("playing"):
            self.publish()

    def on_action(self, action_id):
        svc = _service()
        fn = {"toggle": svc.toggle, "next": svc.next, "previous": svc.previous}.get(action_id)
        if fn is None:
            return False
        fn()
        return True
