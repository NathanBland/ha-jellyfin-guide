"""strings.json and the English translation must stay identical."""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).parent.parent / "custom_components" / "jellyfin_guide"


def test_strings_match_english_translation() -> None:
    strings = json.loads((ROOT / "strings.json").read_text())
    english = json.loads((ROOT / "translations" / "en.json").read_text())
    assert strings == english


def test_every_flow_step_has_strings() -> None:
    strings = json.loads((ROOT / "strings.json").read_text())
    assert set(strings["config"]["step"]) == {"user", "teams", "reconfigure", "reauth_confirm"}
    assert set(strings["options"]["step"]) == {"init"}
