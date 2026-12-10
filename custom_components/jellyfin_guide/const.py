"""Constants for the Jellyfin Guide integration."""

from __future__ import annotations

from datetime import timedelta

DOMAIN = "jellyfin_guide"
LLM_API_ID = DOMAIN
LLM_API_NAME = "Jellyfin Guide"

CONF_TEAMS = "teams"
CONF_PREFERRED_CHANNELS = "preferred_channels"
CONF_NETWORK_ALIASES = "network_aliases"
CONF_HOME_MARKET = "home_market"
CONF_CHANNEL_NAMES = "channel_names"

# Empty defaults: teams are chosen during setup. Channels and aliases come from
# the built-in team map; the options only add to them.
DEFAULT_TEAMS: list[str] = []
DEFAULT_PREFERRED_CHANNELS = ""
DEFAULT_NETWORK_ALIASES = ""
DEFAULT_CHANNEL_NAMES = ""
# Not a market id, so each team uses its own market.
HOME_MARKET_TEAM = "team_market"
DEFAULT_HOME_MARKET = HOME_MARKET_TEAM

UPDATE_INTERVAL = timedelta(minutes=15)
SEARCH_WINDOW = timedelta(hours=3)

STATE_NONE = "none"
