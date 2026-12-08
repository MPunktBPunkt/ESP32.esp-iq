# ESP32.esp-iq

**RX-Capture und IQ10-Playback auf esp-hub-base. Kein WLAN-, BLE-, 802.15.4- oder Zigbee-Sender.**

![Version](https://img.shields.io/badge/version-0.4.2-blue)
[![License: GPL v3](https://img.shields.io/badge/License-GPLv3-blue.svg)](https://www.gnu.org/licenses/gpl-3.0)

`MPunktBPunkt ESP32 · PLATFORM`

Referenz-Firmware: **0.4.2** auf **esp-hub-base** 1.12.0. Der Playback-Kern von 0.4.0 bleibt Commit `333e114`. 0.4.2 gibt nach `TX STOP` und `TX RADIO restore` die Station und die WebUI ohne Reboot zurück. Die Weboberfläche ist ein Spectrum-Analyzer mit Kanal-Label CH1–CH13, Signalgenerator und Zwei-Board-Loopback. Absolute RF bleibt unbekannt.

Technische Aussagen stehen in [technology-audit](https://github.com/MPunktBPunkt/technology-audit). Dieses Repo hat kein zweites Registerhandbuch. Die Phasenberichte unter `docs/PHASE*.md` und [`docs/ESP32-IQ-MODULE-ARCHITECTURE.md`](docs/ESP32-IQ-MODULE-ARCHITECTURE.md) sind der Stand von Ende November 2026, nicht der Produktvertrag von 0.4.0.

## Stand 0.4.2

| Bereich | Status |
|---------|--------|
| RX `IQ`/`RX` Status, Config, Capture, Dump, Trigger | Produkt, A-2026-174. `freq_abs=UNKNOWN`, `hardware_pretrigger=NOT_PROVEN` |
| CAP16 und IQTX auf Port 8745 | Produkt. IQTX ist der RX-Transport, kein Sender |
| IQ10-Playback `TX STATUS/CONFIG/LOAD/RADIO release [free|keep]/RADIO restore/START/STOP` | Produkt, A-2026-175 und A-2026-176. Rate nur 40. Kanal ist ein Label 1..13. `free` legt die Station ab. `keep` lässt sie an; `TX START` antwortet dann `ERR wifi_shared`. `TX STOP` und `TX RADIO restore` bringen Station und WebUI ohne Reboot zurück |
| Relativer 1-MHz-Ton, beide Richtungen, dasselbe Image | Gemessen, A-2026-176. Abstand im Basisband, keine absolute Frequenz |
| Absolute RF, TX-Leistung, EIRP | UNKNOWN |
| WLAN-, BLE-, 802.15.4-, Zigbee-PHY, 16-QAM als Funktion | keine Produktfunktion |
| Debian-Weboberfläche `host/analyzer-web` | Spectrum, Signalgenerator und Loopback. Wi-Fi-Label CH1–CH13, Trace und Anzeige-Glättung. Gerät über USB-Seriennummer. Peak aus der gezeichneten Kurve, nicht aus der TX-Konfiguration |
| `ESPHUB_IQ_LAB` | 0 im Produktimage. `PLLPROBE`, `PLLCAP`, `PLLHOLD`, `PLLTRACE`, `PLLSTATE`, `CAP16NW`, `CADENCE`, `SENTINEL` sind damit nicht auf der seriellen Fläche |
| RX-Gain, CSI, regi2c als Forensic-API | nicht hier. Das bleibt `ESP32.esp-capability` 0.17.4 |

Laborgeräte, nur nach USB-Seriennummer, nicht nach `/dev/ttyACM*`: `.88` ist `54CE026242`, `.89` ist `54CE025095`. Der ACM-Index kann sich ändern.

**Lab-Basis (übernommen, nicht neu gemessen):** ESP32-S3 `.88` CAP16 über UART/USB mit esp-sdr@`3ab3b65` — siehe A-2026-121.

## Zielbild

```text
technology-audit          ESP32.esp-capability
claims, UNKNOWN,          RX-Gain, CSI, regi2c reads
REJECTED                        │
     │                          │ eigenes Image, nicht das Produktimage
     ▼                          ▼
ESP32.esp-iq 0.4.2
RX CAP16 + IQ10 playback
     │
     ├── Serial 115200  IQ/RX und TX
     ├── TCP :8745      IQTX, nur RX-Dump
     └── host/analyzer-web   Spectrum, Generator, Loopback
```

## Build

```bash
./scripts/build.sh esp32s3          # default IQ ON
IQ=0 ./scripts/build.sh esp32s3     # define gate OFF
IQ=1 ./scripts/build.sh esp32s3     # define gate ON
python3 esp-iq/tools/hub_base_sync.py check
```

Bins: `iq.{version}[.iq0|.iq1].esp32s3.bin`. Evidence: [`docs/PHASE1-BUILD-VALIDATION.md`](docs/PHASE1-BUILD-VALIDATION.md).

## Modulaktivierung

Konvention analog `ESPHUB_ENABLE_EXAMPLE_MODULE` / WireGuard-Produktmuster:

| Kontext | Mechanismus |
|---------|-------------|
| Standalone-Produkt `ESP32.esp-iq` | `IqModule` wird im Sketch immer registriert (wie WireGuard) |
| Optional in Fremd-Sketches | `#define ESPHUB_ENABLE_IQ_MODULE 1` in `ProjectConfig.h` |

Siehe [`PROJECT-DECISION.md`](PROJECT-DECISION.md) § Define-Strategie.

## Abgrenzung

| Gehört in ESP32.esp-iq | Gehört nicht hinein |
|------------------------|---------------------|
| CAP16, IQTX, IQ10-Playback, Status | Absolute Frequenz, dBm, EIRP |
| RF-Label und Kanal-Label | WLAN-, BLE-, 802.15.4-, Zigbee-PHY |
| Host-Spektrum der aufgenommenen Fenster | 16-QAM als Produktfunktion |
| Produktbild auf `.88` und `.89` | RX-Gain-Force, CSI und freie Register-API. Das ist esp-capability |

## Technical Evidence

Produktnachweise: A-2026-174 (RX), A-2026-175 (TX-Grenze), A-2026-176 (TX auf beiden Boards). Ältere Audits A-2026-121 und folgende bleiben die Capability-Grundlage und sind nicht der Produktvertrag.

Ein Register- und ROM-Katalog liegt nicht in diesem Repo. Die belegten Gain- und regi2c-Läufe stehen in `ESP32.esp-capability` unter `docs/evidence/` und `docs/STATUS.md`.

## Releases

Version history: [GitHub Releases](https://github.com/MPunktBPunkt/ESP32.esp-iq/releases) (nach erstem Release).

Current version: **0.4.1**

Seriell, 115200, Produktbild: `IQ HELP` und `TX HELP`. `RX` ist der Alias von `IQ`. TX startet erst nach `TX RADIO release`. `TX STOP` stoppt die Wiedergabe. `TX RADIO restore` gibt die Station und die Geräte-Seite zurück, ohne den USB-Port zu schließen. Antworten nennen `freq_abs=UNKNOWN` und, auf TX, `power_dbm=UNKNOWN`.

Web: `python3 host/analyzer-web/server.py --host 0.0.0.0 --port 8746`. Das Gerät wird in der Seite gewählt. Ein ACM-Default gibt es nicht.

Remote-RX: `python3 tools/iqtx_recv.py --host <device-ip> ping`. Die Adresse ist die gespeicherte Stationsadresse, keine zweite Firmware.

## License & Support

GNU GPL v3 — siehe [LICENSE](LICENSE). Basis: [ESP32.esp-hub](https://github.com/MPunktBPunkt/ESP32.esp-hub).  
IQ-Dump-Engine-Provenance: ESPARGOS/esp-sdr (pin in technology-audit).

If this project is useful, you can support development:

[![Donate](https://img.shields.io/badge/Donate-PayPal-00457C.svg?logo=paypal)](https://www.paypal.com/donate/?business=martin%40bchmnn.de&currency_code=EUR)
