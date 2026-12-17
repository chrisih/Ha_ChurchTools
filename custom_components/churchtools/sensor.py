"""Sensors for the next service, running order and personal service requests."""

from __future__ import annotations

from datetime import datetime

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .coordinator import ChurchToolsCoordinator


SENSORS = {
    "service": ("next_service", "mdi:church"),
    "agenda": ("agenda", "mdi:format-list-numbered"),
    "confirmed": ("confirmed", "mdi:calendar-check"),
    "pending": ("pending", "mdi:calendar-question"),
    "next_assignment": ("next_assignment", "mdi:calendar-clock"),
}


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities) -> None:
    async_add_entities([
        ChurchToolsSensor(entry.runtime_data, entry, kind) for kind in SENSORS
    ] + [ChurchToolsSyncSensor(entry.runtime_data, entry, kind)
         for kind in ("last_success", "last_services_success")])


class ChurchToolsSensor(CoordinatorEntity[ChurchToolsCoordinator], SensorEntity):
    """Expose normalized fields instead of raw API responses."""

    _attr_has_entity_name = True
    _unrecorded_attributes = frozenset({"items", "event", "next_assignment"})

    def __init__(self, coordinator: ChurchToolsCoordinator, entry: ConfigEntry, kind: str):
        super().__init__(coordinator)
        self.kind = kind
        self._attr_unique_id = f"{entry.entry_id}_{kind}"
        self._attr_translation_key, self._attr_icon = SENSORS[kind]
        if kind in ("service", "next_assignment"):
            self._attr_device_class = SensorDeviceClass.TIMESTAMP

    @property
    def available(self) -> bool:
        if not super().available:
            return False
        data = self.coordinator.data
        if self.kind == "service":
            return data["events_available"]
        if self.kind == "next_assignment":
            return data["confirmed"] is not None
        return data[self.kind] is not None

    @property
    def native_value(self) -> datetime | int | None:
        data = self.coordinator.data
        if self.kind == "service":
            record = data["next_service"]
            return datetime.fromisoformat(record["start"]) if record else None
        if self.kind == "next_assignment":
            rows = data["confirmed"]
            return datetime.fromisoformat(rows[0]["start"]) if rows else None
        rows = data[self.kind]
        return len(rows) if rows is not None else None

    @property
    def extra_state_attributes(self) -> dict:
        data = self.coordinator.data
        if self.kind == "service":
            return {"event": data["next_service"]} if data["next_service"] else {}
        if self.kind == "next_assignment":
            rows = data["confirmed"]
            return {"next_assignment": rows[0]} if rows else {}
        if self.kind == "agenda":
            return {"event": data["next_service"], "items": data["agenda"] or []}
        return {"items": data[self.kind] or []}


class ChurchToolsSyncSensor(CoordinatorEntity[ChurchToolsCoordinator], SensorEntity):
    """Timestamp of the last successful fetch, independent of changed values."""

    _attr_has_entity_name = True
    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_icon = "mdi:clock-check-outline"
    _unrecorded_attributes = frozenset({"sections", "service_counts"})

    def __init__(self, coordinator, entry, kind):
        super().__init__(coordinator)
        self.kind = kind
        self._attr_unique_id = f"{entry.entry_id}_{kind}"
        self._attr_translation_key = kind

    @property
    def available(self):
        # Keep the last known successful timestamp visible even after failure.
        return True

    @property
    def native_value(self):
        return getattr(self.coordinator, self.kind)

    @property
    def extra_state_attributes(self):
        return self.coordinator.diagnostic_snapshot()
