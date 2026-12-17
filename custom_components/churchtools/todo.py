"""Personal ChurchTools assignments and service requests."""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta

from homeassistant.components.todo import TodoItem, TodoItemStatus, TodoListEntity, TodoListEntityFeature
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import dt as dt_util

from .api import ChurchToolsError
from .const import CONF_SERVICE_LIST_PERIOD, DEFAULT_SERVICE_LIST_PERIOD, DOMAIN
from .coordinator import ChurchToolsCoordinator
from .models import assignment_description, positive_id, service_requests

PERIOD_DAYS = {"days_7": 7, "days_30": 30, "days_90": 90}


def assignment_items(rows, now, period, *, agendas=None, local_tz=None):
    """Build chronologically ordered tasks for confirmed and pending assignments."""
    days = PERIOD_DAYS.get(period)
    cutoff = now + timedelta(days=days) if days is not None else None
    upcoming = []
    for row in rows:
        start = datetime.fromisoformat(row["start"])
        if start < now or (cutoff is not None and start > cutoff):
            continue
        upcoming.append((start, row))
    upcoming.sort(key=lambda item: (item[0], item[1]["request_id"]))
    items = []
    for start, row in upcoming:
        pending = row["status"] == "pending"
        description = assignment_description(row, agendas or {}, local_tz)
        if pending:
            description = "Abhaken sagt den Dienst in ChurchTools zu."
        items.append(TodoItem(
            uid=str(row["request_id"]),
            summary=f'{"[?]" if pending else "[OK]"} {" — ".join(filter(None, (row["service"], row["event"])))}',
            due=start,
            description=description or None,
            status=TodoItemStatus.NEEDS_ACTION,
        ))
    return items


async def async_setup_entry(hass, entry, async_add_entities):
    registry = er.async_get(hass)
    for kind in ("pending_list", "next_assignment_list"):
        old = registry.async_get_entity_id("todo", DOMAIN, f"{entry.entry_id}_{kind}")
        if old:
            registry.async_remove(old)
    async_add_entities([ChurchToolsAssignmentList(entry.runtime_data, entry)])


class ChurchToolsAssignmentList(CoordinatorEntity[ChurchToolsCoordinator], TodoListEntity):
    """Unified list; completing a pending task accepts that request."""

    _attr_has_entity_name = True
    _attr_supported_features = TodoListEntityFeature.UPDATE_TODO_ITEM
    _attr_icon = "mdi:calendar-check"
    _attr_translation_key = "confirmed_list"

    def __init__(self, coordinator, entry):
        super().__init__(coordinator)
        self._attr_unique_id = f"{entry.entry_id}_confirmed_list"
        self.period = entry.options.get(CONF_SERVICE_LIST_PERIOD, DEFAULT_SERVICE_LIST_PERIOD)
        self._accept_lock = asyncio.Lock()
        self._accepted_requests = set()

    @property
    def available(self):
        data = self.coordinator.data
        return (super().available and data.get("confirmed") is not None
                and data.get("pending") is not None)

    @property
    def todo_items(self):
        if not self.available:
            return None
        data = self.coordinator.data
        return assignment_items(
            data["confirmed"] + data["pending"], dt_util.utcnow(), self.period,
            agendas=data.get("assignment_agendas", {}), local_tz=dt_util.DEFAULT_TIME_ZONE,
        )

    async def async_update_todo_item(self, item: TodoItem) -> None:
        """Only accept a currently pending personal request; never modify other fields."""
        async with self._accept_lock:
            if not self.available or item.status != TodoItemStatus.COMPLETED:
                raise HomeAssistantError("Only pending requests can be accepted.")
            current = next((row for row in self.todo_items if row.uid == item.uid), None)
            if (current is None or item.summary != current.summary or item.due != current.due
                    or item.description != current.description
                    or getattr(item, "completed", None) != getattr(current, "completed", None)):
                raise HomeAssistantError("Only the request status can be changed.")
            request_id = positive_id(item.uid)
            row = next((row for row in self.coordinator.data["pending"]
                        if row["request_id"] == request_id), None)
            if not row or request_id in self._accepted_requests or not row.get("event_id"):
                raise HomeAssistantError("This request is not available for acceptance.")
            try:
                person_id = await self.coordinator.client.verify()
                raw = await self.coordinator.client.get_list(
                    f"/persons/{person_id}/servicerequests", {"only_future": "true"}
                )
                _, pending = service_requests(raw, person_id, dt_util.utcnow(), dt_util.DEFAULT_TIME_ZONE)
                if not any(request["request_id"] == request_id
                           and request["event_id"] == row["event_id"] for request in pending):
                    raise HomeAssistantError(
                        "This request is no longer pending for the current ChurchTools user."
                    )
                accepted = await self.coordinator.client.accept_service_request(row["event_id"], request_id)
            except ChurchToolsError as err:
                raise HomeAssistantError(
                    "ChurchTools could not confirm the request. Check ChurchTools before retrying."
                ) from err
            self._accepted_requests.add(request_id)
            await self.coordinator.async_refresh()
            if (not self.coordinator.last_update_success
                    or self.coordinator.data.get("pending") is None
                    or self.coordinator.data.get("confirmed") is None
                    or any(row["request_id"] == request_id
                           for row in self.coordinator.data["pending"])
                    or not any(confirmed["request_id"] == positive_id(accepted.get("id"))
                               and confirmed["event_id"] == row["event_id"]
                               for confirmed in self.coordinator.data["confirmed"])):
                raise HomeAssistantError(
                    "Request sent, but acceptance could not be verified. Check ChurchTools before retrying."
                )
