"""Next-channel sensors for the Jellyfin Guide integration."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from homeassistant.components.sensor import SensorEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, STATE_NONE
from .coordinator import (
    JellyfinGuideConfigEntry,
    JellyfinGuideCoordinator,
    TeamMatch,
    team_slug,
)
from .matcher import STATUS_BEYOND_HORIZON, STATUS_MATCH, STATUS_NO_GAME, STATUS_NONE

# Coordinator-driven and read-only.
PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: JellyfinGuideConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Create one sensor for each configured TeamTracker entity."""
    coordinator = entry.runtime_data.coordinator
    async_add_entities(
        NextChannelSensor(coordinator, entity_id) for entity_id in coordinator.team_entities
    )


class NextChannelSensor(CoordinatorEntity[JellyfinGuideCoordinator], SensorEntity):
    """The channel that carries a team's next game."""

    _attr_icon = "mdi:television-guide"
    _attr_has_entity_name = True

    def __init__(self, coordinator: JellyfinGuideCoordinator, source_entity_id: str) -> None:
        super().__init__(coordinator)
        slug = team_slug(source_entity_id)
        self._source_entity_id = source_entity_id
        self.entity_id = f"sensor.jellyfin_next_channel_{slug}"
        self._attr_unique_id = f"{coordinator.config_entry.entry_id}_{slug}_next_channel"
        # The device name "Jellyfin Guide" prefixes this in the friendly name.
        self._attr_name = f"Next channel {slug.replace('_', ' ').title()}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, coordinator.config_entry.entry_id)},
            name="Jellyfin Guide",
            manufacturer="Jellyfin",
            entry_type=DeviceEntryType.SERVICE,
        )
        self._update_from_data()

    @property
    def _match(self) -> TeamMatch | None:
        if self.coordinator.data is None:
            return None
        return self.coordinator.data.teams.get(self._source_entity_id)

    @callback
    def _handle_coordinator_update(self) -> None:
        self._update_from_data()
        super()._handle_coordinator_update()

    @callback
    def _update_from_data(self) -> None:
        match = self._match
        if match is None:
            self._attr_native_value = None
            self._attr_extra_state_attributes = {"source_entity_id": self._source_entity_id}
            return
        result = match.result
        if match.status == STATUS_MATCH:
            self._attr_native_value = result.get("channel_name") or result.get("channel")
        elif match.status in (STATUS_NONE, STATUS_NO_GAME):
            self._attr_native_value = STATE_NONE
        else:
            self._attr_native_value = None

        horizon = self.coordinator.data.horizon if self.coordinator.data else None
        attributes: dict[str, Any] = {
            "source_entity_id": self._source_entity_id,
            "match_status": match.status,
            "detail": _detail(match, horizon),
            "kickoff": match.kickoff.isoformat() if match.kickoff else None,
            "event_name": match.event_name,
            "guide_horizon": horizon.isoformat() if horizon else None,
            "channel_number": result.get("channel_number"),
            "channel_name_raw": result.get("channel_name_raw"),
            "quality": result.get("quality"),
            "region": result.get("region"),
            "channel_id": result.get("channel_id"),
            "program_name": result.get("program_name"),
            "program_id": result.get("program_id"),
            "start": result.get("start"),
            "end": result.get("end"),
            "confidence": result.get("confidence"),
            "alternatives": result.get("alternatives", []),
            "reasons": result.get("reasons", []),
            "market": match.channels.get("market"),
            "preferred_channels": match.channels.get("preferred_channels", []),
            "network_aliases": match.channels.get("network_aliases", {}),
        }
        self._attr_extra_state_attributes = attributes


def _detail(match: TeamMatch, horizon: datetime | None) -> str:
    """Explain the match status in one sentence for dashboards and people."""
    result = match.result
    if match.status == STATUS_MATCH:
        channel = result.get("channel_name") or result.get("channel")
        return f"{result.get('program_name')} on {channel} ({result.get('confidence')} confidence)."
    if match.status == STATUS_NO_GAME:
        return "TeamTracker has no upcoming game."
    if match.status == STATUS_BEYOND_HORIZON and match.kickoff and horizon:
        hours = max(1, round((match.kickoff - horizon).total_seconds() / 3600))
        return (
            f"Not in the guide yet: the guide ends {hours} h before kickoff. "
            "The sensor fills in once the guide reaches the game."
        )
    if match.status == STATUS_NONE:
        return "No guide program near kickoff looks like this game."
    return "Waiting for TeamTracker or the guide."
