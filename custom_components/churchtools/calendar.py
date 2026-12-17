"""Home Assistant calendar of readable ChurchTools appointments."""

from __future__ import annotations

from datetime import timedelta

from homeassistant.components.calendar import CalendarEntity, CalendarEvent
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import dt as dt_util

from .api import ChurchToolsError
from .coordinator import ChurchToolsCoordinator
from .models import appointments, boundary


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities) -> None:
    async_add_entities([ChurchToolsCalendar(entry.runtime_data, entry)])


class ChurchToolsCalendar(CoordinatorEntity[ChurchToolsCoordinator], CalendarEntity):
    """Read-only ChurchTools calendar entity."""

    _attr_name = "ChurchTools Termine"

    def __init__(self, coordinator: ChurchToolsCoordinator, entry: ConfigEntry):
        super().__init__(coordinator)
        self._attr_unique_id = f"{entry.entry_id}_appointments"

    @property
    def available(self) -> bool:
        return super().available and self.coordinator.data["appointments"] is not None

    @property
    def event(self) -> CalendarEvent | None:
        now = dt_util.now()
        tz = dt_util.DEFAULT_TIME_ZONE
        for row in self.coordinator.data["appointments"] or []:
            if boundary(row["end"], tz) > now:
                return CalendarEvent(**row)
        return None

    async def async_get_events(self, hass, start_date, end_date) -> list[CalendarEvent]:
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
        return [CalendarEvent(**row) for row in rows
                if boundary(row["end"], tz) > start_date and boundary(row["start"], tz) < end_date]
