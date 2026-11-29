# Phase 0 — Repository-, Modul- und Audit-Forensik

**Datum:** 2026-11-29  
**Regel:** Kein umfangreicher IQ-Code vor Abschluss dieser Forensik.

Quellen lokal: `esphub/ESP32.esp-hub`, `esphub/esp32.wireguard`, `rfmonitor`, `technology-audit` (Audits 121–124, INDEX count 124).

---

## 1. Architekturkarte ESP32.esp-hub

Siehe Kurzfassung in `ESP32-IQ-MODULE-ARCHITECTURE.md`. Kern-FACTs:

| Finding | Tag |
|---------|-----|
| Buildable Einheit = `esp-hub-base/` Sketch | FACT |
| Module via `BaseModule` + `ModuleManager` (max 6) | FACT |
| Feature-Defines: `ESPHUB_ENABLE_EXAMPLE_MODULE`, `ESPHUB_ENABLE_TEST_MODULE` | FACT |
| Kein PlatformIO in Hub/WireGuard — arduino-cli | FACT |
| Dual-Target FQBN esp32 / esp32s3 | FACT |
| HTTP/SSE Status; Serial Logging; kein USB-Gadget-Stack in Base | FACT |
| Version SoT: `FW_VERSION` in `ProjectConfig.h` (1.12.0) | FACT |
| technology-audit: `projects/esp32-esp-hub` | FACT |

## 2. Modulvergleich esp32.wireguard

| Finding | Tag |
|---------|-----|
| Consumer vendors `src/core/` + Manifest BASE_SYNC/FORK | FACT |
| Domain unter `src/wireguard/`, Klasse `WireGuardModule` | FACT |
| Kein `ESPHUB_ENABLE_WIREGUARD` — always-on Registration | FACT |
| `build_opt.h` nur für Library-`-D`s; `ESPHUB_WG_STACK` unreferenziert in C++ | FACT |
| UiTab id `wg`, APIs `/api/wg/*` | FACT |
| README: PLATFORM + Status-Tabelle + technology-audit Link | FACT |

## 3. ESP-SDR Reuse-Karte

| Komponente | Reuse? | Tag |
|------------|--------|-----|
| CAP16 Protocol / CRC / `(I,-Q)` | ja | FACT C-IQ-003/008 |
| S3 IQ_BUFFER `0x3fcd0000`, ctrl regs | Evidenz vorhanden; nicht blind kopieren | FACT regs; INFERENCE adapter |
| Max 16380 Samples | ja als Limit | FACT |
| Continuous 80 MS/s Host | nein | REJECTED C-IQ-004 |
| SPEC on-chip FFT | Host/optional later | FACT C-IQ-011 path; not v1 viz |
| Local clone | `technology-audit/work/upstream/esp-sdr@3ab3b65` | FACT |

## 4. Abgrenzung esp32.rfmonitor

| Finding | Tag |
|---------|-----|
| Env-Monitor; Spektrumanalyse out of scope | FACT SCOPE |
| Zero CAP16 in tree @ forensics pin | FACT A-124 |
| Fold IQ into RFMonitor | REJECTED |
| Hard hybrid CAP16+HTTP/SSE | REJECTED |
| Soft hybrid image swap | INFERENCE erlaubt |
| MeasSession ≠ IQ sample SoT | FACT |

## 5. Audit-/SoT-Verknüpfung

| Item | Tag |
|------|-----|
| A-2026-121…124 gemappt in INDEX.yaml | FACT |
| Nächste freie ID = **A-2026-125** | FACT |
| Claim-Prefixe: C-IQ / C-PHY / C-TX / C-CAP | FACT |
| Neues Modul → `C-IQMOD-*`, kein Claim-Duplikat | INFERENCE |
| `esp32-iq-capture` GitHub-Repo fehlt | FACT |
| ta-assist: `index`, `check`, `prompt bootstrap-repo` | FACT |

## 6. Vorgeschlagene Modulstruktur

```text
esp-iq/
  esp-iq.ino
  ProjectConfig.h          # ESPHUB_ENABLE_IQ_MODULE
  hub-base.manifest.json   # Phase 1
  src/core/                # Phase 1 vendor
  src/iq/IqModule.*        # Stub Phase 0/1
  src/iq/IqCapture.*       # Phase 2
  src/iq/IqTransport.*     # Phase 2
```

## 7. Build-/Define-Strategie

- arduino-cli FQBN wie WireGuard; **primär esp32s3**  
- Classic: compile-time unsupported bis Evidenz  
- Define: `ESPHUB_ENABLE_IQ_MODULE` (Base-Konvention)

## 8. Klassifikationsliste (Arbeitsstand)

### FACT (übernommen / beobachtet)

- RF → S3 modem dump → CAP16 → Host Pfad lab-bewiesen (C-IQ-008)  
- SPEC über native USB lab-bewiesen (C-IQ-011)  
- `(I,-Q)` int8 CAP16 Contract  
- Real RF → BLE Advertising AA (C-PHY-014); nicht vollständige PDU-CRC  
- Hub Module = BaseModule Pattern  
- A-124: RFMonitor nicht IQ-Backend  
- INDEX endet bei A-2026-124  

### INFERENCE

- esp-iq als PLATFORM-Consumer analog WireGuard  
- Adapter vor Vollkopie Dump-Engine  
- Soft-Hybrid Image-Swap bleibt Produktoption  
- A-2026-125 + C-IQMOD-* für dieses Repo  

### HYPOTHESIS

- Dump-Minimalpfad in dedizierter Hub-IQ-FW ohne Scan-Stack ist machbar  
- C-CAP-003 Host-Implementierung wird esp-iq CAP16 konsumieren  
- BLE PDU-CRC aus Real-CAP später auf Host (C-PHY-015)  

### UNKNOWN

- Hub-Modul USB Bulk-Verhalten unter Last  
- Classic-ESP32 IQ-Support  
- Exakter finaler technology-audit `project_id` Slug (Vorschlag: `esp32-esp-iq`)  

### REJECTED (nicht wieder öffnen ohne neue Evidenz)

- Continuous lossless 80 MS/s Host-IQ  
- HTTP/SSE als CAP16-Bulk  
- IQ in RFMonitor-Prozess / MeasSession-Samples  
- BLE-Komplettdecode als FW-v1-Ziel  
- Greenfield-Firmware ohne esp-hub-base  

## 9. Konkrete nächste Implementierungsphase

**Phase 1 — Build-fähiger Hub-Stub** (kein Dump-Port in diesem Schritt):

1. Core 1.12.0 vendorn  
2. `IqModule` Status/API-Stub  
3. Define-Gate testen  
4. A-2026-125 Scaffold + `ta-assist index`  
5. Commit/Push inkrementell  

Danach **Phase 2:** CAP16-Adapter + Host-Roundtrip.
