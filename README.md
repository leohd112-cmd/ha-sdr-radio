# SDR Radio für Home Assistant

RTL-SDR-Stick (z. B. NooElec NESDR) am Raspberry Pi: Kanäle speichern, umschalten, im Browser
hören, Squelch live einstellen, Scanner. Drei Teile:

| Teil | Ordner | Aufgabe |
|---|---|---|
| Add-on | `sdr_radio/` | steuert den Stick (`rtl_fm`), liefert MP3-Stream und API |
| Integration | `custom_components/sdr_radio/` | Entitäten, Services, Stream-Weiterleitung, lädt die Karte |
| Dashboard-Karte | `custom_components/sdr_radio/www/` | wird von der Integration automatisch geladen |

## Installation

1. **Add-on (lokal):** Ordner `sdr_radio` nach `/addons/sdr_radio` auf den HA-Server kopieren
   (Samba- oder SSH-Add-on, Freigabe „addons“). Einstellungen → Add-ons → Add-on-Store → ⋮ →
   *Nach Updates suchen*, dann unter „Lokale Add-ons“ **SDR Radio** installieren und starten.
   Stick vorher anstecken.
2. **Integration:** Ordner `custom_components/sdr_radio` nach `/config/custom_components/sdr_radio`
   kopieren, Home Assistant **neu starten**.
3. Einstellungen → Geräte & Dienste → Integration hinzufügen → **SDR Radio**.
   Hostname: `local-sdr-radio` (steht auf der Info-Seite des Add-ons), Port `8099`.
4. Dashboard bearbeiten → Karte hinzufügen → **Manuell**:
   ```yaml
   type: custom:sdr-radio-card
   ```
   (optional `entity: select.sdr_radio_kanal` und `title: Funk`). Die Karte lädt sich selbst,
   eine Ressource muss nicht eingetragen werden. Nach dem ersten Mal ggf. Browser-Cache leeren.

## Bedienung

- **Kanal speichern**: Name, Frequenz (MHz, Komma oder Punkt), Modulation, Squelch, Verstärkung.
  Ist gerade eine Frequenz eingestellt, wird sie ins Formular übernommen. „Nur hören“ stimmt ab, ohne zu speichern.
- **Hören** schaltet den Empfänger bei Bedarf ein und startet den Stream. **Stopp** beendet nur die Wiedergabe,
  der Empfänger bleibt an (für Automationen); mit dem Power-Knopf oben schaltest du ihn aus.
- **Squelch**: 0 = aus (Dauerrauschen), sonst öffnet er ab diesem Signalpegel. Der Wert ist stickabhängig,
  typisch 50 bis 250. Am besten auf einem bekannten Kanal hochziehen, bis das Rauschen gerade verschwindet.
  Mit „Squelch und Verstärkung für diesen Kanal speichern“ wird der Wert zum Standard des Kanals.
- **Scanner**: springt durch alle Kanäle mit Haken „Scan“ und Squelch > 0, bleibt bei Signal stehen.

## Entitäten und Automationen

`select.sdr_radio_kanal`, `number.sdr_radio_squelch`, `number.sdr_radio_verstarkung`,
`switch.sdr_radio_empfanger`, `switch.sdr_radio_scanner`, `sensor.sdr_radio_frequenz`,
`binary_sensor.sdr_radio_signal` (an = Squelch offen, z. B. für Push-Nachricht bei Funkverkehr).
Services: `sdr_radio.tune`, `set_levels`, `power`, `scan`, `save_channel`, `delete_channel`.

## Grenzen (ehrlich)

- Ein Stick = **eine Frequenz gleichzeitig**. Squelch-/Kanalwechsel startet `rtl_fm` neu (ca. 1 s);
  der Scanner braucht deshalb ca. 1,5 s pro Kanal.
- Verzögerung im Browser ca. 2 bis 5 s (Live-MP3).
- Stick-Bereich ca. 24 bis 1766 MHz; darunter nur per `direct_sampling` (schlechte Qualität) oder Upconverter.
- Das Abhören von Behördenfunk (BOS) ist in Deutschland verboten.

## Fehlersuche

- *„Add-on nicht erreichbar“*: Hostname prüfen (Info-Seite des Add-ons), Add-on gestartet?
- *„rtl_fm beendet … usb_claim_interface“ / „No supported devices“*: Stick nicht durchgereicht oder von einem
  anderen Add-on belegt (z. B. rtl_433). Stick neu stecken, andere Add-ons stoppen.
- Browser spielt nicht ab: erst auf „Hören“ tippen (Autoplay-Sperre), Lautstärke prüfen.

## Tests (`tests/`)

`test_addon.py` (Add-on mit simuliertem `rtl_fm`, echtes ffmpeg), `test_integration_stub.py`,
`test_card_browser.py` (Chromium). Benötigen Python, ffmpeg, numpy bzw. Node + Playwright.
