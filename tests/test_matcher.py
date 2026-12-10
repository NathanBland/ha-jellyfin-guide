"""Unit tests for the pure matcher."""

from __future__ import annotations

from datetime import UTC, datetime

from custom_components.jellyfin_guide.matcher import (
    STATUS_BEYOND_HORIZON,
    STATUS_MATCH,
    STATUS_NO_GAME,
    STATUS_NONE,
    Game,
    Program,
    _channel_matches,
    clean_channel_name,
    match_game,
    network_channels,
    parse_channel_list,
    parse_network_aliases,
    parse_time,
)

from .fixtures import (
    ESPN_PLUS_ATTRS,
    ESPN_PLUS_PROGRAMS,
    GLACIERS_ATTRS,
    GLACIERS_PROGRAMS,
    NETWORK_ALIASES,
    PEAKS_ATTRS,
    PEAKS_PROGRAMS,
    PREFERRED_CHANNELS,
    program,
)

HORIZON = datetime(2026, 12, 13, 5, 30, tzinfo=UTC)


def _match(game, programs, **kwargs):
    kwargs.setdefault("network_aliases", parse_network_aliases(NETWORK_ALIASES))
    kwargs.setdefault("preferred_channels", parse_channel_list(PREFERRED_CHANNELS))
    return match_game(game, programs, **kwargs)


def test_no_defaults_tied_to_a_market() -> None:
    game = _game(PEAKS_ATTRS)
    result = match_game(game, _programs(PEAKS_PROGRAMS), horizon=HORIZON)
    assert result.best is not None
    assert "preferred channel" not in result.best.reasons


def _programs(items):
    return [Program.from_jellyfin(item) for item in items]


def _game(attrs, state="PRE"):
    game = Game.from_teamtracker(state, attrs)
    assert game is not None
    return game


def test_parse_time_handles_jellyfin_and_teamtracker_formats() -> None:
    assert parse_time("2026-12-11T03:00Z") == datetime(2026, 12, 11, 3, tzinfo=UTC)
    assert parse_time("2026-12-11T03:00:00.0000000Z") == datetime(2026, 12, 11, 3, tzinfo=UTC)
    assert parse_time("nonsense") is None
    assert parse_time(None) is None


def test_peaks_away_game_picks_summit() -> None:
    result = _match(_game(PEAKS_ATTRS), _programs(PEAKS_PROGRAMS), horizon=HORIZON)
    assert result.status == STATUS_MATCH
    assert result.best is not None
    assert result.best.program.channel_name == "USA: SUMMIT SPORTS [720p]"
    assert result.best.program.channel_number == "9120"
    assert result.best.program.name == "Live: NBA Basketball"
    assert result.confidence == "high"
    alternatives = [c.program.channel_name for c in result.alternatives]
    assert "USA: NBC SPORTS HARBOR [1080p]" in alternatives
    assert all("COASTAL" not in name for name in alternatives)


def test_glaciers_home_game_picks_kxaa_not_pregame() -> None:
    result = _match(_game(GLACIERS_ATTRS), _programs(GLACIERS_PROGRAMS), horizon=HORIZON)
    assert result.status == STATUS_MATCH
    assert result.best is not None
    assert result.best.program.channel_name == "KXAA-HD"
    assert result.best.program.name == "Live: NHL Hockey"
    assert "tv network" in result.best.reasons
    data = result.as_dict()
    assert data["channel_number"] == "20.1"
    assert data["start"] == "2026-12-13T02:00:00+00:00"
    assert all(alt["program"] != "Glaciers Live! Pregame Show" for alt in data["alternatives"])


def test_espn_plus_placeholder_matches_by_abbreviation_and_skips_college() -> None:
    college = program(
        "ESPN+ 316",
        "17495",
        "NCAA Men`s Basketball: RVR vs LKS NMU vs. EMU",
        "2026-12-11T02:30",
        "2026-12-11T05:30",
    )
    result = _match(
        _game(ESPN_PLUS_ATTRS), _programs([college, *ESPN_PLUS_PROGRAMS]), horizon=HORIZON
    )
    assert result.status == STATUS_MATCH
    assert result.best is not None
    assert result.best.program.channel_name == "ESPN+ 311"


def test_beyond_horizon_is_unknown_and_inside_horizon_is_none() -> None:
    miners = _game(
        {
            "date": "2026-12-13T18:00Z",
            "team_name": "Miners",
            "opponent_name": "Comets",
            "venue": "Riverside Stadium",
            "league": "NFL",
            "tv_network": "CBS",
        }
    )
    assert _match(miners, [], horizon=HORIZON).status == STATUS_BEYOND_HORIZON
    assert _match(miners, [], horizon=None).status == STATUS_BEYOND_HORIZON
    later = datetime(2026, 12, 14, 6, tzinfo=UTC)
    assert _match(miners, [], horizon=later).status == STATUS_NONE


