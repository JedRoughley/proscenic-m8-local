"""Constants for the Proscenic M8 Pro (local) integration."""
from __future__ import annotations

from typing import Final

DOMAIN: Final = "proscenic_m8_local"

# Config entry keys
CONF_DEVICE_ID: Final = "device_id"
CONF_LOCAL_KEY: Final = "local_key"
CONF_MAC: Final = "mac"
CONF_PROTOCOL_VERSION: Final = "protocol_version"

DEFAULT_PROTOCOL_VERSION: Final = 3.3
DEFAULT_NAME: Final = "Proscenic M8 Pro"
PROTOCOL_VERSIONS: Final = ["3.1", "3.2", "3.3", "3.4", "3.5"]

# Data points (see PROTOCOL.md)
DPS_POWER_GO: Final = "2"  # bool: False stops/pauses
DPS_MODE: Final = "3"  # str: "smart" starts a whole-house clean, "chargego" docks
DPS_STATUS: Final = "5"  # str: smart_clean, cleaning, standby, goto_charge, charging, ...
MODE_SMART: Final = "smart"
MODE_DOCK: Final = "chargego"

# Values decoded from the JSON messages on DPS 102/107, kept in the coordinator cache
KEY_BATTERY: Final = "battery"
KEY_CLEAN_TIME: Final = "clean_time"  # minutes, current/last clean
KEY_CLEAN_AREA: Final = "clean_area"  # m², current/last clean
KEY_TOTAL_CLEANS: Final = "total_cleans"
KEY_TOTAL_AREA: Final = "total_area"  # m²
KEY_TOTAL_TIME: Final = "total_time"  # hours

# Proscenic cloud (Tuya white-label app), used only to read the local key and the room/area list
TUYA_REGIONS: Final = {
    "eu": "Europe",
    "us": "United States",
    "cn": "China",
    "in": "India",
}
PROSCENIC_CLIENT_ID: Final = "ja9ntfcxcs8qg5sqdcfm"
PROSCENIC_SECRET: Final = "A_4vgq3tcqnam9drtvgam8hneqjprtjnf4_c5rkn5tga889whe5cd7pc9j387knwsuc"
