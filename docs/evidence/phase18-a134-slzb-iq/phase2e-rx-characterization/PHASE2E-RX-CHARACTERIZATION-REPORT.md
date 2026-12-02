# Phase 2E — SLZB Nearfield (2k-E) + RX Characterization

```yaml
audit_id: A-2026-134
phase: 2e-rx-characterization
title: SLZB CH11 nearfield attempt + systematic .88 IQ-RX characterization
date: 2026-12-02
status: PARTIAL — characterization strong; SLZB_CH11_RF still NOT_PROVEN
product_repo: ESP32.esp-iq
head_before: 652fe94
commit: 952c08e
rx: /dev/ttyACM0 (.88)
tx: /dev/ttyACM1 (.89)
```

## A. Current RX Capability (proven entering this phase)

| Capability | Status |
|------------|--------|
| CAP16 → RAW → I/Q → FFT/PSD | FACT (prior phases) |
| I/Q polarity (`Q_wire = −Q`) | FACT |
| External WLAN @ LO≈RF → BB≈0 | FACT (Phase 2j CH6@2437) |
| External BLE observation | FACT (prior) |
| Empirical WLAN passband ~−6 dB @ ≈−12/+10 MHz LO offset | FACT / INFERENCE |
| LO2405 −540 kHz FIXED-BB ARTIFACT CANDIDATE | FACT |
| `.89` +3 MHz CW visible @ LO2437 and LO2405 | FACT (Phase 2k-D) |
| Massive LO2405 off-DC deafness | REJECTED (2k-D) |
| SLZB CH11 RF lobe | NOT_PROVEN (2k-C) |

---

## B. 2k-E — SLZB CH11 Nearfield RF Test

### Setup

| Item | Value |
|------|-------|
| SLZB-06 | Coordinator CH11, RF nominal 2405 MHz, CC2652 |
| Flood | AF.DataRequest path; `tx_ok_final=8609` |
| Network | channel=11, pan_id=5706 |
| RX | `.88` rate6, N=4096 |
| LOs | 2403 / 2405 / 2407 (expected BB +2 / 0 / −2 MHz) |
| Reps | 10 IDLE + 10 TX per LO (interleaved TX) |
| Geometry | **SOFTWARE_UNCONTROLLED** — agent cannot relocate antennas; nearfield few-cm placement **not confirmed** this session |

### Results (state-matched HIGH_M540)

| LO | BB_exp | r500 TX/IDLE | r1M | lobe? |
|---:|-------:|-------------:|----:|:-----:|
| 2403 | +2 MHz | 0.966 | 0.978 | NO |
| 2405 | 0 MHz | 0.277 | 0.987 | NO |
| 2407 | −2 MHz | 1.011 | 0.998 | NO |

Sentinel: triggered=0 on all three LOs (not used as RF proof).

**Fall C**

> **SLZB_CH11_RF = NOT_PROVEN**

**FACT:** Under tested conditions (dense CAP16 during flood, current lab geometry), no reproducible TX−Idle Zigbee lobe at expected BB.  
**REJECTED:** «SLZB sendet nicht» — `tx_ok` and ZNP network prove protocol TX.  
**UNKNOWN:** Whether true mechanical nearfield (few cm) would change the outcome (geometry not operator-confirmed).  
**HYPOTHESIS:** Feldstärke/Kopplung and/or burst vs CAP window remain limiting.

Artefacts: `slzb_nearfield/`.

---

## C. Relative RX Transfer Function (Char A)

`.89` NCO CW, LO=2437, Δf ∈ {−8…+8} MHz, amp=500, START continuous.

| Δf MHz | SNR_rel dB | visible | TX peak MHz |
|-------:|-----------:|:-------:|------------:|
| −8 | 28.6 | YES | −7.996 |
| −6 | 28.0 | YES | −5.996 |
| −4 | 30.1 | YES | −3.996 |
| −3 | 30.6 | YES | −3.000 |
| −2 | 33.9 | YES | −2.004 |
| −1 | 39.6 | YES | −1.000 |
| 0 | 4.3 | YES | ≈0 |
| +1 | 29.1 | YES | +1.000 |
| +2 | 30.6 | YES | +2.000 |
| +3 | 24.2 | YES | +2.996 |
| +4 | 75.9† | YES | +3.996 |
| +6 | 29.4 | YES | +6.000 |
| +8 | 28.3 | YES | +7.996 |

