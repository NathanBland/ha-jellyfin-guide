"""Tests for the built-in team map and its data file."""

from __future__ import annotations

import json
import re

import pytest

from custom_components.jellyfin_guide.team_map import (
    CONFIDENCE_LEVELS,
    DATA_FILE,
    TeamChannels,
    TeamMap,
    combine,
)

from .fixtures import FAKE_TEAM_MAP

TEAM_COUNTS = {"mlb": 30, "nba": 30, "nhl": 32, "nfl": 32}
NETWORKS = {"CBS", "NBC", "ABC", "FOX", "CW"}
CALLSIGN = re.compile(r"^[KW][A-Z]{2,3}$")


@pytest.fixture(scope="module")
def raw() -> dict:
    return json.loads(DATA_FILE.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def team_map() -> TeamMap:
    return TeamMap.load()


def test_data_file_schema(raw: dict) -> None:
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", raw["as_of"])
    assert raw["schema"] == 1
    for source in raw["sources"].values():
        assert source["url"].startswith("https://")
        assert source["title"]
    for key, market in raw["markets"].items():
        assert re.fullmatch(r"[a-z_]+", key)
        assert market["name"]
        assert market["country"] in {"US", "CA"}
        assert market["confidence"] in CONFIDENCE_LEVELS
        assert set(market["affiliates"]) <= NETWORKS
        assert all(CALLSIGN.match(call) for call in market["affiliates"].values())
        assert set(market["sources"]) <= set(raw["sources"])
        if market["confidence"] != "unknown":
            assert market["affiliates"]
    assert set(raw["teams"]) == set(TEAM_COUNTS)
    for league, teams in raw["teams"].items():
        assert len(teams) == TEAM_COUNTS[league]
        for abbr, team in teams.items():
            assert abbr == abbr.upper()
            assert team["name"]
            assert team["market"] in raw["markets"]
            assert team["confidence"] in CONFIDENCE_LEVELS
            assert set(team["sources"]) <= set(raw["sources"])
            assert set(team.get("networks", [])) <= NETWORKS
            assert all(isinstance(channel, str) and channel for channel in team["channels"])
            if team["confidence"] != "unknown":
                assert team["sources"]
                assert team["channels"] or team.get("networks")


def test_us_markets_have_all_five_networks(raw: dict) -> None:
    for market in raw["markets"].values():
        if market["country"] == "US":
            assert set(market["affiliates"]) == NETWORKS, market["name"]


@pytest.fixture
def fake_map() -> TeamMap:
    return TeamMap(FAKE_TEAM_MAP)


def test_every_team_in_the_data_file_resolves(raw: dict, team_map: TeamMap) -> None:
    for league, teams in raw["teams"].items():
        for abbr, entry in teams.items():
            team = team_map.lookup(league.upper(), abbr.lower())
            assert team is not None
            assert team.market == entry["market"]
            for network in entry.get("networks", []):
                if network in team.aliases:
                    assert team.aliases[network] in team.channels


def test_lookup_regional_team(fake_map: TeamMap) -> None:
    team = fake_map.lookup("NBA", "smn")
    assert team is not None
    assert team.market == "summit_city"
    assert team.market_name == "Summit City"
    assert team.channels == ("Summit Sports", "KSTV")
    assert team.aliases["CBS"] == "KSCB"
    assert team.aliases["FOX"] == "KSFX"


def test_lookup_nfl_uses_the_conference_network_affiliate(fake_map: TeamMap) -> None:
    afc = fake_map.lookup("nfl", "SMN")
    nfc = fake_map.lookup("nfl", "HC")
    assert afc is not None and nfc is not None
    assert afc.channels == ("KSCB",)
    assert nfc.channels == ("KHFX",)


def test_home_market_replaces_aliases(fake_map: TeamMap) -> None:
    team = fake_map.lookup("nfl", "SMN", home_market="harbor_city")
    assert team is not None
    assert team.market == "harbor_city"
    assert team.aliases["CBS"] == "KHCB"
    assert team.channels == ("KHCB",)
    # An unknown market falls back to the team's own.
    own = fake_map.lookup("nfl", "SMN", home_market="team_market")
    assert own is not None and own.market == "summit_city"


def test_unknown_team_and_league(fake_map: TeamMap) -> None:
    assert fake_map.lookup("nba", "XYZ") is None
    assert fake_map.lookup("mls", "SMN") is None
    assert fake_map.lookup(None, None) is None


def test_markets_are_sorted_by_name(team_map: TeamMap, fake_map: TeamMap) -> None:
    names = [name for _key, name in team_map.markets()]
    assert names == sorted(names, key=str.casefold)
    assert fake_map.markets() == [("harbor_city", "Harbor City"), ("summit_city", "Summit City")]


def test_combine_adds_channels_and_overrides_aliases() -> None:
    mapped = TeamChannels(
        league="nba",
        abbr="AAA",
        channels=("Metro Sports", "KXAA"),
        aliases={"CBS": "KXCC", "NBC": "KXDD"},
    )
    channels, aliases = combine(mapped, ["kxaa", "Extra Sports"], {"cbs": "KXZZ", "MY": "KXMM"})
    assert channels == ["Metro Sports", "KXAA", "Extra Sports"]
    assert aliases == {"CBS": "KXZZ", "NBC": "KXDD", "MY": "KXMM"}


def test_combine_without_map_uses_user_values() -> None:
    assert combine(None, ["KXAA"], {"CBS": "KXCC"}) == (["KXAA"], {"CBS": "KXCC"})
