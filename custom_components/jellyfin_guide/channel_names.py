"""Turn IPTV channel names into short display names."""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, replace

_REGION = re.compile(r"^([A-Z]{2,3})\s*[:|]\s*")
_QUALITY_TAG = re.compile(
    r"[\[(](\d{3,4}[pi]|[48]K|F?HD|SD|UHD|H\.?26[45]|HEVC)[\])]", re.IGNORECASE
)
_QUALITY_SUFFIX = re.compile(r"[\s-]+(F?HD|SD|UHD|\d{3,4}[pi])$", re.IGNORECASE)
_CALL_SIGN = re.compile(r"^[KW][A-Z]{2,3}$")
_ACRONYMS = frozenset(
    "NBC CBS ABC FOX TNT TBS USA AMC ALT BTN SEC ACC NFL NBA NHL MLB MSG TSN CNBC WGN".split()
)
_ACRONYM_PREFIXES = ("ESPN", "NBCS", "HBO")


@dataclass(frozen=True, slots=True)
class ChannelName:
    """A channel's display name and what was taken off the raw name."""

    display: str
    raw: str
    region: str | None = None
    quality: str | None = None


def _keep_upper(word: str) -> bool:
    letters = re.sub(r"[^A-Za-z0-9]", "", word)
    return (
        len(letters) <= 2
        or bool(_CALL_SIGN.match(letters))
        or letters in _ACRONYMS
        or letters.startswith(_ACRONYM_PREFIXES)
        or any(char.isdigit() for char in letters)
    )


def _title(text: str) -> str:
    if text != text.upper():
        return text
    return " ".join(word if _keep_upper(word) else word.capitalize() for word in text.split(" "))


def parse_channel_name(raw: str | None) -> ChannelName:
    """Split a raw channel name into a display name, region and quality."""
    raw = raw or ""
    text = raw.strip()
    region = quality = None
    if match := _REGION.match(text):
        region = match.group(1)
        text = text[match.end() :]
    if match := _QUALITY_TAG.search(text):
        quality = match.group(1)
    text = _QUALITY_TAG.sub(" ", text)
    text = re.sub(r"\s+", " ", text).strip()
    if match := _QUALITY_SUFFIX.search(text):
        quality = quality or match.group(1)
        text = text[: match.start()]
    text = re.sub(r"\s+", " ", text).strip()
    if not text:
        return ChannelName(display=raw, raw=raw, region=region, quality=quality)
    return ChannelName(display=_title(text), raw=raw, region=region, quality=quality)


def parse_name_overrides(text: str | None) -> dict[str, str]:
    """Parse "raw name=Display" pairs, one per line or comma-separated."""
    overrides: dict[str, str] = {}
    for part in re.split(r"[\n,]", text or ""):
        key, sep, value = part.partition("=")
        if sep and key.strip() and value.strip():
            overrides[key.strip().casefold()] = value.strip()
    return overrides


def display_name(
    raw: str | None, channel_id: str | None = None, overrides: Mapping[str, str] | None = None
) -> ChannelName:
    """Return the channel name to show, with any override applied."""
    name = parse_channel_name(raw)
    for key in (channel_id, raw):
        if key and overrides and (value := overrides.get(key.strip().casefold())):
            return replace(name, display=value)
    return name
