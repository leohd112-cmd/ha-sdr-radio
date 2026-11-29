"""Sensor für die aktuell eingestellte Frequenz."""
from __future__ import annotations

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import UnitOfFrequency
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .entity import SdrEntity


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback) -> None:
    async_add_entities([SdrFrequency(hass.data[DOMAIN][entry.entry_id], entry)])


class SdrFrequency(SdrEntity, SensorEntity):
    _attr_device_class = SensorDeviceClass.FREQUENCY
    _attr_native_unit_of_measurement = UnitOfFrequency.MEGAHERTZ
    _attr_suggested_display_precision = 4

    def __init__(self, coordinator, entry) -> None:
        super().__init__(coordinator, entry, "frequency", "Frequenz")

    @property
    def native_value(self) -> float | None:
        return self.status.get("frequency")
