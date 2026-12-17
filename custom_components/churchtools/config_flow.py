"""Configure ChurchTools from Home Assistant's UI."""

from __future__ import annotations

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    SelectSelector, SelectSelectorConfig, TextSelector, TextSelectorConfig, TextSelectorType,
)

from .api import (
    ChurchToolsAuthenticationError, ChurchToolsClient, ChurchToolsError,
    ChurchToolsPermissionError, normalize_url,
)
from .const import (
    CONF_SERVICE_KEYWORD, CONF_TOKEN, CONF_URL, DEFAULT_SERVICE_KEYWORD, DOMAIN,
    CONF_UPDATE_INTERVAL, DEFAULT_UPDATE_INTERVAL, MIN_UPDATE_INTERVAL, MAX_UPDATE_INTERVAL,
    CONF_SERVICE_LIST_PERIOD, DEFAULT_SERVICE_LIST_PERIOD, SERVICE_LIST_PERIODS,
    CONF_SHOW_ASSIGNMENTS, DEFAULT_SHOW_ASSIGNMENTS,
)

TOKEN_SELECTOR = TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))
SCHEMA = vol.Schema({
    vol.Required(CONF_URL): str,
    vol.Required(CONF_TOKEN): TOKEN_SELECTOR,
    vol.Optional(CONF_SERVICE_KEYWORD, default=DEFAULT_SERVICE_KEYWORD): str,
})


class ChurchToolsConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Configure ChurchTools and verify the login-token owner."""

    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return ChurchToolsOptionsFlow()


    async def _validate(self, url, token):
        if not token.strip():
            raise ChurchToolsAuthenticationError("Empty token")
        client = ChurchToolsClient(async_get_clientsession(self.hass), url, token)
        return await client.verify()

    async def async_step_user(self, user_input=None):
        errors = {}
        if user_input is not None:
            try:
                user_input[CONF_URL] = normalize_url(user_input[CONF_URL])
                user_input[CONF_SERVICE_KEYWORD] = user_input.get(
                    CONF_SERVICE_KEYWORD, DEFAULT_SERVICE_KEYWORD
                ).strip() or DEFAULT_SERVICE_KEYWORD
                user_input[CONF_TOKEN] = user_input[CONF_TOKEN].strip()
                await self._validate(user_input[CONF_URL], user_input[CONF_TOKEN])
            except ValueError:
                errors["base"] = "invalid_url"
            except (ChurchToolsAuthenticationError, ChurchToolsPermissionError):
                errors["base"] = "invalid_auth"
            except ChurchToolsError:
                errors["base"] = "cannot_connect"
            else:
                await self.async_set_unique_id(user_input[CONF_URL])
                self._abort_if_unique_id_configured()
                return self.async_create_entry(title="ChurchTools", data=user_input)
        return self.async_show_form(step_id="user", data_schema=SCHEMA, errors=errors)

    async def async_step_reauth(self, entry_data):
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input=None):
        entry = self._get_reauth_entry()
        errors = {}
        if user_input is not None:
            token = user_input[CONF_TOKEN].strip()
            try:
                await self._validate(entry.data[CONF_URL], token)
            except (ChurchToolsAuthenticationError, ChurchToolsPermissionError):
                errors["base"] = "invalid_auth"
            except ChurchToolsError:
                errors["base"] = "cannot_connect"
            else:
                return self.async_update_reload_and_abort(entry, data_updates={CONF_TOKEN: token})
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=vol.Schema({vol.Required(CONF_TOKEN): TOKEN_SELECTOR}),
            errors=errors,
        )


class ChurchToolsOptionsFlow(config_entries.OptionsFlowWithReload):
    """Adjust polling and list period without changing credentials."""

    async def async_step_init(self, user_input=None):
        if user_input is not None:
            return self.async_create_entry(title="", data={**self.config_entry.options, **user_input})
        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema({
                vol.Required(
                    CONF_SHOW_ASSIGNMENTS,
                    default=self.config_entry.options.get(
                        CONF_SHOW_ASSIGNMENTS, DEFAULT_SHOW_ASSIGNMENTS
                    ),
                ): bool,
                vol.Required(
                    CONF_UPDATE_INTERVAL,
                    default=self.config_entry.options.get(
                        CONF_UPDATE_INTERVAL, DEFAULT_UPDATE_INTERVAL
                    ),
                ): vol.All(vol.Coerce(int), vol.Range(
                    min=MIN_UPDATE_INTERVAL, max=MAX_UPDATE_INTERVAL
                )),
                vol.Required(
                    CONF_SERVICE_LIST_PERIOD,
                    default=self.config_entry.options.get(
                        CONF_SERVICE_LIST_PERIOD, DEFAULT_SERVICE_LIST_PERIOD
                    ),
                ): SelectSelector(SelectSelectorConfig(
                    options=list(SERVICE_LIST_PERIODS),
                    translation_key=CONF_SERVICE_LIST_PERIOD,
                )),
            }),
        )
