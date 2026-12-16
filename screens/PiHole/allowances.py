"""Domains allowed "for an hour" from the Pi-hole screen, taken back on time.

Pi-hole has no allow-list expiry, so PiHome keeps {domain: until} in
cache/pihole_allowed.json and removes each one when its hour is up. The screen
module imports this at boot, so a restart still takes them back: anything
already due is removed at once.
"""

import json
import os
import threading
import time

from util.configuration import CONFIG
from util.phlog import PIHOME_LOGGER

PATH = "cache/pihole_allowed.json"


class Allowances:
    def __init__(self, path=PATH):
        self.path = path
        self._lock = threading.Lock()
        self._timer = None
        self._items = self._load()
        self._arm()

    def _load(self):
        try:
            with open(self.path) as f:
                data = json.load(f)
            return {str(k): float(v) for k, v in data.items()}
        except Exception:
            return {}

    def _save(self):
        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            with open(self.path, "w") as f:
                json.dump(self._items, f)
        except Exception as e:
            PIHOME_LOGGER.warn("Pi-hole: allow list not saved: %s" % e)

    def domains(self):
        with self._lock:
            return set(self._items)

    def add(self, domain, until):
        with self._lock:
            self._items[domain] = float(until)
            self._save()
        self._arm()

    def forget(self, domain):
        with self._lock:
            self._items.pop(domain, None)
            self._save()

    def _arm(self):
        with self._lock:
            if self._timer is not None:
                self._timer.cancel()
                self._timer = None
            if not self._items:
                return
            wait = max(1.0, min(self._items.values()) - time.time())
            self._timer = threading.Timer(wait, self._expire)
            self._timer.daemon = True
            self._timer.start()

    def _expire(self):
        from screens.PiHole import phview as v
        from screens.PiHole.phclient import PiHoleClient
        with self._lock:
            due = v.due(self._items, time.time())
        if due:
            host = CONFIG.get("pihole", "host", "").strip()
            client = PiHoleClient(host, CONFIG.get("pihole", "api_key", "").strip())
            for domain, _ in due:
                try:
                    client.unallow(domain)
                    PIHOME_LOGGER.info("Pi-hole: blocking %s again" % domain)
                    self.forget(domain)
                except Exception as e:
                    PIHOME_LOGGER.warn("Pi-hole: could not block %s again yet: %s" % (domain, e))
                    with self._lock:
                        self._items[domain] = time.time() + 300   # try again in 5 min
                        self._save()
            client.logout()
        self._arm()


ALLOWANCES = Allowances()
