"""Empfänger-Steuerung.

Pipeline:  rtl_fm  ->  Pacer (füllt Squelch-Pausen mit Stille)  ->  ffmpeg (MP3)  ->  HTTP-Clients

rtl_fm gibt bei geschlossenem Squelch gar keine Daten aus. Damit der Browser-Stream
trotzdem durchläuft, takten wir die Audiodaten selbst und fügen bei Bedarf Stille ein.
Die Tatsache, dass Daten fließen, ist gleichzeitig die "Signal aktiv"-Anzeige.
"""
import asyncio
import collections
import logging
import os
import time

log = logging.getLogger("sdr.radio")

RTL_FM = os.environ.get("RTL_FM_BIN", "rtl_fm")
FFMPEG = os.environ.get("FFMPEG_BIN", "ffmpeg")

RATE = 32000                 # Abtastrate des Streams (mono, s16le)
BYTES_PER_SEC = RATE * 2
SILENCE_AFTER = 0.25         # s ohne Daten -> Stille einfügen
ACTIVE_HOLD = 0.6            # s nach letztem Datenblock gilt das Signal noch als aktiv
MAX_BUFFER = BYTES_PER_SEC   # 1 s Puffer, danach wird gekürzt

# rtl_fm kann Audio nur herunter-, nicht hochrechnen (-r). Darum liefern die schmalen
# Modi direkt mit -s die Stream-Rate; nur WFM (170k) wird mit -r auf RATE verkleinert.
MODE_ARGS = {
    "nfm": ["-M", "fm", "-s", "32k"],
    "wfm": ["-M", "fm", "-s", "170k", "-r", "32k", "-A", "fast", "-E", "deemp"],
    "am": ["-M", "am", "-s", "32k"],
    "usb": ["-M", "usb", "-s", "32k"],
    "lsb": ["-M", "lsb", "-s", "32k"],
}


class RadioError(Exception):
    """Fehler, der dem Benutzer angezeigt werden darf."""


