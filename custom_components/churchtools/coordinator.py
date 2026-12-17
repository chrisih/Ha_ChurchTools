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

from .api import (
    ChurchToolsAuthenticationError, ChurchToolsClient, ChurchToolsError,
    ChurchToolsNotFound, ChurchToolsPermissionError, ChurchToolsResponseError,
    ChurchToolsConnectionError,
)
from .const import (
    CONF_SERVICE_KEYWORD, DEFAULT_SERVICE_KEYWORD, DOMAIN,
    CONF_UPDATE_INTERVAL, DEFAULT_UPDATE_INTERVAL, MIN_UPDATE_INTERVAL, MAX_UPDATE_INTERVAL,
)
from .models import (agenda_items, appointments, next_event, service_requests,
                     positive_id, timestamp)

_LOGGER = logging.getLogger(__name__)


def error_code(err):
    """Fixed labels only; exception details may contain sensitive URLs."""
    if isinstance(err, ChurchToolsAuthenticationError):
        return "authentication_failed"
    if isinstance(err, ChurchToolsPermissionError):
        return "permission_denied"
    if isinstance(err, ChurchToolsNotFound):
        return "not_found"
    if isinstance(err, ChurchToolsResponseError):
        return "invalid_response"
    if isinstance(err, ChurchToolsConnectionError):
        return "connection_error"
    return "api_error"


