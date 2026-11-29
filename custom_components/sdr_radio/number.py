"""Squelch und Verstärkung als Schieberegler."""
from __future__ import annotations

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .entity import SdrEntity


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback) -> None:
    coordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([SdrSquelch(coordinator, entry), SdrGain(coordinator, entry)])


class SdrSquelch(SdrEntity, NumberEntity):
    _attr_icon = "mdi:volume-off"
    _attr_native_min_value = 0
    _attr_native_max_value = 500
    _attr_native_step = 1
    _attr_mode = NumberMode.SLIDER

    def __init__(self, coordinator, entry) -> None:
        super().__init__(coordinator, entry, "squelch", "Squelch")

    @property
    def native_value(self) -> float:
        return self.status["squelch"]

    async def async_set_native_value(self, value: float) -> None:
        await self._call(self.coordinator.client.set_levels(squelch=int(value)))


class SdrGain(SdrEntity, NumberEntity):
    _attr_icon = "mdi:signal"
    _attr_native_min_value = 0
    _attr_native_max_value = 50
    _attr_native_step = 0.5
    _attr_mode = NumberMode.SLIDER

    def __init__(self, coordinator, entry) -> None:
        super().__init__(coordinator, entry, "gain", "Verstärkung")

    @property
    def native_value(self) -> float:
        return self.status["gain"]

    async def async_set_native_value(self, value: float) -> None:
        await self._call(self.coordinator.client.set_levels(gain=float(value)))
