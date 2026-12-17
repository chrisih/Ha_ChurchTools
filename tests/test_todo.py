"""Tests for unified personal assignment list and explicit acceptance."""
import importlib
import pathlib
import sys
import types
import unittest
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
from enum import Enum, IntFlag
from unittest.mock import AsyncMock, MagicMock, patch

ROOT = pathlib.Path(__file__).parents[1] / "custom_components/churchtools"
NOW = datetime(2026, 12, 17, tzinfo=timezone.utc)


class Status(Enum):
    NEEDS_ACTION = "needs_action"
    COMPLETED = "completed"


class Features(IntFlag):
    UPDATE_TODO_ITEM = 4


@dataclass
class Item:
    uid: str
    summary: str
    due: datetime
    status: Status
    description: str | None = None


class CoordinatorEntity:
    def __init__(self, coordinator):
        self.coordinator = coordinator

    @property
    def available(self):
        return self.coordinator.last_update_success

    @classmethod
    def __class_getitem__(cls, item):
        return cls


def row(id_, days, status):
    return {"request_id": id_, "event_id": 8, "service": "Technik", "event": "Gottesdienst",
            "start": (NOW + timedelta(days=days)).isoformat(), "status": status}


class TestLists(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        pkg = types.ModuleType("ct_list")
        pkg.__path__ = [str(ROOT)]
        modules = {"ct_list": pkg}
        for name in ("homeassistant", "homeassistant.components",
                     "homeassistant.components.todo", "homeassistant.helpers",
                     "homeassistant.helpers.entity_registry", "homeassistant.exceptions",
                     "homeassistant.helpers.update_coordinator", "homeassistant.util",
                     "homeassistant.util.dt", "ct_list.coordinator"):
            modules[name] = types.ModuleType(name)
        todo = modules["homeassistant.components.todo"]
        todo.TodoItem = Item
        todo.TodoItemStatus = Status
        todo.TodoListEntityFeature = Features
        todo.TodoListEntity = type("TodoListEntity", (), {})
        modules["homeassistant.exceptions"].HomeAssistantError = type("HomeAssistantError", (Exception,), {})
        modules["homeassistant.helpers.update_coordinator"].CoordinatorEntity = CoordinatorEntity
        modules["ct_list.coordinator"].ChurchToolsCoordinator = object
        dt = modules["homeassistant.util.dt"]
        dt.utcnow = lambda: NOW
        dt.DEFAULT_TIME_ZONE = timezone.utc
        modules["homeassistant.util"].dt = dt
        patcher = patch.dict(sys.modules, modules)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.mod = importlib.import_module("ct_list.todo")
        raw_request = {"id": 2, "personId": 12, "isAccepted": False, "isValid": True,
                       "event": {"id": 8, "startDate": (NOW + timedelta(days=1)).isoformat()}}
        self.coordinator = types.SimpleNamespace(
            data={"confirmed": [row(3, 10, "accepted"), row(1, -1, "accepted")],
                  "pending": [row(2, 1, "pending")]},
            last_update_success=True,
            client=types.SimpleNamespace(accept_service_request=AsyncMock(return_value={"id": 13}),
                                         verify=AsyncMock(return_value=12),
                                         get_list=AsyncMock(return_value=[raw_request])),
            async_refresh=AsyncMock(),
        )
        self.coordinator.async_refresh.side_effect = lambda: self.coordinator.data.update(
            pending=[], confirmed=[row(13, 1, "accepted")]
        )
        self.entry = types.SimpleNamespace(entry_id="entry", options={})
        self.entry.runtime_data = self.coordinator
        self.entity = self.mod.ChurchToolsAssignmentList(self.coordinator, self.entry)

    async def test_setup_removes_old_lists_and_registers_one(self):
        registry = MagicMock()
        registry.async_get_entity_id.side_effect = ["todo.old_pending", "todo.old_next"]
        added = MagicMock()
        with patch.object(self.mod.er, "async_get", return_value=registry, create=True):
            await self.mod.async_setup_entry(None, self.entry, added)
        self.assertEqual(registry.async_remove.call_count, 2)
        self.assertEqual(len(added.call_args.args[0]), 1)

    def test_combines_sorts_and_distinguishes_status(self):
        items = self.entity.todo_items
        self.assertEqual([x.uid for x in items], ["2", "3"])
        self.assertTrue(items[0].summary.startswith("[?]"))
        self.assertTrue(items[1].summary.startswith("[OK]"))
        self.assertTrue(all(x.status == Status.NEEDS_ACTION for x in items))
        self.entry.options["service_list_period"] = "days_7"
        self.assertEqual(len(self.mod.ChurchToolsAssignmentList(self.coordinator, self.entry).todo_items), 1)

    def test_unavailable_if_either_source_fails(self):
        self.coordinator.data["pending"] = None
        self.assertFalse(self.entity.available)
        self.assertIsNone(self.entity.todo_items)

    async def test_completion_accepts_only_pending_request(self):
        item = self.entity.todo_items[0]
        await self.entity.async_update_todo_item(replace(item, status=Status.COMPLETED))
        self.coordinator.client.accept_service_request.assert_awaited_once_with(8, 2)
        self.coordinator.async_refresh.assert_awaited_once()
        with self.assertRaises(Exception):
            await self.entity.async_update_todo_item(replace(item, status=Status.COMPLETED))
        self.coordinator.client.accept_service_request.assert_awaited_once()

    async def test_confirmed_edits_and_missing_event_cannot_write(self):
        pending, confirmed = self.entity.todo_items
        for item in (replace(confirmed, status=Status.COMPLETED),
                     replace(pending, status=Status.COMPLETED, summary="Changed"),
                     replace(pending, status=Status.NEEDS_ACTION)):
            with self.assertRaises(Exception):
                await self.entity.async_update_todo_item(item)
        self.coordinator.data["pending"][0]["event_id"] = None
        with self.assertRaises(Exception):
            await self.entity.async_update_todo_item(replace(pending, status=Status.COMPLETED))
        self.coordinator.client.accept_service_request.assert_not_awaited()

    async def test_failure_is_visible_and_not_reported_as_success(self):
        api = importlib.import_module("ct_list.api")
        self.coordinator.client.accept_service_request.side_effect = api.ChurchToolsPermissionError()
        with self.assertRaisesRegex(Exception, "could not confirm"):
            await self.entity.async_update_todo_item(replace(self.entity.todo_items[0], status=Status.COMPLETED))
        self.coordinator.async_refresh.assert_not_awaited()

    async def test_stale_or_other_person_request_is_not_accepted(self):
        self.coordinator.client.get_list.return_value[0]["personId"] = 99
        with self.assertRaisesRegex(Exception, "no longer pending"):
            await self.entity.async_update_todo_item(replace(self.entity.todo_items[0], status=Status.COMPLETED))
        self.coordinator.client.accept_service_request.assert_not_awaited()

    async def test_unverified_refresh_is_reported(self):
        self.coordinator.async_refresh.side_effect = None
        with self.assertRaisesRegex(Exception, "could not be verified"):
            await self.entity.async_update_todo_item(replace(self.entity.todo_items[0], status=Status.COMPLETED))
