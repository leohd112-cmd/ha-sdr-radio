"""HTTP-API und MP3-Stream des SDR-Radio-Add-ons (nur Standardbibliothek)."""
import asyncio
import json
import logging
import os
import re
import signal

from . import storage
from .radio import MODE_ARGS, Radio, RadioError

VERSION = "0.1.0"
PORT = int(os.environ.get("PORT", "8099"))
MAX_BODY = 64 * 1024

log = logging.getLogger("sdr.main")

STATUS_TEXT = {
    200: "OK", 201: "Created", 400: "Bad Request", 404: "Not Found",
    405: "Method Not Allowed", 409: "Conflict", 413: "Payload Too Large",
    500: "Internal Server Error",
}


class HttpError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status
        self.message = message


class Request:
    def __init__(self, method, path, body):
        self.method = method
        self.path = path
        self.body = body

    def json(self):
        if not self.body:
            return {}
        try:
            data = json.loads(self.body.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            raise HttpError(400, "Ungültiges JSON")
        if not isinstance(data, dict):
            raise HttpError(400, "JSON-Objekt erwartet")
        return data


class App:
    def __init__(self):
        self.options = storage.load_options()
        self.channels = storage.Channels()
        self.state = storage.State()
        self.radio = Radio(self.options, on_change=self._persist)
        self.radio.restore(self.state.load())

    def _persist(self):
        self.state.save(self.radio.snapshot())

    # --------------------------------------------------------------- Handler
    def full_status(self):
        data = self.radio.status()
        data["version"] = VERSION
        data["modes"] = list(MODE_ARGS)
        return data

    async def get_status(self, req):
        return 200, self.full_status()

    async def get_state(self, req):
        return 200, {"status": self.full_status(), "channels": self.channels.items}

    async def get_channels(self, req):
        return 200, {"channels": self.channels.items}

    async def add_channel(self, req):
        try:
            chan = self.channels.add(req.json())
        except ValueError as err:
            raise HttpError(400, str(err))
        return 201, chan

    async def update_channel(self, req, channel_id):
        try:
            chan = self.channels.update(channel_id, req.json())
        except KeyError:
            raise HttpError(404, "Kanal nicht gefunden")
        except ValueError as err:
            raise HttpError(400, str(err))
        radio = self.radio
        if radio.channel_id == channel_id and (
            (radio.frequency, radio.mode, radio.squelch, radio.gain)
            != (chan["frequency"], chan["mode"], chan["squelch"], chan["gain"])
        ):
            await radio.tune(
                chan["frequency"], chan["mode"], chan["squelch"], chan["gain"],
                channel_id, stop_scan=False,
            )
        return 200, chan

    async def delete_channel(self, req, channel_id):
        try:
            self.channels.delete(channel_id)
        except KeyError:
            raise HttpError(404, "Kanal nicht gefunden")
        if self.radio.channel_id == channel_id:
            self.radio.channel_id = None
            self._persist()
        return 200, {"deleted": channel_id}

    async def tune(self, req):
        data = req.json()
        radio = self.radio
        try:
            if data.get("channel_id"):
                chan = self.channels.get(str(data["channel_id"]))
                if chan is None:
                    raise HttpError(404, "Kanal nicht gefunden")
                args = (chan["frequency"], chan["mode"], chan["squelch"], chan["gain"], chan["id"])
            else:
                if "frequency" not in data:
                    raise HttpError(400, "Frequenz oder Kanal fehlt")
                args = (
                    storage.parse_frequency(data["frequency"]),
                    storage.parse_mode(data.get("mode", radio.mode)),
                    storage.parse_squelch(data.get("squelch", radio.squelch)),
                    storage.parse_gain(data.get("gain", radio.gain)),
                    None,
                )
        except ValueError as err:
            raise HttpError(400, str(err))
        await radio.tune(*args)
        return 200, self.full_status()

    async def settings(self, req):
        data = req.json()
        try:
            squelch = storage.parse_squelch(data["squelch"]) if "squelch" in data else None
            gain = storage.parse_gain(data["gain"]) if "gain" in data else None
        except ValueError as err:
            raise HttpError(400, str(err))
        await self.radio.set_levels(squelch=squelch, gain=gain)
        return 200, self.full_status()

    async def power(self, req):
        data = req.json()
        if "on" not in data:
            raise HttpError(400, "Feld „on“ fehlt")
        try:
            if data["on"]:
                await self.radio.power_on()
            else:
                await self.radio.power_off()
        except RadioError as err:
            raise HttpError(409, str(err))
        return 200, self.full_status()

    async def scan(self, req):
        data = req.json()
        if "on" not in data:
            raise HttpError(400, "Feld „on“ fehlt")
        try:
            if data["on"]:
                await self.radio.start_scan(lambda: self.channels.items)
            else:
                await self.radio.stop_scan()
        except RadioError as err:
            raise HttpError(409, str(err))
        return 200, self.full_status()

    # ---------------------------------------------------------------- Routing
    def route(self, method, path):
        table = [
            ("GET", r"/api/status", self.get_status),
            ("GET", r"/api/state", self.get_state),
            ("GET", r"/api/channels", self.get_channels),
            ("POST", r"/api/channels", self.add_channel),
            ("PUT", r"/api/channels/([0-9a-f]+)", self.update_channel),
            ("DELETE", r"/api/channels/([0-9a-f]+)", self.delete_channel),
            ("POST", r"/api/tune", self.tune),
            ("POST", r"/api/settings", self.settings),
            ("POST", r"/api/power", self.power),
            ("POST", r"/api/scan", self.scan),
        ]
        path_matched = False
        for verb, pattern, handler in table:
            match = re.fullmatch(pattern, path)
            if match:
                path_matched = True
                if verb == method:
                    return handler, match.groups()
        if path_matched:
            raise HttpError(405, "Methode nicht erlaubt")
        raise HttpError(404, "Nicht gefunden")


# ------------------------------------------------------------------- HTTP-Teil
async def read_request(reader):
    head = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), 10)
    lines = head.decode("latin-1").split("\r\n")
    try:
        method, target, _ = lines[0].split(" ", 2)
    except ValueError:
        raise HttpError(400, "Ungültige Anfrage")
    headers = {}
    for line in lines[1:]:
        if ":" in line:
            key, value = line.split(":", 1)
            headers[key.strip().lower()] = value.strip()
    try:
        length = int(headers.get("content-length", "0"))
    except ValueError:
        raise HttpError(400, "Ungültige Content-Length")
    if length > MAX_BODY:
        raise HttpError(413, "Anfrage zu groß")
    body = await asyncio.wait_for(reader.readexactly(length), 10) if length else b""
    return Request(method.upper(), target.split("?", 1)[0], body)


