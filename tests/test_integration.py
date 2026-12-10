"""Home Assistant tests for setup, sensors, config flow and LLM tools."""

from __future__ import annotations

from datetime import UTC, datetime
from unittest.mock import AsyncMock, patch

import pytest
from homeassistant import config_entries
from homeassistant.const import CONF_API_KEY, CONF_URL, STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import llm
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.jellyfin_guide.const import (
    CONF_NETWORK_ALIASES,
    CONF_PREFERRED_CHANNELS,
    CONF_TEAMS,
    DOMAIN,
    LLM_API_ID,
)
from custom_components.jellyfin_guide.jellyfin import JellyfinAuthError, JellyfinError

from .fixtures import (
    GLACIERS_ATTRS,
    GLACIERS_PROGRAMS,
    NETWORK_ALIASES,
    PEAKS_ATTRS,
    PEAKS_PROGRAMS,
    PREFERRED_CHANNELS,
)

CLIENT = "custom_components.jellyfin_guide.jellyfin.JellyfinGuideClient"
HORIZON = datetime(2026, 12, 13, 5, 30, tzinfo=UTC)
TEAMS = ["sensor.peaks", "sensor.miners", "sensor.glaciers"]
CHANNELS = [
    {"Name": "USA: SUMMIT SPORTS [720p]", "Number": "9120", "Id": "ch-9120"},
    {"Name": "USA: SUMMIT SPORTS 2 [720p]", "Number": "9121", "Id": "ch-9121"},
    {"Name": "KXAA-HD", "Number": "20.1", "Id": "ch-20.1"},
]


async def _programs(**kwargs):
    min_start = kwargs.get("min_start")
    if min_start is None:
        return [*PEAKS_PROGRAMS, *GLACIERS_PROGRAMS]
    if min_start < datetime(2026, 12, 11, 12, tzinfo=UTC):
        return PEAKS_PROGRAMS
    if min_start < datetime(2026, 12, 13, 12, tzinfo=UTC):
        return GLACIERS_PROGRAMS
    return []


def _set_teams(hass: HomeAssistant) -> None:
    hass.states.async_set("sensor.peaks", "PRE", PEAKS_ATTRS)
    hass.states.async_set("sensor.glaciers", "PRE", GLACIERS_ATTRS)
    hass.states.async_set(
        "sensor.miners",
        "PRE",
        {
            "date": "2026-12-13T18:00Z",
            "team_name": "Miners",
            "opponent_name": "Comets",
            "venue": "Riverside Stadium",
            "league": "NFL",
            "tv_network": "CBS",
            "event_name": "SMN @ NCO",
        },
    )


def _entry() -> MockConfigEntry:
    return MockConfigEntry(
        domain=DOMAIN,
        unique_id="server-1",
        data={CONF_URL: "http://jellyfin.test:8096", CONF_API_KEY: "test-key"},
        options={
            CONF_TEAMS: TEAMS,
            CONF_PREFERRED_CHANNELS: PREFERRED_CHANNELS,
            CONF_NETWORK_ALIASES: NETWORK_ALIASES,
        },
    )


@pytest.fixture
def mock_client():
    with (
        patch(f"{CLIENT}.async_get_guide_horizon", AsyncMock(return_value=HORIZON)) as horizon,
        patch(f"{CLIENT}.async_get_programs", AsyncMock(side_effect=_programs)) as programs,
        patch(f"{CLIENT}.async_get_channels", AsyncMock(return_value=CHANNELS)) as channels,
        patch(
            f"{CLIENT}.async_get_server_info",
            AsyncMock(return_value={"Id": "server-1", "ServerName": "Home Jellyfin"}),
        ) as info,
    ):
        yield {"horizon": horizon, "programs": programs, "channels": channels, "info": info}


