"""Fictional guide data shaped like a real Jellyfin Live TV guide."""

from __future__ import annotations

from typing import Any


def program(
    channel: str,
    number: str,
    name: str,
    start: str,
    end: str,
    overview: str = "",
    channel_id: str | None = None,
) -> dict[str, Any]:
    cid = channel_id or f"ch-{number}"
    return {
        "Id": f"p-{cid}-{start}",
        "Name": name,
        "Overview": overview,
        "StartDate": f"{start}:00.0000000Z",
        "EndDate": f"{end}:00.0000000Z",
        "ChannelId": cid,
        "ChannelName": channel,
        "ChannelNumber": number,
    }


ALT = "USA: SUMMIT SPORTS [720p]"
NBCSBA = "USA: NBC SPORTS HARBOR [1080p]"

PEAKS_ATTRS = {
    "date": "2026-12-11T03:00Z",
    "event_name": "SPK @ HC",
    "team_name": "Peaks",
    "team_long_name": "Summit Peaks",
    "team_abbr": "SMN",
    "opponent_name": "Herons",
    "opponent_long_name": "Harbor City Herons",
    "opponent_abbr": "HC",
    "venue": "Bayfront Center",
    "league": "NBA",
    "tv_network": None,
}

PEAKS_PROGRAMS = [
    program(ALT, "9120", "Live: Peaks Live!", "2026-12-11T02:00", "2026-12-11T03:00"),
    program(
        NBCSBA,
        "9176",
        "Live: Herons Pregame Live",
        "2026-12-11T02:00",
        "2026-12-11T03:00",
        "Pregame analysis of the Herons and their opponents.",
    ),
    program(
        "KXBB-DT",
        "2.1",
        "Summit Football Playbook",
        "2026-12-11T02:30",
        "2026-12-11T03:00",
        "Summit Football Playbook takes fans inside the team.",
    ),
    program(
        ALT,
        "9120",
        "Live: NBA Basketball",
        "2026-12-11T03:00",
        "2026-12-11T05:30",
        "From Bayfront Center in Harbor City.",
    ),
    program(
        NBCSBA,
        "9176",
        "Live: NBA Basketball",
        "2026-12-11T03:00",
        "2026-12-11T05:30",
        "From Bayfront Center in Harbor City.",
    ),
    program(
        "USA: NBC HARBOR [720p]",
        "9131",
        "Live: NBA Basketball",
        "2026-12-11T03:00",
        "2026-12-11T05:30",
        "From Bayfront Center in Harbor City.",
    ),
    program(
        "USA: COASTAL SPORTSNET [1080p]",
        "9149",
        "Live: NBA Basketball",
        "2026-12-11T03:00",
        "2026-12-11T05:30",
        "From Coastal Arena in Port Royal.",
    ),
    program(
        "ESPN+ 316",
        "17495",
        "NCAA Men`s Basketball: RVR vs LKS NMU vs. EMU",
        "2026-12-11T03:00",
        "2026-12-11T06:00",
        "US (ESPN+ 316): NCAA Men`s Basketball: RVR vs. LKS",
    ),
    program(
        "ESPN+ 225",
        "17404",
        "Event ended",
        "2026-12-11T03:00",
        "2026-12-11T09:00",
        "US (ESPN+ 225): NCAA Men`s Basketball: BRK vs. FRT",
    ),
    program(ALT, "9120", "Live: Peaks Postgame Live", "2026-12-11T05:30", "2026-12-11T06:15"),
]

GLACIERS_ATTRS = {
    "date": "2026-12-13T02:00Z",
    "event_name": "RVR @ SGL",
    "team_name": "Glaciers",
    "team_long_name": "Summit Glaciers",
    "team_abbr": "SGL",
    "opponent_name": "Rivermen",
    "opponent_long_name": "River City Rivermen",
    "opponent_abbr": "RVR",
    "venue": "Summit Arena",
    "league": "NHL",
    "tv_network": "ESPN+/RSN2/Summit 2 Sports/KXAA-TV (My20)/RSN",
}

GLACIERS_PROGRAMS = [
    program(
        "KXAA-HD", "20.1", "Glaciers Live! Pregame Show", "2026-12-13T01:30", "2026-12-13T02:00"
    ),
    program(
        "KXAA-HD",
        "20.1",
        "Live: NHL Hockey",
        "2026-12-13T02:00",
        "2026-12-13T04:30",
        "From Summit Arena in Summit City.",
    ),
    program("KXCC-TV", "4.1", "CBS Summit at 5PM", "2026-12-13T00:00", "2026-12-13T01:00"),
    program(
        "KXAA-HD",
        "20.1",
        "Glaciers Live! Post Game Show",
        "2026-12-13T04:30",
        "2026-12-13T05:00",
    ),
]

ESPN_PLUS_ATTRS = {
    **GLACIERS_ATTRS,
    "date": "2026-12-11T02:30Z",
    "team_name": "Rivermen",
    "team_long_name": "River City Rivermen",
    "team_abbr": "RVR",
    "opponent_name": "Loons",
    "opponent_long_name": "Lakeshore Loons",
    "opponent_abbr": "LKS",
    "venue": "Lakeshore Arena",
    "tv_network": "ESPN+",
}

ESPN_PLUS_PROGRAMS = [
    program(
        "ESPN+ 311",
        "17490",
        "MTN vs PIN RVR vs. LKS",
        "2026-12-11T02:30",
        "2026-12-11T05:30",
        "MTN vs PIN RVR vs. LKS. League: NHL.",
    ),
]

# Option values a user in the fictional market would enter.
PREFERRED_CHANNELS = "Summit Sports, Summit Sports 2, KXAA, KXCC"
NETWORK_ALIASES = "CBS=KXCC, NBC=KXDD, ABC=KXEE, FOX=KXFF, CW=KXBB"

# A made-up team map in the shape of data/teams.json.
FAKE_TEAM_MAP = {
    "as_of": "2026-01-01",
    "schema": 1,
    "sources": {"fake": {"title": "Made-up source", "url": "https://example.com/teams"}},
    "markets": {
        "summit_city": {
            "name": "Summit City",
            "country": "US",
            "affiliates": {
                "CBS": "KSCB",
                "NBC": "KSNB",
                "ABC": "KSAB",
                "FOX": "KSFX",
                "CW": "KSCW",
            },
            "sources": ["fake"],
            "confidence": "likely",
        },
        "harbor_city": {
            "name": "Harbor City",
            "country": "US",
            "affiliates": {
                "CBS": "KHCB",
                "NBC": "KHNB",
                "ABC": "KHAB",
                "FOX": "KHFX",
                "CW": "KHCW",
            },
            "sources": ["fake"],
            "confidence": "likely",
        },
    },
    "teams": {
        "nba": {
            "SMN": {
                "name": "Summit Peaks",
                "market": "summit_city",
                "channels": ["Summit Sports", "KSTV"],
                "sources": ["fake"],
                "confidence": "likely",
            }
        },
        "nfl": {
            "SMN": {
                "name": "Summit Miners",
                "market": "summit_city",
                "channels": [],
                "networks": ["CBS"],
                "sources": ["fake"],
                "confidence": "likely",
            },
            "HC": {
                "name": "Harbor City Herons",
                "market": "harbor_city",
                "channels": [],
                "networks": ["FOX"],
                "sources": ["fake"],
                "confidence": "likely",
            },
        },
    },
}
