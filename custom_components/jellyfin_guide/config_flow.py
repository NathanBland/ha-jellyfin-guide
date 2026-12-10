"""Config flow for the Jellyfin Guide integration."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import Any

import probatio as vol
from homeassistant.config_entries import ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.const import CONF_API_KEY, CONF_URL
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    EntitySelector,
    EntitySelectorConfig,
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .const import (
    CONF_CHANNEL_NAMES,
    CONF_HOME_MARKET,
    CONF_NETWORK_ALIASES,
    CONF_PREFERRED_CHANNELS,
    CONF_TEAMS,
    DEFAULT_CHANNEL_NAMES,
    DEFAULT_HOME_MARKET,
    DEFAULT_NETWORK_ALIASES,
    DEFAULT_PREFERRED_CHANNELS,
    DEFAULT_TEAMS,
    DOMAIN,
    HOME_MARKET_TEAM,
)
from .jellyfin import JellyfinAuthError, JellyfinError, JellyfinGuideClient
from .team_map import TeamMap

_LOGGER = logging.getLogger(__name__)

_PASSWORD = TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))


def _connection_schema(url: str | None = None) -> vol.Schema:
    url_key = vol.Required(CONF_URL) if url is None else vol.Required(CONF_URL, default=url)
    return vol.Schema(
        {
            url_key: TextSelector(TextSelectorConfig(type=TextSelectorType.URL)),
            vol.Required(CONF_API_KEY): _PASSWORD,
        }
    )


def _settings_schema(options: Mapping[str, Any], team_map: TeamMap) -> vol.Schema:
    """Return the team and channel settings form, shared by setup and options."""
    markets = [SelectOptionDict(value=HOME_MARKET_TEAM, label="Each team's own market")]
    markets += [SelectOptionDict(value=key, label=name) for key, name in team_map.markets()]
    return vol.Schema(
        {
            vol.Optional(
                CONF_TEAMS, default=list(options.get(CONF_TEAMS, DEFAULT_TEAMS))
            ): EntitySelector(EntitySelectorConfig(domain="sensor", multiple=True)),
            vol.Optional(
                CONF_HOME_MARKET,
                default=options.get(CONF_HOME_MARKET, DEFAULT_HOME_MARKET),
            ): SelectSelector(
                SelectSelectorConfig(
                    options=markets,
                    mode=SelectSelectorMode.DROPDOWN,
                    translation_key=CONF_HOME_MARKET,
                )
            ),
            vol.Optional(
                CONF_PREFERRED_CHANNELS,
                default=options.get(CONF_PREFERRED_CHANNELS, DEFAULT_PREFERRED_CHANNELS),
            ): TextSelector(),
            vol.Optional(
                CONF_NETWORK_ALIASES,
                default=options.get(CONF_NETWORK_ALIASES, DEFAULT_NETWORK_ALIASES),
            ): TextSelector(),
            vol.Optional(
                CONF_CHANNEL_NAMES,
                default=options.get(CONF_CHANNEL_NAMES, DEFAULT_CHANNEL_NAMES),
            ): TextSelector(TextSelectorConfig(multiline=True)),
        }
    )


def _settings(user_input: Mapping[str, Any]) -> dict[str, Any]:
    return {
        CONF_TEAMS: list(user_input.get(CONF_TEAMS, DEFAULT_TEAMS)),
        CONF_HOME_MARKET: str(user_input.get(CONF_HOME_MARKET) or DEFAULT_HOME_MARKET),
        CONF_PREFERRED_CHANNELS: str(
            user_input.get(CONF_PREFERRED_CHANNELS, DEFAULT_PREFERRED_CHANNELS)
        ).strip(),
        CONF_NETWORK_ALIASES: str(
            user_input.get(CONF_NETWORK_ALIASES, DEFAULT_NETWORK_ALIASES)
        ).strip(),
        CONF_CHANNEL_NAMES: str(user_input.get(CONF_CHANNEL_NAMES, DEFAULT_CHANNEL_NAMES)).strip(),
    }


class JellyfinGuideConfigFlow(ConfigFlow, domain=DOMAIN):
    """Ask for the Jellyfin URL and an API key, then the teams to follow."""

    VERSION = 1

    def __init__(self) -> None:
        """Start a flow."""
        self._data: dict[str, Any] = {}
        self._title = "Jellyfin Guide"

    async def _async_validate(
        self, url: str, api_key: str
    ) -> tuple[dict[str, Any], dict[str, str]]:
        client = JellyfinGuideClient(async_get_clientsession(self.hass), url, api_key)
        try:
            info = await client.async_get_server_info()
        except JellyfinAuthError:
            return {}, {"base": "invalid_auth"}
        except JellyfinError:
            return {}, {"base": "cannot_connect"}
        except Exception:  # noqa: BLE001
            _LOGGER.exception("Unexpected error while checking Jellyfin")
            return {}, {"base": "unknown"}
        return info, {}

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Connect to the Jellyfin server."""
        errors: dict[str, str] = {}
        if user_input is not None:
            url = user_input[CONF_URL].rstrip("/")
            info, errors = await self._async_validate(url, user_input[CONF_API_KEY])
            if not errors:
                await self.async_set_unique_id(str(info.get("Id") or url))
                self._abort_if_unique_id_configured()
                self._data = {CONF_URL: url, CONF_API_KEY: user_input[CONF_API_KEY]}
                self._title = str(info.get("ServerName") or "Jellyfin Guide")
                return await self.async_step_teams()
        return self.async_show_form(step_id="user", data_schema=_connection_schema(), errors=errors)

    async def async_step_teams(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Pick the TeamTracker sensors and the local channels."""
        if user_input is not None:
            return self.async_create_entry(
                title=self._title, data=self._data, options=_settings(user_input)
            )
        team_map = await self.hass.async_add_executor_job(TeamMap.load)
        return self.async_show_form(step_id="teams", data_schema=_settings_schema({}, team_map))

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Change the URL or API key of the same Jellyfin server."""
        errors: dict[str, str] = {}
        entry = self._get_reconfigure_entry()
        if user_input is not None:
            url = user_input[CONF_URL].rstrip("/")
            info, errors = await self._async_validate(url, user_input[CONF_API_KEY])
            if not errors:
                await self.async_set_unique_id(str(info.get("Id") or url))
                self._abort_if_unique_id_mismatch(reason="wrong_server")
                return self.async_update_reload_and_abort(
                    entry, data_updates={CONF_URL: url, CONF_API_KEY: user_input[CONF_API_KEY]}
                )
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=_connection_schema(entry.data[CONF_URL]),
            errors=errors,
        )

    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> ConfigFlowResult:
        """Start reauthentication when Jellyfin refuses the key."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for a new API key."""
        errors: dict[str, str] = {}
        entry = self._get_reauth_entry()
        if user_input is not None:
            _info, errors = await self._async_validate(
                entry.data[CONF_URL], user_input[CONF_API_KEY]
            )
            if not errors:
                return self.async_update_reload_and_abort(
                    entry, data_updates={CONF_API_KEY: user_input[CONF_API_KEY]}
                )
        schema = vol.Schema({vol.Required(CONF_API_KEY): _PASSWORD})
        return self.async_show_form(step_id="reauth_confirm", data_schema=schema, errors=errors)

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: Any) -> JellyfinGuideOptionsFlow:
        """Return the options flow."""
        return JellyfinGuideOptionsFlow()


class JellyfinGuideOptionsFlow(OptionsFlow):
    """Change the TeamTracker sensors and channel preferences."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Show the options form."""
        if user_input is not None:
            return self.async_create_entry(data=_settings(user_input))
        team_map = await self.hass.async_add_executor_job(TeamMap.load)
        return self.async_show_form(
            step_id="init", data_schema=_settings_schema(self.config_entry.options, team_map)
        )