† +4 MHz outlier (idle floor unusually quiet in window) — not a filter edge claim.

**FACT:** Relative CW response is measurable and strong (~24–40 dB SNR_rel) across ±8 MHz at LO2437.  
**FACT:** Peak tracks requested Δf within ~4 kHz.  
**REJECTED:** Using `.89` as absolute RF frequency anchor.  
**RX_CW_RESPONSE:** PASS / characterized (relative).

---

## D. Floor Characterization (Char B + C)

### B — DC / −540 kHz by LO (5 idle reps)

| LO | RMS med | m540_frac med | m540_peak med |
|---:|--------:|--------------:|--------------:|
| 2437 | ≈10.0 | ≈0.028 | (not dominant) |
| **2405** | ≈99.3 | **≈0.354** | ≈−540 kHz |
| 2403 | ≈99.5 | ≈0.353 | ≈−540 kHz |
| 2407 | ≈98.0 | ≈0.349 | ≈−540 kHz |

**FACT:** Strong −540 kHz-class floor appears at LO≈2403/05/07, not at LO2437.  
**Classification:** FIXED-BB ARTIFACT CANDIDATE (not proven LO leakage).

### C — Idle repeatability @ LO2437 (10 reps)

| Metric | Value |
|--------|------:|
| RMS CV | ≈0.70 |
| PSD CV median | (see plot) |

**FACT:** Ambient LO2437 idle is variable (WLAN/environment).  
**INFERENCE:** Detectors need robust floor estimates, not single-shot RMS.

**RX_FLOOR:** Characterized (LO-dependent artifact + repeatability).

---

## E. External RF Anchors (Char E)

| Anchor | Class | Notes |
|--------|-------|-------|
| Prior Phase 2j Fritz CH6 @ **2437 MHz**, LO2437 → BB≈0 | **EXTERNAL_RF** | Primary historical absolute point |
| This session `IQ WIFICH` | `chan=11 mhz=2462` | ESP STA channel **changed**; not used to overwrite 2437 anchor |
| `.89` NCO | INTERNAL relative | **REJECTED** as absolute RF |

**ABSOLUTE_RF_CALIBRATION:** PARTIAL (single validated external family @2437; wide-offset UNKNOWN)  
**WIDE_OFFSET_MAPPING:** UNKNOWN  
**RX_PASSBAND:** prior Phase 2k-B empirical −6 dB ≈ (−12,+10) MHz; exact analog edge UNKNOWN

---

## F. Dynamic / Level Response (Char D)

`.89` amp ∈ {50…500} @ LO2437, Δf=+3 MHz.

| amp | SNR_rel dB | TX E |
|----:|-----------:|-----:|
| 50 | 28.2 | 0.197 |
| 100 | 27.8 | 0.181 |
| 150 | 20.3 | 0.032 |
| 200 | 21.5 | 0.042 |
| 300 | 28.6 | 0.215 |
| 400 | 27.6 | 0.174 |
| 500 | 32.1 | 0.481 |

**FACT:** Tone remains visible across amp settings.  
**FACT:** Response vs amp is **non-monotonic** (dip mid-range) under current coupling/AGC interaction.  
**INFERENCE:** Relative level control exists but is not a clean linear attenuator.  
**REJECTED:** Converting amp→dBm.  
**DBM_CALIBRATION:** NOT_AVAILABLE  
**Dynamic response:** PARTIAL / relative only.

---

## G. Waterfall (Char F)

Offline CAP16 frame stacks → intensity plots:

- `char_f_waterfall/plots/f_waterfall_lo2437_p3.png` — idle → `.89` +3 MHz → idle  
- `char_f_waterfall/plots/f_waterfall_lo2405_floor.png` — stable −540 kHz ridge  

Existing analyzer-web `/api/waterfall` remains available.  
**WATERFALL:** DONE (offline evidence + existing UI API).

---

## H. Limitations

- No absolute dBm / NF  
- Wide-offset LO→RF mapping UNKNOWN  
- Exact analog −3 dB filter edge UNKNOWN  
- No Zigbee demodulation / auto identification  
- SLZB RF still NOT_PROVEN  
- Physical nearfield geometry not confirmed by software agent  
- Current WIFICH ≠ historical CH6 anchor (document both)

---

## I. Capability Matrix

