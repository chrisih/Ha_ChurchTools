"""Poll the current ChurchTools user's services, calendars and agenda."""

from __future__ import annotations

import asyncio
from datetime import timedelta
import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import ChurchToolsAuthenticationError, ChurchToolsClient, ChurchToolsError, ChurchToolsNotFound
from .const import CONF_SERVICE_KEYWORD, DEFAULT_SERVICE_KEYWORD, DOMAIN, UPDATE_INTERVAL
from .models import agenda_items, appointments, next_event, service_requests

_LOGGER = logging.getLogger(__name__)


class ChurchToolsCoordinator(DataUpdateCoordinator[dict]):
    """Fetch sections independently; failures are not mistaken for zero results."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, client: ChurchToolsClient):
        super().__init__(hass, _LOGGER, config_entry=entry, name=DOMAIN, update_interval=UPDATE_INTERVAL)
        self.entry = entry
        self.client = client

    async def _section(self, name, request):
        try:
            return await request
        except ChurchToolsError as err:
            _LOGGER.debug("ChurchTools %s unavailable: %s", name, err)
            return None

    async def _async_update_data(self) -> dict:
        now = dt_util.utcnow()
        today = dt_util.as_local(now).date()
        tz = dt_util.DEFAULT_TIME_ZONE
        first = today - timedelta(days=30)
        last = today + timedelta(days=91)
        try:
            person_id = await self.client.verify()
        except ChurchToolsAuthenticationError as err:
            raise ConfigEntryAuthFailed from err
        except ChurchToolsError as err:
            raise UpdateFailed(str(err)) from err
        calendar_rows, event_rows, requests = await asyncio.gather(
            self._section("calendar", self.client.get_appointments(first.isoformat(), last.isoformat())),
            self._section("events", self.client.get_list("/events", {
                "from": today.isoformat(), "to": last.isoformat(),
            })),
            self._section("service requests", self.client.get_list(
                f"/persons/{person_id}/servicerequests", {"only_future": "true"},
            )),
        )
        if calendar_rows is None and event_rows is None and requests is None:
            raise UpdateFailed("ChurchTools data endpoints unavailable")
        keyword = self.entry.data.get(CONF_SERVICE_KEYWORD, DEFAULT_SERVICE_KEYWORD).strip()
        service = next_event(event_rows, keyword, now, tz) if event_rows is not None else None
        agenda = None
        if service:
            try:
                raw = await self.client.get(f"/events/{service['event_id']}/agenda")
                if isinstance(raw, dict):
                    agenda = agenda_items(raw, service["event_id"], tz)
            except ChurchToolsNotFound:
                _LOGGER.debug("No agenda for the next event")
            except (ChurchToolsError, ValueError) as err:
                _LOGGER.debug("ChurchTools agenda unavailable: %s", err)
        confirmed, pending = service_requests(requests, person_id, now, tz) if requests is not None else (None, None)
        return {
            "appointments": appointments(calendar_rows, tz) if calendar_rows is not None else None,
            "calendar_from": first,
            "calendar_to": last,
            "events_available": event_rows is not None,
            "next_service": service,
            "agenda": agenda,
            "confirmed": confirmed,
            "pending": pending,
        }
