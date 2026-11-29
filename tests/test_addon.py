#!/usr/bin/env python3
"""End-to-End-Test: startet den echten Add-on-Server mit einem simulierten rtl_fm."""
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PORT = 18099
BASE = f"http://127.0.0.1:{PORT}"
tmp = tempfile.mkdtemp()
fake_log = os.path.join(tmp, "rtl.log")
open(fake_log, "w").close()
with open(os.path.join(tmp, "options.json"), "w") as fh:
    json.dump({"scan_dwell": 0.8, "scan_hold": 1.0, "ppm": 3, "log_level": "debug"}, fh)

env = dict(
    os.environ,
    DATA_DIR=tmp,
    PORT=str(PORT),
    RTL_FM_BIN=os.path.join(ROOT, "tests", "fake_rtl_fm.py"),
    FAKE_LOG=fake_log,
    FAKE_ACTIVE="118700000,121500000",
    FAKE_LIMIT="300",
)
passed = failed = 0


def check(name, cond, extra=""):
    global passed, failed
    if cond:
        passed += 1
        print(f"  ok   {name}")
    else:
        failed += 1
        print(f"  FAIL {name} {extra}")


def call(method, path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, data=data, method=method)
    if data:
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return resp.status, json.loads(resp.read())
    except urllib.error.HTTPError as err:
        return err.code, json.loads(err.read())


def wait_for(fn, timeout=6.0):
    end = time.time() + timeout
    while time.time() < end:
        if fn():
            return True
        time.sleep(0.1)
    return False


def status():
    return call("GET", "/api/status")[1]


def record(seconds):
    """Liest den MP3-Stream und liefert (Rohbytes, erste Antwortzeile)."""
    sock = socket.create_connection(("127.0.0.1", PORT), timeout=5)
    sock.sendall(b"GET /stream.mp3 HTTP/1.1\r\nHost: x\r\n\r\n")
    buf = b""
    end = time.time() + seconds
    while time.time() < end:
        try:
            chunk = sock.recv(8192)
        except socket.timeout:
            break
        if not chunk:
            break
        buf += chunk
    sock.close()
    head, _, body = buf.partition(b"\r\n\r\n")
    return body, head.split(b"\r\n")[0]


def rms_of_mp3(mp3):
    path = os.path.join(tmp, "rec.mp3")
    with open(path, "wb") as fh:
        fh.write(mp3)
    raw = subprocess.run(
        ["ffmpeg", "-loglevel", "error", "-i", path, "-f", "s16le", "-ac", "1", "-ar", "48000", "-"],
        capture_output=True,
    ).stdout
    samples = np.frombuffer(raw, dtype="<i2").astype(float)
    return (np.sqrt(np.mean(samples ** 2)) if len(samples) else 0.0), len(samples) / 48000


def rtl_log():
    return open(fake_log).read().strip().splitlines()


