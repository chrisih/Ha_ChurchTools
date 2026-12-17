"""Isolated coordinator and button tests using small Home Assistant interface doubles."""
import importlib
import json
import pathlib
import sys
import types
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock, patch

ROOT = pathlib.Path(__file__).parents[1] / "custom_components/churchtools"
NOW = datetime(2026, 12, 17, tzinfo=timezone.utc)


class FakeCoordinator:
    def __init__(self, *args, **kwargs):
        self.update_interval = kwargs["update_interval"]

    @classmethod
    def __class_getitem__(cls, item):
        return cls


class FakeEntity:
    def __init__(self, coordinator):
        self.coordinator = coordinator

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
                     "homeassistant.components.button"):
            modules[name] = types.ModuleType(name)
        modules["homeassistant.config_entries"].ConfigEntry = object
        modules["homeassistant.core"].HomeAssistant = object
        exc = modules["homeassistant.exceptions"]
        exc.ConfigEntryAuthFailed = type("ConfigEntryAuthFailed", (Exception,), {})
        coord = modules["homeassistant.helpers.update_coordinator"]
        coord.DataUpdateCoordinator = FakeCoordinator
        coord.CoordinatorEntity = FakeEntity
        coord.UpdateFailed = type("UpdateFailed", (Exception,), {})
        dt = modules["homeassistant.util.dt"]
        self.clock = MagicMock(return_value=NOW)
        dt.utcnow = self.clock
        dt.as_local = lambda value: value
        dt.DEFAULT_TIME_ZONE = timezone.utc
        modules["homeassistant.util"].dt = dt
        modules["homeassistant.components.button"].ButtonEntity = type("ButtonEntity", (), {})
        self.patcher = patch.dict(sys.modules, modules)
        self.patcher.start()
        self.addCleanup(self.patcher.stop)
        self.mod = importlib.import_module("ct_sync.coordinator")
        self.api = importlib.import_module("ct_sync.api")
        self.button = importlib.import_module("ct_sync.button")
        self.diag = importlib.import_module("ct_sync.diagnostics")
        self.entry = types.SimpleNamespace(data={"token": "private-token", "url": "private-server"}, options={})
        self.client = MagicMock()
        self.client.verify = AsyncMock(return_value=12)
        self.client.get_appointments = AsyncMock(return_value=[])
        self.rows = []
        self.client.get_list = AsyncMock(side_effect=lambda path, params: self.rows if "servicerequests" in path else [])
        self.client.get = AsyncMock(return_value={})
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