async def _setup(hass: HomeAssistant) -> MockConfigEntry:
    _set_teams(hass)
    entry = _entry()
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def test_sensors_report_channels(hass: HomeAssistant, mock_client) -> None:
    await _setup(hass)

    peaks = hass.states.get("sensor.jellyfin_next_channel_peaks")
    assert peaks is not None
    assert peaks.state == "USA: SUMMIT SPORTS [720p]"
    assert peaks.attributes["channel_number"] == "9120"
    assert peaks.attributes["program_name"] == "Live: NBA Basketball"
    assert peaks.attributes["confidence"] == "high"
    assert peaks.attributes["start"] == "2026-12-11T03:00:00+00:00"
    assert peaks.attributes["match_status"] == "match"

    glaciers = hass.states.get("sensor.jellyfin_next_channel_glaciers")
    assert glaciers.state == "KXAA-HD"
    assert glaciers.attributes["channel_number"] == "20.1"

    miners = hass.states.get("sensor.jellyfin_next_channel_miners")
    assert miners.state == STATE_UNKNOWN
    assert miners.attributes["match_status"] == "beyond_horizon"


async def test_no_match_inside_horizon_is_none(hass: HomeAssistant, mock_client) -> None:
    mock_client["horizon"].return_value = datetime(2026, 12, 20, tzinfo=UTC)
    await _setup(hass)
    assert hass.states.get("sensor.jellyfin_next_channel_miners").state == "none"


async def test_jellyfin_down_makes_sensors_unavailable(hass: HomeAssistant, mock_client) -> None:
    entry = await _setup(hass)
    mock_client["horizon"].side_effect = JellyfinError("down")
    await entry.runtime_data.coordinator.async_refresh()
    await hass.async_block_till_done()
    assert hass.states.get("sensor.jellyfin_next_channel_peaks").state == STATE_UNAVAILABLE


async def test_llm_api_tools(hass: HomeAssistant, mock_client) -> None:
    await _setup(hass)
    assert LLM_API_ID in {api.id for api in llm.async_get_apis(hass)}

    context = llm.LLMContext(
        platform="test", context=None, language="en", assistant=None, device_id=None
    )
    api = await llm.async_get_api(hass, LLM_API_ID, context)
    names = {tool.name for tool in api.tools}
    assert names == {"search_guide", "list_channels", "whats_on", "next_game_channel"}
    assert all(
        tool.annotations.read_only and not tool.annotations.destructive for tool in api.tools
    )

    result = await api.async_call_tool(
        llm.ToolInput(tool_name="next_game_channel", tool_args={"team": "Peaks"})
    )
    assert not result.error
    assert result.data["channel"] == "USA: SUMMIT SPORTS [720p]"
    assert result.data["status"] == "match"

    result = await api.async_call_tool(
        llm.ToolInput(tool_name="next_game_channel", tool_args={"team": "lakers"})
    )
    assert result.error

    result = await api.async_call_tool(
        llm.ToolInput(tool_name="list_channels", tool_args={"query": "summit"})
    )
    assert result.data["total"] == 2

    result = await api.async_call_tool(
        llm.ToolInput(
            tool_name="search_guide",
            tool_args={"query": "bayfront center", "start": "2026-12-11T00:00:00Z", "hours": 12},
        )
    )
    assert result.data["total"] == 3
    assert result.data["programs"][0]["program"] == "Live: NBA Basketball"

    result = await api.async_call_tool(
        llm.ToolInput(
            tool_name="whats_on",
            tool_args={"channel": "KXAA", "at": "2026-12-13T02:30:00Z"},
        )
    )
    assert not result.error
    _, kwargs = mock_client["programs"].call_args
    assert kwargs["channel_ids"] == ["ch-20.1"]


async def test_unload_removes_llm_api(hass: HomeAssistant, mock_client) -> None:
    entry = await _setup(hass)
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert LLM_API_ID not in {api.id for api in llm.async_get_apis(hass)}


async def test_config_flow_creates_entry(hass: HomeAssistant, mock_client) -> None:
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    with patch("custom_components.jellyfin_guide.async_setup_entry", return_value=True):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {CONF_URL: "http://jellyfin.test:8096/", CONF_API_KEY: "test-key"},
        )
        assert result["type"] is FlowResultType.FORM
        assert result["step_id"] == "teams"
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {
                CONF_TEAMS: TEAMS,
                CONF_PREFERRED_CHANNELS: f" {PREFERRED_CHANNELS} ",
                CONF_NETWORK_ALIASES: NETWORK_ALIASES,
            },
        )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Home Jellyfin"
    assert result["data"][CONF_URL] == "http://jellyfin.test:8096"
    assert result["options"] == {
        CONF_TEAMS: TEAMS,
        CONF_PREFERRED_CHANNELS: PREFERRED_CHANNELS,
        CONF_NETWORK_ALIASES: NETWORK_ALIASES,
    }