server = subprocess.Popen(
    [sys.executable, "-m", "app.main"], cwd=os.path.join(ROOT, "sdr_radio"), env=env,
    stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
)
try:
    def up():
        try:
            call("GET", "/api/status")
            return True
        except OSError:
            return False
    check("Server startet", wait_for(up, 8))

    print("Status & Validierung")
    code, st = call("GET", "/api/status")
    check("Status erreichbar", code == 200 and st["power"] is False, str(st))
    check("Modi gelistet", set(st["modes"]) == {"nfm", "wfm", "am", "usb", "lsb"})
    check("404 bei unbekanntem Pfad", call("GET", "/nix")[0] == 404)
    check("405 bei falscher Methode", call("DELETE", "/api/status")[0] == 405)
    code, both = call("GET", "/api/state")
    check("/api/state liefert Status + Kanäle", code == 200 and "status" in both and both["channels"] == [])
    check("Stream ohne Power -> 409", call("GET", "/stream.mp3")[0] == 409)

    code, tower = call("POST", "/api/channels", {"name": "Tower", "frequency": "118,700", "mode": "am", "squelch": 100})
    check("Kanal anlegen (Komma-Frequenz)", code == 201 and tower["frequency"] == 118.7, str(tower))
    code, guard = call("POST", "/api/channels", {"name": "Notruf", "frequency": 121.5, "mode": "am", "squelch": 100, "scan": True})
    code, quiet = call("POST", "/api/channels", {"name": "Leer", "frequency": 145.5, "mode": "nfm", "squelch": 100})
    check("Doppelter Name abgelehnt", call("POST", "/api/channels", {"name": "tower", "frequency": 100})[0] == 400)
    check("Frequenz zu hoch abgelehnt", call("POST", "/api/channels", {"name": "X", "frequency": 5000})[0] == 400)
    check("Ungültige Modulation abgelehnt", call("POST", "/api/channels", {"name": "X", "frequency": 100, "mode": "foo"})[0] == 400)
    check("Name fehlt abgelehnt", call("POST", "/api/channels", {"frequency": 100})[0] == 400)
    code, upd = call("PUT", f"/api/channels/{quiet['id']}", {"name": "Leerer Kanal"})
    check("Kanal umbenennen behält Frequenz", code == 200 and upd["frequency"] == 145.5 and upd["name"] == "Leerer Kanal")
    check("Unbekannte ID -> 404", call("PUT", "/api/channels/deadbeef", {"name": "a"})[0] == 404)
    check("3 Kanäle vorhanden", len(call("GET", "/api/channels")[1]["channels"]) == 3)

    print("Empfang & Stream")
    check("Einschalten", call("POST", "/api/power", {"on": True})[1]["power"] is True)
    code, st = call("POST", "/api/tune", {"channel_id": tower["id"]})
    check("Tune auf Kanal", code == 200 and st["frequency"] == 118.7 and st["channel_id"] == tower["id"])
    check("Signal wird aktiv (Squelch offen)", wait_for(lambda: status()["active"], 5))
    cmd = rtl_log()[-1]
    check("rtl_fm-Argumente korrekt", all(x in cmd for x in ["-f 118700000", "-M am", "-l 100", "-p 3", "-s 32k"]), cmd)

    body, line = record(3)
    check("Stream antwortet 200", line == b"HTTP/1.1 200 OK", str(line))
    rms, dur = rms_of_mp3(body)
    check("Stream enthält Ton bei offenem Squelch", rms > 1500, f"rms={rms:.0f}")
    check("Stream: 4 s Vorlauf + ~3 s live", 5.0 < dur < 9.0, f"dur={dur:.2f}")

    print("Squelch live ändern")
    n_before = len(rtl_log())
    for value in (150, 250, 400):
        call("POST", "/api/settings", {"squelch": value})
        time.sleep(0.1)
    check("Squelch-Wert übernommen", status()["squelch"] == 400)
    check("Signal geht aus bei Squelch 400", wait_for(lambda: not status()["active"], 6))
    wait_for(lambda: len(rtl_log()) > n_before, 4)
    time.sleep(1.0)
    new = rtl_log()[n_before:]
    check("Slider-Bewegung = genau 1 Neustart (Debounce)", len(new) == 1 and "-l 400" in new[0], str(new))
    time.sleep(4.5)  # Vorlauf-Puffer (4 s) enthält sonst noch den alten Ton
    body, _ = record(2)
    rms, dur = rms_of_mp3(body)
    check("Stille bei geschlossenem Squelch, Stream bleibt offen", rms < 50 and dur > 5.0, f"rms={rms:.0f} dur={dur:.2f}")
    call("POST", "/api/settings", {"squelch": 100})
    check("Signal wieder aktiv bei Squelch 100", wait_for(lambda: status()["active"], 6))
    check("Squelch 5000 abgelehnt", call("POST", "/api/settings", {"squelch": 5000})[0] == 400)

    print("Verstärkung / manuell abstimmen")
    call("POST", "/api/tune", {"frequency": 121.5, "mode": "am", "squelch": 100, "gain": 28.5})
    check("Manuelle Frequenz ohne Kanal", status()["channel_id"] is None and status()["frequency"] == 121.5)
    check("Gain als -g übergeben", wait_for(lambda: "-g 28.5" in rtl_log()[-1], 3), rtl_log()[-1])
    check("Tune ohne Frequenz abgelehnt", call("POST", "/api/tune", {})[0] == 400)
    check("Tune auf unbekannten Kanal -> 404", call("POST", "/api/tune", {"channel_id": "deadbeef"})[0] == 404)

    print("Scanner")
    call("PUT", f"/api/channels/{tower['id']}", {"scan": False})
    call("PUT", f"/api/channels/{guard['id']}", {"scan": True})
    call("PUT", f"/api/channels/{quiet['id']}", {"scan": True})
    call("POST", "/api/tune", {"channel_id": quiet["id"]})
    code, st = call("POST", "/api/scan", {"on": True})
    check("Scanner startet", code == 200 and st["scanning"] is True, str(st))
    check("Scanner bleibt auf aktivem Kanal stehen", wait_for(lambda: status()["active"] and status()["channel_id"] == guard["id"], 8))
    time.sleep(2.5)
    st = status()
    check("… und hält ihn", st["active"] and st["channel_id"] == guard["id"] and st["scanning"])
    check("Manuelles Tunen stoppt den Scanner", call("POST", "/api/tune", {"channel_id": quiet["id"]})[1]["scanning"] is False)
    call("PUT", f"/api/channels/{guard['id']}", {"scan": False})
    call("PUT", f"/api/channels/{quiet['id']}", {"scan": False})
    code, err = call("POST", "/api/scan", {"on": True})
    check("Scanner ohne Kandidaten -> 409 mit Hinweis", code == 409 and "Scan" in err["error"], str(err))

    print("Fehlerbehandlung")
    call("POST", "/api/tune", {"frequency": 999.0, "mode": "nfm", "squelch": 100})
    check("rtl_fm-Absturz wird als Fehler gemeldet", wait_for(lambda: (status()["error"] or "").find("No supported devices") >= 0, 6), str(status()["error"]))
    call("POST", "/api/tune", {"channel_id": tower["id"]})
    check("Erholt sich nach neuem Tune", wait_for(lambda: status()["active"] and status()["error"] is None, 6), str(status()))

    print("Ausschalten & Persistenz")
    call("POST", "/api/scan", {"on": False})
    call("POST", "/api/power", {"on": False})
    check("Power aus", status()["power"] is False and status()["listeners"] == 0)
    check("Stream danach wieder 409", call("GET", "/stream.mp3")[0] == 409)
    code, _ = call("DELETE", f"/api/channels/{quiet['id']}")
    check("Kanal löschen", code == 200 and len(call("GET", "/api/channels")[1]["channels"]) == 2)

    server.terminate()
    server.wait(10)
    check("Sauberer Shutdown (Exit 0)", server.returncode == 0, str(server.returncode))
    server = subprocess.Popen(
        [sys.executable, "-m", "app.main"], cwd=os.path.join(ROOT, "sdr_radio"), env=env,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
    )
    time.sleep(1.2)
    names = sorted(c["name"] for c in call("GET", "/api/channels")[1]["channels"])
    check("Kanäle nach Neustart noch da", names == ["Notruf", "Tower"], str(names))
    st = status()
    check("Letzte Frequenz nach Neustart gemerkt", st["frequency"] == 118.7 and st["power"] is False, str(st))
finally:
    server.terminate()
    try:
        out = server.communicate(timeout=10)[0]
    except subprocess.TimeoutExpired:
        server.kill()
        out = ""
    leftovers = subprocess.run(["pgrep", "-f", "fake_rtl_fm"], capture_output=True, text=True).stdout.strip()
    check("Keine verwaisten rtl_fm-Prozesse", leftovers == "", leftovers)
    if failed:
        print("\n--- Server-Log (Ende) ---\n" + "\n".join(out.splitlines()[-40:]))
    shutil.rmtree(tmp, ignore_errors=True)

print(f"\n{passed} bestanden, {failed} fehlgeschlagen")
sys.exit(1 if failed else 0)
