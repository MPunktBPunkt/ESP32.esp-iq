# Phase 2k — Near-DC forensics, WLAN passband, SLZB CH11 escape test

```yaml
audit_id: A-2026-134
phase: 2k
title: Offline floor forensics + EXTERNAL_RF WLAN passband + SLZB CH11 Near-DC Escape
date: 2026-12-02
status: PARTIAL — 2k-A/B PASS; 2k-C completed as Case D (SLZB RF NOT_PROVEN)
product_repo: ESP32.esp-iq
head_before: e89ead7
commit: 1dae181
no_wsdcgq: true
```

## 1. Executive Summary

Phase 2k continues from Phase 2j without claiming “SLZB is not received.”

| Paket | Ergebnis |
|-------|----------|
| **2k-A** Offline Phase-2j RAW forensics | **PASS** — LO2405 floor ≫ LO2437; −540 kHz dominates LO2405 |
| **2k-B** Fritz CH6 WLAN passband LO 2423…2451 / 2 MHz | **PASS** — empirical LO-near passband; −6 dB offsets ≈ (−12,+10) MHz |
| **2k-C** SLZB CH11 idle/TX @ LO 2403/2405/2407 | **DONE / Case D** — kein reproduzierbarer TX−Idle-Zigbee-Lobe |

**SLZB_CH11_RF:** **NOT_PROVEN**  
**NEAR_DC_MASKING:** Floor-Unterschied = FACT; als alleinige Erklärung des Phase-2i-Fails nach Escape-Test = **UNKNOWN**  
**DESENSE:** **NOT_SUPPORTED** (RMS allein beweist keine AGC-Kompression)

Primärer Nachweisstandard blieb: RAW IQ → CAP16-Dekodierung → PSD → TX−Idle-Differenz an erwarteter BB-Lage. Sentinel war sekundär (`triggered=0` auf allen drei LOs).

---

## 2. Ausgangslage aus Phase 2j

Übernommen ohne Neuinterpretation:

| Aussage | Klasse |
|---------|--------|
| Fritz WLAN CH6 = 2437 MHz = EXTERNAL_RF-Anker | FACT |
| LO2437 → WLAN-Lobe bei BB≈0 | FACT |
| LO2405 → kein WLAN-Lobe bei +32 MHz | FACT |
| WLAN-OBW90 ≈ 9 MHz | FACT |
| Effektive beobachtete RX-BW Größenordnung ±5…10 MHz | INFERENCE |
| −540 kHz @ LO2405 = FIXED-BB ARTIFACT CANDIDATE | FACT (Klassifikation) |
| Absolute Wide-Offset-LO→RF-Kalibrierung | UNKNOWN |
| `.89` NCO / IQ-TX als Frequenzanker | REJECTED |

---

## 3. 2k-A — Offline Floor Forensics (Phase-2j RAWs)

Keine neue Hardwaremessung. Analyse von **32** Phase-2j CAP16-RAWs (LO ∈ {2405,2412,2437,2462} × rate 0/1/6).

### 3.1 Gesamtpegel (Median je LO×rate)

| LO | rate | RMS | Crest | m540_frac | m540_peak_hz |
|---:|-----:|----:|------:|----------:|-------------:|
| 2405 | 0 | ≈99.9 | ≈1.80 | **≈0.358** | ≈−546.9 kHz |
| 2405 | 1 | ≈99.6 | ≈1.80 | **≈0.356** | ≈−537.1 kHz |
| 2405 | 6 | ≈96.6 | ≈1.87 | **≈0.327** | ≈−539.1 kHz |
| 2437 | 0 | ≈9.4 | — | ≈0.033 | (nicht dominant) |
| 2437 | 1 | ≈9.9 | — | ≈0.024 | — |
| 2437 | 6 | ≈9.4 | — | ≈0.025 | — |
| 2412 / 2462 | * | ≈9–14 | — | ≈0.02–0.04 | — |

### 3.2 LO2405 vs LO2437

| rate | RMS_2405 / RMS_2437 | m540_frac_2405 | m540_frac_2437 |
|-----:|--------------------:|---------------:|---------------:|
| 0 | **≈10.6×** | ≈0.358 | ≈0.033 |
| 1 | **≈10.0×** | ≈0.356 | ≈0.024 |
| 6 | **≈10.2×** | ≈0.327 | ≈0.025 |

**Near-DC-Fenster:** Bei rate0/1 liegt ±500 kHz um DC bei LO2405 *unter* dem −540 kHz-Peak (Peak knapp außerhalb) → `near500_frac` allein unterschätzt die Belastung. ±1…2 MHz und `m540_frac` sind die relevanten Metriken.

### 3.3 Interpretation 2k-A

