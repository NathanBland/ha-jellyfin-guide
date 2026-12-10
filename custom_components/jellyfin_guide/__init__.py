"""The Jellyfin Guide integration."""

from __future__ import annotations

from homeassistant.const import CONF_API_KEY, CONF_URL, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .coordinator import (
    JellyfinGuideConfigEntry,
    JellyfinGuideCoordinator,
    JellyfinGuideRuntimeData,
)
from .jellyfin import JellyfinGuideClient
from .llm_api import async_register_llm_api

PLATFORMS = [Platform.SENSOR]


async def async_setup_entry(hass: HomeAssistant, entry: JellyfinGuideConfigEntry) -> bool:
    """Set up Jellyfin Guide from a config entry."""
    client = JellyfinGuideClient(
        async_get_clientsession(hass), entry.data[CONF_URL], entry.data[CONF_API_KEY]
    )
    coordinator = JellyfinGuideCoordinator(hass, entry, client)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = JellyfinGuideRuntimeData(client=client, coordinator=coordinator)

    entry.async_on_unload(async_register_llm_api(hass, entry))
    entry.async_on_unload(entry.add_update_listener(_async_reload_on_options))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def _async_reload_on_options(hass: HomeAssistant, entry: JellyfinGuideConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: JellyfinGuideConfigEntry) -> bool:
    """Unload a config entry."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
