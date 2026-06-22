"""Thin client for the Transit App API (https://external.transitapp.com, v4).

Every call is routed through a `BudgetGuard` so the 5/min and 1500/month developer
limits are never exceeded. Calls are blocking (use `requests`) and are expected to
be invoked from background threads by the screen.
"""

import requests

_BASE = "https://external.transitapp.com"
_TIMEOUT = 15


class TransitError(Exception):
    """Generic API failure."""


class BudgetExceeded(TransitError):
    """Raised when a call would exceed the per-minute or monthly budget."""


class TransitNotFound(TransitError):
    """HTTP 404 — the resource isn't available (e.g. a route with no realtime
    vehicle feed). Distinct from a transient error so callers can stop retrying."""


class TransitAPI:
    def __init__(self, api_key="", budget=None):
        self.api_key = (api_key or "").strip()
        self.budget = budget

    def set_key(self, api_key):
        self.api_key = (api_key or "").strip()

    @property
    def has_key(self):
        return bool(self.api_key)

    def _get(self, path, params):
        if not self.api_key:
            raise TransitError("Transit API key not configured")
        if self.budget is not None and not self.budget.try_spend(1):
            raise BudgetExceeded("Transit API budget exhausted")
        try:
            resp = requests.get(
                _BASE + path,
                params=params,
                headers={"apiKey": self.api_key, "Accept": "application/json"},
                timeout=_TIMEOUT,
            )
        except requests.RequestException as exc:
            raise TransitError("request failed: {}".format(exc))
        if resp.status_code == 404:
            raise TransitNotFound("no data available (404) for {}".format(path))
        if resp.status_code != 200:
            raise TransitError("HTTP {} for {}".format(resp.status_code, path))
        try:
            return resp.json()
        except ValueError:
            raise TransitError("invalid JSON from {}".format(path))

    # ── Endpoints ─────────────────────────────────────────────────────

    def nearby_routes(self, lat, lon, max_distance=1500, max_num_departures=3):
        """Routes (with departure countdowns + alerts) around a location."""
        return self._get("/v4/public/nearby_routes", {
            "lat": lat,
            "lon": lon,
            "max_distance": max_distance,
            "should_update_realtime": "true",
            "max_num_departures": max_num_departures,
        })

    def route_details(self, global_route_id):
        """Shape (polyline) + ordered stops for a route. Cached aggressively."""
        return self._get("/v4/public/route_details", {
            "global_route_id": global_route_id,
        })

    def vehicles(self, global_route_id, direction_id=None):
        """Real-time vehicle positions for a route. With no direction_id this
        returns vehicles for both directions in a single call (each vehicle
        carries its own direction_id), which is cheaper and avoids a 404 from
        an unsupported direction filter."""
        params = {"global_route_id": global_route_id}
        if direction_id is not None:
            params["direction_id"] = direction_id
        return self._get("/v4/vehicles", params)