- **FACT:** LO2405 besitzt einen deutlich stärkeren Near-DC-/Artifact-Floor als LO2437 (RMS ≈10×, m540_frac ≈0.33–0.36 vs ≈0.02–0.03).
- **HYPOTHESIS:** Dieser Floor könnte ein schwaches Zigbee-Lobe im Bereich BB≈0 maskieren.
- **HYPOTHESIS:** AGC-/Desense-Wirkung ist möglich, aber durch diese Analyse **nicht bewiesen**.
- **REJECTED:** „Hoher Idle-RMS = bewiesene Desense.“
- **REJECTED:** „−540 kHz-Peak = bewiesene RF-Komponente.“

Artefakte: `a_offline/summaries/2ka_latest.json`, Plots unter `a_offline/plots/`.

---

## 4. 2k-B — Externes WLAN-Passband-Mapping

### 4.1 Setup

| Item | Value |
|------|-------|
| EXTERNAL_RF | Fritz WLAN CH6, RF = **2437 MHz** (unverändert) |
| `IQ WIFICH` | `ok=1 chan=6 mhz=2437` |
| LO-Grid | 2423…2451 MHz, Schritt 2 MHz (2437±14) |
| Primär-Rate | rate **0** (80 MS/s) |
| Erwartung | `BB_expected = RF − LO` (nicht immer BB=0) |
| N | 4096 / Capture |

**FACT:** LO **2449** fehlt im OK-Set (Capture incomplete) — Grid sonst vollständig (23 OK-Captures).

### 4.2 Passbandkurve (Energie am erwarteten BB, relativ zu LO2437)

| LO | ΔLO MHz | BB_exp MHz | rel_to_LO2437 dB | snr_proxy | m540_frac |
|---:|--------:|-----------:|-----------------:|----------:|----------:|
| 2423 | −14 | +14 | **−19.3** | 16 | 0.028 |
| 2425 | −12 | +12 | +7.9† | hoch | 0.001 |
| 2427 | −10 | +10 | −2.6 | 613 | 0.038 |
| 2429 | −8 | +8 | −0.5 | 1286 | 0.025 |
| 2431 | −6 | +6 | +2.8 | 2282 | 0.011 |
| 2433 | −4 | +4 | −4.6 | 406 | 0.027 |
| 2435 | −2 | +2 | +1.2 | 847 | 0.023 |
| **2437** | **0** | **0** | **0.0** | 15 | 0.038 |
| 2439 | +2 | −2 | +1.4 | 24 | 0.033 |
| 2441 | +4 | −4 | +0.9 | 2.7 | 0.028 |
| 2443 | +6 | −6 | −1.2 | 1.4 | 0.027 |
| 2445 | +8 | −8 | −1.5 | 0.7 | 0.023 |
| 2447 | +10 | −10 | −2.9 | 0.6 | 0.025 |
| 2451 | +14 | −14 | **−20.9** | ≈0 | 0.021 |

† LO2425: einzelner Hoch-RMS-Ausreißer → rel_dB nicht als Filterkante verwenden.

### 4.3 Klassifikation Passband

| Aussage | Klasse |
|---------|--------|
| Gemessene Energie vs. |ΔLO| (Tabelle oben) | **FACT** |
| −6 dB-LO-Offsets grob ≈ (−12, +10) MHz (ohne exakte Kante) | **INFERENCE** |
| Effektive Halbfenster-Größenordnung ≈ **10…12 MHz** | **INFERENCE** |
| Exakte analoge Filtercharakteristik / −3 dB-Kante | **UNKNOWN** |
| Mathematisch exakte Filterkante aus 2 MHz-Grid | **REJECTED** |

**Zielerreichung:** Ein externer RF-Träger ist LO-nah beobachtbar; bei |ΔLO|≈14 MHz stark abgeschwächt (~−19…−21 dB). Das bestätigt die Phase-2j-Größenordnung und rechtfertigt den Escape-Test bei nur ±2 MHz LO-Versatz (noch tief im Passband).

Artefakte: `b_passband/raw/*.bin` + JSON, `b_passband/summaries/2kb_latest.json`.

---

## 5. 2k-C — SLZB CH11 Near-DC Escape Test

### 5.1 Setup

| Item | Value |
|------|-------|
| SLZB-06 | Coordinator, **CH11**, RF nominal ≈ **2405 MHz**, kein Kanalwechsel |
| ESP `.88` | `/dev/ttyACM0`, rate **6** (16 MS/s, ±8 MHz) |
| LOs | **2403** → BB≈+2 MHz; **2405** → 0; **2407** → −2 MHz |
| IDLE | zigbee.0 disabled, kein Flood |
| TX | ZNP AF.DataRequest-Flood, `tx_ok` dokumentiert |
| Run1 | 3 reps / LO / kind (explorativ; modus-vermischt → verworfen als Primärentscheid) |
| **Run2 (primär)** | **8** reps / LO / kind; **state-matched** HIGH_M540 / LOW_M540 / LOW_GAIN |

