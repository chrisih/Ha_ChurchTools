"""Async ChurchTools REST client."""

from __future__ import annotations

from typing import Any
from urllib.parse import urlsplit

from aiohttp import ClientError, ClientSession, ClientTimeout

from .models import object_value, positive_id


class ChurchToolsError(Exception):
    """API request failure."""


class ChurchToolsResponseError(ChurchToolsError):
    """API returned an unexpected response structure."""


class ChurchToolsConnectionError(ChurchToolsError):
    """Transport failure or timeout."""


class ChurchToolsAuthenticationError(ChurchToolsError):
    """Invalid or revoked login token."""


class ChurchToolsPermissionError(ChurchToolsError):
    """The logged-in person is not authorized for a section."""


class ChurchToolsNotFound(ChurchToolsError):
    """The requested resource does not exist."""


def normalize_url(value: str) -> str:
    """Require an HTTPS instance root, without credentials or paths."""
    parsed = urlsplit(value.strip())
    if (
        parsed.scheme != "https" or not parsed.hostname
        or parsed.username or parsed.password or parsed.query or parsed.fragment
        or parsed.port or parsed.path.strip("/")
        or any(c.isspace() for c in parsed.netloc) or "\\" in parsed.netloc
    ):
        raise ValueError("Provide the ChurchTools HTTPS instance root.")
    return f"https://{parsed.netloc.lower()}"


class ChurchToolsClient:
    """Access REST endpoints using a ChurchTools login token."""

    def __init__(self, session: ClientSession, url: str, token: str) -> None:
        self._session = session
        self.url = normalize_url(url)
        self._token = token.strip()

    async def _request(self, method: str, path: str, params=None, json=None) -> dict:
        if not path.startswith("/") or path.startswith("//") or ".." in path or "?" in path:
            raise ValueError("Invalid API path")
        try:
            async with getattr(self._session, method.lower())(
                f"{self.url}/api{path}",
                headers={"Authorization": f"Login {self._token}", "Accept": "application/json"},
                params=params,
                **({"json": json} if json is not None else {}),
                timeout=ClientTimeout(total=20),
                allow_redirects=False,
            ) as response:
                if response.status == 401:
                    raise ChurchToolsAuthenticationError("Invalid ChurchTools credentials")
                if response.status == 403:
                    raise ChurchToolsPermissionError("ChurchTools permission denied")
                if response.status == 404:
                    raise ChurchToolsNotFound("ChurchTools resource not found")
                if response.status >= 300:
                    raise ChurchToolsError(f"ChurchTools HTTP {response.status}")
                try:
                    body = await response.json(content_type=None)
                except (ValueError, ClientError) as err:
                    raise ChurchToolsResponseError("Invalid JSON response") from err
                if not isinstance(body, dict) or "data" not in body:
                    raise ChurchToolsResponseError("Unexpected ChurchTools response")
                return body
        except (ClientError, TimeoutError) as err:
            raise ChurchToolsConnectionError("Cannot reach ChurchTools") from err

    async def _get(self, path: str, params=None) -> dict:
        return await self._request("GET", path, params=params)

    async def get(self, path: str, params=None) -> Any:
        return (await self._get(path, params))["data"]

    async def accept_service_request(self, event_id: int, request_id: int) -> Any:
        """Accept a personal service request; IDs must be validated by the caller."""
        if (type(event_id) is not int or type(request_id) is not int
                or not positive_id(event_id) or not positive_id(request_id)):
            raise ValueError("Invalid service request identifiers")
        result = (await self._request(
            "POST", f"/events/{event_id}/servicerequests/{request_id}/accept", json={}
        ))["data"]
        if (not isinstance(result, dict) or positive_id(result.get("id")) is None
                or result.get("isAccepted", result.get("agreed")) is not True):
            raise ChurchToolsResponseError("Unexpected service acceptance response")
        return result

    async def get_list(self, path: str, params=None) -> list[dict]:
        """Read lists and follow metadata pagination, never external URLs."""
        result = []
        params = dict(params or {})
        for page in range(1, 101):
            query = params if page == 1 else {**params, "page": str(page)}
            body = await self._get(path, query)
            data = body["data"]
            if not isinstance(data, list) or not all(isinstance(row, dict) for row in data):
                raise ChurchToolsResponseError("Unexpected ChurchTools list response")
            result.extend(data)
            meta = object_value(body.get("meta"))
            pagination = object_value(meta.get("pagination"))
            last = pagination.get("lastPage")
            if not data or not isinstance(last, int) or page >= last:
                return result
            if pagination.get("current", page) != page:
                raise ChurchToolsResponseError("Unexpected ChurchTools pagination")
        raise ChurchToolsResponseError("ChurchTools pagination limit exceeded")

    async def verify(self) -> int:
        """Resolve the actual token owner, not a user-entered person ID."""
        person = await self.get("/whoami")
        person_id = positive_id(person.get("id")) if isinstance(person, dict) else None
        if person_id is None:
            raise ChurchToolsAuthenticationError("ChurchTools user not authenticated")
        return person_id

    async def get_appointments(self, from_date: str, to_date: str) -> list[dict]:
        calendars = await self.get_list("/calendars")
        ids = [str(id_) for row in calendars if (id_ := positive_id(row.get("id")))]
        if not ids:
            return []
        rows = []
        for offset in range(0, len(ids), 40):
            rows.extend(await self.get_list("/calendars/appointments", {
                "calendar_ids[]": ids[offset:offset + 40],
                "from": from_date, "to": to_date,
            }))
        return rows
