"""Isolated coordinator and button tests using small Home Assistant interface doubles."""
import importlib
import json
import pathlib
import sys
import types
import unittest
from datetime import datetime, timedelta, timezone
from dataclasses import dataclass
from unittest.mock import AsyncMock, MagicMock, patch

ROOT = pathlib.Path(__file__).parents[1] / "custom_components/churchtools"
NOW = datetime(2026, 12, 17, tzinfo=timezone.utc)


class FakeCoordinator:
    def __init__(self, *args, **kwargs):
        self.update_interval = kwargs["update_interval"]

    @classmethod
    def __class_getitem__(cls, item):
        return cls


@dataclass
class FakeCalendarEvent:
    start: datetime
    end: datetime
    summary: str
    description: str
    uid: str
    location: str = ""


class FakeEntity:
    def __init__(self, coordinator):
        self.coordinator = coordinator

    @property
    def available(self):
        return True

    @classmethod
    def __class_getitem__(cls, item):
        return cls


class TestSync(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        pkg = types.ModuleType("ct_sync")
        pkg.__path__ = [str(ROOT)]
        modules = {"ct_sync": pkg}
        for name in ("homeassistant", "homeassistant.config_entries", "homeassistant.core",
                     "homeassistant.exceptions", "homeassistant.helpers",
                     "homeassistant.helpers.update_coordinator", "homeassistant.util",
                     "homeassistant.util.dt", "homeassistant.components",
                     "homeassistant.components.button", "homeassistant.components.calendar",
                     "homeassistant.helpers.entity_registry"):
            modules[name] = types.ModuleType(name)
        modules["homeassistant.config_entries"].ConfigEntry = object
        modules["homeassistant.core"].HomeAssistant = object
        exc = modules["homeassistant.exceptions"]
        exc.ConfigEntryAuthFailed = type("ConfigEntryAuthFailed", (Exception,), {})
        exc.HomeAssistantError = type("HomeAssistantError", (Exception,), {})
        cal = modules["homeassistant.components.calendar"]
        cal.CalendarEntity = type("CalendarEntity", (), {})
        cal.CalendarEvent = FakeCalendarEvent
        coord = modules["homeassistant.helpers.update_coordinator"]
        coord.DataUpdateCoordinator = FakeCoordinator
        coord.CoordinatorEntity = FakeEntity
        coord.UpdateFailed = type("UpdateFailed", (Exception,), {})
        dt = modules["homeassistant.util.dt"]
        self.clock = MagicMock(return_value=NOW)
        dt.utcnow = self.clock
        dt.now = self.clock
        dt.as_local = lambda value: value
        dt.DEFAULT_TIME_ZONE = timezone.utc
        modules["homeassistant.util"].dt = dt
        modules["homeassistant.components.button"].ButtonEntity = type("ButtonEntity", (), {})
        self.patcher = patch.dict(sys.modules, modules)
        self.patcher.start()
        self.addCleanup(self.patcher.stop)
        self.mod = importlib.import_module("ct_sync.coordinator")
        self.api = importlib.import_module("ct_sync.api")
        self.calendar = importlib.import_module("ct_sync.calendar")
        self.button = importlib.import_module("ct_sync.button")
        self.diag = importlib.import_module("ct_sync.diagnostics")
        self.entry = types.SimpleNamespace(data={"token": "private-token", "url": "private-server"}, options={})
        self.client = MagicMock()
        self.client.verify = AsyncMock(return_value=12)
        self.client.get_appointments = AsyncMock(return_value=[])
        self.rows = []
        self.client.get_list = AsyncMock(side_effect=lambda path, params: self.rows if "servicerequests" in path else [])
        self.client.get = AsyncMock(side_effect=lambda path: (
            {} if path.endswith("/agenda") else {"id": int(path.rsplit("/", 1)[-1])}
        ))
        self.coordinator = self.mod.ChurchToolsCoordinator(None, self.entry, self.client)
        self.entry.runtime_data = self.coordinator

    async def test_empty_success_and_unchanged_data_new_timestamp(self):
        data = await self.coordinator._async_update_data()
        self.assertEqual(data["confirmed"], [])
        self.assertEqual(self.coordinator.last_success, NOW)
        self.clock.return_value += timedelta(minutes=5)
        await self.coordinator._async_update_data()
        self.assertEqual(self.coordinator.last_success, NOW + timedelta(minutes=5))
        self.assertEqual(self.coordinator.last_services_success, self.coordinator.last_success)

    async def test_partial_failure_does_not_advance_full_or_service_success(self):
        await self.coordinator._async_update_data()
        self.clock.return_value += timedelta(minutes=5)
        self.client.get_list.side_effect = lambda path, params: (
            [] if "servicerequests" not in path else self._permission_error()
        )
        result = await self.coordinator._async_update_data()
        self.assertIsNone(result["confirmed"])
        self.assertEqual(self.coordinator.last_success, NOW)
        self.assertEqual(self.coordinator.last_services_success, NOW)
        self.assertEqual(self.coordinator.sections["services"], "permission_denied")

    def _permission_error(self):
        raise self.api.ChurchToolsPermissionError("private-server")

    async def test_malformed_and_other_person_not_false_zero(self):
        self.rows.extend([{}, {"id": 10, "personId": 99}])
        data = await self.coordinator._async_update_data()
        self.assertIsNone(data["pending"])
        self.assertEqual(self.coordinator.sections["services"], "unexpected_rows")
        self.assertEqual(self.coordinator.service_counts["malformed"], 1)
        self.assertEqual(self.coordinator.service_counts["other_person"], 1)
        self.assertIsNone(self.coordinator.last_services_success)

    async def test_valid_documented_rows_and_diagnostic_privacy(self):
        for i, accepted in enumerate((True, False), 1):
            self.rows.append({"id": i, "personId": 12, "person": {"title": "private-name"},
                              "serviceId": 2, "serviceName": "private-role",
                              "isValid": True, "isAccepted": accepted, "comment": "private-note",
                              "event": {"id": 8, "name": "private-event", "startDate": "2026-12-20T09:00:00Z"}})
        data = await self.coordinator._async_update_data()
        self.assertEqual(len(data["confirmed"]), 1)
        self.assertEqual(len(data["pending"]), 1)
        self.client.get_list.assert_any_await("/persons/12/servicerequests", {"only_future": "true"})
        diagnostics = await self.diag.async_get_config_entry_diagnostics(None, self.entry)
        self.assertEqual(diagnostics["service_counts"]["pending"], 1)
        self.assertNotIn("private-", json.dumps(diagnostics))

    async def test_manual_refresh_available_after_failure(self):
        self.coordinator.async_request_refresh = AsyncMock()
        button = self.button.ChurchToolsRefreshButton(self.coordinator, "entry")
        self.assertTrue(button.available)
        await button.async_press()
        self.coordinator.async_request_refresh.assert_awaited_once()

    async def test_interval_options(self):
        self.assertEqual(self.coordinator.update_interval, timedelta(minutes=15))
        self.entry.options["update_interval"] = 5
        coordinator = self.mod.ChurchToolsCoordinator(None, self.entry, self.client)
        self.assertEqual(coordinator.update_interval, timedelta(minutes=5))
        self.entry.options["update_interval"] = 0
        coordinator = self.mod.ChurchToolsCoordinator(None, self.entry, self.client)
        self.assertEqual(coordinator.update_interval, timedelta(minutes=15))

    async def test_identity_auth_failure_keeps_diagnostic(self):
        self.client.verify.side_effect = self.api.ChurchToolsAuthenticationError("private-token")
        with self.assertRaisesRegex(Exception, "ChurchTools authentication failed"):
            await self.coordinator._async_update_data()
        self.assertEqual(self.coordinator.sections["identity"], "authentication_failed")
        self.assertNotIn("private-", json.dumps(self.coordinator.diagnostic_snapshot()))


    def _assignment(self, id_, event_id, role="Videotechnik", accepted=True, title="Gottesdienst"):
        return {"id": id_, "personId": 12, "serviceName": role, "serviceId": 4,
                "isValid": True, "isAccepted": accepted,
                "event": {"id": event_id, "name": title,
                          "startDate": "2026-12-20T09:00:00Z"}}

    async def test_agendas_cover_all_confirmed_assignments_and_deduplicate_events(self):
        self.rows.extend([self._assignment(1, 8), self._assignment(2, 8, "Video-Technik"),
                          self._assignment(3, 8, "Tontechnik"), self._assignment(4, 9, accepted=False),
                          self._assignment(5, 10, title="Probe"), self._assignment(6, 11)])
        events = [{"id": 7, "name": "Gottesdienst",
                   "startDate": "2026-12-18T09:00:00Z"},
                  {"id": 8, "name": "Gottesdienst", "startDate": "2026-12-20T09:00:00Z",
                   "endDate": "2026-12-20T11:00:00Z"}]
        self.client.get_list.side_effect = lambda path, params: self.rows if "servicerequests" in path else events
        self.client.get.side_effect = lambda path: (
            {"items": [{"title": path.split("/")[-2]}]} if path.endswith("/agenda")
            else {"id": int(path.rsplit("/", 1)[-1])}
        )
        data = await self.coordinator._async_update_data()
        self.assertEqual(set(data["assignment_agendas"]), {1, 2, 3, 5, 6})
        self.assertEqual(data["assignment_agendas"][1][0]["title"], "8")
        self.assertEqual(data["assignment_agendas"][3][0]["title"], "8")
        self.assertEqual(data["assignment_agendas"][5][0]["title"], "10")
        self.assertEqual(data["assignment_agendas"][6][0]["title"], "11")
        self.assertEqual(data["agenda"][0]["title"], "7")
        self.assertEqual(data["confirmed"][0]["end"], "2026-12-20T11:00:00+00:00")
        self.assertEqual(self.client.get.await_count, 6)
        self.coordinator.data = data
        cal = self.calendar.ChurchToolsCalendar(
            self.coordinator, types.SimpleNamespace(entry_id="entry", options={})
        )
        events = await cal.async_get_events(None, NOW, NOW + timedelta(days=7))
        self.assertEqual(len(events), 3)
        by_id = {e.uid: e for e in events}
        self.assertIn("1. 8", by_id["churchtools-assignment-1"].description)
        self.assertIn("Tontechnik", by_id["churchtools-assignment-1"].summary)
        self.assertIn("Platzhalter", by_id["churchtools-assignment-6"].description)
        self.assertEqual(by_id["churchtools-assignment-1"].end.hour, 11)
        self.assertEqual(await cal.async_get_events(None, NOW, NOW + timedelta(days=1)), [])
        self.coordinator.data["confirmed"] = None
        self.assertFalse(cal.available)
        with self.assertRaisesRegex(Exception, "unavailable"):
            await cal.async_get_events(None, NOW, NOW + timedelta(days=7))

    async def test_reuses_global_agenda_and_handles_failed_video_agenda(self):
        self.rows.extend([self._assignment(1, 8), self._assignment(2, 9)])
        self.client.get_list.side_effect = lambda path, params: (
            self.rows if "servicerequests" in path else
            [{"id": 8, "name": "Gottesdienst", "startDate": "2026-12-20T09:00:00Z"}])
        def agenda(path):
            if not path.endswith("/agenda"):
                return {"id": int(path.rsplit("/", 1)[-1])}
            if "/9/" in path:
                raise self.api.ChurchToolsPermissionError("private-plan")
            return {"items": [{"title": "private-song"}]}
        self.client.get.side_effect = agenda
        result = await self.coordinator._async_update_data()
        self.assertEqual(self.client.get.await_count, 3)
        self.assertEqual(len(result["confirmed"]), 2)
        self.assertIsNone(result["assignment_agendas"][2])
        self.assertEqual(self.coordinator.sections["assignment_agendas"], "partial_failure")
        self.assertEqual(self.coordinator.last_services_success, NOW)
        self.assertIsNone(self.coordinator.last_success)
        self.assertNotIn("private-", json.dumps(self.coordinator.diagnostic_snapshot()))

    async def test_no_agenda_is_not_sync_failure(self):
        self.rows.append(self._assignment(1, 8, "Gesang"))
        self.client.get.side_effect = lambda path: (
            self._not_found() if path.endswith("/agenda")
            else {"id": int(path.rsplit("/", 1)[-1])}
        )
        data = await self.coordinator._async_update_data()
        self.assertIsNone(data["assignment_agendas"][1])
        self.assertEqual(self.coordinator.last_success, NOW)

    async def test_calendar_merges_linked_occurrence_and_can_hide_assignments(self):
        self.rows.append(self._assignment(1, 8, "Ton"))
        raw_event = {"id": 8, "name": "Gottesdienst", "appointmentId": 99,
                     "startDate": "2026-12-20T09:00:00Z"}
        self.client.get_list.side_effect = lambda path, params: (
            self.rows if "servicerequests" in path else [raw_event]
        )
        self.client.get.side_effect = lambda path: {"items": [{"title": "Lied"}]}
        self.client.get_appointments.return_value = [{
            "base": {"id": 99, "title": "Gottesdienst", "description": "Original"},
            "calculated": {"startDate": "2026-12-20T09:00:00Z",
                           "endDate": "2026-12-20T10:00:00Z", "iCalUid": "appointment"},
        }]
        self.coordinator.data = await self.coordinator._async_update_data()
        entry = types.SimpleNamespace(entry_id="entry", options={})
        cal = self.calendar.ChurchToolsCalendar(self.coordinator, entry)
        events = await cal.async_get_events(None, NOW, NOW + timedelta(days=7))
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0].summary, "Ton — Gottesdienst")
        self.assertIn("Original", events[0].description)
        self.assertIn("Lied", events[0].description)
        entry.options["show_assignments"] = False
        cal = self.calendar.ChurchToolsCalendar(self.coordinator, entry)
        events = await cal.async_get_events(None, NOW, NOW + timedelta(days=7))
        self.assertEqual(events[0].summary, "Gottesdienst")
        self.assertNotIn("Lied", events[0].description)

    async def test_calendar_setup_removes_old_assignment_calendar(self):
        registry = MagicMock()
        registry.async_get_entity_id.return_value = "calendar.old_assignments"
        added = MagicMock()
        self.entry.entry_id = "entry"
        with patch.object(self.calendar.er, "async_get", return_value=registry, create=True):
            await self.calendar.async_setup_entry(None, self.entry, added)
        registry.async_remove.assert_called_once_with("calendar.old_assignments")
        self.assertEqual(len(added.call_args.args[0]), 1)

    async def test_missing_event_details_report_partial_failure_and_keep_assignment(self):
        self.rows.append(self._assignment(1, 8, "Ton"))
        def response(path):
            if path.endswith("/agenda"):
                return {"items": []}
            raise self.api.ChurchToolsPermissionError()
        self.client.get.side_effect = response
        data = await self.coordinator._async_update_data()
        self.assertEqual(self.coordinator.sections["assignment_event_links"], "partial_failure")
        self.assertEqual(data["event_links"], {})
        self.assertEqual(len(data["confirmed"]), 1)
        self.assertIsNone(self.coordinator.last_success)

    def _not_found(self):
        raise self.api.ChurchToolsNotFound("missing")
