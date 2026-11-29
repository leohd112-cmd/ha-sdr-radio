"""Holt regelmäßig Status und Kanalliste vom Add-on."""
from __future__ import annotations

import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import SdrApiError, SdrClient
from .const import DOMAIN, SCAN_INTERVAL

_LOGGER = logging.getLogger(__name__)


class SdrCoordinator(DataUpdateCoordinator[dict]):
    def __init__(self, hass: HomeAssistant, client: SdrClient, entry: ConfigEntry) -> None:
        super().__init__(
            hass, _LOGGER, name=DOMAIN, update_interval=SCAN_INTERVAL, config_entry=entry
        )
        self.client = client

    async def _async_update_data(self) -> dict:
        try:
            return await self.client.state()
        except SdrApiError as err:
            raise UpdateFailed(str(err)) from err

    def find_channel(self, key: str) -> dict | None:
        """Kanal per ID oder Name (ohne Groß-/Kleinschreibung) finden."""
        wanted = str(key).strip().lower()
        for chan in self.data["channels"]:
            if chan["id"] == key or chan["name"].lower() == wanted:
                return chan
        return None
