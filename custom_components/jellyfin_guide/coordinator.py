"""Data update coordinator for the Jellyfin Guide integration."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .const import (
    CONF_NETWORK_ALIASES,
    CONF_PREFERRED_CHANNELS,
    CONF_TEAMS,
    DEFAULT_NETWORK_ALIASES,
    DEFAULT_PREFERRED_CHANNELS,
    DEFAULT_TEAMS,
    DOMAIN,
    SEARCH_WINDOW,
    UPDATE_INTERVAL,
)
from .jellyfin import JellyfinAuthError, JellyfinError, JellyfinGuideClient
from .matcher import (
    STATUS_BEYOND_HORIZON,
    Game,
    MatchResult,
    Program,
    match_game,
    parse_channel_list,
    parse_network_aliases,
)

_LOGGER = logging.getLogger(__name__)

STATUS_SOURCE_UNAVAILABLE = "source_unavailable"


def team_slug(entity_id: str) -> str:
    """Return the object id of a TeamTracker entity ("sensor.home_team" -> "home_team")."""
    return entity_id.partition(".")[2] or entity_id


@dataclass(slots=True)
class TeamMatch:
    """The match for one TeamTracker entity."""

    source_entity_id: str
    status: str
    result: dict[str, Any] = field(default_factory=dict)
    kickoff: datetime | None = None
    event_name: str | None = None


@dataclass(slots=True)
class GuideData:
    """Data produced by one coordinator update."""

    horizon: datetime | None
    teams: dict[str, TeamMatch]


@dataclass(slots=True)
class JellyfinGuideRuntimeData:
    """Runtime data stored on the config entry."""

    client: JellyfinGuideClient
    coordinator: JellyfinGuideCoordinator


type JellyfinGuideConfigEntry = ConfigEntry[JellyfinGuideRuntimeData]


class JellyfinGuideCoordinator(DataUpdateCoordinator[GuideData]):
    """Match each configured team to a guide program every 15 minutes."""

    config_entry: JellyfinGuideConfigEntry

    def __init__(
        self,
        hass: HomeAssistant,
        entry: JellyfinGuideConfigEntry,
        client: JellyfinGuideClient,
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=UPDATE_INTERVAL,
        )
        self.client = client

    @property
    def team_entities(self) -> list[str]:
        """Return the TeamTracker entities chosen in the options."""
        return list(self.config_entry.options.get(CONF_TEAMS, DEFAULT_TEAMS))

    @property
    def preferred_channels(self) -> list[str]:
        """Return the preferred channel list from the options."""
        return parse_channel_list(
            self.config_entry.options.get(CONF_PREFERRED_CHANNELS, DEFAULT_PREFERRED_CHANNELS)
        )

    @property
    def network_aliases(self) -> dict[str, str]:
        """Return the network to local channel aliases from the options."""
        return parse_network_aliases(
            self.config_entry.options.get(CONF_NETWORK_ALIASES, DEFAULT_NETWORK_ALIASES)
        )

    async def _async_update_data(self) -> GuideData:
        try:
            horizon = await self.client.async_get_guide_horizon()
            teams = {
                entity_id: await self.async_match_entity(entity_id, horizon)
                for entity_id in self.team_entities
            }
        except JellyfinAuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except JellyfinError as err:
            raise UpdateFailed(str(err)) from err
        return GuideData(horizon=horizon, teams=teams)

    async def async_match_entity(self, entity_id: str, horizon: datetime | None) -> TeamMatch:
        """Match the next game of one TeamTracker entity."""
        state = self.hass.states.get(entity_id)
        if state is None or state.state in (STATE_UNAVAILABLE, STATE_UNKNOWN):
            return TeamMatch(source_entity_id=entity_id, status=STATUS_SOURCE_UNAVAILABLE)
        game = Game.from_teamtracker(state.state, state.attributes)
        if game is None:
            return TeamMatch(source_entity_id=entity_id, status=STATUS_SOURCE_UNAVAILABLE)
        result = await self.async_match_game(game, horizon)
        return TeamMatch(
            source_entity_id=entity_id,
            status=result.status,
            result=result.as_dict(),
            kickoff=game.kickoff,
            event_name=state.attributes.get("event_name"),
        )

    async def async_match_game(self, game: Game, horizon: datetime | None) -> MatchResult:
        """Query the guide around kickoff and run the matcher."""
        if horizon is not None and horizon < game.kickoff - SEARCH_WINDOW:
            return MatchResult(status=STATUS_BEYOND_HORIZON)
        items = await self.client.async_get_programs(
            min_start=game.kickoff - SEARCH_WINDOW,
            max_start=game.kickoff + SEARCH_WINDOW,
        )
        programs = [p for item in items if (p := Program.from_jellyfin(item)) is not None]
        _LOGGER.debug(
            "%s programs between %s and %s for %s",
            len(programs),
            game.kickoff - SEARCH_WINDOW,
            game.kickoff + SEARCH_WINDOW,
            game.team_name,
        )
        return match_game(
            game,
            programs,
            horizon=horizon,
            network_aliases=self.network_aliases,
            preferred_channels=self.preferred_channels,
        )
