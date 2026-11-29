# SDR Radio

Steuert einen RTL-SDR-Stick (z. B. NooElec NESDR) per `rtl_fm` und stellt den Empfang als
MP3-Stream bereit. Die Bedienung erfolgt über die Home-Assistant-Integration **SDR Radio**
und die zugehörige Dashboard-Karte.

## Optionen

| Option | Bedeutung |
|---|---|
| `ppm` | Frequenzkorrektur des Sticks (meist 0 bis ±60) |
| `device_index` | Nummer des Sticks, falls mehrere angeschlossen sind |
| `direct_sampling` | 0 = aus, 1 = I-Zweig, 2 = Q-Zweig (nur für Kurzwelle unter 24 MHz, schlechte Qualität) |
| `autostart` | Empfänger beim Start des Add-ons einschalten |
| `scan_dwell` | Sekunden, die der Scanner pro Kanal wartet (mindestens 1 s, der Neustart von `rtl_fm` braucht Zeit) |
| `scan_hold` | Sekunden, die der Scanner nach Ende eines Signals auf dem Kanal bleibt |
| `log_level` | Protokollstufe |

## Hostname für die Integration

Der Hostname steht oben auf der Info-Seite dieses Add-ons (bei lokaler Installation
`local-sdr-radio`, bei Installation über ein Repository eine Zeichenfolge wie `a1b2c3d4-sdr-radio`).
Port: `8099`. Die API ist nur im internen Netz von Home Assistant erreichbar.

## Squelch

`rtl_fm` misst die Signalleistung. Der Wert ist stickabhängig: 0 = Squelch aus (dauerhaft Rauschen),
typisch öffnet er bei 50 bis 250. Am besten auf einem bekannten Kanal den Regler hochziehen, bis das
Rauschen gerade verschwindet. Eine Änderung startet `rtl_fm` neu und dauert etwa eine Sekunde.
