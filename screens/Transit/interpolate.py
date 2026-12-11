"""Dead-reckoning interpolation for vehicle markers.

Because the API budget only allows infrequent real position polls, vehicle
markers are moved smoothly *between* polls by projecting each vehicle onto its
route's cached polyline and advancing it along that path at the speed implied by
its last two real fixes.

All math is pure Python (no Kivy), so it is unit-test friendly. Distances are in
meters via an equirectangular approximation, which is accurate enough at the
scale of a single transit route.
"""

import math

# Clamp implied speed to a sane transit ceiling (~30 m/s ≈ 108 km/h) so a bad
# fix or a long gap can't fling a marker across the map.
_MAX_SPEED_MS = 30.0
# Never extrapolate further forward than this many seconds past the last real
# fix — beyond it we hold position and let the next poll correct us.
_MAX_HORIZON_S = 180.0
_EARTH_R = 6371000.0  # meters


def _meters(lat1, lon1, lat2, lon2):
    """Approximate distance in meters between two lat/lon points."""
    mlat = math.radians((lat1 + lat2) / 2.0)
    dx = math.radians(lon2 - lon1) * math.cos(mlat) * _EARTH_R
    dy = math.radians(lat2 - lat1) * _EARTH_R
    return math.hypot(dx, dy)


def cumulative(points):
    """Cumulative along-path distance (meters) for each point in `points`."""
    cum = [0.0]
    for i in range(1, len(points)):
        cum.append(cum[-1] + _meters(points[i - 1][0], points[i - 1][1],
                                     points[i][0], points[i][1]))
    return cum


def _project_segment(px, py, ax, ay, bx, by):
    """Project P onto segment AB. Returns (t, qx, qy) where t in [0,1]."""
    abx, aby = bx - ax, by - ay
    denom = abx * abx + aby * aby
    if denom == 0:
        return 0.0, ax, ay
    t = ((px - ax) * abx + (py - ay) * aby) / denom
    t = max(0.0, min(1.0, t))
    return t, ax + t * abx, ay + t * aby


def project_distance(lat, lon, points, cum):
    """Distance (meters) along the path of the point on it nearest to (lat, lon)."""
    if not points:
        return 0.0
    if len(points) == 1:
        return 0.0
    best_d2 = None
    best_dist = 0.0
    for i in range(1, len(points)):
        ay, ax = points[i - 1][0], points[i - 1][1]
        by, bx = points[i][0], points[i][1]
        t, qy, qx = _project_segment(lat, lon, ay, ax, by, bx)
        d2 = (lat - qy) ** 2 + (lon - qx) ** 2
        if best_d2 is None or d2 < best_d2:
            best_d2 = d2
            seg_len = cum[i] - cum[i - 1]
            best_dist = cum[i - 1] + t * seg_len
    return best_dist


def point_at_distance(points, cum, dist):
    """(lat, lon) at `dist` meters along the path (clamped to the path ends)."""
    if not points:
        return None
    if dist <= 0:
        return points[0]
    if dist >= cum[-1]:
        return points[-1]
    # Find the segment containing `dist`.
    lo, hi = 0, len(cum) - 1
    while lo < hi:
        mid = (lo + hi) // 2
        if cum[mid] < dist:
            lo = mid + 1
        else:
            hi = mid
    i = max(1, lo)
    seg_len = cum[i] - cum[i - 1]
    t = 0.0 if seg_len == 0 else (dist - cum[i - 1]) / seg_len
    ay, ax = points[i - 1]
    by, bx = points[i]
    return (ay + t * (by - ay), ax + t * (bx - ax))


class VehicleInterpolator:
    """Tracks one vehicle and predicts its position between real fixes."""

    def __init__(self, points=None):
        self.set_path(points or [])
        self._last_dist = None    # along-path distance of last real fix
        self._last_time = None    # epoch of last real fix
        self._speed = 0.0         # m/s along path (signed)
        self._raw = None          # last raw (lat, lon) fix
        self.meta = {}            # caller-attached data (occupancy, label, ...)

    def set_path(self, points):
        self._points = list(points or [])
        self._cum = cumulative(self._points) if self._points else [0.0]

    def update(self, lat, lon, t):
        """Feed a real fix at epoch time `t`."""
        self._raw = (lat, lon)
        if not self._points:
            # No geometry to ride — just remember the raw fix.
            self._last_dist = None
            self._last_time = t
            self._speed = 0.0
            return
        dist = project_distance(lat, lon, self._points, self._cum)
        if self._last_dist is not None and self._last_time is not None:
            dt = t - self._last_time
            if dt > 0:
                speed = (dist - self._last_dist) / dt
                self._speed = max(-_MAX_SPEED_MS, min(_MAX_SPEED_MS, speed))
        self._last_dist = dist
        self._last_time = t

    def position_at(self, now):
        """Predicted (lat, lon) at epoch `now`, or None if unknown."""
        if not self._points or self._last_dist is None or self._last_time is None:
            return self._raw
        elapsed = max(0.0, min(_MAX_HORIZON_S, now - self._last_time))
        predicted = self._last_dist + self._speed * elapsed
        predicted = max(0.0, min(self._cum[-1], predicted))
        return point_at_distance(self._points, self._cum, predicted)