class Radio:
    def __init__(self, options, on_change=None):
        self.opts = options
        self.on_change = on_change or (lambda: None)
        self.power = False
        self.channel_id = None
        self.frequency = None      # MHz
        self.mode = "nfm"
        self.squelch = 0
        self.gain = 0.0            # 0 = automatisch
        self.scanning = False
        self.error = None

        self._rtl = None
        self._rtl_stderr = collections.deque(maxlen=6)
        self._ffmpeg = None
        self._tasks = []
        self._bg = set()
        self._scan_task = None
        self._debounce = None
        self._restart_pending = False
        self._lock = asyncio.Lock()
        self._buf = bytearray()
        self._last_data = 0.0
        self._fails = 0
        self._clients = set()
        self._recent = collections.deque()  # ~4 s MP3 als Vorlauf (Browser puffern ca. 32 KB)
        self._recent_bytes = 0

    # ------------------------------------------------------------------ Status
    @property
    def active(self):
        """True, solange der Squelch offen ist (Daten fließen)."""
        return (
            self.power
            and self.squelch > 0
            and self._rtl is not None
            and time.monotonic() - self._last_data < ACTIVE_HOLD
        )

    def status(self):
        return {
            "power": self.power,
            "channel_id": self.channel_id,
            "frequency": self.frequency,
            "mode": self.mode,
            "squelch": self.squelch,
            "gain": self.gain,
            "scanning": self.scanning,
            "active": self.active,
            "listeners": len(self._clients),
            "error": self.error,
        }

    def snapshot(self):
        return {
            "channel_id": self.channel_id,
            "frequency": self.frequency,
            "mode": self.mode,
            "squelch": self.squelch,
            "gain": self.gain,
        }

    def restore(self, saved):
        if not isinstance(saved, dict):
            return
        try:
            if saved.get("frequency") is not None:
                self.frequency = float(saved["frequency"])
            if saved.get("mode") in MODE_ARGS:
                self.mode = saved["mode"]
            self.squelch = int(saved.get("squelch", 0))
            self.gain = float(saved.get("gain", 0))
            self.channel_id = saved.get("channel_id")
        except (TypeError, ValueError):
            log.warning("Gespeicherter Zustand ungültig, wird ignoriert")

    # ----------------------------------------------------------- Hilfsfunktionen
    def _spawn(self, coro):
        task = asyncio.get_running_loop().create_task(coro)
        self._bg.add(task)
        task.add_done_callback(self._bg.discard)
        return task

    def add_client(self):
        queue = asyncio.Queue(maxsize=400)
        for chunk in self._recent:
            queue.put_nowait(chunk)
        self._clients.add(queue)
        return queue

    def remove_client(self, queue):
        self._clients.discard(queue)

    def _broadcast(self, data):
        self._recent.append(data)
        self._recent_bytes += len(data)
        while self._recent_bytes > 32768 and len(self._recent) > 1:
            self._recent_bytes -= len(self._recent.popleft())
        for queue in list(self._clients):
            if queue.full():
                try:
                    queue.get_nowait()
                except asyncio.QueueEmpty:
                    pass
            queue.put_nowait(data)

    def _end_clients(self):
        for queue in list(self._clients):
            while not queue.empty():
                queue.get_nowait()
            queue.put_nowait(None)

    async def _drain(self, stream, tag, keep=None):
        try:
            while True:
                line = await stream.readline()
                if not line:
                    return
                text = line.decode("utf-8", "replace").strip()
                if not text:
                    continue
                if keep is not None:
                    keep.append(text)
                log.debug("%s: %s", tag, text)
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001
            return

    # ------------------------------------------------------------------- Power
    async def power_on(self):
        async with self._lock:
            if self.power:
                return
            self.error = None
            try:
                ffmpeg = await asyncio.create_subprocess_exec(
                    FFMPEG, "-hide_banner", "-loglevel", "error",
                    "-f", "s16le", "-ar", str(RATE), "-ac", "1", "-i", "pipe:0",
                    "-c:a", "libmp3lame", "-b:a", "64k",
                    "-write_xing", "0", "-id3v2_version", "0",
                    "-flush_packets", "1", "-f", "mp3", "pipe:1",
                    stdin=asyncio.subprocess.PIPE,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE,
                )
            except FileNotFoundError:
                self.error = "ffmpeg nicht gefunden"
                raise RadioError(self.error)
            self._ffmpeg = ffmpeg
            self.power = True
            self._buf.clear()
            self._last_data = 0.0
            loop = asyncio.get_running_loop()
            self._tasks = [
                loop.create_task(self._pump(ffmpeg)),
                loop.create_task(self._read_mp3(ffmpeg)),
                loop.create_task(self._drain(ffmpeg.stderr, "ffmpeg")),
            ]
            # Vorlauf: Browser starten erst nach ~32 KB Daten. 4 s Stille werden sofort
            # (schneller als Echtzeit) kodiert, damit "Hören" ohne Wartezeit beginnt.
            ffmpeg.stdin.write(bytes(BYTES_PER_SEC * 4))
            await ffmpeg.stdin.drain()
            log.info("Empfänger eingeschaltet")
            if self.frequency is not None:
                await self._start_rtl()

    async def power_off(self):
        await self._stop_scan()
        async with self._lock:
            if not self.power:
                return
            self.power = False
            await self._stop_rtl()
            for task in self._tasks:
                task.cancel()
            await asyncio.gather(*self._tasks, return_exceptions=True)
            self._tasks = []
            ffmpeg, self._ffmpeg = self._ffmpeg, None
            if ffmpeg is not None:
                try:
                    ffmpeg.stdin.close()
                except Exception:  # noqa: BLE001
                    pass
                if ffmpeg.returncode is None:
                    try:
                        ffmpeg.terminate()
                    except ProcessLookupError:
                        pass
                    try:
                        await asyncio.wait_for(ffmpeg.wait(), 2)
                    except asyncio.TimeoutError:
                        ffmpeg.kill()
                        await ffmpeg.wait()
            self._end_clients()
            self._recent.clear()
            self._recent_bytes = 0
            self._buf.clear()
            log.info("Empfänger ausgeschaltet")

    # ---------------------------------------------------------------- Pipeline
    async def _pump(self, ffmpeg):
        """Schreibt in Echtzeit PCM zu ffmpeg: echte Daten oder Stille."""
        last = time.monotonic()
        owed = 0.0
        try:
            while True:
                await asyncio.sleep(0.02)
                now = time.monotonic()
                owed += (now - last) * BYTES_PER_SEC
                last = now
                count = int(owed) & ~1
                if count <= 0:
                    continue
                if len(self._buf) >= count:
                    chunk = bytes(self._buf[:count])
                    del self._buf[:count]
                elif now - self._last_data > SILENCE_AFTER:
                    chunk = bytes(count)
                    self._buf.clear()
                elif self._buf and owed > BYTES_PER_SEC * 0.3:
                    # Quelle liefert langsamer als Echtzeit: vorhandene Daten trotzdem senden
                    chunk = bytes(self._buf)
                    self._buf.clear()
                    count = min(count, len(chunk) & ~1)
                    chunk = chunk[:count]
                else:
                    continue  # Daten kommen gleich, owed sammelt sich weiter
                owed -= count
                if len(self._buf) > MAX_BUFFER:
                    keep = (BYTES_PER_SEC // 5) & ~1
                    del self._buf[: len(self._buf) - keep]
                ffmpeg.stdin.write(chunk)
                await ffmpeg.stdin.drain()
        except (BrokenPipeError, ConnectionResetError):
            return

    async def _read_mp3(self, ffmpeg):
        while True:
            data = await ffmpeg.stdout.read(2048)
            if not data:
                break
            self._broadcast(data)
        if self.power and self._ffmpeg is ffmpeg:
            self.error = "ffmpeg unerwartet beendet"
            log.error(self.error)
            self._spawn(self.power_off())

    def _rtl_cmd(self):
        cmd = [
            RTL_FM,
            "-f", str(round(self.frequency * 1_000_000)),
            *MODE_ARGS[self.mode],
            "-d", str(self.opts["device_index"]),
            "-p", str(self.opts["ppm"]),
        ]
        if self.squelch > 0:
            cmd += ["-l", str(self.squelch)]
        if self.gain > 0:
            cmd += ["-g", f"{self.gain:g}"]
        if int(self.opts["direct_sampling"]) == 1:
            cmd += ["-E", "direct"]
        elif int(self.opts["direct_sampling"]) == 2:
            cmd += ["-E", "direct2"]
        cmd.append("-")
        return cmd

    async def _start_rtl(self):
        """(Neu-)Start von rtl_fm. Aufrufer hält self._lock."""
        await self._stop_rtl()
        if not self.power or self.frequency is None:
            return
        cmd = self._rtl_cmd()
        log.info("Starte: %s", " ".join(cmd))
        try:
            proc = await asyncio.create_subprocess_exec(
                *cmd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
        except FileNotFoundError:
            self.error = "rtl_fm nicht gefunden"
            log.error(self.error)
            return
        self._buf.clear()
        self._last_data = 0.0
        self._rtl_stderr.clear()
        self._rtl = proc
        self._spawn(self._read_rtl(proc))
        self._spawn(self._drain(proc.stderr, "rtl_fm", keep=self._rtl_stderr))
        self._spawn(self._mark_healthy(proc))

    async def _stop_rtl(self):
        proc, self._rtl = self._rtl, None
        self._last_data = 0.0
        if proc is None or proc.returncode is not None:
            return
        try:
            proc.terminate()
        except ProcessLookupError:
            return
        try:
            await asyncio.wait_for(proc.wait(), 3)
        except asyncio.TimeoutError:
            proc.kill()
            await proc.wait()

    async def _read_rtl(self, proc):
        while True:
            data = await proc.stdout.read(4096)
            if not data:
                break
            if self._rtl is not proc:
                return
            self._buf += data
            self._last_data = time.monotonic()
        await proc.wait()
        if self._rtl is proc:
            self._rtl = None
            self._spawn(self._on_rtl_exit(proc))

    async def _mark_healthy(self, proc):
        await asyncio.sleep(3)
        if self._rtl is proc and proc.returncode is None:
            self._fails = 0
            self.error = None

    async def _on_rtl_exit(self, proc):
        tail = " | ".join(self._rtl_stderr) or "keine Meldung"
        self._fails += 1
        self.error = f"rtl_fm beendet (Code {proc.returncode}): {tail}"
        log.error(self.error)
        await asyncio.sleep(min(2 * self._fails, 10))
        async with self._lock:
            if self.power and self._rtl is None:
                await self._start_rtl()

    # ---------------------------------------------------------------- Abstimmen
    async def tune(self, frequency, mode, squelch, gain, channel_id=None, stop_scan=True):
        if stop_scan:
            await self._stop_scan()
        async with self._lock:
            self.frequency = frequency
            self.mode = mode
            self.squelch = squelch
            self.gain = gain
            self.channel_id = channel_id
            self.error = None
            self._fails = 0
            if self.power:
                await self._start_rtl()
        self.on_change()

    async def set_levels(self, squelch=None, gain=None):
        if squelch is not None:
            self.squelch = squelch
        if gain is not None:
            self.gain = gain
        self.on_change()
        if self.power and self.frequency is not None:
            self._restart_pending = True
            if self._debounce is None or self._debounce.done():
                self._debounce = asyncio.get_running_loop().create_task(self._debounced())

    async def _debounced(self):
        """Fasst schnelle Slider-Bewegungen zu einem einzigen Neustart zusammen."""
        while True:
            self._restart_pending = False
            await asyncio.sleep(0.4)
            if self._restart_pending:
                continue
            async with self._lock:
                if self.power:
                    await self._start_rtl()
            if not self._restart_pending:
                return

    # ------------------------------------------------------------------ Scanner
    async def start_scan(self, get_channels):
        scannable = [c for c in get_channels() if c.get("scan") and c.get("squelch", 0) > 0]
        if not scannable:
            raise RadioError("Für den Scanner braucht mindestens ein Kanal den Haken „Scan“ und Squelch > 0")
        await self.power_on()
        await self._stop_scan()
        self.error = None
        self.scanning = True
        self._scan_task = asyncio.get_running_loop().create_task(self._scan_loop(get_channels))

    async def stop_scan(self):
        await self._stop_scan()

    async def _stop_scan(self):
        self.scanning = False
        task, self._scan_task = self._scan_task, None
        if task is not None and task is not asyncio.current_task():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    async def _scan_loop(self, get_channels):
        index = 0
        try:
            while self.scanning and self.power:
                channels = [c for c in get_channels() if c.get("scan") and c.get("squelch", 0) > 0]
                if not channels:
                    self.error = "Scanner gestoppt: kein Kanal mit Scan-Haken und Squelch > 0"
                    break
                chan = channels[index % len(channels)]
                index += 1
                await self.tune(
                    chan["frequency"], chan["mode"], chan["squelch"], chan["gain"],
                    chan["id"], stop_scan=False,
                )
                await asyncio.sleep(float(self.opts["scan_dwell"]))
                hold = float(self.opts["scan_hold"])
                while (
                    self.scanning and self.power and self._rtl is not None
                    and time.monotonic() - self._last_data < hold
                ):
                    await asyncio.sleep(0.25)
        finally:
            if self._scan_task is asyncio.current_task():
                self._scan_task = None
                self.scanning = False
