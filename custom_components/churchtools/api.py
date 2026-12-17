"""Async ChurchTools REST client."""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any
from urllib.parse import urlsplit

from aiohttp import ClientError, ClientSession, ClientTimeout


class ChurchToolsError(Exception):
    """API request failure."""


class ChurchToolsAuthenticationError(ChurchToolsError):
    """Authentication or authorization failure."""


def normalize_url(value: str) -> str:
    """Require a HTTPS instance root, without credentials or paths."""
    parsed = urlsplit(value.strip())
    if (
        parsed.scheme != "https"
        or not parsed.hostname
        or parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
        or parsed.port
        or parsed.path.strip("/")
    ):
        raise ValueError("Provide the ChurchTools HTTPS instance root.")
    return f"https://{parsed.hostname.lower()}"


class ChurchToolsClient:
    """Wrap read-only endpoints using a ChurchTools login token."""

    def __init__(self, session: ClientSession, url: str, token: str) -> None:
        self._session = session
        self.url = normalize_url(url)
        self._token = token

    async def get(self, path: str, params: Mapping[str, Any] | None = None) -> Any:
        if not path.startswith("/") or path.startswith("//") or ".." in path or "?" in path:
            raise ValueError("Invalid API path")
        try:
            async with self._session.get(
                f"{self.url}/api{path}",
                headers={"Authorization": f"Login {self._token}", "Accept": "application/json"},
                params=params,
                timeout=ClientTimeout(total=20),
                allow_redirects=False,
            ) as response:
                if response.status in (401, 403):
                    raise ChurchToolsAuthenticationError("Access denied")
                if response.status >= 300:
                    raise ChurchToolsError(f"ChurchTools HTTP {response.status} for {path}")
                try:
                    body = await response.json(content_type=None)
                except (ValueError, ClientError) as err:
                    raise ChurchToolsError("Invalid JSON response") from err
                return body.get("data", body) if isinstance(body, dict) else body
        except (ClientError, TimeoutError) as err:
            raise ChurchToolsError("Cannot reach ChurchTools") from err

    async def verify(self) -> None:
        await self.get("/whoami")
