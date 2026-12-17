"""Manual, read-only ChurchTools refresh."""
from homeassistant.components.button import ButtonEntity
from homeassistant.helpers.update_coordinator import CoordinatorEntity


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities([ChurchToolsRefreshButton(entry.runtime_data, entry.entry_id)])


class ChurchToolsRefreshButton(CoordinatorEntity, ButtonEntity):
    _attr_has_entity_name = True
    _attr_translation_key = "refresh"
    _attr_icon = "mdi:sync"

    def __init__(self, coordinator, entry_id):
        super().__init__(coordinator)
        self._attr_unique_id = f"{entry_id}_refresh"

    @property
    def available(self):
        # Permit recovery attempts even after a failed poll.
        return True

    async def async_press(self):
        await self.coordinator.async_request_refresh()
