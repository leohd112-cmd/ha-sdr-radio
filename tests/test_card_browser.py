#!/usr/bin/env python3
"""Browser-Test der Karte: echter Add-on-Server (simuliertes rtl_fm) + Chromium."""
import http.server, json, os, shutil, socketserver, subprocess, sys, tempfile, threading, time, urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ADDON_PORT, WEB_PORT = 18097, 18096
tmp = tempfile.mkdtemp()
shots = os.environ.get("SHOT_DIR", tmp)
os.makedirs(shots, exist_ok=True)
open(os.path.join(tmp, "rtl.log"), "w").close()
json.dump({"scan_dwell": 0.8, "scan_hold": 1.0}, open(os.path.join(tmp, "options.json"), "w"))
env = dict(os.environ, DATA_DIR=tmp, PORT=str(ADDON_PORT), RTL_FM_BIN=os.path.join(ROOT, "tests", "fake_rtl_fm.py"),
           FAKE_LOG=os.path.join(tmp, "rtl.log"), FAKE_ACTIVE="118700000", FAKE_LIMIT="300")
addon = subprocess.Popen([sys.executable, "-m", "app.main"], cwd=os.path.join(ROOT, "sdr_radio"), env=env,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

class H(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"
    def log_message(self, *a): pass
    def _send(self, code, ctype, body):
        self.send_response(code); self.send_header("Content-Type", ctype); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)
    def _proxy(self, method):
        path = self.path.split("?")[0]
        if method == "GET" and path == "/":
            return self._send(200, "text/html", open(os.path.join(ROOT, "tests", "card_page.html"), "rb").read())
        if method == "GET" and path == "/card.js":
            return self._send(200, "text/javascript", open(os.path.join(ROOT, "custom_components/sdr_radio/www/sdr-radio-card.js"), "rb").read())
        if path == "/api/sdr_radio/stream":
            try:
                up = urllib.request.urlopen(f"http://127.0.0.1:{ADDON_PORT}/stream.mp3", timeout=10)
            except Exception:
                return self._send(503, "text/plain", b"aus")
            self.send_response(200); self.send_header("Content-Type", "audio/mpeg"); self.end_headers()
            try:
                while True:
                    chunk = up.read(1024)
                    if not chunk: break
                    self.wfile.write(chunk); self.wfile.flush()
            except Exception:
                pass
            return
        if path.startswith("/addon/"):
            n = int(self.headers.get("Content-Length") or 0)
            body = self.rfile.read(n) if n else None
            req = urllib.request.Request(f"http://127.0.0.1:{ADDON_PORT}{path[6:]}", data=body, method=method)
            if body: req.add_header("Content-Type", "application/json")
            try:
                with urllib.request.urlopen(req, timeout=10) as r: return self._send(r.status, "application/json", r.read())
            except urllib.error.HTTPError as e: return self._send(e.code, "application/json", e.read())
        self._send(404, "text/plain", b"nf")
    def do_GET(self): self._proxy("GET")
    def do_POST(self): self._proxy("POST")
    def do_PUT(self): self._proxy("PUT")
    def do_DELETE(self): self._proxy("DELETE")

class S(socketserver.ThreadingMixIn, http.server.HTTPServer): daemon_threads = True
srv = S(("127.0.0.1", WEB_PORT), H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
time.sleep(1.5)
try:
    rc = subprocess.run(["node", os.path.join(ROOT, "tests", "card_test.js")],
                        env=dict(os.environ, TEST_URL=f"http://127.0.0.1:{WEB_PORT}/", SHOT_DIR=shots,
                                 NODE_PATH="/opt/npm-tools/node_modules")).returncode
finally:
    addon.terminate(); addon.wait(10); srv.shutdown(); shutil.rmtree(tmp, ignore_errors=True)
sys.exit(rc)