async def test_config_flow_defaults_are_empty(hass: HomeAssistant, mock_client) -> None:
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_URL: "http://jellyfin.test:8096", CONF_API_KEY: "test-key"}
    )
    with patch("custom_components.jellyfin_guide.async_setup_entry", return_value=True):
        result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["options"] == {
        CONF_TEAMS: [],
        CONF_PREFERRED_CHANNELS: "",
        CONF_NETWORK_ALIASES: "",
    }


async def test_config_flow_aborts_for_same_server(hass: HomeAssistant, mock_client) -> None:
    await _setup(hass)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_URL: "http://other.test:8096", CONF_API_KEY: "test-key"}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_reconfigure_updates_url(hass: HomeAssistant, mock_client) -> None:
    entry = await _setup(hass)
    result = await entry.start_reconfigure_flow(hass)
    assert result["step_id"] == "reconfigure"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_URL: "http://new-host.test:8096/", CONF_API_KEY: "new-key"}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert entry.data == {CONF_URL: "http://new-host.test:8096", CONF_API_KEY: "new-key"}


async def test_reconfigure_refuses_another_server(hass: HomeAssistant, mock_client) -> None:
    entry = await _setup(hass)
    mock_client["info"].return_value = {"Id": "server-2", "ServerName": "Other"}
    result = await entry.start_reconfigure_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_URL: "http://other.test:8096", CONF_API_KEY: "k"}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "wrong_server"
    assert entry.data[CONF_URL] == "http://jellyfin.test:8096"


async def test_reauth_updates_key(hass: HomeAssistant, mock_client) -> None:
    entry = await _setup(hass)
    result = await entry.start_reauth_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_API_KEY: "fresh-key"}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    assert entry.data[CONF_API_KEY] == "fresh-key"


async def test_diagnostics_redact_key_and_url(hass: HomeAssistant, mock_client) -> None:
    from custom_components.jellyfin_guide.diagnostics import (
        async_get_config_entry_diagnostics,
    )

    entry = await _setup(hass)
    diag = await async_get_config_entry_diagnostics(hass, entry)
    text = repr(diag)
    assert "test-key" not in text
    assert "jellyfin.test" not in text
    assert diag["version"]
    assert diag["coordinator"]["last_update_success"] is True
    assert diag["teams"]["sensor.peaks"]["channel_number"] == "9120"


async def test_diagnostics_while_setup_retries(hass: HomeAssistant, mock_client) -> None:
    from custom_components.jellyfin_guide.diagnostics import (
        async_get_config_entry_diagnostics,
    )

    mock_client["horizon"].side_effect = JellyfinError("Jellyfin did not answer in time")
    entry = _entry()
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    diag = await async_get_config_entry_diagnostics(hass, entry)
    assert diag["entry"]["state"] == "setup_retry"
    assert "coordinator" not in diag


@pytest.mark.parametrize(
    ("error", "key"),
    [(JellyfinAuthError("no"), "invalid_auth"), (JellyfinError("x"), "cannot_connect")],
)
async def test_config_flow_errors(hass: HomeAssistant, mock_client, error, key) -> None:
    mock_client["info"].side_effect = error
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_URL: "http://jellyfin.test:8096", CONF_API_KEY: "bad"}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": key}


async def test_options_flow_changes_teams(hass: HomeAssistant, mock_client) -> None:
    entry = await _setup(hass)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            CONF_TEAMS: ["sensor.peaks"],
            CONF_PREFERRED_CHANNELS: "Summit Sports",
            CONF_NETWORK_ALIASES: "CBS=KXCC",
        },
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert entry.options[CONF_TEAMS] == ["sensor.peaks"]
    assert hass.states.get("sensor.jellyfin_next_channel_peaks").state.startswith("USA: SUMMIT")
