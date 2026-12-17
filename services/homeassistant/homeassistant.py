from threading import Thread
import json
import os
import uuid
import requests
import websockets
import asyncio
from events.pihomeevent import PihomeEventFactory
from util.configuration import CONFIG
from util.phlog import PIHOME_LOGGER
from kivy.clock import Clock

# Home Assistant reports one of these whenever a device is briefly unreachable,
# an integration reloads, or HA itself restarts.  They are not real states: a
# water heater that flaps eco -> unavailable -> eco never actually left eco, and
# counting that round trip as two transitions is what re-fires a rule long after
# the device last changed.  Treated as "no known state" throughout.
TRANSIENT_STATES = ("unavailable", "unknown", "none", "")


class HaReactListener:
    """A Home Assistant automation, in the shape the HA screen's Listeners view
    reads (``id``, ``entity_id``, ``state``, ``action``). The rules themselves
    live in services/homeassistant/harules.py (a RuleStore)."""

    def __init__(self, entity_id, action, state=None, id=None, rule=None):
        self.id        = id or str(uuid.uuid4())
        self.entity_id = entity_id
        self.state     = state
        self.action    = action
        self.rule      = rule or {}

    @staticmethod
    def from_rule(rule):
        from services.homeassistant import harules
        cond = harules.condition(rule)
        if cond == "becomes":
            state = rule.get("state")
        elif cond in ("above", "below"):
            state = "%s %s" % ("above" if cond == "above" else "below", harules._fmt(rule.get("limit")))
        else:
            state = None
        return HaReactListener(rule.get("entity_id"), rule.get("event"), state, rule.get("id"), rule)


