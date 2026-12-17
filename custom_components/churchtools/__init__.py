"""ChurchTools integration setup."""
from __future__ import annotations

from pathlib import Path

from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import ChurchToolsClient
from .const import CONF_TOKEN, CONF_URL, DOMAIN
from .coordinator import ChurchToolsCoordinator

PLATFORMS = ["sensor", "calendar", "button", "todo"]


async def async_setup(hass: HomeAssistant, config: dict) -> bool:
    """Make the dashboard card available without exposing integration data."""
    await hass.http.async_register_static_paths([
        StaticPathConfig(
            "/churchtools/churchtools-todo-card.js",
            str(Path(__file__).parent / "frontend" / "churchtools-todo-card.js"),
            cache_headers=False,
        )
    ])
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up ChurchTools and its entities."""
    client = ChurchToolsClient(
        async_get_clientsession(hass), entry.data[CONF_URL], entry.data[CONF_TOKEN]
    )
    coordinator = ChurchToolsCoordinator(hass, entry, client)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload ChurchTools."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
