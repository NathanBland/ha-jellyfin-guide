"""Constants for the Jellyfin Guide integration."""

from __future__ import annotations

from datetime import timedelta

DOMAIN = "jellyfin_guide"
LLM_API_ID = DOMAIN
LLM_API_NAME = "Jellyfin Guide"

CONF_TEAMS = "teams"
CONF_PREFERRED_CHANNELS = "preferred_channels"
CONF_NETWORK_ALIASES = "network_aliases"

# Empty defaults: teams and local channels are chosen during setup or in options.
DEFAULT_TEAMS: list[str] = []
DEFAULT_PREFERRED_CHANNELS = ""
DEFAULT_NETWORK_ALIASES = ""

UPDATE_INTERVAL = timedelta(minutes=15)
SEARCH_WINDOW = timedelta(hours=3)

STATE_NONE = "none"