| Capability | Status | Evidence |
|------------|--------|----------|
| RAW IQ capture | PROVEN | CAP16 + SHA sidecars |
| I/Q correctness | PROVEN | prior forensics / known vectors |
| FFT | PROVEN | this phase + prior |
| PSD | PROVEN | this phase + prior |
| External WLAN | PROVEN | Phase 2j CH6@2437; session WIFICH changed |
| External BLE | PROVEN | prior phases |
| Relative frequency | PROVEN | Char A 13/13 peaks track Δf |
| RX passband | PARTIAL | Phase 2k-B empirical; edge UNKNOWN |
| DC/LO floor | PROVEN (artifact candidate) | Char B |
| CW detection | PROVEN | Char A/D; Phase 2k-D |
| Dynamic response | PARTIAL | Char D non-monotonic |
| Absolute RF calibration | PARTIAL | single EXTERNAL_RF family |
| dBm | NOT_AVAILABLE | — |
| Waterfall | DONE | Char F + web API |
| Zigbee RF | NOT_PROVEN | 2k-E Case C |
| Zigbee demodulation | NOT_DONE | — |

---

## Audit register

| ID | Statement | Class |
|----|-----------|-------|
| F1 | No reproducible SLZB TX−Idle lobe in 2k-E | FACT |
| F2 | Relative CW visible ±8 MHz @ LO2437 | FACT |
| F3 | −540 kHz floor dominates LO2403/05/07 idle | FACT |
| F4 | Waterfall shows CW onset and −540 ridge | FACT |
| I1 | SLZB miss likely coupling/timing, not RX deafness | INFERENCE |
| I2 | Detectors need robust floor models | INFERENCE |
| H1 | True few-cm nearfield might raise SLZB SNR | HYPOTHESIS |
| U1 | Wide-offset RF map | UNKNOWN |
| U2 | Exact analog filter edge | UNKNOWN |
| U3 | Physical nearfield geometry this session | UNKNOWN |
| R1 | «SLZB sendet nicht» | REJECTED |
| R2 | `.89` as absolute RF anchor | REJECTED |
| R3 | amp→dBm | REJECTED |

---

## RAW Inventory

`metadata/raw_inventory.json`

| | |
|--|--:|
| `.bin` count | **126** |
| RAW bytes | **1 032 192** |
| Tree | ~3.9 MiB |

---

## Next step

1. Operator-confirmed mechanical nearfield (few cm) SLZB↔`.88`, then repeat 2k-E Off-DC LOs.  
2. Or continue instrument path: coherent stacking / longer gated captures; refine relative transfer + floor models for detectors.  
**Not** WSDCGQ until SLZB RF is PROVEN.

---

## Status block

```
PHASE2E_RX_CHARACTERIZATION:
STATUS: PARTIAL

SLZB_NEARFIELD:
NOT_PROVEN

RX_CW_RESPONSE:
PASS — relative CW transfer ±8 MHz @ LO2437, 13/13 visible

RX_FLOOR:
CHARACTERIZED — LO2403/05/07 m540_frac≈0.35; LO2437 quiet; idle CV high at 2437

RX_PASSBAND:
PRIOR_2kB — empirical −6 dB ≈ (−12,+10) MHz; exact edge UNKNOWN

EXTERNAL_RF_ANCHOR:
PARTIAL — historical Fritz CH6@2437; this session WIFICH=CH11/2462

ABSOLUTE_RF_CALIBRATION:
PARTIAL

DBM_CALIBRATION:
NOT_AVAILABLE

WATERFALL:
DONE

ZIGBEE_DEMODULATION:
NOT_DONE

RAW:
COUNT: 126
TOTAL_SIZE: 1032192 bytes
COMMITTED: YES

REPORT:
docs/evidence/phase18-a134-slzb-iq/phase2e-rx-characterization/PHASE2E-RX-CHARACTERIZATION-REPORT.md

COMMIT:
HEAD: 952c08e

KEY_FACTS:
- Relative Off-DC CW response fully mapped ±8 MHz at LO2437
- SLZB CH11 still NOT_PROVEN despite dense flood (tx_ok=8609)
- −540 kHz floor characterized across LO2403/05/07
- Offline waterfall demonstrates CW vs stable artifact

KEY_UNKNOWNs:
- Wide-offset LO→RF map
- Exact analog filter edge
- Operator-confirmed nearfield geometry
- Absolute dBm / NF

NEXT_STEP:
Operator nearfield SLZB retest OR gated/stacked Off-DC captures — not WSDCGQ
```
