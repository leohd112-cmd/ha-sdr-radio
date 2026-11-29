"""Konstanten der SDR-Radio-Integration."""
from datetime import timedelta

DOMAIN = "sdr_radio"
VERSION = "0.1.0"

CONF_HOST = "host"
CONF_PORT = "port"
DEFAULT_HOST = "local-sdr-radio"
DEFAULT_PORT = 8099

SCAN_INTERVAL = timedelta(seconds=2)
MODES = ["nfm", "wfm", "am", "usb", "lsb"]

STREAM_PATH = "/api/sdr_radio/stream"
CARD_URL = "/sdr_radio/sdr-radio-card.js"
