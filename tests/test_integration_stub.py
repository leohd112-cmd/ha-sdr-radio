#!/usr/bin/env python3
"""Prüft die Logik der Integration (Entitäten, Services, Fehler) gegen den echten Add-on-Server.

Home Assistant selbst ist hier nicht installiert: die benötigten HA-Basisklassen werden
minimal nachgebildet. Das prüft NICHT die Kompatibilität mit einer echten HA-Version.
"""
import asyncio
import enum
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import types
import urllib.error
import urllib.request
from types import SimpleNamespace

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PORT = 18098


# ------------------------------------------------------------------ Stubs
def mod(name, **attrs):
    m = types.ModuleType(name)
    m.__dict__.update(attrs)
    sys.modules[name] = m
    parts = name.split(".")
    if len(parts) > 1:
        setattr(sys.modules[".".join(parts[:-1])], parts[-1], m)
    return m


class Generic:
    def __class_getitem__(cls, item):
        return cls


# aiohttp (auf urllib aufgesetzt)
class ClientError(Exception):
    pass


class _Resp:
    def __init__(self, status, body):
        self.status, self._body = status, body

    async def json(self, content_type=None):
        return json.loads(self._body)


class _Ctx:
    def __init__(self, method, url, payload):
        self.args = (method, url, payload)

    def _do(self):
        method, url, payload = self.args
        data = json.dumps(payload).encode() if payload is not None else None
        req = urllib.request.Request(url, data=data, method=method)
        if data:
            req.add_header("Content-Type", "application/json")
        try:
            with urllib.request.urlopen(req, timeout=8) as r:
                return _Resp(r.status, r.read())
        except urllib.error.HTTPError as err:
            return _Resp(err.code, err.read())
        except urllib.error.URLError as err:
            raise ClientError(str(err))

    async def __aenter__(self):
        return await asyncio.to_thread(self._do)

    async def __aexit__(self, *exc):
        return False


class ClientSession:
    def request(self, method, url, json=None):
        return _Ctx(method, url, json)


mod("aiohttp", ClientError=ClientError, ClientSession=ClientSession, ClientTimeout=lambda **k: None)
web = mod("aiohttp.web", Request=object, Response=object, StreamResponse=object)
sys.modules["aiohttp"].web = web

# voluptuous
mod("voluptuous", Schema=lambda x: x, Required=lambda k, default=None: k, Optional=lambda k: k,
    All=lambda *a: a, Coerce=lambda t: t, Range=lambda **k: k, In=lambda x: x)

# homeassistant
mod("homeassistant")
mod("homeassistant.components")


class HomeAssistantError(Exception):
    pass


class ServiceValidationError(HomeAssistantError):
    pass


class DataUpdateCoordinator(Generic):
    def __init__(self, hass, logger, name=None, update_interval=None, config_entry=None):
        self.hass, self.data, self.last_update_success = hass, None, True

    async def async_refresh(self):
        self.data = await self._async_update_data()

    async_config_entry_first_refresh = async_refresh


class CoordinatorEntity(Generic):
    def __init__(self, coordinator):
        self.coordinator = coordinator


class UpdateFailed(Exception):
    pass


class _Base:
    pass


class _Enum(enum.Enum):
    SLIDER = "slider"
    FREQUENCY = "frequency"
    SOUND = "sound"
    MEGAHERTZ = "MHz"


mod("homeassistant.const", UnitOfFrequency=_Enum)
mod("homeassistant.core", HomeAssistant=object, ServiceCall=object, callback=lambda f: f)
mod("homeassistant.exceptions", HomeAssistantError=HomeAssistantError, ServiceValidationError=ServiceValidationError)
mod("homeassistant.config_entries", ConfigEntry=object, ConfigFlow=type("ConfigFlow", (), {"__init_subclass__": classmethod(lambda cls, **k: None)}), ConfigFlowResult=dict)
mod("homeassistant.helpers")
mod("homeassistant.helpers.config_validation", string=str, boolean=bool, config_entry_only_config_schema=lambda d: {})
mod("homeassistant.helpers.aiohttp_client", async_get_clientsession=lambda hass: ClientSession())
mod("homeassistant.helpers.typing", ConfigType=dict)
mod("homeassistant.helpers.device_registry", DeviceInfo=dict)
mod("homeassistant.helpers.entity_platform", AddEntitiesCallback=object)
mod("homeassistant.helpers.update_coordinator", DataUpdateCoordinator=DataUpdateCoordinator,
    CoordinatorEntity=CoordinatorEntity, UpdateFailed=UpdateFailed)
mod("homeassistant.components.frontend", add_extra_js_url=lambda hass, url: hass.js.append(url))
mod("homeassistant.components.http", HomeAssistantView=_Base, StaticPathConfig=lambda *a, **k: a)
mod("homeassistant.components.select", SelectEntity=_Base)
mod("homeassistant.components.number", NumberEntity=_Base, NumberMode=_Enum)
mod("homeassistant.components.switch", SwitchEntity=_Base)
mod("homeassistant.components.sensor", SensorEntity=_Base, SensorDeviceClass=_Enum)
mod("homeassistant.components.binary_sensor", BinarySensorEntity=_Base, BinarySensorDeviceClass=_Enum)

