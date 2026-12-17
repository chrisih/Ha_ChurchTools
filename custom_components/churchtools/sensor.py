"""ChurchTools next-service and agenda sensors."""
from __future__ import annotations

from homeassistant.components.sensor import SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .coordinator import ChurchToolsCoordinator, event_start


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities) -> None:
    async_add_entities([
        ChurchToolsSensor(entry.runtime_data, entry, "service"),
        ChurchToolsSensor(entry.runtime_data, entry, "agenda"),
    ])


class ChurchToolsSensor(CoordinatorEntity[ChurchToolsCoordinator], SensorEntity):
    """Show the next matching service or its running order."""

    def __init__(self, coordinator: ChurchToolsCoordinator, entry: ConfigEntry, kind: str):
        super().__init__(coordinator)
        self.kind = kind
        self._attr_unique_id = f"{entry.entry_id}_{kind}"
        self._attr_name = "ChurchTools Nächster Gottesdienst" if kind == "service" else "ChurchTools Gottesdienst Ablauf"
        self._attr_icon = "mdi:church" if kind == "service" else "mdi:format-list-numbered"

    @property
    def native_value(self) -> str | None:
        if self.kind == "service":
            row = self.coordinator.data["next_service"]
            return event_start(row).isoformat() if row and event_start(row) else None
        agenda = self.coordinator.data["agenda"]
        if agenda is None:
            return None
        if isinstance(agenda, dict):
            return str(agenda.get("name") or agenda.get("title") or "Ablauf verfügbar")
        return "Ablauf verfügbar"

    @property
    def extra_state_attributes(self) -> dict:
        if self.kind == "agenda":
            agenda = self.coordinator.data["agenda"]
            return {"agenda": agenda} if agenda is not None else {}
        row = self.coordinator.data["next_service"]
        return {"event": row} if row is not None else {}