async def send_json(writer, status, obj):
    body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
    head = (
        f"HTTP/1.1 {status} {STATUS_TEXT.get(status, 'OK')}\r\n"
        "Content-Type: application/json; charset=utf-8\r\n"
        f"Content-Length: {len(body)}\r\n"
        "Cache-Control: no-store\r\n"
        "Connection: close\r\n\r\n"
    )
    writer.write(head.encode("latin-1") + body)
    await writer.drain()


async def send_stream(app, writer):
    radio = app.radio
    if not radio.power:
        raise HttpError(409, "Empfänger ist aus")
    queue = radio.add_client()
    try:
        writer.write(
            b"HTTP/1.1 200 OK\r\n"
            b"Content-Type: audio/mpeg\r\n"
            b"Cache-Control: no-cache, no-store\r\n"
            b"Connection: close\r\n\r\n"
        )
        await writer.drain()
        while True:
            chunk = await queue.get()
            if chunk is None:
                break
            writer.write(chunk)
            await writer.drain()
    finally:
        radio.remove_client(queue)


def make_handler(app):
    async def handle(reader, writer):
        try:
            try:
                req = await read_request(reader)
                if req.path == "/stream.mp3":
                    if req.method != "GET":
                        raise HttpError(405, "Methode nicht erlaubt")
                    await send_stream(app, writer)
                else:
                    handler, args = app.route(req.method, req.path)
                    status, obj = await handler(req, *args)
                    await send_json(writer, status, obj)
            except HttpError as err:
                await send_json(writer, err.status, {"error": err.message})
        except (ConnectionError, asyncio.IncompleteReadError,
                asyncio.TimeoutError, asyncio.LimitOverrunError):
            pass
        except Exception:  # noqa: BLE001
            log.exception("Unerwarteter Fehler")
            try:
                await send_json(writer, 500, {"error": "Interner Fehler"})
            except Exception:  # noqa: BLE001
                pass
        finally:
            try:
                writer.close()
            except Exception:  # noqa: BLE001
                pass

    return handle


async def amain():
    app = App()
    logging.basicConfig(
        level=getattr(logging, str(app.options["log_level"]).upper(), logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    server = await asyncio.start_server(make_handler(app), "0.0.0.0", PORT)
    log.info("SDR Radio %s läuft auf Port %s, %d Kanäle", VERSION, PORT, len(app.channels.items))

    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(sig, stop.set)

    if app.options.get("autostart") and app.radio.frequency is not None:
        try:
            await app.radio.power_on()
        except RadioError as err:
            log.error("Autostart fehlgeschlagen: %s", err)

    await stop.wait()
    log.info("Beende …")
    server.close()
    await app.radio.power_off()


def main():
    asyncio.run(amain())


if __name__ == "__main__":
    main()
