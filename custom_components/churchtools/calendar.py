"""Consolidated ChurchTools appointments and personal assignments."""

from __future__ import annotations

from datetime import timedelta

from homeassistant.components.calendar import CalendarEntity, CalendarEvent
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import dt as dt_util

from .api import ChurchToolsError
from .const import CONF_SHOW_ASSIGNMENTS, DEFAULT_SHOW_ASSIGNMENTS, DOMAIN
from .coordinator import ChurchToolsCoordinator
from .models import appointments, boundary, consolidated_calendar_events


async def async_setup_entry(hass, entry, async_add_entities):
    registry = er.async_get(hass)
    old = registry.async_get_entity_id("calendar", DOMAIN, f"{entry.entry_id}_assignment_calendar")
    if old:
        registry.async_remove(old)
    async_add_entities([ChurchToolsCalendar(entry.runtime_data, entry)])


class ChurchToolsCalendar(CoordinatorEntity[ChurchToolsCoordinator], CalendarEntity):
    """Calendar with optionally enriched personal service assignments."""

    _attr_name = "ChurchTools Termine"

    def __init__(self, coordinator, entry):
        super().__init__(coordinator)
        self._attr_unique_id = f"{entry.entry_id}_appointments"
        self.show_assignments = entry.options.get(CONF_SHOW_ASSIGNMENTS, DEFAULT_SHOW_ASSIGNMENTS)

    @property
    def available(self):
        data = self.coordinator.data
        return (super().available and data["appointments"] is not None
                and (not self.show_assignments or data.get("confirmed") is not None))

    def _events(self, rows):
        data = self.coordinator.data
        return consolidated_calendar_events(
            rows, (data.get("confirmed") or []) if self.show_assignments else [],
            data.get("event_links", {}), data.get("assignment_agendas", {}),
            dt_util.DEFAULT_TIME_ZONE,
        )

    @property
    def event(self):
        if not self.available:
            return None
        now = dt_util.now()
        tz = dt_util.DEFAULT_TIME_ZONE
        return next((CalendarEvent(**row) for row in self._events(self.coordinator.data["appointments"])
                     if boundary(row["end"], tz) > now), None)

    async def async_get_events(self, hass, start_date, end_date):
        if self.show_assignments and self.coordinator.data.get("confirmed") is None:
            raise HomeAssistantError("ChurchTools assignments unavailable")
        tz = dt_util.DEFAULT_TIME_ZONE
        data = self.coordinator.data
        rows = data["appointments"]
        if (rows is None or start_date.date() < data["calendar_from"]
                or end_date.date() >= data["calendar_to"]):
            try:
                raw = await self.coordinator.client.get_appointments(
                    (start_date.date() - timedelta(days=1)).isoformat(),
                    (end_date.date() + timedelta(days=1)).isoformat(),
                )
                rows = appointments(raw, tz)
            except ChurchToolsError as err:
                raise HomeAssistantError("ChurchTools calendar unavailable") from err
        return [CalendarEvent(**row) for row in self._events(rows)
                if boundary(row["end"], tz) > start_date and boundary(row["start"], tz) < end_date]
