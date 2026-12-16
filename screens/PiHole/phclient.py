"""A small blocking client for the Pi-hole v6 API.

Call from background threads only. One session id is kept and reused (v6
allows only a few sessions at once) and renewed on a 401. The session id
travels in the X-FTL-SID header, never in a URL, so it is not logged.
"""

import json
import threading
import urllib.error
import urllib.parse
import urllib.request

TIMEOUT = 8


class AuthError(Exception):
    """Pi-hole refused the password."""


class PiHoleClient:
    def __init__(self, host, password=""):
        host = (host or "").strip().rstrip("/")
        if host and "://" not in host:
            host = "http://" + host
        self.host = host
        self.password = password or ""
        self._sid = None
        self._lock = threading.Lock()

    # ── Plumbing ──

    def _open(self, path, method="GET", body=None, sid=None):
        data = json.dumps(body).encode("utf-8") if body is not None else None
        req = urllib.request.Request(self.host + path, data=data, method=method)
        req.add_header("Content-Type", "application/json")
        if sid:
            req.add_header("X-FTL-SID", sid)
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            raw = resp.read()
            return json.loads(raw.decode("utf-8")) if raw else {}

    def _login(self):
        try:
            result = self._open("/api/auth", "POST", {"password": self.password})
        except urllib.error.HTTPError as e:
            if e.code in (400, 401):
                raise AuthError("Pi-hole refused the password")
            raise
        session = result.get("session") or {}
        if not session.get("valid"):
            raise AuthError("Pi-hole refused the password")
        return session.get("sid")

    def call(self, path, method="GET", body=None):
        with self._lock:
            if self.password and not self._sid:
                self._sid = self._login()
            sid = self._sid
        try:
            return self._open(path, method, body, sid)
        except urllib.error.HTTPError as e:
            if e.code != 401 or not self.password:
                raise
            with self._lock:
                self._sid = self._login()
                sid = self._sid
            return self._open(path, method, body, sid)

    def logout(self):
        with self._lock:
            sid, self._sid = self._sid, None
        if sid:
            try:
                self._open("/api/auth", "DELETE", None, sid)
            except Exception:
                pass

    # ── Reads ──

    def summary(self):
        return self.call("/api/stats/summary")

    def blocking(self):
        return self.call("/api/dns/blocking")

    def history(self):
        return self.call("/api/history").get("history") or []

    def top_blocked(self, count=8):
        return self.call("/api/stats/top_domains?blocked=true&count=%d" % count).get("domains") or []

    def top_clients(self, count=10):
        return self.call("/api/stats/top_clients?count=%d" % count).get("clients") or []

    def recent_blocked(self, length=60):
        return self.call("/api/queries?upstream=blocklist&length=%d" % length).get("queries") or []

    # ── Writes ──

    def set_blocking(self, on, seconds=None):
        return self.call("/api/dns/blocking", "POST",
                         {"blocking": bool(on), "timer": None if on else seconds})

    def allow(self, domain, comment="Allowed from PiHome"):
        return self.call("/api/domains/allow/exact", "POST",
                         {"domain": domain, "comment": comment, "enabled": True})

    def unallow(self, domain):
        return self.call("/api/domains/allow/exact/" + urllib.parse.quote(domain, safe=""),
                         "DELETE")
