"""Persistenz (Kanäle, letzter Zustand, Optionen) und Validierung."""
import json
import os
import threading
import uuid

DATA_DIR = os.environ.get("DATA_DIR", "/data")
MODES = ("nfm", "wfm", "am", "usb", "lsb")
FREQ_MIN_MHZ = 0.1
FREQ_MAX_MHZ = 1800.0
SQUELCH_MAX = 1000
GAIN_MAX = 50.0

DEFAULT_OPTIONS = {
    "ppm": 0,
    "device_index": 0,
    "direct_sampling": 0,
    "autostart": False,
    "scan_dwell": 1.5,
    "scan_hold": 4.0,
    "log_level": "info",
}


def _read_json(path, default):
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return default


def _write_json(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def load_options():
    opts = dict(DEFAULT_OPTIONS)
    raw = _read_json(os.path.join(DATA_DIR, "options.json"), {})
    if isinstance(raw, dict):
        for key in DEFAULT_OPTIONS:
            if key in raw and raw[key] is not None:
                opts[key] = raw[key]
    return opts


def parse_frequency(value):
    """Akzeptiert 118.7, '118,700' oder '118.700 MHz' und liefert MHz."""
    if isinstance(value, str):
        value = value.lower().replace("mhz", "").replace(",", ".").strip()
    try:
        freq = float(value)
    except (TypeError, ValueError):
        raise ValueError("Frequenz ist keine Zahl")
    if not FREQ_MIN_MHZ <= freq <= FREQ_MAX_MHZ:
        raise ValueError(
            f"Frequenz muss zwischen {FREQ_MIN_MHZ} und {FREQ_MAX_MHZ} MHz liegen"
        )
    return round(freq, 6)


def parse_squelch(value):
    try:
        sq = int(float(value))
    except (TypeError, ValueError):
        raise ValueError("Squelch ist keine Zahl")
    if not 0 <= sq <= SQUELCH_MAX:
        raise ValueError(f"Squelch muss zwischen 0 und {SQUELCH_MAX} liegen")
    return sq


def parse_gain(value):
    try:
        gain = float(value)
    except (TypeError, ValueError):
        raise ValueError("Verstärkung ist keine Zahl")
    if not 0 <= gain <= GAIN_MAX:
        raise ValueError(f"Verstärkung muss zwischen 0 und {GAIN_MAX:g} liegen")
    return round(gain, 1)


def parse_mode(value):
    mode = str(value).lower().strip()
    if mode not in MODES:
        raise ValueError("Modulation muss eine von " + ", ".join(MODES) + " sein")
    return mode


def clean_channel(data, base=None):
    """Prüft Kanaldaten. `base` liefert Standardwerte (beim Bearbeiten)."""
    if not isinstance(data, dict):
        raise ValueError("Ungültige Daten")
    merged = dict(base or {})
    merged.update({k: v for k, v in data.items() if k != "id"})
    name = str(merged.get("name", "")).strip()
    if not name:
        raise ValueError("Name fehlt")
    if len(name) > 60:
        raise ValueError("Name ist zu lang (max. 60 Zeichen)")
    if "frequency" not in merged:
        raise ValueError("Frequenz fehlt")
    return {
        "name": name,
        "frequency": parse_frequency(merged["frequency"]),
        "mode": parse_mode(merged.get("mode", "nfm")),
        "squelch": parse_squelch(merged.get("squelch", 0)),
        "gain": parse_gain(merged.get("gain", 0)),
        "scan": bool(merged.get("scan", True)),
    }


class Channels:
    def __init__(self, path=None):
        self.path = path or os.path.join(DATA_DIR, "channels.json")
        self._lock = threading.Lock()
        raw = _read_json(self.path, [])
        if not isinstance(raw, list):
            raw = []
        self.items = [c for c in raw if isinstance(c, dict) and "id" in c]

    def _save(self):
        _write_json(self.path, self.items)

    def _name_taken(self, name, exclude_id=None):
        low = name.lower()
        return any(c["name"].lower() == low and c["id"] != exclude_id for c in self.items)

    def get(self, channel_id):
        for chan in self.items:
            if chan["id"] == channel_id:
                return chan
        return None

    def add(self, data):
        chan = clean_channel(data)
        with self._lock:
            if self._name_taken(chan["name"]):
                raise ValueError("Es gibt bereits einen Kanal mit diesem Namen")
            chan["id"] = uuid.uuid4().hex[:8]
            self.items.append(chan)
            self._save()
        return chan

    def update(self, channel_id, data):
        with self._lock:
            old = self.get(channel_id)
            if old is None:
                raise KeyError(channel_id)
            chan = clean_channel(data, base=old)
            if self._name_taken(chan["name"], exclude_id=channel_id):
                raise ValueError("Es gibt bereits einen Kanal mit diesem Namen")
            chan["id"] = channel_id
            self.items[self.items.index(old)] = chan
            self._save()
        return chan

    def delete(self, channel_id):
        with self._lock:
            old = self.get(channel_id)
            if old is None:
                raise KeyError(channel_id)
            self.items.remove(old)
            self._save()


class State:
    """Letzte Einstellung, damit sie nach einem Neustart erhalten bleibt."""

    def __init__(self, path=None):
        self.path = path or os.path.join(DATA_DIR, "state.json")

    def load(self):
        raw = _read_json(self.path, {})
        return raw if isinstance(raw, dict) else {}

    def save(self, obj):
        try:
            _write_json(self.path, obj)
        except OSError:
            pass
