# Phase 1 — Build Integration Report

**Status: PASS** (2026-11-29)

## 1. Welche Core-Version wurde vendored?

`esp-hub-base` **1.12.0** @ git `82019757887ecc982de0af0debc51fc22c78f8c9`  
(SoT: `MPunktBPunkt/ESP32.esp-hub`). Während Phase 1 lag Hub-HEAD bei `f8c9f93…` — BASE_SYNC nutzt den Pin, nicht den dirty HEAD.

## 2. Wie wird der Vendor synchronisiert?

`esp-iq/tools/hub_base_sync.py` → Hub-Tool `hub_base_vendor_sync.py` + `hub-base.manifest.json`.  
`check` / `sync` nur für **BASE_SYNC**; `UiPagesGz.h` = **GENERATED** via `pack_ui.py`. Keine INTENTIONAL_FORK in Phase 1.

## 3. Wie wird `ESPHUB_ENABLE_IQ_MODULE` aktiviert?

Default in `ProjectConfig.h` = `1`. Override: `IQ=0|1 ./scripts/build.sh` → `-DESPHUB_ENABLE_IQ_MODULE=…`. Sketch registriert `IqModule` nur unter `#if ESPHUB_ENABLE_IQ_MODULE`. `.cpp`-Bodies analog TestUiModule leer wenn OFF.

## 4. Was passiert ohne Define?

S3-Build PASS; kleinere Firmware; keine IQ-Strings; kein `[MOD] begin iq`; Tabs `[]`; Hub ready.

## 5. Was passiert mit Define?

S3-Build PASS; `[IQ] module enabled/initialized`; `/api/iq/status` 200; UiTab `iq`; Hub ready.

## 6. Auf welchem S3-Target wurde getestet?

Lab `.88` — ESP32-S3 N8R2, MAC `68:b6:b3:29:33:9c`, IP `192.168.178.88`. Flash `/dev/ttyACM1`, Log `/dev/ttyACM0`.

## 7. Ist Runtime-Initialisierung nachgewiesen?

**Ja** — Serial + HTTP (siehe `PHASE1-BUILD-VALIDATION.md`, `docs/evidence/phase1/`).

## 8. Welche Hub-Funktionen wurden regression-getestet?

WiFiManager AutoConnect, mDNS, Web UI (`/` gzip), `/api/status`, Hub register heartbeat → `hub_ok` / `ready`.

## 9. Bewusst noch nicht implementiert

CAP16 dump engine, ESP-SDR Register, USB bulk IQ, FFT, BLE PHY, Transport framing, Capture backend.

## 10. Evidence in A-2026-125

Claims C-IQMOD-001/007–011 aktualisiert; Evidence-IDs für Vendor/Build/Boot; Retrieval via `ta-assist index`.

## 11. Nächster Schritt Phase 2

CAP16-Adapter + erster Host-Roundtrip (esp32-iq-capture Contract), ohne RFMonitor-Merge und ohne Fake-Capture-PASS.
