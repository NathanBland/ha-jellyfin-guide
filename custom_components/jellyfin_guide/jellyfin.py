"""Small read-only client for the Jellyfin Live TV guide.

Only GET requests are made. The client never calls recording, timer or
settings endpoints.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import aiohttp

PAGE_SIZE = 500
MAX_PROGRAMS = 50000
REQUEST_TIMEOUT = aiohttp.ClientTimeout(total=60)


class JellyfinError(Exception):
    """Jellyfin could not be reached or returned an error."""


class JellyfinAuthError(JellyfinError):
    """Jellyfin refused the API key."""


def format_time(value: datetime) -> str:
    """Format a datetime the way the Jellyfin API expects."""
    return value.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


class JellyfinGuideClient:
    """Read the Live TV guide from a Jellyfin server."""

    def __init__(self, session: aiohttp.ClientSession, url: str, api_key: str) -> None:
        self._session = session
        self._url = url.rstrip("/")
        self._headers = {
            "Authorization": f'MediaBrowser Token="{api_key}"',
            "Accept": "application/json",
        }

    async def _get(self, path: str, params: dict[str, Any] | None = None) -> Any:
        query = {key: value for key, value in (params or {}).items() if value is not None}
        try:
            async with self._session.get(
                f"{self._url}{path}",
                params=query,
                headers=self._headers,
                timeout=REQUEST_TIMEOUT,
            ) as response:
                if response.status in (401, 403):
                    raise JellyfinAuthError(f"Jellyfin refused the API key ({response.status})")
                if response.status >= 400:
                    raise JellyfinError(f"Jellyfin returned HTTP {response.status} for {path}")
                return await response.json(content_type=None)
        except TimeoutError as err:
            raise JellyfinError("Jellyfin did not answer in time") from err
        except aiohttp.ClientError as err:
            raise JellyfinError(f"Cannot reach Jellyfin: {err}") from err

    async def async_get_server_info(self) -> dict[str, Any]:
        """Return /System/Info. This needs a valid API key."""
        return await self._get("/System/Info")

    async def async_get_channels(self) -> list[dict[str, Any]]:
        """Return all Live TV channels."""
        items: list[dict[str, Any]] = []
        start = 0
        while True:
            page = await self._get(
                "/LiveTv/Channels",
                {
                    "StartIndex": start,
                    "Limit": PAGE_SIZE,
                    "EnableImages": "false",
                    "EnableUserData": "false",
                },
            )
            batch = page.get("Items") or []
            items.extend(batch)
            start += len(batch)
            if not batch or start >= int(page.get("TotalRecordCount") or 0):
                return items

    async def async_get_programs(
        self,
        *,
        min_start: datetime | None = None,
        max_start: datetime | None = None,
        min_end: datetime | None = None,
        max_end: datetime | None = None,
        channel_ids: list[str] | None = None,
        limit: int = MAX_PROGRAMS,
    ) -> list[dict[str, Any]]:
        """Return guide programs that match the filters, page by page."""
        base: dict[str, Any] = {
            "MinStartDate": format_time(min_start) if min_start else None,
            "MaxStartDate": format_time(max_start) if max_start else None,
            "MinEndDate": format_time(min_end) if min_end else None,
            "MaxEndDate": format_time(max_end) if max_end else None,
            "ChannelIds": ",".join(channel_ids) if channel_ids else None,
            "Fields": "Overview,ChannelInfo",
            "SortBy": "StartDate",
            "EnableImages": "false",
            "EnableUserData": "false",
        }
        items: list[dict[str, Any]] = []
        start = 0
        while len(items) < limit:
            page = await self._get(
                "/LiveTv/Programs",
                {**base, "StartIndex": start, "Limit": min(PAGE_SIZE, limit - len(items))},
            )
            batch = page.get("Items") or []
            items.extend(batch)
            start += len(batch)
            if not batch or start >= int(page.get("TotalRecordCount") or 0):
                break
        return items

    async def async_get_guide_horizon(self) -> datetime | None:
        """Return the end of the last real program in the guide."""
        from .matcher import EMPTY_PROGRAM_NAMES, normalize, parse_time

        page = await self._get(
            "/LiveTv/Programs",
            {
                "SortBy": "StartDate",
                "SortOrder": "Descending",
                "Limit": 50,
                "EnableImages": "false",
                "EnableUserData": "false",
            },
        )
        latest: datetime | None = None
        for item in page.get("Items") or []:
            if any(normalize(item.get("Name")).startswith(e) for e in EMPTY_PROGRAM_NAMES):
                continue
            end = parse_time(item.get("EndDate"))
            if end and (latest is None or end > latest):
                latest = end
        return latest
