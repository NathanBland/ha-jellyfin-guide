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


def test_every_form_field_has_a_label_and_description() -> None:
    from custom_components.jellyfin_guide.config_flow import (
        _connection_schema,
        _settings_schema,
    )
    from custom_components.jellyfin_guide.team_map import TeamMap

    strings = json.loads((ROOT / "strings.json").read_text())
    settings = _settings_schema({}, TeamMap.load())
    schemas = {
        ("config", "user"): _connection_schema(),
        ("config", "reconfigure"): _connection_schema("http://jellyfin.test:8096"),
        ("config", "teams"): settings,
        ("options", "init"): settings,
    }
    for (section, step_id), schema in schemas.items():
        step = strings[section]["step"][step_id]
        for key in schema.schema:
            assert str(key) in step["data"], (step_id, str(key))
            if step_id != "reconfigure":
                assert str(key) in step.get("data_description", {}), (step_id, str(key))
    for key in ("preferred_channels", "network_aliases", "channel_names"):
        for step in (strings["config"]["step"]["teams"], strings["options"]["step"]["init"]):
            assert step["data"][key].endswith("(optional)")