sys.path.insert(0, ROOT)
import custom_components.sdr_radio as integ  # noqa: E402
from custom_components.sdr_radio import (binary_sensor, number, select, sensor, switch)  # noqa: E402
from custom_components.sdr_radio.const import DOMAIN  # noqa: E402

# ------------------------------------------------------------------ Server
tmp = tempfile.mkdtemp()
fake_log = os.path.join(tmp, "rtl.log")
open(fake_log, "w").close()
with open(os.path.join(tmp, "options.json"), "w") as fh:
    json.dump({"scan_dwell": 0.8, "scan_hold": 1.0}, fh)
env = dict(os.environ, DATA_DIR=tmp, PORT=str(PORT), RTL_FM_BIN=os.path.join(ROOT, "tests", "fake_rtl_fm.py"),
           FAKE_LOG=fake_log, FAKE_ACTIVE="118700000", FAKE_LIMIT="300")
server = subprocess.Popen([sys.executable, "-m", "app.main"], cwd=os.path.join(ROOT, "sdr_radio"), env=env,
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
passed = failed = 0


def check(name, cond, extra=""):
    global passed, failed
    if cond:
        passed += 1
        print(f"  ok   {name}")
    else:
        failed += 1
        print(f"  FAIL {name} {extra}")


async def expect_error(coro, kind):
    try:
        await coro
    except kind as err:
        return str(err)
    except Exception as err:  # noqa: BLE001
        return None
    return None


async def waitfor(fn, timeout=6):
    end = time.time() + timeout
    while time.time() < end:
        if fn():
            return True
        await asyncio.sleep(0.1)
    return False


async def main():
    hass = SimpleNamespace(data={}, js=[], views=[], services_reg={})
    hass.http = SimpleNamespace(async_register_static_paths=lambda cfg: asyncio.sleep(0),
                                register_view=lambda v: hass.views.append(v))
    hass.services = SimpleNamespace(async_register=lambda d, n, h, schema=None: hass.services_reg.__setitem__(n, h))
    entities = []

    async def forward(entry, platforms):
        for p in platforms:
            m = sys.modules[f"custom_components.sdr_radio.{p}"]
            await m.async_setup_entry(hass, entry, entities.extend)

    hass.config_entries = SimpleNamespace(async_forward_entry_setups=forward,
                                          async_unload_platforms=lambda e, p: asyncio.sleep(0, True))
    entry = SimpleNamespace(entry_id="e1", data={"host": "127.0.0.1", "port": PORT})

    print("Einrichtung")
    check("async_setup", await integ.async_setup(hass, {}) is True)
    check("Karte wird automatisch geladen", len(hass.js) == 1 and "sdr-radio-card.js" in hass.js[0], str(hass.js))
    check("Stream-View registriert", len(hass.views) == 1 and hass.views[0].url == "/api/sdr_radio/stream")
    check("6 Services registriert", set(hass.services_reg) == {"tune", "set_levels", "power", "scan", "save_channel", "delete_channel"})

    for _ in range(40):  # Server hochfahren lassen
        try:
            await asyncio.to_thread(urllib.request.urlopen, f"http://127.0.0.1:{PORT}/api/status", None, 2)
            break
        except Exception:  # noqa: BLE001
            await asyncio.sleep(0.2)

    # Nicht erreichbarer Host -> ConfigEntryNotReady-Pfad (UpdateFailed)
    bad = SimpleNamespace(entry_id="bad", data={"host": "127.0.0.1", "port": 1})
    coord_bad = integ.SdrCoordinator(hass, integ.SdrClient(ClientSession(), "127.0.0.1", 1), bad)
    check("Nicht erreichbares Add-on -> UpdateFailed", await expect_error(coord_bad.async_refresh(), UpdateFailed) is not None)

    check("async_setup_entry", await integ.async_setup_entry(hass, entry) is True)
    by_id = {e._attr_unique_id: e for e in entities}
    check("7 Entitäten angelegt", len(entities) == 7, str(sorted(by_id)))
    coord = hass.data[DOMAIN]["e1"]

    svc = hass.services_reg
    print("Kanäle per Service")
    await svc["save_channel"](SimpleNamespace(data={"name": "Tower", "frequency": "118,700", "mode": "am", "squelch": 100}))
    await svc["save_channel"](SimpleNamespace(data={"name": "PMR 1", "frequency": "446.00625", "mode": "nfm", "squelch": 80, "scan": False}))
    names = [c["name"] for c in coord.data["channels"]]
    check("Kanäle angelegt und im Coordinator sichtbar", names == ["Tower", "PMR 1"], str(names))
    msg = await expect_error(svc["save_channel"](SimpleNamespace(data={"name": "Tower", "frequency": "100"})), HomeAssistantError)
    check("Doppelter Name -> verständliche HomeAssistantError", msg is not None and "Namen" in msg, str(msg))
    msg = await expect_error(svc["save_channel"](SimpleNamespace(data={"name": "X", "frequency": "9999"})), HomeAssistantError)
    check("Ungültige Frequenz -> HomeAssistantError", msg is not None and "Frequenz" in msg, str(msg))

    sel = by_id["e1_channel"]
    check("Select: Optionen = Kanalnamen", sel.options == ["Tower", "PMR 1"])
    check("Select: ohne Auswahl None", sel.current_option is None)

    print("Empfänger")
    await by_id["e1_power"].async_turn_on()
    check("Power-Schalter an", by_id["e1_power"].is_on is True)
    await sel.async_select_option("Tower")
    check("Select: aktueller Kanal", sel.current_option == "Tower")
    check("Frequenz-Sensor 118.7 MHz", by_id["e1_frequency"].native_value == 118.7)
    attrs = sel.extra_state_attributes
    check("Select-Attribute für Karte", attrs["frequency"] == 118.7 and attrs["mode"] == "am" and len(attrs["channels"]) == 2 and attrs["power"] is True)
    ok = False
    for _ in range(50):
        await coord.async_refresh()
        if by_id["e1_signal"].is_on:
            ok = True
            break
        await asyncio.sleep(0.1)
    check("Signal-Sensor ist an bei offenem Squelch", ok)
    msg = await expect_error(sel.async_select_option("Gibt es nicht"), ServiceValidationError)
    check("Select: unbekannter Kanal -> ServiceValidationError", msg is not None)

    print("Squelch / Gain")
    await by_id["e1_squelch"].async_set_native_value(420.0)
    check("Squelch-Entität übernimmt Wert", by_id["e1_squelch"].native_value == 420)
    await by_id["e1_gain"].async_set_native_value(28.5)
    check("Gain-Entität übernimmt Wert", by_id["e1_gain"].native_value == 28.5)
    await svc["set_levels"](SimpleNamespace(data={"squelch": 100, "gain": 10.0}))
    check("Service set_levels", by_id["e1_squelch"].native_value == 100 and by_id["e1_gain"].native_value == 10.0)
    msg = await expect_error(svc["set_levels"](SimpleNamespace(data={})), ServiceValidationError)
    check("set_levels ohne Angabe -> Fehler", msg is not None)

    print("Tune-Service")
    await svc["tune"](SimpleNamespace(data={"channel": "pmr 1"}))
    check("Tune per Kanalname (case-insensitive)", sel.current_option == "PMR 1")
    await svc["tune"](SimpleNamespace(data={"frequency": "121.5", "mode": "am", "squelch": 90}))
    check("Tune per Frequenz", by_id["e1_frequency"].native_value == 121.5 and sel.current_option is None)
    msg = await expect_error(svc["tune"](SimpleNamespace(data={})), ServiceValidationError)
    check("Tune ohne Angabe -> ServiceValidationError", msg is not None)
    msg = await expect_error(svc["tune"](SimpleNamespace(data={"channel": "xyz"})), ServiceValidationError)
    check("Tune auf unbekannten Kanal -> ServiceValidationError", msg is not None)

    print("Scanner")
    await svc["save_channel"](SimpleNamespace(data={"channel_id": coord.find_channel("PMR 1")["id"], "scan": False}))
    await by_id["e1_scan"].async_turn_on()
    check("Scanner-Schalter an", by_id["e1_scan"].is_on is True)
    await by_id["e1_scan"].async_turn_off()
    check("Scanner-Schalter aus", by_id["e1_scan"].is_on is False)
    await svc["save_channel"](SimpleNamespace(data={"channel_id": coord.find_channel("Tower")["id"], "scan": False}))
    msg = await expect_error(by_id["e1_scan"].async_turn_on(), HomeAssistantError)
    check("Scanner ohne Kandidaten -> Hinweis", msg is not None and "Scan" in msg, str(msg))

    print("Löschen & Aus")
    await svc["delete_channel"](SimpleNamespace(data={"channel": "PMR 1"}))
    check("Kanal gelöscht", [c["name"] for c in coord.data["channels"]] == ["Tower"])
    await svc["power"](SimpleNamespace(data={"enabled": False}))
    check("Service power aus", by_id["e1_power"].is_on is False)
    check("Unload", await integ.async_unload_entry(hass, entry) is True and "e1" not in hass.data[DOMAIN])


try:
    asyncio.run(main())
finally:
    server.terminate()
    server.wait(10)
    shutil.rmtree(tmp, ignore_errors=True)
print(f"\n{passed} bestanden, {failed} fehlgeschlagen")
sys.exit(1 if failed else 0)
