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

from .channel_names import display_name, parse_name_overrides
from .const import (
    CONF_CHANNEL_NAMES,
    CONF_HOME_MARKET,
    CONF_NETWORK_ALIASES,
    CONF_PREFERRED_CHANNELS,
    CONF_TEAMS,
    DEFAULT_HOME_MARKET,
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
from .team_map import TeamMap, combine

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
    # What the built-in map and the options resolved to for this team.
    channels: dict[str, Any] = field(default_factory=dict)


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
        team_map: TeamMap | None = None,
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=UPDATE_INTERVAL,
        )
        self.client = client
        self.team_map = team_map or TeamMap({})

    @property
    def team_entities(self) -> list[str]:
        """Return the TeamTracker entities chosen in the options."""
        return list(self.config_entry.options.get(CONF_TEAMS, DEFAULT_TEAMS))

    @property
    def home_market(self) -> str | None:
        """Return the market whose affiliates to use, or None for each team's own."""
        return self.config_entry.options.get(CONF_HOME_MARKET, DEFAULT_HOME_MARKET) or None

    @property
    def preferred_channels(self) -> list[str]:
        """Return the additional channels from the options."""
        return parse_channel_list(
            self.config_entry.options.get(CONF_PREFERRED_CHANNELS, DEFAULT_PREFERRED_CHANNELS)
        )

    @property
    def channel_name_overrides(self) -> dict[str, str]:
        """Return the channel display name overrides from the options."""
        return parse_name_overrides(self.config_entry.options.get(CONF_CHANNEL_NAMES))

    def name_channels(self, result: dict[str, Any]) -> dict[str, Any]:
        """Add display names to a match result and its alternatives."""
        overrides = self.channel_name_overrides
        if "channel" in result:
            name = display_name(result["channel"], result.get("channel_id"), overrides)
            result["channel_name"] = name.display
            result["channel_name_raw"] = name.raw
            result["quality"] = name.quality
            result["region"] = name.region
        for alternative in result.get("alternatives", []):
            raw = alternative["channel"]
            alternative["channel"] = display_name(
                raw, alternative.get("channel_id"), overrides
            ).display
            alternative["channel_raw"] = raw
        return result

    @property
    def network_aliases(self) -> dict[str, str]:
        """Return the additional network aliases from the options."""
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
        channels, aliases, resolved = self.resolve_channels(
            state.attributes.get("league"), state.attributes.get("team_abbr")
        )
        result = await self.async_match_game(game, horizon, channels, aliases)
        return TeamMatch(
            source_entity_id=entity_id,
            status=result.status,
            result=self.name_channels(result.as_dict()),
            kickoff=game.kickoff,
            event_name=state.attributes.get("event_name"),
            channels=resolved,
        )

    def resolve_channels(
        self, league: Any, team_abbr: Any
    ) -> tuple[list[str], dict[str, str], dict[str, Any]]:
        """Return the channels and aliases for a team, and a summary of them.

        The built-in map gives the team's channels and its market's affiliates;
        the options add channels and override aliases network by network.
        """
        mapped = self.team_map.lookup(
            str(league or ""), str(team_abbr or ""), home_market=self.home_market
        )
        channels, aliases = combine(mapped, self.preferred_channels, self.network_aliases)
        summary: dict[str, Any] = {
            "in_team_map": mapped is not None,
            "team_map_as_of": self.team_map.as_of or None,
            "market": mapped.market_name if mapped else None,
            "map_confidence": mapped.confidence if mapped else None,
            "preferred_channels": channels,
            "network_aliases": aliases,
        }
        return channels, aliases, summary

    async def async_match_game(
        self,
        game: Game,
        horizon: datetime | None,
        channels: list[str] | None = None,
        aliases: dict[str, str] | None = None,
    ) -> MatchResult:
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
            network_aliases=self.network_aliases if aliases is None else aliases,
            preferred_channels=self.preferred_channels if channels is None else channels,
        )
