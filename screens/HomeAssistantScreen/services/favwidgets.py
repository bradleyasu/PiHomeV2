"""Boot-time registration of one Home strip chip per Home Assistant favourite.

Importing this module (done by util/screen_services.py at startup) registers the
widgets; later changes are synced by save_ha_favorites(). The logic lives in
composites/HomeAssistant/favwidgets.py.
"""

from composites.HomeAssistant.favwidgets import sync
from util.phlog import PIHOME_LOGGER

try:
    _added, _ = sync()
    PIHOME_LOGGER.info(f"HA favourite widgets: registered {len(_added)}")
except Exception as e:  # never break startup over a chip
    PIHOME_LOGGER.error(f"HA favourite widgets: sync failed: {e}")
