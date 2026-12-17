"""HTTP client tests; no live ChurchTools installation or token required."""

import importlib
import pathlib
import sys
import types
import unittest
from unittest.mock import AsyncMock, MagicMock

# Import API and pure helpers without executing Home Assistant's entry point.
package = types.ModuleType("ct_test_package")
package.__path__ = [str(pathlib.Path(__file__).parents[1] / "custom_components/churchtools")]
sys.modules[package.__name__] = package
api = importlib.import_module("ct_test_package.api")


class TestAPI(unittest.IsolatedAsyncioTestCase):
    def make_client(self, *bodies):
        session = MagicMock()
        contexts = []
        for status, body in bodies:
            response = MagicMock(status=status)
            response.json = AsyncMock(return_value=body)
            context = MagicMock()
            context.__aenter__ = AsyncMock(return_value=response)
            context.__aexit__ = AsyncMock(return_value=False)
            contexts.append(context)
        session.get.side_effect = contexts
        session.post.side_effect = contexts
        return api.ChurchToolsClient(session, "https://church.example/", "test-token"), session

    async def test_authenticated_identity_and_no_redirects(self):
        client, session = self.make_client((200, {"data": {"id": 12}}))
        self.assertEqual(await client.verify(), 12)
        args, kwargs = session.get.call_args
        self.assertEqual(args[0], "https://church.example/api/whoami")
        self.assertEqual(kwargs["headers"]["Authorization"], "Login test-token")
        self.assertFalse(kwargs["allow_redirects"])

    async def test_auth_failure(self):
        client, _ = self.make_client((401, {}))
        with self.assertRaises(api.ChurchToolsAuthenticationError):
            await client.verify()

    async def test_permission_failure_not_empty(self):
        client, _ = self.make_client((403, {}))
        with self.assertRaises(api.ChurchToolsPermissionError):
            await client.get_list("/persons/12/servicerequests")

    async def test_accept_sends_authenticated_post_without_redirects(self):
        client, session = self.make_client((200, {"data": {"id": 13, "isAccepted": True}}))
        result = await client.accept_service_request(8, 12)
        self.assertTrue(result["isAccepted"])
        args, kwargs = session.post.call_args
        self.assertEqual(args[0], "https://church.example/api/events/8/servicerequests/12/accept")
        self.assertEqual(kwargs["headers"]["Authorization"], "Login test-token")
        self.assertEqual(kwargs["json"], {})
        self.assertFalse(kwargs["allow_redirects"])

    async def test_accept_rejects_unconfirmed_response_and_permission_failure(self):
        client, _ = self.make_client((200, {"data": {"id": 13, "isAccepted": False}}))
        with self.assertRaises(api.ChurchToolsResponseError):
            await client.accept_service_request(8, 12)
        client, _ = self.make_client((403, {}))
        with self.assertRaises(api.ChurchToolsPermissionError):
            await client.accept_service_request(8, 12)

    async def test_reject_malformed_response(self):
        client, _ = self.make_client((200, {"data": {"error": "not a list"}}))
        with self.assertRaises(api.ChurchToolsError):
            await client.get_list("/events")

    async def test_pagination(self):
        client, session = self.make_client(
            (200, {"data": [{"id": 1}], "meta": {"pagination": {"current": 1, "lastPage": 2}}}),
            (200, {"data": [{"id": 2}], "meta": {"pagination": {"current": 2, "lastPage": 2}}}),
        )
        self.assertEqual(await client.get_list("/events"), [{"id": 1}, {"id": 2}])
        self.assertEqual(session.get.call_args.kwargs["params"]["page"], "2")

    async def test_calendar_ids(self):
        client, session = self.make_client(
            (200, {"data": [{"id": 21}, {"id": 23}]}),
            (200, {"data": [{"id": 1}]}),
        )
        result = await client.get_appointments("2026-12-01", "2027-01-01")
        self.assertEqual(result, [{"id": 1}])
        self.assertEqual(session.get.call_args.kwargs["params"]["calendar_ids[]"], ["21", "23"])
        self.assertEqual(session.get.call_args.kwargs["params"]["from"], "2026-12-01")

    def test_https_instance_root(self):
        self.assertEqual(api.normalize_url(" https://church.example/ "), "https://church.example")
        for url in ("http://church.example", "https://evil@church.example", "https://church.example/api"):
            with self.assertRaises(ValueError):
                api.normalize_url(url)


if __name__ == "__main__":
    unittest.main()
