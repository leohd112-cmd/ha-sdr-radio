"""Schalter für Empfänger und Scanner."""
from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .entity import SdrEntity


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback) -> None:
    coordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([SdrPowerSwitch(coordinator, entry), SdrScanSwitch(coordinator, entry)])


class SdrPowerSwitch(SdrEntity, SwitchEntity):
    _attr_icon = "mdi:radio"

    def __init__(self, coordinator, entry) -> None:
        super().__init__(coordinator, entry, "power", "Empfänger")

    @property
    def is_on(self) -> bool:
        return self.status["power"]

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self._call(self.coordinator.client.power(True))

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._call(self.coordinator.client.power(False))


class SdrScanSwitch(SdrEntity, SwitchEntity):
    _attr_icon = "mdi:radar"

    def __init__(self, coordinator, entry) -> None:
        super().__init__(coordinator, entry, "scan", "Scanner")

    @property
    def is_on(self) -> bool:
        return self.status["scanning"]

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self._call(self.coordinator.client.scan(True))

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._call(self.coordinator.client.scan(False))
