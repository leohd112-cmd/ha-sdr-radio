"""Kanalauswahl. Trägt zusätzlich alle Daten, die die Dashboard-Karte braucht."""
from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .entity import SdrEntity


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback) -> None:
    async_add_entities([SdrChannelSelect(hass.data[DOMAIN][entry.entry_id], entry)])


class SdrChannelSelect(SdrEntity, SelectEntity):
    _attr_icon = "mdi:radio-tower"
    _unrecorded_attributes = frozenset(
        {"channels", "frequency", "mode", "squelch", "gain", "power", "scanning", "active", "listeners", "error"}
    )

    def __init__(self, coordinator, entry) -> None:
        super().__init__(coordinator, entry, "channel", "Kanal")

    @property
    def options(self) -> list[str]:
        return [chan["name"] for chan in self.coordinator.data["channels"]]

    @property
    def current_option(self) -> str | None:
        channel_id = self.status.get("channel_id")
        for chan in self.coordinator.data["channels"]:
            if chan["id"] == channel_id:
                return chan["name"]
        return None

    async def async_select_option(self, option: str) -> None:
        chan = self.coordinator.find_channel(option)
        if chan is None:
            raise ServiceValidationError(f"Kanal „{option}“ existiert nicht")
        await self._call(self.coordinator.client.tune(channel_id=chan["id"]))

    @property
    def extra_state_attributes(self) -> dict:
        status = self.status
        return {
            "channels": self.coordinator.data["channels"],
            "channel_id": status.get("channel_id"),
            "frequency": status.get("frequency"),
            "mode": status.get("mode"),
            "squelch": status.get("squelch"),
            "gain": status.get("gain"),
            "power": status.get("power"),
            "scanning": status.get("scanning"),
            "active": status.get("active"),
            "listeners": status.get("listeners"),
            "error": status.get("error"),
        }
