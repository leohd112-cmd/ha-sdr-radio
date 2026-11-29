#!/usr/bin/with-contenv bashio
cd /opt/sdr
bashio::log.info "Starte SDR Radio ..."
exec python3 -m app.main
