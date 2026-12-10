"""Static checks on the integration files."""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).parents[1]
INTEGRATION = ROOT / "custom_components" / "jellyfin_guide"


def test_manifest() -> None:
    manifest = json.loads((INTEGRATION / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["domain"] == "jellyfin_guide"
    assert manifest["config_flow"] is True
    assert manifest["iot_class"] == "local_polling"
    assert "version" in manifest


def test_translations_match_strings() -> None:
    strings = json.loads((INTEGRATION / "strings.json").read_text(encoding="utf-8"))
    english = json.loads((INTEGRATION / "translations" / "en.json").read_text(encoding="utf-8"))
    assert english == strings


def test_client_only_uses_get_and_never_touches_recordings() -> None:
    source = (INTEGRATION / "jellyfin.py").read_text(encoding="utf-8")
    assert "session.get(" in source
    for forbidden in (".post(", ".put(", ".delete(", "/Timers", "/Recordings", "SeriesTimers"):
        assert forbidden not in source
