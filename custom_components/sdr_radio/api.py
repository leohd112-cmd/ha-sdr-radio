"""Kleiner Client für die HTTP-API des SDR-Radio-Add-ons."""
from __future__ import annotations

import asyncio
from typing import Any

import aiohttp


class SdrApiError(Exception):
    """Add-on nicht erreichbar oder Anfrage abgelehnt."""


class SdrClient:
    def __init__(self, session: aiohttp.ClientSession, host: str, port: int) -> None:
        self._session = session
        self.base = f"http://{host}:{port}"

    @property
    def stream_url(self) -> str:
        return f"{self.base}/stream.mp3"

    async def _request(self, method: str, path: str, payload: dict | None = None) -> Any:
        try:
            async with asyncio.timeout(10):
                async with self._session.request(method, self.base + path, json=payload) as resp:
                    data = await resp.json(content_type=None)
                    if resp.status >= 400:
                        message = data.get("error") if isinstance(data, dict) else None
                        raise SdrApiError(message or f"HTTP {resp.status}")
                    return data
        except (aiohttp.ClientError, TimeoutError, ValueError) as err:
            raise SdrApiError(f"Add-on nicht erreichbar: {err}") from err

    async def state(self) -> dict:
        return await self._request("GET", "/api/state")

    async def status(self) -> dict:
        return await self._request("GET", "/api/status")

    async def tune(self, **kwargs: Any) -> dict:
        payload = {k: v for k, v in kwargs.items() if v is not None}
        return await self._request("POST", "/api/tune", payload)

    async def set_levels(self, squelch: int | None = None, gain: float | None = None) -> dict:
        payload = {}
        if squelch is not None:
            payload["squelch"] = squelch
        if gain is not None:
            payload["gain"] = gain
        return await self._request("POST", "/api/settings", payload)

    async def power(self, enabled: bool) -> dict:
        return await self._request("POST", "/api/power", {"on": enabled})

    async def scan(self, enabled: bool) -> dict:
        return await self._request("POST", "/api/scan", {"on": enabled})

    async def add_channel(self, payload: dict) -> dict:
        return await self._request("POST", "/api/channels", payload)

    async def update_channel(self, channel_id: str, payload: dict) -> dict:
        return await self._request("PUT", f"/api/channels/{channel_id}", payload)

    async def delete_channel(self, channel_id: str) -> dict:
        return await self._request("DELETE", f"/api/channels/{channel_id}")
