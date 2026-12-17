"""ChurchTools configuration flow."""
from __future__ import annotations

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import ChurchToolsAuthenticationError, ChurchToolsClient, ChurchToolsError, normalize_url
from .const import CONF_SERVICE_KEYWORD, CONF_TOKEN, CONF_URL, DEFAULT_SERVICE_KEYWORD, DOMAIN

SCHEMA = vol.Schema(
    {
        vol.Required(CONF_URL, default="https://elkw5517.krz.tools"): str,
        vol.Required(CONF_TOKEN): str,
        vol.Optional(CONF_SERVICE_KEYWORD, default=DEFAULT_SERVICE_KEYWORD): str,
    }
)


class ChurchToolsConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Configure ChurchTools from Home Assistant."""

    VERSION = 1

    async def async_step_user(self, user_input=None):
        errors = {}
        if user_input is not None:
            try:
                user_input[CONF_URL] = normalize_url(user_input[CONF_URL])
                client = ChurchToolsClient(
                    async_get_clientsession(self.hass),
                    user_input[CONF_URL],
                    user_input[CONF_TOKEN],
                )
                await client.verify()
            except ValueError:
                errors["base"] = "invalid_url"
            except ChurchToolsAuthenticationError:
                errors["base"] = "invalid_auth"
            except ChurchToolsError:
                errors["base"] = "cannot_connect"
            else:
                await self.async_set_unique_id(user_input[CONF_URL])
                self._abort_if_unique_id_configured()
                return self.async_create_entry(title=user_input[CONF_URL], data=user_input)
        return self.async_show_form(step_id="user", data_schema=SCHEMA, errors=errors)
