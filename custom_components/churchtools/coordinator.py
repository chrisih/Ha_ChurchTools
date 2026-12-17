"""Poll ChurchTools calendars, events and event agendas."""
from __future__ import annotations

from datetime import datetime, timedelta
import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import ChurchToolsClient, ChurchToolsError
from .const import CONF_SERVICE_KEYWORD, DEFAULT_SERVICE_KEYWORD, DOMAIN, UPDATE_INTERVAL

_LOGGER = logging.getLogger(__name__)


def records(value: Any) -> list[dict]:
    """Accept an API result array or a nested data array."""
    if isinstance(value, list):
        return [v for v in value if isinstance(v, dict)]
    if isinstance(value, dict):
        for key in ("data", "items", "appointments", "events"):
            if isinstance(value.get(key), list):
                return records(value[key])
    return []


def event_start(item: dict) -> datetime | None:
    """Read common ChurchTools start fields."""
    raw = item.get("startDate") or item.get("startDateTime") or item.get("start")
    if not isinstance(raw, str):
        return None
    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        return dt_util.as_utc(dt) if dt.tzinfo else dt_util.as_utc(dt_util.as_local(dt))
    except (ValueError, TypeError):
        return None


class ChurchToolsCoordinator(DataUpdateCoordinator[dict]):
    """Fetch updates without failing because an optional agenda is unavailable."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, client: ChurchToolsClient):
        super().__init__(hass, _LOGGER, name=DOMAIN, update_interval=UPDATE_INTERVAL)
        self.entry = entry
        self.client = client

    async def _async_update_data(self) -> dict:
        now = dt_util.utcnow()
        after = now.isoformat(timespec="seconds")
        before = (now + timedelta(days=90)).isoformat(timespec="seconds")
        try:
            appointments = records(await self.client.get(
                "/calendars/appointments",
                {"from": after, "to": before},
            ))
            events = records(await self.client.get(
                "/events",
                {"from": after, "to": before},
            ))
        except ChurchToolsError as err:
            raise UpdateFailed(str(err)) from err
        appointments.sort(key=lambda i: event_start(i) or datetime.max.replace(tzinfo=dt_util.UTC))
        events.sort(key=lambda i: event_start(i) or datetime.max.replace(tzinfo=dt_util.UTC))
        keyword = self.entry.data.get(CONF_SERVICE_KEYWORD, DEFAULT_SERVICE_KEYWORD).casefold()
        services = [
            event for event in events
            if (start := event_start(event))
            and start >= now
            and keyword in str(event.get("name") or event.get("title") or "").casefold()
        ]
        next_service = services[0] if services else None
        agenda = None
        if next_service and next_service.get("id") is not None:
            try:
                agenda = await self.client.get(f"/events/{int(next_service['id'])}/agenda")
            except (ChurchToolsError, ValueError, TypeError) as err:
                _LOGGER.debug("ChurchTools agenda unavailable: %s", err)
        return {
            "appointments": appointments,
            "events": events,
            "next_service": next_service,
            "agenda": agenda,
        }
