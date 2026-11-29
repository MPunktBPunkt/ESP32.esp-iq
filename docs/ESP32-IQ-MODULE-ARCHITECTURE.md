# ESP32.esp-iq — Modularchitektur

**Stand:** 2026-11-29 · Phase 0  
**Kein zweites Audit-SoT** — Evidenz bleibt in [technology-audit](https://github.com/MPunktBPunkt/technology-audit). Dieses Dokument beschreibt nur die **Implementierungsarchitektur** des Repos.

---

## Ausgangslage

Neues eigenständiges Repo `MPunktBPunkt/ESP32.esp-iq` als IQ-Instrumentierungsmodul. Basis ist nicht Greenfield, sondern **esp-hub-base** (Consumer-Muster wie `esp32.wireguard`). Fachliche Priors: A-2026-121…124.

## Verwendete Wissensbasis

| ID | Directory | Fokus |
|----|-----------|--------|
| A-2026-121 | `esp32-raw-iq-modem-capture-2026-11` | Dump → CAP16/SPEC Lab auf `.88` |
| A-2026-122 | `esp32-raw-iq-ble-phy-2026-11` | Normalizer / BLE AA; PDU-CRC offen |
| A-2026-123 | `esp32-s3-tx-phy-2026-11` | TX separat |
| A-2026-124 | `esp32-iq-capture-2026-11` | Host + RFMonitor-Abgrenzung |
| *(geplant)* A-2026-125 | `esp32-esp-iq-2026-11` | Hub-Modul Claims `C-IQMOD-*` |

Upstream-Pin: `ESPARGOS/esp-sdr@3ab3b65`.

## Analyse ESP32.esp-hub

```text
ESP32.esp-hub/
└── esp-hub-base/          # Arduino-Sketch = Plattform-SoT
    ├── ProjectConfig.h    # DEVICE_NAME, FW_VERSION, ESPHUB_ENABLE_*
    ├── esp-hub-base.ino
    └── src/
        ├── core/          # AppCore, BaseModule, WebUi, Hub, Diag, OTA
        └── modules/       # Example / Test (optional via Define)
```

- Plug-in: `BaseModule` → `app.modules().add()` vor `app.begin()`  
- Build: **arduino-cli**, kein PlatformIO in Hub/WireGuard  
- Transport-Basis: HTTP/SSE für Status; Serial für Diag/Flash — **kein** Bulk-IQ in Base  
- Manifest-Sync: `hub_base_vendor_sync.py` + `hub-base.manifest.json`

## Vergleich mit esp32.wireguard

| Aspekt | WireGuard | ESP32.esp-iq (Ziel) |
|--------|-----------|---------------------|
| Repo | `esp32.wireguard` | `ESP32.esp-iq` |
| Core | vendored `src/core/` @ 1.12.0 | gleich |
| Domain | `src/wireguard/` | `src/iq/` |
| Enable | always-on im Sketch | `ESPHUB_ENABLE_IQ_MODULE` + Produkt always-on |
| Extra | `build_opt.h`, vendored lib | nur wenn Adapter es braucht |
| API | `/api/wg/*`, tab `wg` | `/api/iq/*`, tab `iq` |
| Bin | `wireguard.{ver}.esp32[s3].bin` | `iq.{ver}.esp32s3.bin` |

## Abgrenzung zu esp32.rfmonitor

RFMonitor = Env-Monitor (Scan, Score, Hub, MeasSession).  
esp-iq = Raw-IQ Burst-Instrument.  
Gleiche Hardware (`.88`) möglich nur per **Image-Wechsel** — keine gemeinsame MeasSession für Samples (A-2026-124 **REJECTED** Hard-Hybrid).

## ESP-SDR-Reuse

```text
Reuse:     CAP16 Wire-Format, Sample-Limits, (I,-Q) int8 Contract, Pin 3ab3b65
Adapter:   Capture-Session, Hub-Status, Serial/USB Framing zum Host
Avoid v1:  Vollkopie Dump-Engine in WiFi/NimBLE-Prozess; SPEC-UI; Continuous 80 MS/s
```

Schlüsselpfade (Upstream-Checkout in technology-audit `work/upstream/esp-sdr`):  
`main/targets/esp32s3/receiver.c`, `main/common/burst_capture.*`, `burst_commands.h`, `docs/protocol.md`.

## Modularchitektur

```text
ESP32.esp-hub (SoT core)
        │ vendor
        ▼
ESP32.esp-iq / esp-iq/
├── ProjectConfig.h          # ESPHUB_ENABLE_IQ_MODULE
├── esp-iq.ino
└── src/
    ├── core/                # vendored (Phase 1)
    └── iq/
        ├── IqModule.*       # BaseModule: UI/API/Status
        ├── IqCapture.*      # Session / CAP16 control (Phase 2)
        ├── IqTransport.*    # USB/Serial framing (Phase 2)
        └── IqMeta.*         # rate, count, capture-id, crc (Phase 2)
```

## Define-Aktivierung

```c
#define ESPHUB_ENABLE_IQ_MODULE 1
```

Siehe `PROJECT-DECISION.md`. Nicht `ESP_HUB_ENABLE_IQ`.

## Transport

Priorität: (1) Hub Serial/USB-Konsolenpfad + CAP16-kompatibles Framing  
(2) bewährte esp-sdr UART 2 Mbaud / native USB Evidenz  
(3) Host-Erwartungen aus A-2026-124 `PROTOCOL.md`  

**REJECTED v1:** HTTP/SSE als Raw-IQ-Bulk.

## Datenformat

- Wire: CAP16 — int8 I, int8 **−Q**; Host: `I + jQ` mit `Q = -b1`  
- Container Host: IQCAP (Draft A-124)  
- Keine neue Formatdefinition ohne Evidenzlücke

## Host-Grenze zu esp32-iq-capture

Firmware → Raw CAP16 + Metadaten.  
Host → IQCAP, FFT, Spectrum, Waterfall, Constellation.  
BLE-Decode bleibt A-122/Host — kein FW-DoD.

## Tests (geplant)

IQ-CAP-01…08 wie Auftrag; kein BLE-Erkennungs-Gate in der Firmware-Abnahme.

## Claims (A-2026-125, vorgeschlagen)

| Claim | Aussage |
|-------|---------|
| C-IQMOD-001 | Hub-Produkt aktiviert IQ-Modul via `ESPHUB_ENABLE_IQ_MODULE` / Sketch-Registration |
| C-IQMOD-002 | S3 CAP16 Capture startbar über esp-iq |
| C-IQMOD-003 | CAP16 Transport ohne Korruption (CRC) |
| C-IQMOD-004 | Samples kompatibel zu esp32-iq-capture Contract |
| … | weitere nur bei neuer Evidenz — keine Duplikate von C-IQ-*/C-CAP-* |

## Offene Punkte

- Dump-Adapter vs. Image-Swap-Gate (Lab)  
- Classic-ESP32 = unsupported bis Evidenz  
- Host-Repo noch nicht auf GitHub  
- A-2026-125 Index-Eintrag nach Audit-Scaffold

## Nächste Schritte

1. Phase 1: Core vendor + build-fähiger Stub  
2. Phase 2: CAP16-Adapter minimal  
3. Phase 3: Host-Roundtrip + IQ-CAP-01…08  
4. Evidence in A-2026-125 pflegen
