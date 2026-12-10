"""Diagnostics for the Jellyfin Guide integration."""

from __future__ import annotations

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.const import CONF_API_KEY, CONF_URL
from homeassistant.core import HomeAssistant
from homeassistant.loader import async_get_integration

from .const import DOMAIN
from .coordinator import JellyfinGuideConfigEntry

TO_REDACT = {CONF_API_KEY, CONF_URL, "unique_id", "title"}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: JellyfinGuideConfigEntry
) -> dict[str, Any]:
    """Return diagnostics for a config entry, with the key and URL redacted."""
    integration = await async_get_integration(hass, DOMAIN)
    result: dict[str, Any] = {
        "version": str(integration.version),
        "entry": async_redact_data(
            {
                "title": entry.title,
                "unique_id": entry.unique_id,
                "state": entry.state.value,
                "data": dict(entry.data),
                "options": dict(entry.options),
            },
            TO_REDACT,
        ),
    }
    runtime = getattr(entry, "runtime_data", None)
    if runtime is None:
        # Setup is still retrying; there is no coordinator yet.
        return result
    coordinator = runtime.coordinator
    data = coordinator.data
    result["coordinator"] = {
        "last_update_success": coordinator.last_update_success,
        "last_exception": repr(coordinator.last_exception) if coordinator.last_exception else None,
        "update_interval": str(coordinator.update_interval),
        "guide_horizon": data.horizon.isoformat() if data and data.horizon else None,
        "team_map_as_of": coordinator.team_map.as_of or None,
        "home_market": coordinator.home_market,
    }
    result["teams"] = (
        {
            entity_id: {
                "status": match.status,
                "kickoff": match.kickoff.isoformat() if match.kickoff else None,
                "event_name": match.event_name,
                "channels": match.channels,
                **match.result,
            }
            for entity_id, match in data.teams.items()
        }
        if data
        else {}
    )
    return result
