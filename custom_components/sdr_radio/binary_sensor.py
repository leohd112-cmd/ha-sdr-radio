"""Signal aktiv = Squelch ist offen. Taugt als Auslöser für Automationen."""
from __future__ import annotations

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .entity import SdrEntity


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback) -> None:
    async_add_entities([SdrSignal(hass.data[DOMAIN][entry.entry_id], entry)])


class SdrSignal(SdrEntity, BinarySensorEntity):
    _attr_device_class = BinarySensorDeviceClass.SOUND

    def __init__(self, coordinator, entry) -> None:
        super().__init__(coordinator, entry, "signal", "Signal")

    @property
    def is_on(self) -> bool:
        return self.status["active"]

    @property
    def extra_state_attributes(self) -> dict:
        return {"error": self.status.get("error")}
