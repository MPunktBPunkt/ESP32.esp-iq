# PROJECT-DECISION — ESP32.esp-iq

**Datum:** 2026-11-29  
**Status:** Phase 0 (Forensik abgeschlossen, Implementierung noch nicht gestartet)  
**SoT:** [technology-audit](https://github.com/MPunktBPunkt/technology-audit) — Priors A-2026-121…124; neues Audit **A-2026-125** (nächste freie ID laut `audits/INDEX.yaml`, count 124)

Klassifikation: Aussagen sind mit **FACT** / **INFERENCE** / **HYPOTHESIS** / **UNKNOWN** / **REJECTED** markiert, sofern sie über reine Produktentscheidungen hinausgehen.

---

## 1. Warum „ESP32.esp-iq“?

Eigenständiges **IQ-Capture-/PHY-Forensik-Instrument** als Family-Produkt, parallel zu Env-Monitor und Host-Analyse.

- Repo-Name folgt der Plattform-Konvention `ESP32.esp-*` (**FACT**: `ESP32.esp-hub` existiert so).  
- Klassenlabel: **PLATFORM** (**INFERENCE**: wiederverwendbare Instrumentierungsfähigkeit wie `esp32.wireguard`, kein HUB-NODE-Sensor).  
- Nicht „zweites ESP-SDR“, nicht RFMonitor-Fork, nicht C#-Host.

## 2. Warum auf „ESP32.esp-hub“ aufbauen?

**FACT:** `esp-hub-base` liefert BaseModule, ModuleManager, WebUi/UiTab, HubClient, OTA, Diag, Dual-Target-Build (arduino-cli).  
**FACT:** `esp32.wireguard` zeigt den Consumer-Pfad: Core vendorn + Domain unter `src/<feature>/` + Manifest-Sync.  
**Entscheidung:** Reuse vor Neubau — keine parallele Firmware-Plattform.

## 3. Warum kein eigenes Firmware-Framework?

Parallele Infrastruktur (eigenes Web/OTA/Config/Logging) würde SoT und Hub-Verträge verdoppeln.  
**REJECTED:** Greenfield-Firmware ohne Hub-Base für v1.

## 4. Warum kein IQ-Modul in „esp32.rfmonitor“?

**FACT (A-2026-124 `DECISION.md`):** Recommendation **B_with_soft_hybrid** — IQ bleibt getrennt; Option A (Fold into RFMonitor) und Hard-Hybrid (CAP16 + HTTP/SSE im RFMonitor-Prozess) sind **REJECTED**.  
**FACT:** RFMonitor = WLAN/BLE-Env-Monitor; kein CAP16/Dump; S3-CDC oft aus.  
**Entscheidung:** Soft-Hybrid nur als Image-Wechsel / zweite Board-Rolle — keine gemeinsame MeasSession für Raw-IQ.

## 5. Welche Teile von ESP-SDR werden wiederverwendet?

| Teil | Entscheidung | Tag |
|------|--------------|-----|
| Burst-Protokoll CAP16 (`DATA <n> <crc> <us>` + int8 `(I,-Q)`) | **Reuse als Wire-Contract** | FACT A-121/A-124 |
| Dump-Engine / undoc S3-Register | **Nicht blind in Hub-Arduino kopieren** | A-124 REJECTED hard-hybrid / C-CAP-009 |
| Pin `ESPARGOS/esp-sdr@3ab3b65` | Ausgangs-SoT für Capture | FACT |
| Adapter-/Wrapper-Schicht im Modul | **Bevorzugt** gegenüber Vollkopie | INFERENCE / Auftrag |
| SPEC/FFT on-chip, Continuous 80 MS/s Host | **Nicht v1** | REJECTED myth C-IQ-004 / C-CAP-007 |

**v1-Strategie (Entscheidung):** kleinster Hub-Modulpfad mit CAP16-kompatiblem Transport; Dump-Engine zuerst als **isolierter Adapter** (ggf. vorübergehend esp-sdr-Image / später portierte Minimalpfad-Integration) — Lab-Gate entscheidet, nicht Spekulation.

## 6. Wo endet die Firmware-Verantwortung?

Firmware (`ESP32.esp-iq`): Capture-Control, CAP16-Erzeugung/-Validierung, Metadaten (Rate, Count, Capture-ID, Freq), Transport, Status/Diagnostics.  
**Nicht:** FFT, Waterfall, Spectrum-/Constellation-Rendering, BLE-PDU-CRC-Decoder, C# UI, Langzeit-DB.

## 7. Wo beginnt „esp32-iq-capture“?

Host: Serial/USB-Client, CAP16-CRC, `(I,-Q)`-Decode, IQCAP, FFT/Spectrum/Waterfall/IQ-Darstellung.  
**FACT:** GitHub-Repo `MPunktBPunkt/esp32-iq-capture` existiert noch nicht; Planung/SoT unter technology-audit A-2026-124.  
Grenze: Firmware liefert Messdaten; Host analysiert.

## 8. Welche Funktionen sind v1?

1. esp-hub-base Core vendor + `IqModule` (BaseModule)  
2. S3-primäre Aktivierung / Board-Gate  
3. CAP16 Capture starten + erwartete Sample-Anzahl  
4. Transport ohne Korruption (UART/USB laut vorhandener Evidenz)  
5. Host kann Capture empfangen → IQCAP (Host-seitig)  
6. Tests IQ-CAP-01…08 (ohne BLE-Decode-Gate)

## 9. Welche Funktionen sind bewusst nicht v1?

- BLE PDU → CRC → Payload als FW-Abnahme  
- TX / Raw-IQ-Playback (A-2026-123 separat)  
- Continuous lossless 80 MS/s Host-Streaming  
- HTTP/SSE als Bulk-IQ-Pfad  
- dBm / kalibrierte Leistung  
- Integration in RFMonitor-MeasSession  
- Vollständige ESP-SDR-WebSDR-/Soapy-Oberfläche

## 10. Offene technische Risiken

| Risiko | Tag | Hinweis |
|--------|-----|---------|
| Dump-Engine in Arduino-WiFi-Prozess vs. Radio-Exklusivität | HYPOTHESIS / Konflikt mit A-124-RFMonitor-Ablehnung | Dediziertes Instrument-Image ≠ RFMonitor; trotzdem Coex prüfen |
| USB-Durchsatz / Framing / Backpressure für größere Bursts | UNKNOWN für Hub-Modulpfad | A-121: CAP16 UART FACT; SPEC USB FACT |
| Classic ESP32 IQ | UNKNOWN / voraussichtlich unsupported | S3-Registerpfad ist S3-spezifisch (FACT A-121) |
| Host-Repo noch nicht vorhanden | FACT | A-124 C-CAP-003 HYPOTHESIS |
| `ESPHUB_ENABLE_IQ_MODULE` vs. always-on | INFERENCE | WireGuard = always-on; Example = Define |

---

## Define-Strategie (verbindlich für Phase 1)

```c
#ifndef ESPHUB_ENABLE_IQ_MODULE
#define ESPHUB_ENABLE_IQ_MODULE 1   /* Produkt-Sketch: an */
#endif
```

- **Produkt** `ESP32.esp-iq`: Define = 1, Modul wird registriert.  
- **Name** folgt `ESPHUB_ENABLE_*_MODULE` (**FACT:** Example/Test), nicht erfundenes `ESP_HUB_ENABLE_IQ`.  
- WireGuard hatte **kein** `ESPHUB_ENABLE_WIREGUARD` — IQ bekommt trotzdem ein Define, weil der Auftrag optionale Feature-Aktivierung verlangt und die Base-Konvention das hergibt.

## Audit-Verknüpfung

| Audit | Rolle |
|-------|--------|
| A-2026-121 | Raw IQ / CAP16 Lab FACT |
| A-2026-122 | BLE PHY / Normalizer (Host-Consumer; kein FW-v1-Gate) |
| A-2026-123 | TX separat; esp-iq bleibt RX-first |
| A-2026-124 | Host-Instrument + RFMonitor-Abgrenzung |
| **A-2026-125** | **Dieses Modul** — Claims `C-IQMOD-*` (nicht C-IQ/C-CAP duplizieren) |

## Nächste Implementierungsphase

**Phase 1 — Scaffold build-fähig**

1. `esp-hub-base` 1.12.0 nach `esp-iq/src/core/` vendorn + Manifest  
2. Stub-`IqModule` mit Status-API + UiTab-Shell  
3. `ESPHUB_ENABLE_IQ_MODULE` Gate im `.ino`  
4. Dual-FQBN-Build; Classic = compile-guard / unsupported  
5. A-2026-125 in technology-audit anlegen + `ta-assist index`  
6. Erst danach CAP16-Adapter (Phase 2)