**FACT:** Flood lief (`network.channel=11`, Run2 `tx_ok_final=8491`).  
**FACT:** Sentinel LO2403/2405/2407: `triggered=0` (nicht als RF-Nachweis verwendet).

### 5.2 State-matched Median TX/IDLE (Run2, HIGH_M540)

| LO | BB_exp | n_idle / n_tx | E±500 kHz TX/IDLE | E±1 MHz TX/IDLE | lobe? |
|---:|-------:|--------------:|------------------:|----------------:|:-----:|
| 2403 | +2 MHz | 8 / 8 | **0.973** | 0.956 | **NO** |
| 2405 | 0 MHz | 6 / 8 | **0.030** | 0.981 | **NO** |
| 2407 | −2 MHz | 8 / 7 | **0.984** | 0.984 | **NO** |

Lobe-Kriterium (vorgegeben/operativ): `r500≥1.25` ∧ `r1M≥1.20` ∧ ΔP-Peak innerhalb ±500 kHz der erwarteten BB-Lage, −540 kHz-Region ausgeschlossen.

**FACT:** Unter den getesteten Bedingungen konnte **kein** reproduzierbarer TX−Idle-Zigbee-Lobe an den erwarteten Positionen nachgewiesen werden.

**FACT:** Capture-Modi sind bimodal (HIGH_M540 rms≈100, m540_frac≈0.35 vs gelegentlich LOW_GAIN). Run1-Median ohne Mode-Match erzeugte **falsch-positive** Energie-Ratios → **verworfen**.

LO2405 `r500≈0.03` bei `r1M≈0.98`: Near-DC-Energie **verschiebt** sich innerhalb ±1 MHz zwischen Idle und TX, ohne TX-Anstieg am erwarteten Zigbee-Fenster → **kein** Lobe-Nachweis; keine Desense-Behauptung.

### 5.3 Entscheidungslogik

**Fall D** (zutreffend):

> **FACT:** Unter den getesteten Bedingungen konnte kein reproduzierbarer TX−Idle-Zigbee-Lobe nachgewiesen werden.

Mögliche Ursachen (getrennt):

| Ursache | Klasse |
|---------|--------|
| Near-DC-Maskierung @ LO2405 | HYPOTHESIS — Floor ja (2k-A); Escape @ ±2 MHz half aber auch negativ → alleinige Ursache **UNKNOWN** |
| SLZB-RF-Feldstärke am ESP-RX zu gering / Antennenkopplung | HYPOTHESIS |
| Timing: kurze CAP16-Fenster treffen selten TX-Bursts | HYPOTHESIS |
| AGC/Desense durch −540 kHz-Floor | HYPOTHESIS / **NOT_SUPPORTED** als bewiesen |
| SLZB sendet nicht auf CH11-RF | **REJECTED** als Schlussfolgerung — `tx_ok` und ZNP-Netzwerk belegen Protokoll-TX; RF-Sichtbarkeit bleibt offen |
| „SLZB wird nicht empfangen“ | **REJECTED** als Formulierung |

Artefakte: `c_slzb/run2/raw/`, `c_slzb/summaries/2kc_run2_latest.json`, Plots `c_slzb/run2/plots/`. Run1 unter `c_slzb/raw/` nur als Methoden-Warnung behalten.

---

## 6. RAW Inventory + SHA256

Index: `metadata/raw_inventory.json`

| Tree | approx |
|------|--------|
| `b_passband/raw/` | WLAN passband CAP16 |
| `c_slzb/raw/` | Run1 SLZB idle/TX |
| `c_slzb/run2/raw/` | Run2 SLZB idle/TX (primär) |
| **Total `.bin`** | **89** files, **729 088** bytes (~0.73 MiB) |
| phase2k tree | ~3.2 MiB (inkl. JSON/Plots) |
| phase2j tree (Vergleich) | ~1.6 MiB |

Jede neue Messung: timestamp, device, LO, rate, sample_count, capture_type, RF_reference, expected_bb, sha256 (JSON-Sidecar).

**COMMITTED:** vorgesehen YES (Größe ≪ problematisch).

---

## 7. Tabellen / PSD (Verweis)

- 2k-A: `a_offline/plots/` (LO2405 vs 2437 floor, m540)
- 2k-B: `b_passband/plots/` (Passbandkurve, PSD je LO)
- 2k-C: `c_slzb/run2/plots/r2_LO{2403,2405,2407}_HIGH_M540.png`

---

