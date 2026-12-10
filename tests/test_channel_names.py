"""Tests for channel display names."""

from __future__ import annotations

import pytest

from custom_components.jellyfin_guide.channel_names import (
    display_name,
    parse_channel_name,
    parse_name_overrides,
)


@pytest.mark.parametrize(
    ("raw", "display"),
    [
        ("USA: SUMMIT SPORTS [720p]", "Summit Sports"),
        ("KXAA-HD", "KXAA"),
        ("USA: NBC SPORTS RIVER VALLEY [1080p]", "NBC Sports River Valley"),
        ("USA: FOX SPORTS 1 [1080p]", "FOX Sports 1"),
        ("USA: ESPN2 HD", "ESPN2"),
        ("UK: HARBOR SPORTS MAIN EVENT FHD", "Harbor Sports Main Event"),
        ("CBS 4.1", "CBS 4.1"),
    ],
)
def test_display_names(raw: str, display: str) -> None:
    assert parse_channel_name(raw).display == display


def test_region_and_quality_are_kept() -> None:
    name = parse_channel_name("USA: SUMMIT SPORTS [720p]")
    assert (name.region, name.quality, name.raw) == ("USA", "720p", "USA: SUMMIT SPORTS [720p]")
    assert parse_channel_name("KXAA-HD").quality == "HD"
    assert parse_channel_name("UK: HARBOR SPORTS MAIN EVENT FHD").region == "UK"
    plain = parse_channel_name("CBS 4.1")
    assert (plain.region, plain.quality) == (None, None)


def test_mixed_case_and_odd_names() -> None:
    assert parse_channel_name("Canyon Sports North (HD)").display == "Canyon Sports North"
    assert parse_channel_name("USA: [720p]").display == "USA: [720p]"
    assert parse_channel_name(None).display == ""
    assert parse_channel_name("US| WGN PRAIRIE (H.265)").display == "WGN Prairie"


def test_overrides_by_raw_name_or_channel_id() -> None:
    overrides = parse_name_overrides(
        "usa: summit sports [720p]=Summit\nch-20=Channel 20, broken line"
    )
    assert display_name("USA: SUMMIT SPORTS [720p]", "x", overrides).display == "Summit"
    named = display_name("KXAA-HD", "ch-20", overrides)
    assert (named.display, named.quality) == ("Channel 20", "HD")
    assert display_name("KXAA-HD", "other", overrides).display == "KXAA"
