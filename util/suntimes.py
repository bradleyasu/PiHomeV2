"""Sunrise and sunset for a place and day, worked out locally (no API).

The standard almanac method (accurate to about a minute, plenty for "at
sunset"). Kivy-free; tests in util/test_suntimes.py.
"""

import math
from datetime import date, datetime, timedelta, timezone

_ZENITH = 90.833     # official: the sun's top edge on the horizon, with refraction


def _utc_hours(day, lat, lon, rising):
    n = day.timetuple().tm_yday
    lng_hour = lon / 15.0
    t = n + ((6 if rising else 18) - lng_hour) / 24.0
    m = 0.9856 * t - 3.289
    l = (m + 1.916 * math.sin(math.radians(m)) + 0.020 * math.sin(math.radians(2 * m)) + 282.634) % 360
    ra = math.degrees(math.atan(0.91764 * math.tan(math.radians(l)))) % 360
    ra = (ra + (math.floor(l / 90) * 90 - math.floor(ra / 90) * 90)) / 15.0
    sin_dec = 0.39782 * math.sin(math.radians(l))
    cos_dec = math.cos(math.asin(sin_dec))
    cos_h = (math.cos(math.radians(_ZENITH)) - sin_dec * math.sin(math.radians(lat))) / \
        (cos_dec * math.cos(math.radians(lat)))
    if cos_h > 1 or cos_h < -1:
        return None                      # polar day or night: no sunrise / sunset
    h = (360 - math.degrees(math.acos(cos_h))) if rising else math.degrees(math.acos(cos_h))
    t_local = h / 15.0 + ra - 0.06571 * t - 6.622
    return (t_local - lng_hour) % 24


def sun_time(day, lat, lon, rising=True):
    """Sunrise (or sunset) on *day* at lat/lon as an aware local datetime, or None."""
    if not isinstance(day, date):
        return None
    try:
        lat, lon = float(lat), float(lon)
    except (TypeError, ValueError):
        return None
    if lat == 0 and lon == 0:
        return None                      # unset location
    hours = _utc_hours(day, lat, lon, rising)
    if hours is None:
        return None
    base = datetime(day.year, day.month, day.day, tzinfo=timezone.utc)
    when = base + timedelta(hours=hours)
    local = when.astimezone()
    # The UTC hour can fall on the neighbouring local day; take the one on *day*.
    if local.date() < day:
        local += timedelta(days=1)
    elif local.date() > day:
        local -= timedelta(days=1)
    return local
