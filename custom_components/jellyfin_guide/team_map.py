"""Built-in map of teams to their local channels and market affiliates.

The data file lists, for every MLB, NBA, NHL and NFL team, its home market, the
regional and over-the-air channels that carry its games, and for every market
the local CBS, NBC, ABC, FOX and CW call signs. The integration applies it at
run time, so a newer release with fresher data reaches existing installs.

This module has no Home Assistant imports, so it can be unit tested on its own.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

DATA_FILE = Path(__file__).parent / "data" / "teams.json"
CONFIDENCE_LEVELS = ("verified", "likely", "unknown")


@dataclass(frozen=True, slots=True)
class TeamChannels:
    """The channels and network aliases the map gives one team."""

    league: str
    abbr: str
    name: str = ""
    market: str | None = None
    market_name: str | None = None
    channels: tuple[str, ...] = ()
    aliases: Mapping[str, str] = field(default_factory=dict)
    confidence: str = "unknown"

    def as_dict(self) -> dict[str, Any]:
        """Return JSON-safe data for attributes and diagnostics."""
        return {
            "league": self.league,
            "team": self.abbr,
            "name": self.name,
            "market": self.market,
            "market_name": self.market_name,
            "channels": list(self.channels),
            "aliases": dict(self.aliases),
            "confidence": self.confidence,
        }


class TeamMap:
    """Look up the built-in channel data for a team."""

    def __init__(self, data: Mapping[str, Any]) -> None:
        self.as_of: str = str(data.get("as_of", ""))
        self._markets: Mapping[str, Mapping[str, Any]] = data.get("markets", {})
        self._teams: Mapping[str, Mapping[str, Mapping[str, Any]]] = data.get("teams", {})

    @classmethod
    def load(cls, path: Path = DATA_FILE) -> TeamMap:
        """Read the data file. This blocks, so run it in an executor."""
        return cls(json.loads(path.read_text(encoding="utf-8")))

    def markets(self) -> list[tuple[str, str]]:
        """Return (market id, display name) pairs sorted by name."""
        return sorted(
            ((key, str(market.get("name", key))) for key, market in self._markets.items()),
            key=lambda item: item[1].casefold(),
        )

    def market_aliases(self, market: str | None) -> dict[str, str]:
        """Return the network to call sign aliases of a market."""
        if not market or market not in self._markets:
            return {}
        return dict(self._markets[market].get("affiliates", {}))

    def lookup(
        self, league: str | None, abbr: str | None, home_market: str | None = None
    ) -> TeamChannels | None:
        """Return a team's channels, or None when the team is not in the map.

        Aliases come from home_market when it names a known market, otherwise
        from the team's own market. A team's "networks" (an NFL conference's
        Sunday network) become that network's affiliate in the same market.
        """
        league_key = (league or "").casefold()
        abbr_key = (abbr or "").upper()
        team = self._teams.get(league_key, {}).get(abbr_key)
        if team is None:
            return None
        market = home_market if home_market in self._markets else team.get("market")
        aliases = self.market_aliases(market)
        networks = (aliases.get(net, "") for net in team.get("networks", ()))
        channels = list(_iter_unique([*team.get("channels", ()), *networks]))
        market_data = self._markets.get(market or "", {})
        return TeamChannels(
            league=league_key,
            abbr=abbr_key,
            name=str(team.get("name", "")),
            market=market,
            market_name=market_data.get("name"),
            channels=tuple(channels),
            aliases=aliases,
            confidence=str(team.get("confidence", "unknown")),
        )


def _iter_unique(values: Iterable[str]) -> Iterable[str]:
    seen: set[str] = set()
    for value in values:
        key = value.strip().casefold()
        if key and key not in seen:
            seen.add(key)
            yield value.strip()


def combine(
    mapped: TeamChannels | None,
    extra_channels: Iterable[str],
    extra_aliases: Mapping[str, str],
) -> tuple[list[str], dict[str, str]]:
    """Merge the map's channels and aliases with the user's additions.

    User channels are added to the map's. A user alias for a network replaces
    the map's alias for that network.
    """
    channels = list(_iter_unique([*(mapped.channels if mapped else ()), *extra_channels]))
    aliases = dict(mapped.aliases) if mapped else {}
    aliases.update({network.upper(): channel for network, channel in extra_aliases.items()})
    return channels, aliases
