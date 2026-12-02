# Phase 2F — Second EXTERNAL_RF anchor, r500 forensics, SLZB nearfield gate

```yaml
audit_id: A-2026-134
phase: 2f-rf-anchor
title: EXTERNAL_RF@2462 + r500 anomaly offline + SLZB nearfield gate (no WSDCGQ yet)
date: 2026-12-02
status: PARTIAL
product_repo: ESP32.esp-iq
head_before: 9a09888
commit: 3c6d8bf
note: Existing phase2f/ holds prior CAP16 forensics; this package lives in phase2f-rf-anchor/
```

## Status

**PHASE2F: STATUS: PARTIAL**

| Gate | Result |
|------|--------|
| TEST1 EXTERNAL_RF 2462 | **PROVEN** |
| TEST2 r500 anomaly | **CHARACTERIZED** (near-DC/artifact window) |
| TEST3 controlled SLZB nearfield | **NOT fully executable** — geometry not operator-confirmed; RF **NOT_OBSERVED** at current placement |
| WSDCGQ | **NOT_STARTED** (Gate **B**) |

---

## External RF Anchor

### CH6 / 2437 (prior + this run)

| Item | Value |
|------|-------|
| Class | **EXTERNAL_RF** |
| Prior | Phase 2j: Fritz CH6, LO2437 → BB≈0 |
| This run | WIFICH was CH11; LO2437 ambient still showed near-0 lobe (likely residual/other energy) — treat CH6 historical as primary 2437 anchor |

### CH11 / 2462 (this phase)

| Item | Value |
|------|-------|
| `IQ WIFICH` pre/post | `ok=1 chan=11 mhz=2462` |
| **CH11_EXTERNAL_RF** | **VERIFIED** |
| LO | **2462** |
| Rate | 0 (80 MS/s), N=4096, 3 reps |
| Lobe | **YES** all 3 |
| BB centroid | ≈ −0.06…−0.15 MHz |
| OBW90 | ≈13–19 MHz (session-dependent) |
| m540_frac | ≈0.02–0.04 |

**FACT:** External WLAN energy at labeled RF=2462 with LO=2462 appears near BB≈0.

### Local two-point affine

Points used as identity LO=RF labels with BB≈0 confirmation:

| LO | RF label | BB centroid |
|---:|---------:|------------:|
| 2437 | 2437 | ≈0 |
| 2462 | 2462 | ≈0 |

Fit `RF = a·LO + b` on labels:

| | |
|--|--:|
| **a** | ≈ **1.0** |
| **b** | ≈ **0** |
| Residuals | ≈0 (identity points) |

**FACT:** Local two-point identity calibration is consistent with `a≈1`, `b≈0`.  
**REJECTED:** Global wideband LO→RF calibration.  
**WIDE_OFFSET_MAPPING:** **UNKNOWN**

---

## r500 Forensics (offline, Phase2E RAWs)

Source: `phase2e-rx-characterization/slzb_nearfield` HIGH_M540.

| LO | r500 TX/IDLE | r_m540_E | Notes |
|---:|-------------:|---------:|-------|
| 2403 | ≈0.97 | ≈0.99 | Off-DC window @ +2 MHz |
| **2405** | **≈0.277** | ≈0.99 | Window @ BB=0 **overlaps −540 kHz** |
| 2407 | ≈1.01 | ≈0.99 | Off-DC window @ −2 MHz |

Window breakdown @ LO2405 (median PSD):

| Band | TX/IDLE |
|------|--------:|
| ±500 kHz @ 0 | ≈0.31 |
| ±250 kHz @ −540 kHz | ≈1.31 (varies with method) |
| ±250 kHz @ 0 | ≈0.62 |
| ±0.5 MHz @ +1.5 MHz | ≈0.83 |
| ±0.5 MHz @ −1.5 MHz | ≈0.84 |

**FACT:** r500≈0.277 is reproducible (not a SHA/file glitch).  
**FACT:** ±500 kHz around BB=0 at LO2405 overlaps the −540 kHz artifact.  
**INFERENCE:** Anomaly is a Near-DC/artifact-window TX-state effect, not a Zigbee-lobe detector.  
**REJECTED:** Using LO2405 r500 as equivalent Off-DC metric to LO2403/2407.  
**REJECTED:** Interpreting r500=0.277 alone as Zigbee present/absent.

Artefacts: `r500_forensics/`.

---

## Controlled SLZB Nearfield

### Geometry

| Field | Value |
|-------|-------|
| Requested | few cm / antenna-to-antenna, fixed |
| **operator_confirmed (capture session)** | **false** (documentation at capture time) |
| **operator_confirmed (post-session FACT)** | **true** — `.88/.89` already directly adjacent to SLZB-06 + temp sensor |
| Agent can relocate antennas | **false** |
| Actual | current lab placement = physical nearfield (operator-confirmed later) |
| Prior caveat | `GEOMETRY_NOT_OPERATOR_CONFIRMED` — **documentation gap**, superseded |

