"""The Jellyfin Guide integration."""

from __future__ import annotations

from homeassistant.const import (
    CONF_API_KEY,
    CONF_URL,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
    Platform,
)
from homeassistant.core import Event, EventStateChangedData, HomeAssistant, State, callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.event import async_track_state_change_event

from .coordinator import (
    JellyfinGuideConfigEntry,
    JellyfinGuideCoordinator,
    JellyfinGuideRuntimeData,
)
from .jellyfin import JellyfinGuideClient
from .llm_api import async_register_llm_api
from .team_map import TeamMap

PLATFORMS = [Platform.SENSOR]


async def async_setup_entry(hass: HomeAssistant, entry: JellyfinGuideConfigEntry) -> bool:
    """Set up Jellyfin Guide from a config entry."""
    client = JellyfinGuideClient(
        async_get_clientsession(hass), entry.data[CONF_URL], entry.data[CONF_API_KEY]
    )
    team_map = await hass.async_add_executor_job(TeamMap.load)
    coordinator = JellyfinGuideCoordinator(hass, entry, client, team_map)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = JellyfinGuideRuntimeData(client=client, coordinator=coordinator)

    entry.async_on_unload(async_register_llm_api(hass, entry))

    @callback
    def _async_team_changed(event: Event[EventStateChangedData]) -> None:
        if _game_changed(event.data["old_state"], event.data["new_state"]):
            hass.async_create_task(coordinator.async_request_refresh())

    entry.async_on_unload(
        async_track_state_change_event(hass, coordinator.team_entities, _async_team_changed)
    )
    entry.async_on_unload(entry.add_update_listener(_async_reload_on_options))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def _async_reload_on_options(hass: HomeAssistant, entry: JellyfinGuideConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: JellyfinGuideConfigEntry) -> bool:
    """Unload a config entry."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


_GAME_ATTRIBUTES = ("date", "event_name", "league", "team_abbr", "venue", "tv_network")


def _game_changed(old: State | None, new: State | None) -> bool:
    """Tell whether a TeamTracker update changes the game to look for.

    TeamTracker updates scores every few seconds during a game; only a sensor
    that becomes available, a new game or a new game state needs a new match.
    """
    if new is None or new.state in (STATE_UNAVAILABLE, STATE_UNKNOWN):
        return False
    if old is None or old.state in (STATE_UNAVAILABLE, STATE_UNKNOWN):
        return True
    if old.state != new.state:
        return True
    return any(old.attributes.get(key) != new.attributes.get(key) for key in _GAME_ATTRIBUTES)
