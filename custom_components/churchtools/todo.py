"""Read-only, chronological lists of personal ChurchTools assignments."""
from __future__ import annotations

from datetime import datetime, timedelta

from homeassistant.components.todo import TodoItem, TodoItemStatus, TodoListEntity
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import dt as dt_util

from .const import CONF_SERVICE_LIST_PERIOD, DEFAULT_SERVICE_LIST_PERIOD
from .coordinator import ChurchToolsCoordinator
from .models import assignment_description

LISTS = {
    "confirmed_list": ("confirmed", "mdi:calendar-check"),
    "pending_list": ("pending", "mdi:calendar-question"),
    "next_assignment_list": ("confirmed", "mdi:calendar-clock"),
}
PERIOD_DAYS = {"days_7": 7, "days_30": 30, "days_90": 90}


def assignment_items(rows, now, period, *, next_only=False, agendas=None, local_tz=None):
    """Build items from normalized, already personal records, without API calls."""
    days = PERIOD_DAYS.get(period)
    cutoff = now + timedelta(days=days) if days is not None and not next_only else None
    upcoming = []
    for row in rows:
        start = datetime.fromisoformat(row["start"])
        if start < now or (cutoff is not None and start > cutoff):
            continue
        upcoming.append((start, row))
    upcoming.sort(key=lambda item: (item[0], item[1]["request_id"]))
    if next_only:
        upcoming = upcoming[:1]
    return [
        TodoItem(
            uid=str(row["request_id"]),
            summary=" — ".join(filter(None, (row["service"], row["event"]))),
            due=start,
            description=assignment_description(row, agendas or {}, local_tz) or None,
            # The duty is still upcoming even when confirmed in ChurchTools.
            # It must not be hidden in HA's completed section or be editable.
            status=TodoItemStatus.NEEDS_ACTION,
        )
        for start, row in upcoming
    ]


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities([
        ChurchToolsAssignmentList(entry.runtime_data, entry, kind) for kind in LISTS
    ])


class ChurchToolsAssignmentList(CoordinatorEntity[ChurchToolsCoordinator], TodoListEntity):
    """Native to-do list with no write capabilities."""

    _attr_has_entity_name = True
    _attr_supported_features = 0

    def __init__(self, coordinator, entry, kind):
        super().__init__(coordinator)
        self.kind = kind
        self.source, self._attr_icon = LISTS[kind]
        self._attr_unique_id = f"{entry.entry_id}_{kind}"
        self._attr_translation_key = kind
        self.period = entry.options.get(CONF_SERVICE_LIST_PERIOD, DEFAULT_SERVICE_LIST_PERIOD)

    @property
    def available(self):
        return super().available and self.coordinator.data.get(self.source) is not None

    @property
    def todo_items(self):
        rows = self.coordinator.data.get(self.source)
        if rows is None:
            return None
        return assignment_items(
            rows, dt_util.utcnow(), self.period, next_only=self.kind == "next_assignment_list",
            agendas=self.coordinator.data.get("assignment_agendas", {}),
            local_tz=dt_util.DEFAULT_TIME_ZONE,
        )
