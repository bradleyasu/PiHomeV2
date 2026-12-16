"""Where home is, for anything that needs the sun's times: the Weather
location, else PRT's home stop location. (0, 0) when neither is set."""

from util.configuration import CONFIG


def _num(section, key):
    try:
        return float(str(CONFIG.get(section, key, "")).strip())
    except (TypeError, ValueError):
        return 0.0


def home_location():
    lat, lon = _num("weather", "latitude"), _num("weather", "longitude")
    if not (lat and lon):
        lat, lon = _num("prt", "home_lat"), _num("prt", "home_lon")
    return lat, lon