def test_finished_game_has_no_match() -> None:
    result = _match(_game(PEAKS_ATTRS, state="POST"), _programs(PEAKS_PROGRAMS), horizon=HORIZON)
    assert result.status == STATUS_NO_GAME


def test_cbs_network_alias_prefers_local_affiliate() -> None:
    attrs = {
        "date": "2026-12-13T18:00Z",
        "team_name": "Miners",
        "team_abbr": "SMN",
        "opponent_name": "Comets",
        "opponent_abbr": "NCO",
        "venue": "Riverside Stadium",
        "league": "NFL",
        "tv_network": "CBS",
    }
    items = [
        program(
            "KXCC-TV",
            "4.1",
            "NFL Football",
            "2026-12-13T18:05",
            "2026-12-13T21:30",
            "Summit City Miners at New City Comets. From Riverside Stadium.",
        ),
        program(
            "USA: NFL REDZONE (LOWER) (F) [1080p]",
            "9300",
            "NFL RedZone",
            "2026-12-13T18:00",
            "2026-12-13T23:00",
        ),
    ]
    result = _match(_game(attrs), _programs(items), horizon=datetime(2026, 12, 14, tzinfo=UTC))
    assert result.best is not None
    assert result.best.program.channel_name == "KXCC-TV"


def test_network_channels_and_channel_matching() -> None:
    aliases = parse_network_aliases("CBS=KXCC, NBC = KXDD ,bad")
    assert aliases == {"CBS": "KXCC", "NBC": "KXDD"}
    names = network_channels("ESPN+/MNMT2/Summit 2 Sports/KXAA-TV (My20)/CBS", aliases)
    assert "KXAA" in names and "KXCC" in names and "Summit 2 Sports" in names
    assert _channel_matches("KXAA-HD", "KXAA")
    assert not _channel_matches("KXAA-HD", "KXCC")
    assert _channel_matches("USA: SUMMIT SPORTS 2 [720p]", "Summit 2 Sports")
    assert not _channel_matches("USA: SUMMIT SPORTS 2 [720p]", "Summit Sports")
    assert _channel_matches("USA: SUMMIT SPORTS [720p]", "Summit Sports")
    assert clean_channel_name("USA: NFL REDZONE (LOWER) (F) [1080p]") == "NFL REDZONE (LOWER)"


def test_expected_channel_without_sport_is_not_a_match() -> None:
    items = [
        program("KXAA-HD", "20.1", "FBI: Most Wanted", "2026-12-13T02:00", "2026-12-13T03:00"),
        program(
            "USA: SUMMIT SPORTS [720p]",
            "9120",
            "Live: NHL Hockey",
            "2026-12-13T02:00",
            "2026-12-13T04:30",
        ),
    ]
    result = _match(_game(GLACIERS_ATTRS), _programs(items), horizon=HORIZON)
    assert result.best is not None
    assert result.best.program.channel_name == "USA: SUMMIT SPORTS [720p]"
    assert result.alternatives == []


def _league_only(channel: str, number: str, name: str = "Live: NBA Basketball") -> dict:
    return program(channel, number, name, "2026-12-11T03:00", "2026-12-11T05:30")


def _bare_game():
    attrs = {**PEAKS_ATTRS, "venue": "", "tv_network": None}
    return _game(attrs)


def test_league_word_at_kickoff_on_one_channel_is_a_low_match() -> None:
    programs = _programs(
        [
            _league_only("USA: CANYON SPORTS [720p]", "500"),
            _league_only("USA: CANYON SPORTS HD [1080p]", "501"),
        ]
    )
    result = match_game(_bare_game(), programs, horizon=HORIZON)
    assert result.status == STATUS_MATCH
    assert result.confidence == "low"
    assert "only league program at kickoff" in result.best.reasons


def test_league_word_at_kickoff_on_two_channels_is_no_match() -> None:
    programs = _programs(
        [
            _league_only("USA: CANYON SPORTS [720p]", "500"),
            _league_only("USA: PRAIRIE SPORTS [720p]", "600"),
        ]
    )
    assert match_game(_bare_game(), programs, horizon=HORIZON).status == STATUS_NONE


def test_league_only_fallback_skips_shows_and_other_levels() -> None:
    for name in ("FBI: Most Wanted", "NBA Basketball Pregame", "NCAA Basketball"):
        programs = _programs([_league_only("USA: CANYON SPORTS [720p]", "500", name)])
        assert match_game(_bare_game(), programs, horizon=HORIZON).status == STATUS_NONE


def test_strong_candidate_beats_league_only_fallback() -> None:
    programs = _programs(
        [
            _league_only("USA: CANYON SPORTS [720p]", "500"),
            program(
                "USA: PRAIRIE SPORTS [720p]",
                "600",
                "Live: Peaks at Herons",
                "2026-12-11T03:00",
                "2026-12-11T05:30",
            ),
        ]
    )
    result = match_game(_bare_game(), programs, horizon=HORIZON)
    assert result.best.program.channel_number == "600"