class ChurchToolsCoordinator(DataUpdateCoordinator[dict]):
    """Fetch sections independently; failures are not mistaken for zero results."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, client: ChurchToolsClient):
        interval = entry.options.get(CONF_UPDATE_INTERVAL, DEFAULT_UPDATE_INTERVAL)
        if not isinstance(interval, int) or not MIN_UPDATE_INTERVAL <= interval <= MAX_UPDATE_INTERVAL:
            interval = DEFAULT_UPDATE_INTERVAL
        super().__init__(hass, _LOGGER, config_entry=entry, name=DOMAIN,
                         update_interval=timedelta(minutes=interval))
        self.entry = entry
        self.client = client
        self.interval_minutes = interval
        self.last_attempt = None
        self.last_success = None
        self.last_services_success = None
        self.sections = {}
        self.service_counts = {}

    def diagnostic_snapshot(self):
        return {
            "interval_minutes": self.interval_minutes,
            "last_attempt": self.last_attempt.isoformat() if self.last_attempt else None,
            "last_success": self.last_success.isoformat() if self.last_success else None,
            "last_services_success": (
                self.last_services_success.isoformat() if self.last_services_success else None
            ),
            "sections": dict(self.sections),
            "service_counts": dict(self.service_counts),
        }

    def _status(self, name, status):
        self.sections[name] = status
        if status not in ("ok", "not_applicable", "no_agenda"):
            _LOGGER.debug("ChurchTools %s: %s", name, status)

    async def _section(self, name, request):
        try:
            result = await request
        except ChurchToolsAuthenticationError as err:
            self._status(name, error_code(err))
            raise ConfigEntryAuthFailed("ChurchTools authentication failed") from None
        except ChurchToolsError as err:
            self._status(name, error_code(err))
            return None
        self._status(name, "ok")
        return result

    async def _fetch_agenda(self, event_id, tz):
        """Read a single event agenda without logging its ID or contents."""
        try:
            raw = await self.client.get(f"/events/{event_id}/agenda")
            if not isinstance(raw, dict):
                raise ValueError("Invalid agenda shape")
            return agenda_items(raw, event_id, tz), "ok"
        except ChurchToolsNotFound:
            return None, "no_agenda"
        except ChurchToolsAuthenticationError:
            raise ConfigEntryAuthFailed("ChurchTools authentication failed") from None
        except ChurchToolsError as err:
            return None, error_code(err)
        except ValueError:
            return None, "invalid_response"

    async def _assignment_agendas(self, confirmed, tz, service, agenda):
        """Fetch each matching event once; one failure does not hide assignments."""
        if confirmed is None:
            self._status("assignment_agendas", "not_attempted")
            return {}
        targets = [row for row in confirmed if row["event_id"] is not None]
        if not targets:
            self._status("assignment_agendas", "not_applicable")
            return {}
        cache = {}
        if service:
            cache[service["event_id"]] = (agenda, self.sections["agenda"])
        semaphore = asyncio.Semaphore(4)

        async def fetch(event_id):
            async with semaphore:
                return event_id, await self._fetch_agenda(event_id, tz)

        ids = {row["event_id"] for row in targets if row["event_id"] is not None}
        results = await asyncio.gather(*(fetch(id_) for id_ in sorted(ids - cache.keys())),
                                       return_exceptions=True)
        for result in results:
            if isinstance(result, BaseException):
                self._status("assignment_agendas", "authentication_failed")
                raise result
            event_id, value = result
            cache[event_id] = value
        statuses = [cache.get(row["event_id"], (None, "invalid_response"))[1] for row in targets]
        self._status("assignment_agendas", "ok" if all(
            status in ("ok", "no_agenda") for status in statuses
        ) else "partial_failure")
        return {row["request_id"]: cache.get(row["event_id"], (None, "invalid_response"))[0]
                for row in targets}

    async def _assignment_event_links(self, confirmed, event_rows, tz):
        """Resolve appointment IDs, including assignments beyond the event-list window."""
        ids = {row["event_id"] for row in confirmed or [] if row["event_id"]}
        events = {positive_id(row.get("id")): row for row in event_rows or []}
        semaphore = asyncio.Semaphore(4)

        async def fetch(event_id):
            async with semaphore:
                try:
                    return event_id, await self.client.get(f"/events/{event_id}")
                except ChurchToolsAuthenticationError:
                    raise ConfigEntryAuthFailed("ChurchTools authentication failed") from None
                except ChurchToolsError as err:
                    _LOGGER.debug("ChurchTools assignment event: %s", error_code(err))
                    return event_id, None

        fetched = await asyncio.gather(*(fetch(id_) for id_ in sorted(ids - events.keys())))
        events.update(fetched)
        links = {}
        failed = False
        for id_ in ids:
            row = events.get(id_)
            if not isinstance(row, dict) or positive_id(row.get("id")) != id_:
                failed = True
                continue
            appointment_id = positive_id(row.get("appointmentId"))
            start = timestamp(row.get("startDate"), tz)
            if appointment_id and start and row.get("isCanceled") is not True:
                links[id_] = {"appointment_id": appointment_id, "start": start}
        self._status("assignment_event_links", "partial_failure" if failed
                     else ("ok" if ids else "not_applicable"))
        return links

    async def _async_update_data(self) -> dict:
        now = self.last_attempt = dt_util.utcnow()
        self.sections = dict.fromkeys(("identity", "calendar", "events", "services", "agenda",
                                       "assignment_agendas", "assignment_event_links"), "not_attempted")
        self.service_counts = {}
        today = dt_util.as_local(now).date()
        tz = dt_util.DEFAULT_TIME_ZONE
        first = today - timedelta(days=30)
        last = today + timedelta(days=91)
        try:
            person_id = await self.client.verify()
        except ChurchToolsAuthenticationError as err:
            self._status("identity", error_code(err))
            raise ConfigEntryAuthFailed("ChurchTools authentication failed") from None
        except ChurchToolsError as err:
            self._status("identity", error_code(err))
            raise UpdateFailed("ChurchTools identity unavailable") from None
        self._status("identity", "ok")
        results = await asyncio.gather(
            self._section("calendar", self.client.get_appointments(first.isoformat(), last.isoformat())),
            self._section("events", self.client.get_list("/events", {
                "from": today.isoformat(), "to": last.isoformat(),
            })),
            self._section("services", self.client.get_list(
                f"/persons/{person_id}/servicerequests", {"only_future": "true"},
            )),
            return_exceptions=True,
        )
        for result in results:
            if isinstance(result, BaseException):
                raise result
        calendar_rows, event_rows, requests = results
        if calendar_rows is None and event_rows is None and requests is None:
            raise UpdateFailed("ChurchTools data endpoints unavailable")
        keyword = self.entry.data.get(CONF_SERVICE_KEYWORD, DEFAULT_SERVICE_KEYWORD).strip()
        service = next_event(event_rows, keyword, now, tz) if event_rows is not None else None
        agenda = None
        if service:
            try:
                agenda, status = await self._fetch_agenda(service["event_id"], tz)
            except ConfigEntryAuthFailed:
                self._status("agenda", "authentication_failed")
                raise
            self._status("agenda", status)
        elif event_rows is not None:
            self._status("agenda", "not_applicable")
        confirmed, pending = None, None
        if requests is not None:
            confirmed, pending = service_requests(requests, person_id, now, tz, self.service_counts)
            if self.service_counts["malformed"] or self.service_counts["other_person"]:
                self._status("services", "unexpected_rows")
                confirmed, pending = None, None
            else:
                self.last_services_success = dt_util.utcnow()
            _LOGGER.debug("ChurchTools service counts: %s", self.service_counts)
        # Event list can supply a real end time if the service request omits it.
        ends = {positive_id(row.get("id")): timestamp(row.get("endDate"), tz)
                for row in event_rows or []}
        for row in confirmed or []:
            end = ends.get(row["event_id"]) if row["event_id"] is not None else None
            if "end" not in row and end and end > timestamp(row["start"], tz):
                row["end"] = end.isoformat()
        assignment_agendas = await self._assignment_agendas(confirmed, tz, service, agenda)
        event_links = await self._assignment_event_links(confirmed, event_rows, tz)
        calendar_data = appointments(calendar_rows, tz) if calendar_rows is not None else None
        if all(status in ("ok", "not_applicable", "no_agenda") for status in self.sections.values()):
            self.last_success = dt_util.utcnow()
        return {
            "appointments": calendar_data,
            "calendar_from": first,
            "calendar_to": last,
            "events_available": event_rows is not None,
            "next_service": service,
            "agenda": agenda,
            "confirmed": confirmed,
            "pending": pending,
            "assignment_agendas": assignment_agendas,
            "event_links": event_links,
        }