class HomeAssistant:
    """"
    This class serves as a wrapper for the Home Assistant API.
    """
    PIHOME_CONNECTED_SENSOR = "sensor.pihome_connected"
    ha_is_available = False
    methods = {
        "get": requests.get,
        "post": requests.post,
    }

    current_states = {}
    websocket = None
    event_thread = None
    event_loop = None
    is_shutting_down = False

    def __init__(self, **kwargs):
        super(HomeAssistant, self).__init__(**kwargs)
        self.listeners = []  # instance list — avoids class-level sharing
        # entity_id -> last non-transient state string.  This, not the raw
        # old_state off the wire, is the baseline automations edge against,
        # so an unavailable blip cannot manufacture a fake transition.
        self._last_known_states = {}
        # Automations (once "react listeners") live in a RuleStore; importing
        # it moves an old ha_listeners.pihome into it once.
        from services.homeassistant import harules  # noqa: F401

    @property
    def ha_react_listeners(self):
        """The automations, as listener objects (the HA screen's Listeners view)."""
        from services.homeassistant.harules import HA_RULES
        return [HaReactListener.from_rule(r) for r in HA_RULES.list()["body"]["rules"]]

    def __del__(self):
        self.shutdown()

    def shutdown(self):
        """Immediately shutdown Home Assistant connection"""
        if self.is_shutting_down:
            return
        
        PIHOME_LOGGER.info("Home Assistant: Shutting down...")
        self.is_shutting_down = True
        
        try:
            self.set_state(self.PIHOME_CONNECTED_SENSOR, "off")
        except:
            pass
        
        # Stop the event loop immediately
        if self.event_loop and self.event_loop.is_running():
            self.event_loop.call_soon_threadsafe(self.event_loop.stop)

    async def disconnect(self):
        if self.websocket:
            await self.websocket.close()

    def connect(self):
        try:
            self.configure_connection()
            if not self.HA_TOKEN:
                _startup("skipped", "Not set up")
            else:
                _startup("running", "Connecting")

            # this thread will monitor for event changes in home assistant
            self.event_thread = Thread(target=self._start_loop, daemon=True)
            self.event_thread.start()
            # Initial sensor write + full state fetch are blocking HTTP calls —
            # keep them off the caller's thread (connect() runs during app
            # startup on the Kivy main thread).
            Thread(target=self._initial_sync, daemon=True).start()
        except Exception as e:
            PIHOME_LOGGER.error(f"Error connecting to Home Assistant: {e}")
            self.ha_is_available = False
            return False

    def _initial_sync(self):
        try:
            self.set_state(self.PIHOME_CONNECTED_SENSOR, "off")
            states = self.get_all_states()
            if states is not None:
                self.current_states = states
                self._seed_known_states(states)
        except Exception as e:
            PIHOME_LOGGER.error(f"Home Assistant initial sync failed: {e}")

    def _start_loop(self):
        self.event_loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self.event_loop)
        self.event_loop.create_task(self._connect_to_websocket())
        try:
            self.event_loop.run_forever()
        finally:
            self.event_loop.close()

    async def _connect_to_websocket(self):
        backoff = 1  # seconds
        max_backoff = 60

        while not self.is_shutting_down:
            try:
                socket_url = f"{self.HA_URL}/websocket".replace("http://", "ws://")
                self.websocket = await websockets.connect(socket_url)
                auth = {
                    "type": "auth",
                    "access_token": self.HA_TOKEN
                }
                response = await self.websocket.recv()
                await self.websocket.send(json.dumps(auth))
                response = await self.websocket.recv()
                PIHOME_LOGGER.info("Home Assistant Connection Response: {}".format(response))
                if "auth_ok" not in response:
                    PIHOME_LOGGER.error("Home Assistant authentication failed.")
                    _startup("failed", "Token refused", "Home Assistant refused the access token. Check it in Settings.")
                    break
                try:
                    version = json.loads(response).get("ha_version") or ""
                except Exception:
                    version = ""
                _startup("done", ("Connected, " + version) if version else "Connected")

                message = {
                    "id": 1,
                    "type": "subscribe_events",
                    "event_type": "state_changed"
                }
                await self._send_message(message)
                PIHOME_LOGGER.info("Subscribed to Home Assistant events.")
                self.set_state(self.PIHOME_CONNECTED_SENSOR, "on")
                states = self.get_all_states()
                if states is not None:
                    self.current_states = states
                    self._seed_known_states(states)
                backoff = 1  # reset backoff on successful connection

                while not self.is_shutting_down:
                    message = await self.websocket.recv()
                    data = json.loads(message)
                    self._handle_message(data)

            except Exception as e:
                if self.is_shutting_down:
                    break
                PIHOME_LOGGER.error(f"WebSocket error: {e}")
                _startup("failed", "Didn't answer", f"{type(e).__name__}: {e}", retry=self.retry_now)
                try:
                    self.set_state(self.PIHOME_CONNECTED_SENSOR, "off")
                except Exception:
                    pass

            # Close stale websocket before reconnecting
            if self.websocket:
                try:
                    await self.websocket.close()
                except Exception:
                    pass
                self.websocket = None

            if self.is_shutting_down:
                break

            PIHOME_LOGGER.info(f"Home Assistant: reconnecting in {backoff}s...")
            self._wake = asyncio.Event()
            try:
                await asyncio.wait_for(self._wake.wait(), timeout=backoff)
                backoff = 1            # asked to try now (the startup card's Try again)
            except asyncio.TimeoutError:
                backoff = min(backoff * 2, max_backoff)

    def retry_now(self):
        """Cut the wait before the next reconnect short. Safe from any thread."""
        wake, loop = getattr(self, "_wake", None), self.event_loop
        if wake is not None and loop is not None and loop.is_running():
            loop.call_soon_threadsafe(wake.set)

    async def _send_message(self, message):
        await self.websocket.send(json.dumps(message))


    def add_listener(self, listener):
        self.listeners.append(listener)

    def remove_listener(self, listener):
        try:
            self.listeners.remove(listener)
        except ValueError:
            pass

    # ── Automations (services/homeassistant/harules.py) ────────────────────

    def add_react_listener(self, listener: HaReactListener):
        """Save an automation from a listener object. Returns its id."""
        from services.homeassistant.harules import HA_RULES, validate
        rule = {"id": listener.id, "entity_id": listener.entity_id, "event": listener.action}
        if listener.state not in (None, ""):
            rule.update(condition="becomes", state=listener.state)
        resp = HA_RULES.upsert(rule, validate=validate)
        return resp["body"].get("id")

    def remove_react_listener(self, listener_id: str) -> bool:
        from services.homeassistant.harules import HA_RULES
        return HA_RULES.remove(listener_id)["code"] == 200

    # ── Edge detection ─────────────────────────────────────────────────────

    def _seed_known_states(self, states):
        """Prime the edge-detection baseline from a full state fetch.

        Without this, a PiHome restart forgets every entity's state, so the
        first ``state_changed`` for an entity that has been sitting in the same
        state for days looks like a fresh transition and re-fires its rules.
        Uses setdefault so a live event that already arrived always wins.
        """
        if not states:
            return
        for entity_id, st in states.items():
            value = st.get("state") if isinstance(st, dict) else None
            if value is not None and value not in TRANSIENT_STATES:
                self._last_known_states.setdefault(entity_id, value)

    def _baseline_state(self, entity_id, old_state_str):
        """The state a react listener should compare against.

        Prefers the last non-transient state we recorded, so an
        ``eco -> unavailable -> eco`` round trip edges against "eco" (no
        change) rather than against "unavailable" (a spurious change).  Falls
        back to the event's own old_state for an entity we have never seen.
        """
        return self._last_known_states.get(entity_id, old_state_str)

    # ── Connection ─────────────────────────────────────────────────────────

    def _handle_message(self, data):
        # find and update state in current states
        if "event" in data and "event_type" in data["event"] and data["event"]["event_type"] == "state_changed":
            entity_id = data["event"]["data"]["entity_id"]
            state = data["event"]["data"]["new_state"]
            old = data["event"]["data"].get("old_state")

            # new_state is None when the entity was removed — there is no state
            # to publish, so drop it from the cache and stop here rather than
            # letting every downstream consumer trip over the None.
            if not isinstance(state, dict):
                self.current_states.pop(entity_id, None)
                return

            old_state_str = old.get("state") if isinstance(old, dict) else None
            new_state_str = state.get("state")

            # Snapshot the baseline BEFORE recording this state, then record it
            # (transient states are deliberately not recorded, so they never
            # become a baseline).
            baseline = self._baseline_state(entity_id, old_state_str)
            if new_state_str not in TRANSIENT_STATES:
                self._last_known_states[entity_id] = new_state_str

            self.current_states[entity_id] = state
            try:
                PihomeEventFactory.create_event("state_changed", id=entity_id, state=state["state"], data=state).execute()
            except Exception as e:
                PIHOME_LOGGER.error(f"Error processing state change event: {e}")
            
            # Notify All Listeners
            for listener in self.listeners:
                listener.on_state_change(entity_id, state["state"], state)

            # Run any automations this change matches
            try:
                from services.homeassistant.harules import fire_for
                fire_for(entity_id, new_state_str, baseline)
            except Exception as e:
                PIHOME_LOGGER.error(f"HA automations: failed for {entity_id}: {e}")

    def configure_connection(self):
        """
        This function loads the configuration information from the settings file.  If 
        no settings are configured, Home Hassistant will not be available.
        """
        self.HA_URL = CONFIG.get("homeassistant", "host", "http://homeassistant:8123")
        self.HA_TOKEN = CONFIG.get("homeassistant", "token", "")

        # remove trailing slash from url
        if self.HA_URL.endswith("/"):
            self.HA_URL = self.HA_URL[:-1]
        # add /api to the url
        if not self.HA_URL.endswith("/api"):
            self.HA_URL = f"{self.HA_URL}/api"

        self.headers = {
            "Authorization": f"Bearer {self.HA_TOKEN}",
            "content-type": "application/json",
        }

        if self.HA_URL and self.HA_TOKEN:
            self.ha_is_available = True
            PIHOME_LOGGER.info("Home Assistant connection configured.")
        else:
            self.ha_is_available = False
            PIHOME_LOGGER.info("Home Assistant not configured.  Please configure Home Assistant in the settings for this service if you wish to use it.")
            PIHOME_LOGGER.error("{}, {}".format(self.HA_URL, self.HA_TOKEN))
        return self.ha_is_available

    # Never hang a thread on an unresponsive HA host — LAN calls that take
    # longer than this are effectively down.
    REQUEST_TIMEOUT = 8

    def make_request(self, endpoint, method = "get", data=None):
        """
        Make a request to the Home Assistant API. Returns None on a
        network-level failure (timeout, connection refused, DNS).
        """
        method = self.methods[method.lower()]
        # Construct the URL for the request
        url = f"{self.HA_URL}/{endpoint}"
        # Make the request
        try:
            response = method(url, headers=self.headers, json=data,
                              timeout=self.REQUEST_TIMEOUT)
        except requests.RequestException as e:
            PIHOME_LOGGER.error(f"Home Assistant request failed ({endpoint}): {e}")
            return None
        # If the request was successful, return the response
        if response.status_code < 300:
            return response
        # Otherwise, raise an exception
        else:
            PIHOME_LOGGER.error(f"Error making request to Home Assistant: {response.text}")
            return response


    def set_state(self, entity_id, state):
        """
        Set the state of an entity in Home Assistant.
        """
        if not self.ha_is_available:
            return None
        data = {
            "state": state
        }
        response = self.make_request(f"states/{entity_id}", method="post", data=data)
        return response

        
    def update_service(self, domain, state, entity_id, data):
        service = f"{domain}/{state}"
        data["entity_id"] = entity_id
        PIHOME_LOGGER.info(f"Home Assistant service call: {service} ({entity_id})")
        response = self.make_request(f"services/{service}", method="post", data=data)
        return response

    def get_state(self, entity_id):
        """
        Get the state of an entity in Home Assistant.
        """
        if not self.ha_is_available:
            return None
        response = self.make_request(f"states/{entity_id}")
        if response is None:
            return {}
        return response.json()

    def get_all_states(self):
        """
        Get all states from Home Assistant. Returns None when the fetch
        failed (unreachable / error), {} only when HA is not configured.
        """
        if not self.ha_is_available:
            return {}
        response = self.make_request("states")
        if response is None or response.status_code >= 300:
            return None
        try:
            arr = response.json()
        except ValueError as e:
            PIHOME_LOGGER.error(f"Home Assistant states response not JSON: {e}")
            return None
        states = {}
        for state in arr:
            states[state["entity_id"]] = state
        return states

    def get_all_lights(self):
        """
        Get the state of all the lights in Home Assistant.
        """
        lights = {}
        for entity_id, state in self.current_states.items():
            if "light" in entity_id:
                lights[entity_id] = state


class HomeAssistantListener:
    def __init__(self, callback):
        self.callback = callback

    def set_callback(self, callback):
        self.callback = callback

    def on_state_change(self, id, state, data):
        self.callback(id, state, data)


HOME_ASSISTANT = HomeAssistant()


def _startup(state, value, detail="", retry=None):
    """Report the connection to the startup card (util/startup.py). Once it has
    connected, later drops aren't startup news."""
    try:
        from util.startup import STARTUP, DONE
        if state == "failed" and STARTUP.state("homeassistant") == DONE and value == "Didn't answer":
            return
        if state == "failed":
            STARTUP.failed("homeassistant", value, detail, retry=retry)
        else:
            getattr(STARTUP, state)("homeassistant", value)
    except Exception:
        pass