## 8. Klassifikationsregister

| ID | Aussage | Klasse |
|----|---------|--------|
| F1 | LO2405 Floor/RMS ≫ LO2437; m540 dominant @ LO2405 | FACT |
| F2 | WLAN@2437 Passbandenergie fällt bei \|ΔLO\|≈14 MHz stark ab | FACT |
| F3 | SLZB Flood tx_ok≫0 auf CH11 während 2k-C | FACT |
| F4 | Kein reproduzierbarer TX−Idle-Zigbee-Lobe @ LO2403/05/07 (Run2) | FACT |
| F5 | Sentinel triggered=0 auf allen drei Escape-LOs | FACT |
| I1 | Effektive RX-Halbfenster ~10…12 MHz (WLAN, 2 MHz-Grid) | INFERENCE |
| I2 | ±2 MHz Escape liegt innerhalb des empirischen Passbands | INFERENCE |
| H1 | LO2405-Floor kann schwaches BB≈0-Signal maskieren | HYPOTHESIS |
| H2 | Zu schwache RF-Kopplung ESP↔SLZB | HYPOTHESIS |
| H3 | CAP-Fenster trifft Bursts zu selten | HYPOTHESIS |
| U1 | Exakte analoge Filterkante | UNKNOWN |
| U2 | Near-DC-Maskierung als *alleinige* Phase-2i-Ursache | UNKNOWN |
| U3 | Absolute Wide-Offset LO→RF Map | UNKNOWN |
| R1 | Desense allein aus Idle-RMS | REJECTED |
| R2 | −540 kHz = bewiesene externe RF | REJECTED |
| R3 | „SLZB wird nicht empfangen“ | REJECTED |
| R4 | Fall A/B aus Run1 ohne Mode-Match | REJECTED |

---

## 9. Ist SLZB-RF jetzt nachgewiesen?

**Nein. `SLZB_CH11_RF = NOT_PROVEN`.**

Protokoll-TX ist belegt; ein Zigbee-kompatibles TX−Idle-Lobe an der erwarteten BB-Lage ist unter LO2403/2405/2407 **nicht** reproduzierbar in den RAWs.

---

## 10. Verbleibende Blocker

1. Kein geometrisch/energetisch klares Zigbee-Lobe am ESP-RX trotz Escape aus DC.
2. Persistenter HIGH_M540-Floor bei LO≈2405 (±2 MHz) — Beobachtbarkeit schlecht, Ursache unklar.
3. Kurze CAP16-Snapshots vs. Burst-Duty-Cycle.
4. Keine absolute LO→RF-Kalibrierung (nur EXTERNAL_RF-Anker @2437).

---

## 11a. Phase 2k-D (Nachtrag)

Siehe `PHASE2K-D-REPORT.md`: kontrollierter `.89` +3 MHz-CW — Stimulus bei LO2437 **und** LO2405 sichtbar; **DESENSE NOT_SUPPORTED**; Relative Empfindlichkeit **COMPARABLE**. −540 kHz IDLE↔TX stabil.

## 11. Nächster sinnvoller Schritt

**Nicht** automatisch WSDCGQ.

Empfohlen: **weitere SLZB-RF-Forensik**, z. B.

1. Längere / gestapelte Captures während Flood (Duty-Cycle / Kohärenz),
2. physische Nearfield-Variation (Abstand/Antenne) bei LO2403 oder 2407,
3. optional externes Referenz-SDR nur als Parallelbeobachtung — ohne Decoder-Start,
4. erst bei **PROVEN** SLZB-Lobe: WSDCGQ / Attribution.

---

## Status block

```
PHASE2K:
STATUS: PARTIAL

2k-A:
PASS — LO2405 Near-DC/artifact floor ≫ LO2437; m540_frac≈0.33–0.36

2k-B:
PASS — WLAN CH6 passband mapped; −6 dB LO offsets ≈ (−12,+10) MHz; half-window ~10–12 MHz (INFERENCE)

2k-C:
DONE Case D — no reproducible TX−Idle Zigbee lobe at LO2403/2405/2407 (state-matched Run2); tx_ok=8491; sentinel triggered=0

SLZB_CH11_RF:
NOT_PROVEN

NEAR_DC_MASKING:
UNKNOWN

DESENSE:
NOT_SUPPORTED

PASSBAND:
empirical WLAN response vs |RF−LO|; −6 dB ≈ (−12,+10) MHz LO offset; exact filter UNKNOWN

RAW:
COUNT: 89
TOTAL_SIZE: 729088 bytes
COMMITTED: YES

COMMIT:
HEAD: 1dae181

NEXT_STEP:
Further SLZB RF forensics (longer captures / nearfield / coupling) — not WSDCGQ yet
```
