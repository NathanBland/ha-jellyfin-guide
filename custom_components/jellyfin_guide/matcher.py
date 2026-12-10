"""Match a TeamTracker game to a Jellyfin Live TV program.

This module has no Home Assistant imports, so it can be unit tested on its own.
Guide titles seldom name the teams ("Live: NBA Basketball"), so the score uses
the start time, the venue in the overview, league words, team names and
abbreviations, the TeamTracker TV network and a list of preferred channels.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

_LOGGER = logging.getLogger(__name__)

STATUS_MATCH = "match"
STATUS_NONE = "none"
STATUS_BEYOND_HORIZON = "beyond_horizon"
STATUS_NO_GAME = "no_game"

START_TOLERANCE = timedelta(minutes=30)
CLOSE_START = timedelta(minutes=10)
MIN_SCORE = 6
HIGH_SCORE = 12
MEDIUM_SCORE = 9

LEAGUE_WORDS: dict[str, tuple[str, ...]] = {
    "nba": ("nba", "basketball"),
    "wnba": ("wnba", "basketball"),
    "nhl": ("nhl", "hockey"),
    "nfl": ("nfl", "football"),
    "mlb": ("mlb", "baseball"),
    "mls": ("mls", "soccer"),
}
# Words that mark a program as not the professional game itself.
SIDE_SHOW_WORDS = (
    "pregame",
    "pre game",
    "postgame",
    "post game",
    "preview",
    "highlights",
    "classics",
    "replay",
    "talk",
    "countdown",
    "tonight",
)
OTHER_LEVEL_WORDS = ("college", "ncaa", "women s", "womens", "high school", "g league")
EMPTY_PROGRAM_NAMES = ("event ended", "no program available", "to be announced", "tba")

# No market-specific defaults: local channels come from the integration options.
DEFAULT_NETWORK_ALIASES: dict[str, str] = {}
DEFAULT_PREFERRED_CHANNELS: tuple[str, ...] = ()

_NON_WORD = re.compile(r"[^0-9a-z+]+")
_CALLSIGN = re.compile(r"\b([KW][A-Z]{2,3})(?:-(?:TV|HD|DT|CD|LD))?\b")
_QUALITY = re.compile(r"\[[^\]]*\]|\((?:f|h|hd|fhd|sd)\)", re.IGNORECASE)
_COUNTRY = re.compile(r"^(?:usa?|can|uk)\s*:\s*", re.IGNORECASE)


def normalize(text: str | None) -> str:
    """Return casefolded text with punctuation replaced by single spaces."""
    if not text:
        return ""
    return " ".join(_NON_WORD.sub(" ", text.casefold().replace("`", "'").replace("'", " ")).split())


def clean_channel_name(name: str | None) -> str:
    """Remove the country prefix and quality tags from a channel name."""
    if not name:
        return ""
    return _COUNTRY.sub("", _QUALITY.sub("", name)).strip()


def _has_phrase(haystack: str, phrase: str) -> bool:
    """Return True when the normalized phrase occurs on word boundaries."""
    needle = normalize(phrase)
    if not needle:
        return False
    return f" {needle} " in f" {haystack} "


def _has_abbr(raw: str, abbr: str | None) -> bool:
    """Return True when an uppercase team abbreviation occurs as a whole word."""
    if not abbr or len(abbr) < 2:
        return False
    return re.search(rf"(?<![A-Za-z]){re.escape(abbr.upper())}(?![A-Za-z])", raw) is not None


def parse_time(value: Any) -> datetime | None:
    """Parse a Jellyfin or TeamTracker time into an aware UTC datetime."""
    if value is None:
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=UTC)
    text = str(value).strip()
    if not text:
        return None
    if text.endswith(("Z", "z")):
        text = text[:-1] + "+00:00"
    # Jellyfin sends seven fractional digits; keep at most six.
    text = re.sub(r"(\.\d{6})\d+", r"\1", text)
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


@dataclass(slots=True)
class Game:
    """The facts about one game that the matcher needs."""

    kickoff: datetime
    team_name: str = ""
    team_long_name: str = ""
    team_abbr: str = ""
    opponent_name: str = ""
    opponent_long_name: str = ""
    opponent_abbr: str = ""
    venue: str = ""
    league: str = ""
    tv_network: str = ""
    state: str = ""

    @classmethod
    def from_teamtracker(cls, state: str, attributes: Mapping[str, Any]) -> Game | None:
        """Build a game from a TeamTracker sensor state and its attributes."""
        kickoff = parse_time(attributes.get("date"))
        if kickoff is None:
            return None

        def text(key: str) -> str:
            value = attributes.get(key)
            return str(value) if value else ""

        return cls(
            kickoff=kickoff,
            team_name=text("team_name"),
            team_long_name=text("team_long_name"),
            team_abbr=text("team_abbr"),
            opponent_name=text("opponent_name"),
            opponent_long_name=text("opponent_long_name"),
            opponent_abbr=text("opponent_abbr"),
            venue=text("venue"),
            league=text("league"),
            tv_network=text("tv_network"),
            state=str(state or "").upper(),
        )


@dataclass(slots=True)
class Program:
    """One Jellyfin Live TV program with its channel facts."""

    program_id: str
    name: str
    start: datetime
    end: datetime
    channel_id: str
    channel_name: str
    channel_number: str = ""
    overview: str = ""
    episode_title: str = ""

    @classmethod
    def from_jellyfin(cls, item: Mapping[str, Any]) -> Program | None:
        """Build a program from a Jellyfin /LiveTv/Programs item."""
        start = parse_time(item.get("StartDate"))
        end = parse_time(item.get("EndDate"))
        if start is None or end is None:
            return None
        return cls(
            program_id=str(item.get("Id") or ""),
            name=str(item.get("Name") or ""),
            start=start,
            end=end,
            channel_id=str(item.get("ChannelId") or ""),
            channel_name=str(item.get("ChannelName") or ""),
            channel_number=str(item.get("ChannelNumber") or ""),
            overview=str(item.get("Overview") or ""),
            episode_title=str(item.get("EpisodeTitle") or ""),
        )


@dataclass(slots=True)
class Candidate:
    """A scored program."""

    program: Program
    score: int
    reasons: list[str] = field(default_factory=list)
    # Only the kickoff time and a league word: used when nothing better exists.
    weak: bool = False

    def as_dict(self) -> dict[str, Any]:
        """Return a short summary for attributes and tool output."""
        return {
            "channel": self.program.channel_name,
            "channel_number": self.program.channel_number,
            "channel_id": self.program.channel_id,
            "program": self.program.name,
            "start": self.program.start.isoformat(),
            "score": self.score,
        }


@dataclass(slots=True)
class MatchResult:
    """The result of a match."""

    status: str
    best: Candidate | None = None
    alternatives: list[Candidate] = field(default_factory=list)

    @property
    def confidence(self) -> str | None:
        """Return high, medium or low for a match, else None."""
        if self.best is None:
            return None
        if self.best.score >= HIGH_SCORE:
            return "high"
        if self.best.score >= MEDIUM_SCORE:
            return "medium"
        return "low"

    def as_dict(self) -> dict[str, Any]:
        """Return the result as JSON-safe data."""
        data: dict[str, Any] = {"status": self.status}
        if self.best is not None:
            program = self.best.program
            data.update(
                {
                    "channel": program.channel_name,
                    "channel_number": program.channel_number,
                    "channel_id": program.channel_id,
                    "program_name": program.name,
                    "program_id": program.program_id,
                    "start": program.start.isoformat(),
                    "end": program.end.isoformat(),
                    "confidence": self.confidence,
                    "score": self.best.score,
                    "reasons": list(self.best.reasons),
                }
            )
        data["alternatives"] = [candidate.as_dict() for candidate in self.alternatives]
        return data


def parse_network_aliases(text: str | None) -> dict[str, str]:
    """Parse "CBS=KXYZ, NBC=KABC" into a mapping."""
    aliases: dict[str, str] = {}
    for part in (text or "").split(","):
        network, sep, channel = part.partition("=")
        if sep and network.strip() and channel.strip():
            aliases[network.strip().upper()] = channel.strip()
    return aliases


def parse_channel_list(text: str | None) -> list[str]:
    """Parse a comma-separated channel list."""
    return [part.strip() for part in (text or "").split(",") if part.strip()]


def _channel_matches(channel_name: str, wanted: str) -> bool:
    """Return True when a channel name matches a wanted name or call sign.

    A call sign ("KXYZ") matches "KXYZ-HD". A name matches when its words are
    the same set of words as the cleaned channel name, so "Metro 2 Sports"
    matches "USA: METRO SPORTS 2 [720p]" but "Metro Sports" does not.
    """
    wanted_clean = wanted.strip()
    if not wanted_clean:
        return False
    callsign = _CALLSIGN.fullmatch(wanted_clean.upper().split(" ")[0])
    if callsign and " " not in wanted_clean.strip():
        found = _CALLSIGN.search(channel_name.upper())
        return found is not None and found.group(1) == callsign.group(1)
    return set(normalize(clean_channel_name(channel_name)).split()) == set(
        normalize(wanted_clean).split()
    )


def network_channels(tv_network: str, aliases: Mapping[str, str]) -> list[str]:
    """Turn a TeamTracker tv_network value into channel names or call signs."""
    names: list[str] = []
    for part in re.split(r"[/,]", tv_network or ""):
        part = part.strip()
        if not part:
            continue
        alias = aliases.get(part.upper())
        if alias:
            names.append(alias)
        callsign = _CALLSIGN.search(part.upper())
        if callsign:
            names.append(callsign.group(1))
        else:
            names.append(re.sub(r"\(.*?\)", "", part).strip())
    return names


def score_program(
    game: Game,
    program: Program,
    network_names: Iterable[str],
    preferred: Iterable[str],
) -> Candidate | None:
    """Score one program, or return None when it cannot be the game."""
    name_norm = normalize(program.name)
    if not name_norm or any(name_norm.startswith(empty) for empty in EMPTY_PROGRAM_NAMES):
        return None

    raw = " ".join((program.name, program.episode_title, program.overview, program.channel_name))
    text = normalize(raw)
    title_text = normalize(" ".join((program.name, program.episode_title)))
    reasons: list[str] = []
    score = 0

    team_hit = any(
        _has_phrase(text, value) for value in (game.team_name, game.team_long_name) if value
    )
    opponent_hit = any(
        _has_phrase(text, value) for value in (game.opponent_name, game.opponent_long_name) if value
    )
    abbr_hits = sum(1 for abbr in (game.team_abbr, game.opponent_abbr) if _has_abbr(raw, abbr))

    offset = abs(program.start - game.kickoff)
    covers = program.start <= game.kickoff < program.end
    if offset <= CLOSE_START:
        score += 4
        reasons.append("start within 10 min")
    elif offset <= START_TOLERANCE:
        score += 3
        reasons.append("start within 30 min")
    elif covers and (team_hit or opponent_hit or abbr_hits == 2):
        score += 1
        reasons.append("airs over kickoff")
    else:
        return None

    if game.venue and _has_phrase(text, game.venue):
        score += 4
        reasons.append("venue")

    league_words = LEAGUE_WORDS.get(game.league.casefold(), (game.league.casefold(),))
    if any(word and _has_phrase(title_text, word) for word in league_words):
        score += 2
        reasons.append("league")

    if team_hit:
        score += 3
        reasons.append("team name")
    if opponent_hit:
        score += 2
        reasons.append("opponent name")
    if abbr_hits:
        score += 2 * abbr_hits
        reasons.append(f"abbreviations x{abbr_hits}")

    if any(_channel_matches(program.channel_name, name) for name in network_names):
        score += 3
        reasons.append("tv network")
    if any(_channel_matches(program.channel_name, name) for name in preferred):
        score += 2
        reasons.append("preferred channel")

    content = {"venue", "team name", "opponent name"}.intersection(reasons) or abbr_hits
    channel_signal = {"tv network", "preferred channel"}.intersection(reasons)
    weak = False
    if not content and not ("league" in reasons and channel_signal):
        # A program needs a venue or team signal, or a league word on an expected
        # channel. "FBI: Most Wanted" on the expected channel is not a game. A
        # league word at kickoff on another channel is kept as a weak candidate:
        # match_game uses it only when it is the one such program in the guide.
        if "league" not in reasons or offset > CLOSE_START:
            return None
        weak = True

    if name_norm.startswith("live "):
        score += 1
        reasons.append("live")

    if any(_has_phrase(title_text, word) for word in SIDE_SHOW_WORDS):
        score -= 6
        reasons.append("side show")
    if any(_has_phrase(text, word) for word in OTHER_LEVEL_WORDS):
        score -= 4
        reasons.append("other level")

    if weak:
        if {"side show", "other level"}.intersection(reasons):
            return None
        reasons.append("only league program at kickoff")
        score = min(score, MIN_SCORE)

    return Candidate(program=program, score=score, reasons=reasons, weak=weak)


_FEED_WORDS = {"hd", "fhd", "uhd", "sd", "4k", "east", "west", "1080p", "720p"}


def _channel_key(program: Program) -> str:
    """Return a channel identity that treats HD and SD feeds as one channel."""
    callsign = _CALLSIGN.search(program.channel_name.upper())
    if callsign:
        return callsign.group(1)
    words = normalize(clean_channel_name(program.channel_name)).split()
    return " ".join(word for word in words if word not in _FEED_WORDS)


def _sort_key(candidate: Candidate) -> tuple[int, int, int]:
    channel = candidate.program.channel_name.upper()
    quality = 1 if "1080" in channel or "HD" in channel else 0
    return (candidate.score, quality, -len(channel))


def match_game(
    game: Game,
    programs: Iterable[Program],
    *,
    horizon: datetime | None,
    network_aliases: Mapping[str, str] | None = None,
    preferred_channels: Iterable[str] = DEFAULT_PREFERRED_CHANNELS,
) -> MatchResult:
    """Pick the best program for a game."""
    if game.state in {"POST", "BYE", "NOT_FOUND"}:
        return MatchResult(status=STATUS_NO_GAME)

    aliases = DEFAULT_NETWORK_ALIASES if network_aliases is None else network_aliases
    network_names = network_channels(game.tv_network, aliases)
    preferred = list(preferred_channels)

    candidates: list[Candidate] = []
    seen: set[tuple[str, str]] = set()
    for program in programs:
        key = (program.channel_id, program.program_id)
        if key in seen:
            continue
        seen.add(key)
        candidate = score_program(game, program, network_names, preferred)
        if candidate is None:
            continue
        _LOGGER.debug(
            "Candidate %s on %s scored %s (%s)",
            program.name,
            program.channel_name,
            candidate.score,
            ", ".join(candidate.reasons),
        )
        candidates.append(candidate)

    candidates.sort(key=_sort_key, reverse=True)
    good = [c for c in candidates if not c.weak and c.score >= MIN_SCORE]
    if not good:
        weak = [c for c in candidates if c.weak]
        if weak and len({_channel_key(c.program) for c in weak}) == 1:
            _LOGGER.debug(
                "Only %s on %s has the league at kickoff for %s",
                weak[0].program.name,
                weak[0].program.channel_name,
                game.team_name,
            )
            return MatchResult(status=STATUS_MATCH, best=weak[0])
    if good:
        best = good[0]
        _LOGGER.debug(
            "Picked %s on %s for %s (score %s)",
            best.program.name,
            best.program.channel_name,
            game.team_name,
            best.score,
        )
        return MatchResult(status=STATUS_MATCH, best=best, alternatives=good[1:4])

    if horizon is None or horizon < game.kickoff + START_TOLERANCE:
        _LOGGER.debug("Kickoff for %s is past the guide horizon %s", game.team_name, horizon)
        return MatchResult(status=STATUS_BEYOND_HORIZON)
    return MatchResult(status=STATUS_NONE)
