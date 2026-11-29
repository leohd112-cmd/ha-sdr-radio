"""Gemeinsame Basisklasse aller Entitäten."""
from __future__ import annotations

from collections.abc import Awaitable

from homeassistant.config_entries import ConfigEntry
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .api import SdrApiError
from .const import DOMAIN
from .coordinator import SdrCoordinator


class SdrEntity(CoordinatorEntity[SdrCoordinator]):
    _attr_has_entity_name = True

    def __init__(self, coordinator: SdrCoordinator, entry: ConfigEntry, key: str, name: str) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{entry.entry_id}_{key}"
        self._attr_name = name
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name="SDR Radio",
            manufacturer="RTL-SDR",
            model="rtl_fm Add-on",
        )

    @property
    def status(self) -> dict:
        return self.coordinator.data["status"]

    async def _call(self, request: Awaitable) -> None:
        """Befehl ans Add-on senden, Fehler als Meldung anzeigen, danach Zustand neu laden."""
        try:
            await request
        except SdrApiError as err:
            raise HomeAssistantError(str(err)) from err
        await self.coordinator.async_refresh()
