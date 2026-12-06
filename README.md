# ESP32.esp-iq

**Modulares IQ-Capture-/RF-Instrumentierungsmodul auf esp-hub-base.**

![Version](https://img.shields.io/badge/version-0.4.0-blue)
[![License: GPL v3](https://img.shields.io/badge/License-GPLv3-blue.svg)](https://www.gnu.org/licenses/gpl-3.0)

`MPunktBPunkt ESP32 · PLATFORM`

Referenz-Firmware: **Raw-IQ / CAP16 Instrument** auf **esp-hub-base** (Ziel-Pin: 1.12.0).

- WiFi / Hub-Heartbeat / OTA / Status-UI bleiben die Basis  
- IQ-Capture ist ein gekapseltes Feature-Modul (nicht die Analyse-App)  
- **Kein** Folding in `esp32.rfmonitor` — Env-Monitor und IQ-Instrument bleiben getrennt  
- Host-Analyse bleibt in **esp32-iq-capture** (IQCAP / FFT / Viz)

Technische SoT: [technology-audit](https://github.com/MPunktBPunkt/technology-audit) · Entscheidung: [`PROJECT-DECISION.md`](PROJECT-DECISION.md) · Architektur: [`docs/ESP32-IQ-MODULE-ARCHITECTURE.md`](docs/ESP32-IQ-MODULE-ARCHITECTURE.md).

## Stand 0.3.0 — Phase 6 (SoftAP RF loopback + remote IQ)

| Bereich | Status |
|---------|--------|
| esp-hub-base **1.12.0** + Define-Gate | ✅ |
| EspSdrCaptureAdapter (`esp-sdr@3ab3b65`) | ✅ |
| CAP16 + IQTX remote (`:8745`) | ✅ |
| Host IQCAP / FFT / Waterfall / quality | ✅ |
| SoftAP ON/OFF → CAP16 RMS correlation | ✅ Phase 6 |
| IQ10 playback (`TX CONFIG/LOAD/START/STOP`, rate 40, channel label) | 0.4.0, `freq_abs` and `power_dbm` UNKNOWN |
| Absolute LO / dBm / CW-Ton Peak-Lock | UNKNOWN |
| BLE-Demod | offen (nicht diese Phase) |

**Lab-Basis (übernommen, nicht neu gemessen):** ESP32-S3 `.88` CAP16 über UART/USB mit esp-sdr@`3ab3b65` — siehe A-2026-121.

## Zielbild

```text
                 technology-audit
                       │
                       │ Knowledge / Evidence
                       ▼
                ESP32.esp-hub
                       │
              #define / Modul
                       │
                       ▼
                 ESP32.esp-iq
                       │
                 Raw IQ / CAP16
                       │
                       ▼
                USB / Transport
                       │
                       ▼
              esp32-iq-capture
                       │
             ┌─────────┼──────────┐
             ▼         ▼          ▼
           IQCAP      FFT      Visualization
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

| Gehört in ESP32.esp-iq | Gehört NICHT hinein |
|------------------------|---------------------|
| Capture-Control, CAP16, Metadaten | FFT / Waterfall / Spectrum-UI |
| Session-/Capture-ID, Transport | Constellation / C# Host |
| Firmware-Validierung, Status | BLE-PHY-Komplettdecoder |
| S3 Burst-/PHY-Forensik-Instrument | Langfristige Messdatenbank / MeasSession |

## Technical Evidence

Investigation, validation and evidence:
[MPunktBPunkt/technology-audit — A-2026-125 (geplant)](https://github.com/MPunktBPunkt/technology-audit) · Priors: A-2026-121…124.

The audit holds facts, lab evidence, limits, procedures and open questions.
Local forensics: [`docs/PHASE0-FORENSICS.md`](docs/PHASE0-FORENSICS.md).

## Releases

Version history: [GitHub Releases](https://github.com/MPunktBPunkt/ESP32.esp-iq/releases) (nach erstem Release).

Current version: **0.4.0** (RX command surface plus IQ10 playback)

Serial lab: `IQ HELP` · `IQ CAP` · `CAP16 4096 0` on UART (`/dev/ttyACM0`).  
Remote: `python3 tools/iqtx_recv.py --host 192.168.178.88 ping` · `cap` / `last`  
IQCAP + plots: [`docs/PHASE3-IQ-VISUALIZATION.md`](docs/PHASE3-IQ-VISUALIZATION.md) · remote: [`docs/PHASE5-RF-REMOTE.md`](docs/PHASE5-RF-REMOTE.md).

## License & Support

GNU GPL v3 — siehe [LICENSE](LICENSE). Basis: [ESP32.esp-hub](https://github.com/MPunktBPunkt/ESP32.esp-hub).  
IQ-Dump-Engine-Provenance: ESPARGOS/esp-sdr (pin in technology-audit).

If this project is useful, you can support development:

[![Donate](https://img.shields.io/badge/Donate-PayPal-00457C.svg?logo=paypal)](https://www.paypal.com/donate/?business=martin%40bchmnn.de&currency_code=EUR)
