"""Read-only Jellyfin guide tools for Home Assistant LLM APIs and MCP Server.

The API registers four tools. Each tool only reads the guide. No tool can
schedule a recording, change a timer or change a setting.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any

import probatio as vol
from homeassistant.core import HomeAssistant
from homeassistant.helpers import llm
from homeassistant.util import dt as dt_util

from .const import DOMAIN, LLM_API_ID, LLM_API_NAME
from .coordinator import team_slug
from .matcher import (
    EMPTY_PROGRAM_NAMES,
    clean_channel_name,
    normalize,
    parse_time,
)

if TYPE_CHECKING:
    from .coordinator import JellyfinGuideConfigEntry, JellyfinGuideCoordinator

READ_ONLY = llm.ToolAnnotations(
    read_only=True, destructive=False, idempotent=True, open_world=False
)
MAX_SEARCH_HOURS = 48
API_PROMPT = (
    "Use the Jellyfin Guide tools to answer questions about the live TV guide. "
    "Times are in the Home Assistant time zone. The tools only read the guide. "
    "They cannot record or change anything."
)


def _local(value: datetime | None) -> str | None:
    return dt_util.as_local(value).isoformat() if value else None


def _parse_user_time(value: str | None) -> datetime | None:
    if not value:
        return None
    parsed = dt_util.parse_datetime(value)
    if parsed is None:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=dt_util.get_default_time_zone())
    return dt_util.as_utc(parsed)


def _program_summary(item: dict[str, Any]) -> dict[str, Any]:
    return {
        "channel": item.get("ChannelName"),
        "channel_number": item.get("ChannelNumber"),
        "channel_id": item.get("ChannelId"),
        "program": item.get("Name"),
        "episode": item.get("EpisodeTitle"),
        "overview": (item.get("Overview") or "")[:240] or None,
        "start": _local(parse_time(item.get("StartDate"))),
        "end": _local(parse_time(item.get("EndDate"))),
    }


def _is_empty(item: dict[str, Any]) -> bool:
    name = normalize(item.get("Name"))
    return not name or any(name.startswith(empty) for empty in EMPTY_PROGRAM_NAMES)


def _channel_matches(channel: dict[str, Any], query: str) -> bool:
    wanted = normalize(query)
    if not wanted:
        return True
    number = str(channel.get("Number") or "")
    if query.strip() == number:
        return True
    name = normalize(channel.get("Name"))
    return wanted in name or wanted in normalize(clean_channel_name(channel.get("Name")))


class _GuideTool(llm.Tool):
    """Base class that gives each tool the coordinator."""

    annotations = READ_ONLY
    integration = DOMAIN

    def __init__(self, get_coordinator: Callable[[], JellyfinGuideCoordinator]) -> None:
        self._get_coordinator = get_coordinator

    @property
    def coordinator(self) -> JellyfinGuideCoordinator:
        return self._get_coordinator()


class ListChannelsTool(_GuideTool):
    """List Live TV channels."""

    name = "list_channels"
    title = "List Jellyfin channels"
    description = (
        "List Jellyfin Live TV channels. Give a query to filter by channel name or number."
    )
    parameters = vol.Schema(
        {
            vol.Optional("query", description="Part of a channel name or a channel number"): str,
            vol.Optional("limit", default=100, description="Maximum channels"): vol.All(
                vol.Coerce(int), vol.Range(min=1, max=1000)
            ),
        }
    )

    async def async_call(
        self, hass: HomeAssistant, tool_input: llm.ToolInput, llm_context: llm.LLMContext
    ) -> llm.ToolResult:
        args = tool_input.tool_args
        query = args.get("query") or ""
        limit = int(args.get("limit", 100))
        channels = await self.coordinator.client.async_get_channels()
        found = [c for c in channels if _channel_matches(c, query)]
        return llm.ToolResult(
            data={
                "total": len(found),
                "channels": [
                    {"name": c.get("Name"), "number": c.get("Number"), "channel_id": c.get("Id")}
                    for c in found[:limit]
                ],
            }
        )


class WhatsOnTool(_GuideTool):
    """Show what airs at a time."""

    name = "whats_on"
    title = "What is on"
    description = (
        "Show the programs that air at a time (default now). "
        "Give a channel name or number to see one channel."
    )
    parameters = vol.Schema(
        {
            vol.Optional("channel", description="Part of a channel name or a channel number"): str,
            vol.Optional("at", description="ISO date and time; default is now"): str,
            vol.Optional("limit", default=50, description="Maximum programs"): vol.All(
                vol.Coerce(int), vol.Range(min=1, max=500)
            ),
        }
    )

    async def async_call(
        self, hass: HomeAssistant, tool_input: llm.ToolInput, llm_context: llm.LLMContext
    ) -> llm.ToolResult:
        args = tool_input.tool_args
        at = _parse_user_time(args.get("at")) or dt_util.utcnow()
        limit = int(args.get("limit", 50))
        channel_ids: list[str] | None = None
        if channel := args.get("channel"):
            channels = await self.coordinator.client.async_get_channels()
            channel_ids = [str(c.get("Id")) for c in channels if _channel_matches(c, channel)]
            if not channel_ids:
                return llm.ToolResult(data={"error": f"No channel matches {channel!r}"}, error=True)
            channel_ids = channel_ids[:50]
        items = await self.coordinator.client.async_get_programs(
            min_end=at + timedelta(seconds=1),
            max_start=at,
            channel_ids=channel_ids,
            limit=max(limit * 4, 200),
        )
        programs = [_program_summary(item) for item in items if not _is_empty(item)]
        return llm.ToolResult(
            data={"at": _local(at), "total": len(programs), "programs": programs[:limit]}
        )


class SearchGuideTool(_GuideTool):
    """Search program names, overviews and channel names."""

    name = "search_guide"
    title = "Search the Jellyfin guide"
    description = (
        "Search the guide for programs whose name, overview or channel name contains "
        "all words of the query. The default window is the next 12 hours (maximum 48)."
    )
    parameters = vol.Schema(
        {
            vol.Required(
                "query", description="Words to find, for example a team or venue name"
            ): str,
            vol.Optional("start", description="ISO date and time; default is now"): str,
            vol.Optional("hours", default=12, description="Window length in hours"): vol.All(
                vol.Coerce(float), vol.Range(min=0.5, max=MAX_SEARCH_HOURS)
            ),
            vol.Optional("limit", default=25, description="Maximum programs"): vol.All(
                vol.Coerce(int), vol.Range(min=1, max=200)
            ),
        }
    )

    async def async_call(
        self, hass: HomeAssistant, tool_input: llm.ToolInput, llm_context: llm.LLMContext
    ) -> llm.ToolResult:
        args = tool_input.tool_args
        words = normalize(args.get("query")).split()
        if not words:
            return llm.ToolResult(data={"error": "The query is empty"}, error=True)
        start = _parse_user_time(args.get("start")) or dt_util.utcnow()
        hours = float(args.get("hours", 12))
        limit = int(args.get("limit", 25))
        items = await self.coordinator.client.async_get_programs(
            min_end=start, max_start=start + timedelta(hours=hours)
        )
        found = []
        for item in items:
            if _is_empty(item):
                continue
            text = " ".join(
                normalize(item.get(key))
                for key in ("Name", "EpisodeTitle", "Overview", "ChannelName")
            )
            haystack = f" {text} "
            if all(f" {word}" in haystack for word in words):
                found.append(_program_summary(item))
        return llm.ToolResult(
            data={
                "start": _local(start),
                "end": _local(start + timedelta(hours=hours)),
                "total": len(found),
                "programs": found[:limit],
            }
        )


class NextGameChannelTool(_GuideTool):
    """Find the channel for a team's next game."""

    name = "next_game_channel"
    title = "Next game channel"
    description = (
        "Find the Jellyfin channel that carries the next game of a configured team. "
        "Give the team name, or its TeamTracker entity id."
    )
    parameters = vol.Schema(
        {vol.Required("team", description="Team name or TeamTracker entity id"): str}
    )

    def _resolve(self, hass: HomeAssistant, team: str) -> str | None:
        wanted = normalize(team)
        for entity_id in self.coordinator.team_entities:
            if team.strip() == entity_id or wanted == normalize(team_slug(entity_id)):
                return entity_id
            state = hass.states.get(entity_id)
            if state is None:
                continue
            names = (
                state.attributes.get("team_name"),
                state.attributes.get("team_long_name"),
                state.attributes.get("team_abbr"),
                state.attributes.get("friendly_name"),
            )
            if any(name and normalize(str(name)) == wanted for name in names):
                return entity_id
        return None

    async def async_call(
        self, hass: HomeAssistant, tool_input: llm.ToolInput, llm_context: llm.LLMContext
    ) -> llm.ToolResult:
        team = str(tool_input.tool_args.get("team", ""))
        entity_id = self._resolve(hass, team)
        if entity_id is None:
            return llm.ToolResult(
                data={
                    "error": f"{team!r} is not a configured team",
                    "configured_teams": self.coordinator.team_entities,
                },
                error=True,
            )
        horizon = await self.coordinator.client.async_get_guide_horizon()
        match = await self.coordinator.async_match_entity(entity_id, horizon)
        return llm.ToolResult(
            data={
                "team_entity_id": entity_id,
                "event_name": match.event_name,
                "kickoff": _local(match.kickoff),
                "guide_horizon": _local(horizon),
                **match.result,
                "status": match.status,
            }
        )


class JellyfinGuideAPI(llm.API):
    """The Jellyfin Guide LLM API."""

    def __init__(self, hass: HomeAssistant, entry: JellyfinGuideConfigEntry) -> None:
        super().__init__(hass=hass, id=LLM_API_ID, name=LLM_API_NAME)
        self._entry = entry

    def _coordinator(self) -> JellyfinGuideCoordinator:
        return self._entry.runtime_data.coordinator

    async def async_get_api_instance(self, llm_context: llm.LLMContext) -> llm.APIInstance:
        """Return the tools."""
        tools: list[llm.Tool] = [
            SearchGuideTool(self._coordinator),
            ListChannelsTool(self._coordinator),
            WhatsOnTool(self._coordinator),
            NextGameChannelTool(self._coordinator),
        ]
        return llm.APIInstance(
            api=self, api_prompt=API_PROMPT, llm_context=llm_context, tools=tools
        )


def async_register_llm_api(
    hass: HomeAssistant, entry: JellyfinGuideConfigEntry
) -> Callable[[], None]:
    """Register the API and return the function that removes it."""
    return llm.async_register_api(hass, JellyfinGuideAPI(hass, entry))
