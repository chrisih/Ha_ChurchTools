"""Verify that the dashboard resource is registered during integration setup."""
import importlib.util
import pathlib
import sys
import types
import unittest
from unittest.mock import AsyncMock, Mock, patch

ROOT = pathlib.Path(__file__).parents[1] / "custom_components/churchtools"


class TestSetup(unittest.IsolatedAsyncioTestCase):
    async def test_registers_card_once_for_integration_setup(self):
        modules = {}
        for name in ("homeassistant", "homeassistant.components",
                     "homeassistant.components.frontend", "homeassistant.components.http",
                     "homeassistant.config_entries", "homeassistant.core", "homeassistant.helpers",
                     "homeassistant.helpers.aiohttp_client", "ct_setup.api", "ct_setup.coordinator"):
            modules[name] = types.ModuleType(name)

        class StaticPathConfig:
            def __init__(self, url_path, path, cache_headers=True):
                self.url_path, self.path, self.cache_headers = url_path, path, cache_headers

        add_extra_js_url = modules["homeassistant.components.frontend"].add_extra_js_url = Mock()
        modules["homeassistant.components.http"].StaticPathConfig = StaticPathConfig
        modules["homeassistant.config_entries"].ConfigEntry = object
        modules["homeassistant.core"].HomeAssistant = object
        modules["homeassistant.helpers.aiohttp_client"].async_get_clientsession = lambda _: None
        modules["ct_setup.api"].ChurchToolsClient = object
        modules["ct_setup.coordinator"].ChurchToolsCoordinator = object
        spec = importlib.util.spec_from_file_location(
            "ct_setup", ROOT / "__init__.py", submodule_search_locations=[str(ROOT)]
        )
        integration = importlib.util.module_from_spec(spec)
        modules["ct_setup"] = integration
        with patch.dict(sys.modules, modules):
            spec.loader.exec_module(integration)
            register = AsyncMock()
            hass = types.SimpleNamespace(http=types.SimpleNamespace(async_register_static_paths=register))
            self.assertTrue(await integration.async_setup(hass, {}))
        paths = register.await_args.args[0]
        self.assertEqual(len(paths), 1)
        self.assertEqual(paths[0].url_path, "/churchtools/churchtools-todo-card.js")
        self.assertEqual(pathlib.Path(paths[0].path), ROOT / "frontend/churchtools-todo-card.js")
        self.assertTrue(pathlib.Path(paths[0].path).is_file())
        self.assertFalse(paths[0].cache_headers)
        add_extra_js_url.assert_called_once_with(hass, "/churchtools/churchtools-todo-card.js")