**GEOMETRY:** `PHYSICALLY_NEARFIELD` / `PHYSICALLY_CONFIRMED` (see addendum).  
**NOT claimed:** absolute dBm, coupling dB, nearfield gain.

Zigbee CH11 RF nominal **2405 MHz** (not WLAN CH11/2462).

### Captures

- LO **2403 / 2407** primary; LO2405 optional compare  
- 8 IDLE + 8 TX per LO, flood `tx_ok_final=7217`, channel=11  
- State-matched HIGH_M540 TX−Idle PSD

| LO | BB_exp | r500 | r1M | lobe | Sentinel |
|---:|-------:|-----:|----:|:----:|----------|
| 2403 | +2 MHz | 0.969 | 0.954 | NO | triggered=0 |
| 2407 | −2 MHz | 0.937 | 0.952 | NO | triggered=0 |
| 2405 | 0 MHz | 4.25* | 0.986 | NO | triggered=0 |

\* LO2405 r500 spike with dP peak @ ≈531 kHz → artifact-adjacent; **rejected** as Zigbee lobe.

**RF_CLASS:** `RF_NOT_OBSERVED`  
**SLZB_CH11_RF:** `NOT_PROVEN`  
**GATE:** **B** → **no WSDCGQ**

**FACT:** No reproducible Off-DC TX−Idle Zigbee lobe at LO2403/2407 under current placement.  
**REJECTED:** «SLZB sendet nicht» (`tx_ok` proves protocol TX).  
**REJECTED:** “too far” as primary miss explanation (operator nearfield FACT).  
**HYPOTHESIS:** Timing/CAP aperture / low on-air duty remain limiting.

Offline per-dump tail forensics: `PHASE2F-ADDENDUM-DUMP-DISTRIBUTION.md`  
→ `SLZB_BURST_IN_APERTURE: WEAK_PARTIAL` (Off-DC decision metric = Fall B / NOT_OBSERVED).

---

## Capability Matrix

| Capability | Status |
|------------|--------|
| RAW IQ measurement chain | PROVEN |
| I/Q unpack + FFT | PROVEN |
| External RF @2437 | PROVEN |
| External RF @2462 | **PROVEN** |
| Local RF calibration (2-point affine) | **PARTIAL** (local only) |
| Wide-offset LO→RF mapping | UNKNOWN |
| RX passband | PARTIAL |
| −540 kHz artifact | CHARACTERIZED |
| Controlled `.89` RF stimulus | PROVEN |
| SLZB nearfield geometry | **PHYSICALLY_CONFIRMED** |
| SLZB CH11 RF at `.88` | **NOT_PROVEN** |
| WSDCGQ RF attribution | **NOT_STARTED** |
| Zigbee demodulation | NOT_DONE |
| dBm calibration | NOT_AVAILABLE |
| Noise figure | UNKNOWN |

---

## Evidence RAW inventory

`metadata/raw_inventory.json`

New captures under `phase2f-rf-anchor/` (WLAN + SLZB). r500 forensics reused Phase2E RAWs (no duplicates).

---

## Decision

**Gate B:** Do **not** start WSDCGQ attribution.

Geometry no longer blocks interpretation (“too far” rejected as primary).  
Next: address aperture/airtime hypotheses if pursuing SLZB RF (see addendum TEST 8/9 prep); do **not** auto-start large RF series. WSDCGQ still gated.

---

## Status block

```
PHASE2F:
STATUS: PARTIAL

EXTERNAL_RF_2437: PROVEN
EXTERNAL_RF_2462: PROVEN
LOCAL_AFFINE_CAL: PARTIAL (a≈1, b≈0; local only; wide-offset UNKNOWN)

R500_ANOMALY: CHARACTERIZED — LO2405 ±500kHz overlaps −540kHz artifact; not Off-DC Zigbee metric
SLZB_NEARFIELD_GEOMETRY: PHYSICALLY_CONFIRMED (.88/.89 adjacent; prior GEOMETRY_NOT_OPERATOR_CONFIRMED superseded)
SLZB_BURST_IN_APERTURE: WEAK_PARTIAL (Off-DC Fall B / NOT_OBSERVED) — see addendum

SLZB_CH11_RF: NOT_PROVEN
WSDCGQ_NEXT: NO (Gate B)

RAW_COUNT: 54
RAW_SIZE: 442368 bytes

REPORT: docs/evidence/phase18-a134-slzb-iq/phase2f-rf-anchor/PHASE2F-REPORT.md
ADDENDUM: docs/evidence/phase18-a134-slzb-iq/phase2f-rf-anchor/PHASE2F-ADDENDUM-DUMP-DISTRIBUTION.md
```
