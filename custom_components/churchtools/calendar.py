"""ChurchTools appointments exposed as a Home Assistant calendar."""
from __future__ import annotations

from datetime import datetime
from homeassistant.components.calendar import CalendarEntity, CalendarEvent
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import dt as dt_util

from .const import DOMAIN
from .coordinator import ChurchToolsCoordinator, event_start


def convert(item: dict) -> CalendarEvent | None:
    """Convert appointments while ignoring malformed rows."""
    start = event_start(item)
    if start is None:
        return None
    raw_end = item.get("endDate") or item.get("endDateTime") or item.get("end")
    try:
        end = datetime.fromisoformat(raw_end.replace("Z", "+00:00")) if isinstance(raw_end, str) else None
        if end and end.tzinfo is None:
            end = dt_util.as_local(end)
        if end and end <= start:
            end = None
    except ValueError:
        end = None
    if end is None:
        from datetime import timedelta
        end = start + timedelta(hours=1)
    return CalendarEvent(
        start=start,
        end=end,
        summary=str(item.get("caption") or item.get("name") or item.get("title") or "ChurchTools Termin"),
        description=str(item.get("information") or ""),
        location=str(item.get("location") or ""),
    )


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities) -> None:
    async_add_entities([ChurchToolsCalendar(entry.runtime_data, entry)])


class ChurchToolsCalendar(CoordinatorEntity[ChurchToolsCoordinator], CalendarEntity):
    """Read-only ChurchTools calendar entity."""

    _attr_name = "ChurchTools Termine"

    def __init__(self, coordinator: ChurchToolsCoordinator, entry: ConfigEntry):
        super().__init__(coordinator)
        self._attr_unique_id = f"{entry.entry_id}_appointments"

    @property
    def event(self) -> CalendarEvent | None:
        events = [event for row in self.coordinator.data["appointments"] if (event := convert(row))]
        now = dt_util.now()
        return next((event for event in events if event.end > now), None)

    async def async_get_events(self, hass, start_date, end_date) -> list[CalendarEvent]:
        events = [event for row in self.coordinator.data["appointments"] if (event := convert(row))]
        return [event for event in events if event.end > start_date and event.start < end_date]
