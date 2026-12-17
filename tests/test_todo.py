"""Isolated native list tests with Home Assistant interface doubles."""
import importlib
import pathlib
import sys
import types
import unittest
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from enum import Enum
from unittest.mock import patch

ROOT = pathlib.Path(__file__).parents[1] / "custom_components/churchtools"
NOW = datetime(2026, 12, 17, tzinfo=timezone.utc)


class Status(Enum):
    NEEDS_ACTION = "needs_action"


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


def row(id_, days, service="Technik", event="Gottesdienst"):
    return {"request_id": id_, "service": service, "event": event,
            "start": (NOW + timedelta(days=days)).isoformat()}


class TestLists(unittest.TestCase):
    def setUp(self):
        pkg = types.ModuleType("ct_list")
        pkg.__path__ = [str(ROOT)]
        modules = {"ct_list": pkg}
        for name in ("homeassistant", "homeassistant.components",
                     "homeassistant.components.todo", "homeassistant.helpers",
                     "homeassistant.helpers.update_coordinator", "homeassistant.util",
                     "homeassistant.util.dt", "ct_list.coordinator"):
            modules[name] = types.ModuleType(name)
        todo = modules["homeassistant.components.todo"]
        todo.TodoItem = Item
        todo.TodoItemStatus = Status
        todo.TodoListEntity = type("TodoListEntity", (), {})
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
        self.coordinator = types.SimpleNamespace(
            data={"confirmed": [row(3, 10), row(2, 1), row(1, -1)],
                  "pending": [row(9, 2)]}, last_update_success=True,
        )
        self.entry = types.SimpleNamespace(entry_id="entry", options={})

    def test_sort_and_filter_past(self):
        items = self.mod.assignment_items(self.coordinator.data["confirmed"], NOW, "all")
        self.assertEqual([x.uid for x in items], ["2", "3"])
        self.assertEqual(items[0].summary, "Technik — Gottesdienst")
        self.assertEqual(items[0].due, NOW + timedelta(days=1))
        self.assertEqual(items[0].status, Status.NEEDS_ACTION)

    def test_period_boundary(self):
        rows = [row(1, 7), row(2, 8), row(3, 30), row(4, 90), row(5, 91)]
        for period, expected in (("days_7", 1), ("days_30", 3), ("days_90", 4), ("all", 5)):
            self.assertEqual(len(self.mod.assignment_items(rows, NOW, period)), expected)

    def test_next_ignores_range_and_excludes_past(self):
        items = self.mod.assignment_items([row(1, -1), row(2, 10), row(3, 15)], NOW, "days_7", next_only=True)
        self.assertEqual([x.uid for x in items], ["2"])

    def test_distinct_entities_readonly_and_correct_sources(self):
        entities = [self.mod.ChurchToolsAssignmentList(self.coordinator, self.entry, k)
                    for k in self.mod.LISTS]
        self.assertEqual(len({e._attr_unique_id for e in entities}), 3)
        self.assertEqual([[i.uid for i in e.todo_items] for e in entities],
                         [["2", "3"], ["9"], ["2"]])
        self.assertTrue(all(e._attr_supported_features == 0 for e in entities))

    def test_options_only_affect_view(self):
        self.entry.options["service_list_period"] = "days_7"
        entity = self.mod.ChurchToolsAssignmentList(self.coordinator, self.entry, "confirmed_list")
        self.assertEqual([i.uid for i in entity.todo_items], ["2"])
        self.assertEqual(len(self.coordinator.data["confirmed"]), 3)

    def test_unavailable_not_empty(self):
        entity = self.mod.ChurchToolsAssignmentList(self.coordinator, self.entry, "pending_list")
        self.coordinator.data["pending"] = None
        self.assertFalse(entity.available)
        self.assertIsNone(entity.todo_items)
        self.coordinator.data["pending"] = []
        self.assertTrue(entity.available)
        self.assertEqual(entity.todo_items, [])
        self.coordinator.last_update_success = False
        self.assertFalse(entity.available)


    def test_video_plan_in_confirmed_item_description_only(self):
        self.coordinator.data["confirmed"] = [dict(row(3, 10), status="accepted")]
        self.coordinator.data["pending"] = [dict(row(3, 10), status="pending")]
        self.coordinator.data["assignment_agendas"] = {3: [{
            "position": 1, "title": "Begrüßung", "type": "text",
            "start": "2026-12-27T09:00:00Z",
        }]}
        confirmed = self.mod.ChurchToolsAssignmentList(self.coordinator, self.entry, "confirmed_list")
        pending = self.mod.ChurchToolsAssignmentList(self.coordinator, self.entry, "pending_list")
        self.assertIn("09:00 · Begrüßung", confirmed.todo_items[0].description)
        self.assertIsNone(pending.todo_items[0].description)
