"""SDR Radio: Steuerung eines RTL-SDR-Empfängers über das gleichnamige Add-on."""
from __future__ import annotations

import asyncio
import logging
from pathlib import Path

import aiohttp
import voluptuous as vol
from aiohttp import web

from homeassistant.components.frontend import add_extra_js_url
from homeassistant.components.http import HomeAssistantView, StaticPathConfig
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.typing import ConfigType

from .api import SdrApiError, SdrClient
from .const import (
    CARD_URL,
    CONF_HOST,
    CONF_PORT,
    DOMAIN,
    MODES,
    STREAM_PATH,
    VERSION,
)
from .coordinator import SdrCoordinator

_LOGGER = logging.getLogger(__name__)

PLATFORMS = ["select", "number", "switch", "sensor", "binary_sensor"]
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

_FREQ = cv.string
_MODE = vol.In(MODES)
_SQUELCH = vol.All(vol.Coerce(int), vol.Range(min=0, max=1000))
_GAIN = vol.All(vol.Coerce(float), vol.Range(min=0, max=50))

SERVICE_SCHEMAS = {
    "tune": vol.Schema(
        {
            vol.Optional("channel"): cv.string,
            vol.Optional("frequency"): _FREQ,
            vol.Optional("mode"): _MODE,
            vol.Optional("squelch"): _SQUELCH,
            vol.Optional("gain"): _GAIN,
        }
    ),
    "set_levels": vol.Schema({vol.Optional("squelch"): _SQUELCH, vol.Optional("gain"): _GAIN}),
    "power": vol.Schema({vol.Required("enabled"): cv.boolean}),
    "scan": vol.Schema({vol.Required("enabled"): cv.boolean}),
    "save_channel": vol.Schema(
        {
            vol.Optional("channel_id"): cv.string,
            vol.Optional("name"): cv.string,
            vol.Optional("frequency"): _FREQ,
            vol.Optional("mode"): _MODE,
            vol.Optional("squelch"): _SQUELCH,
            vol.Optional("gain"): _GAIN,
            vol.Optional("scan"): cv.boolean,
        }
    ),
    "delete_channel": vol.Schema({vol.Required("channel"): cv.string}),
}


def _coordinator(hass: HomeAssistant) -> SdrCoordinator:
    coordinators = hass.data.get(DOMAIN, {})
    if not coordinators:
        raise ServiceValidationError("SDR Radio ist nicht eingerichtet")
    return next(iter(coordinators.values()))


class SdrStreamView(HomeAssistantView):
    """Reicht den MP3-Stream des Add-ons über Home Assistant durch.

    Dadurch funktioniert der Stream auch über HTTPS / Nabu Casa / Reverse Proxy.
    Der Browser ruft die Adresse mit einer signierten URL auf (auth/sign_path).
    """

    url = STREAM_PATH
    name = "api:sdr_radio:stream"
    requires_auth = True

    def __init__(self, hass: HomeAssistant) -> None:
        self.hass = hass

    async def get(self, request: web.Request) -> web.StreamResponse:
        coordinators = self.hass.data.get(DOMAIN, {})
        if not coordinators:
            return web.Response(status=503, text="SDR Radio ist nicht eingerichtet")
        client: SdrClient = next(iter(coordinators.values())).client
        session = async_get_clientsession(self.hass)
        timeout = aiohttp.ClientTimeout(total=None, sock_connect=5, sock_read=30)
        try:
            upstream = await session.get(client.stream_url, timeout=timeout)
        except (aiohttp.ClientError, TimeoutError):
            return web.Response(status=502, text="Add-on nicht erreichbar")
        try:
            if upstream.status != 200:
                return web.Response(status=503, text="Empfänger ist aus")
            response = web.StreamResponse(
                status=200,
                headers={"Content-Type": "audio/mpeg", "Cache-Control": "no-cache, no-store"},
            )
            await response.prepare(request)
            try:
                async for chunk in upstream.content.iter_any():
                    await response.write(chunk)
            except (ConnectionResetError, aiohttp.ClientError, asyncio.TimeoutError):
                pass
            return response
        finally:
            upstream.release()


def _register_services(hass: HomeAssistant) -> None:
    async def run(request) -> None:
        try:
            await request
        except SdrApiError as err:
            raise HomeAssistantError(str(err)) from err

    async def after(coord: SdrCoordinator) -> None:
        await coord.async_refresh()

    async def svc_tune(call: ServiceCall) -> None:
        coord = _coordinator(hass)
        data = call.data
        if "channel" in data:
            chan = coord.find_channel(data["channel"])
            if chan is None:
                raise ServiceValidationError(f"Kanal „{data['channel']}“ existiert nicht")
            await run(coord.client.tune(channel_id=chan["id"]))
        elif "frequency" in data:
            await run(
                coord.client.tune(
                    frequency=data["frequency"],
                    mode=data.get("mode"),
                    squelch=data.get("squelch"),
                    gain=data.get("gain"),
                )
            )
        else:
            raise ServiceValidationError("Bitte einen Kanal oder eine Frequenz angeben")
        await after(coord)

    async def svc_set_levels(call: ServiceCall) -> None:
        coord = _coordinator(hass)
        if "squelch" not in call.data and "gain" not in call.data:
            raise ServiceValidationError("Squelch oder Verstärkung angeben")
        await run(coord.client.set_levels(squelch=call.data.get("squelch"), gain=call.data.get("gain")))
        await after(coord)

    async def svc_power(call: ServiceCall) -> None:
        coord = _coordinator(hass)
        await run(coord.client.power(call.data["enabled"]))
        await after(coord)

    async def svc_scan(call: ServiceCall) -> None:
        coord = _coordinator(hass)
        await run(coord.client.scan(call.data["enabled"]))
        await after(coord)

    async def svc_save_channel(call: ServiceCall) -> None:
        coord = _coordinator(hass)
        data = dict(call.data)
        channel_id = data.pop("channel_id", None)
        if channel_id:
            await run(coord.client.update_channel(channel_id, data))
        else:
            await run(coord.client.add_channel(data))
        await after(coord)

    async def svc_delete_channel(call: ServiceCall) -> None:
        coord = _coordinator(hass)
        chan = coord.find_channel(call.data["channel"])
        if chan is None:
            raise ServiceValidationError(f"Kanal „{call.data['channel']}“ existiert nicht")
        await run(coord.client.delete_channel(chan["id"]))
        await after(coord)

    handlers = {
        "tune": svc_tune,
        "set_levels": svc_set_levels,
        "power": svc_power,
        "scan": svc_scan,
        "save_channel": svc_save_channel,
        "delete_channel": svc_delete_channel,
    }
    for name, handler in handlers.items():
        hass.services.async_register(DOMAIN, name, handler, schema=SERVICE_SCHEMAS[name])


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    hass.data.setdefault(DOMAIN, {})

    card_file = Path(__file__).parent / "www" / "sdr-radio-card.js"
    await hass.http.async_register_static_paths(
        [StaticPathConfig(CARD_URL, str(card_file), cache_headers=False)]
    )
    add_extra_js_url(hass, f"{CARD_URL}?v={VERSION}")
    hass.http.register_view(SdrStreamView(hass))
    _register_services(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    client = SdrClient(async_get_clientsession(hass), entry.data[CONF_HOST], entry.data[CONF_PORT])
    coordinator = SdrCoordinator(hass, client, entry)
    await coordinator.async_config_entry_first_refresh()
    hass.data[DOMAIN][entry.entry_id] = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        hass.data[DOMAIN].pop(entry.entry_id, None)
    return unloaded
