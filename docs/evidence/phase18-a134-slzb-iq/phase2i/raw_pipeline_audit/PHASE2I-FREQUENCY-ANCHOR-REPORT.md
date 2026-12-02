# Phase 2i — Offline Frequency Anchor Analysis (existing RAWs only)

```yaml
audit_id: A-2026-134
phase: 2i-frequency-anchor
title: External vs internal source classification + WLAN lobe / H25 / −540 kHz on saved IQ
date: 2026-12-02
status: PARTIAL — one EXTERNAL_RF anchor (Fritz CH6); H25/H30 not supported at LO=2437; absolute affine mapping UNKNOWN
product_repo: ESP32.esp-iq
head_before: e6de2d5
raw_root: docs/evidence/phase18-a134-slzb-iq/phase2i/raw_pipeline_audit/
```

## Scope / hard limits

- Offline only on `raw_pipeline_audit/` IQ (+ sidecars / RAW-PIPELINE-AUDIT evidence).
- No new RF capture, LO sweep, Zigbee test, or decoder.
- No assumed +25/+30 MHz offset.
- **Only `EXTERNAL_RF` may be used as RF frequency anchor.**
- `.89` NCO / internal TX must not be treated as external RF.

## TEST1 — RAW inventory & anchor classification

### Capture context (FACT)

From `RAW-PIPELINE-AUDIT-REPORT.md` / capture session:

- RX only via ESP `.88` `/dev/ttyACM0` (`LabRx`).
- `.89` / `/dev/ttyACM2` NCO **not** used (ACM2 flaky / unavailable; report lists NCO loopback as optional future).
- No SLZB / `AF.DataRequest` / `zigbee.0` disable in this capture.
- `IQ WIFICH`: STA **chan=6 / 2437 MHz** for the whole session.

Therefore tags like `BT_ADV_2402` mean **programmed LO label**, not “BLE advertiser confirmed on air”.

### Classification rules applied

| Class | Meaning |
|-------|---------|
| `EXTERNAL_RF` | Real on-air RF from an external device/AP (or ambient RF of that class) |
| `INTERNAL_NCO_TX` | `.89` NCO/IQ-TX stimulus |
| `UNKNOWN` | Cannot confirm what radiated |

### Compact anchor table

| RAW tag | LO | expected RF (tag) | Quelle / class | Anchor zulässig? | Evidenz |
|---------|---:|------------------:|----------------|:----------------:|---------|
| `WLAN_CH6` | 2437 | **2437** (CH6) | Fritz AP ambient + STA association → **EXTERNAL_RF** | **YES** (RF=2437) | `WIFICH chan=6 mhz=2437`; RX-only; no NCO |
| `WLAN_CH1` | 2412 | 2412 (intent) | Ambient EXTERNAL RF, but **CH1 AP not confirmed** (STA still Ch6) | **NO** as CH1=2412 anchor | WIFICH still 2437; tag aspirational |
| `BT_ADV_2402/2426/2480` | 2402/2426/2480 | =LO label | **UNKNOWN** (not INTERNAL_NCO_TX; not confirmed external BLE) | **NO** | RX-only; no advertiser log; no `.89` TX |
| `ZIGBEE_CH11_LABEL` | 2405 | 2405 nominal | **UNKNOWN** ambient (no SLZB TX this session) | **NO** | No ZNP flood; LO label only |
| `synth_*` | n/a | n/a | Host synthetic | **NO** | Not RF |

**FACT:** Zero captures in this set are `INTERNAL_NCO_TX`.  
**FACT:** Exactly **one** usable external frequency anchor: **WLAN CH6 = 2437 MHz** observed with LO programmed to 2437.  
**REJECTED:** Using `BT_ADV_*` as BLE RF anchors.  
**REJECTED:** Using `.89` family cancellation arguments on these files (NCO not present).

Machine table: `freq_anchor/summaries/frequency_anchor_latest.json` → `anchor_table`.

## TEST2 — WLAN CH6 at LO=2437

Median PSD over OK captures (rate6: n=4; rate0: n=3).

### Rate 0 (Nyquist ±40 MHz) — decisive for ±25/±30 bands

| Region (±5 MHz) | frac of total PSD | centroid |
|-----------------|------------------:|----------|
| **BB ≈ 0** | **≈0.490** | ≈−0.24 MHz |
| BB ≈ −25 MHz | ≈0.00024 | ≈−25.0 MHz |
| BB ≈ +25 MHz | ≈0.00025 | ≈+24.9 MHz |
| BB ≈ −30 MHz | ≈0.00028 | ≈−30.2 MHz |
| BB ≈ +30 MHz | ≈0.00023 | ≈+29.9 MHz |
| BB ≈ −540 kHz (±250 kHz) | ≈0.034 | ≈−0.53 MHz |

Band energy ranking for predicted WLAN BB under LO=2437, RF=2437:

| Model | Predicted BB | Relative band energy |
|-------|-------------:|---------------------:|
| **H0** `BB=RF−LO` | **0** | **highest** (≈0.79 of PSD in ±8 MHz around 0) |
| H25 (`tune=L−25`) | +25 MHz | ~2000× weaker |
| H30 (`tune=L−30`) | +30 MHz | ~2000× weaker |
| alt `tune=L+25` | −25 MHz | ~2000× weaker |

Sliding 5 MHz lobe search also places most energy in a **broad negative-side cloud** (centroid ~−2.5…−3 MHz) with a secondary peak near **≈−6 MHz**, still compatible with **near-DC / in-band WLAN-ish occupancy**, not a ±25 MHz island.

### Rate 6 (Nyquist ±8 MHz)

Cannot see ±25/±30 MHz. Energy is in-band; captures are bursty (RMS 9–69). Peak-excl-DC often ~−5…−6 MHz on quieter frames — not a stable −540 kHz lock.

**Fall classification at LO=2437:** **Fall A** — WLAN-compatible energy **near BB ≈ 0**, not Fall B (−25 MHz).

Plots: `freq_anchor/plots/wlan_ch6_r0_psd.png`, `wlan_ch6_r6_psd.png`.

## TEST3 — LO=2405 vs expected WLAN lobe

Ambient-only at LO2405 (no SLZB). If mapping were identity (H0), Fritz 2437 would sit at **BB ≈ +32 MHz**.

### Rate 0 results (median)

| Region | frac of total PSD |
|--------|------------------:|
| near 0 (±5 MHz) | **≈0.80** |
| −540 kHz (±250 kHz) | **≈0.32** |
| +32 MHz (±5 MHz) | ≈0.00025 |
| −32 MHz (±5 MHz) | ≈0.00014 |
| +7…+17 MHz window | ≈0.013 |
| −7…−17 MHz window | ≈0.11 (overlaps high floor / −540 kHz skirt) |

**FACT:** No WLAN-scale lobe at **+32 MHz** (or −32 MHz) in these LO2405 rate0 RAWs.  
**FACT:** Spectrum is dominated by a **near-zero / −540 kHz** high-RMS floor (RMS≈100), unlike quiet WLAN@2437 frames (RMS~10).  
**INFERENCE:** Failure to see +32 MHz WLAN here does **not** by itself falsify H0 globally — the LO2405 capture is floor-dominated; WLAN duty may also miss the 51 µs aperture.  
**RF attribution:** **WLAN-compatible: NOT SHOWN** at LO2405 in this offline set.  
**REJECTED:** Claiming “WLAN proven at LO2405” from these files.

Rate6 LO2405: same −539 kHz peak, RMS≈100; ±32 MHz outside Nyquist.

Plots: `lo2405_r0_psd.png`, `lo2405_r6_psd.png`, `overlay_lo2405_vs_wlan2437_r0.png`.

## TEST4 — ±25 / ±30 MHz hypotheses

Definitions used (programmed LO label `L`, external RF `R=2437`):

| ID | Assumed actual tune | Predicted BB of R |
|----|---------------------|-------------------|
| H0 | `L` | `R−L` |
| H25 | `L−25` | `R−L+25` |
| H30 | `L−30` | `R−L+30` |
| Halt25 | `L+25` | `R−L−25` |

Against the **only** valid external point (`L=2437`, `R=2437`, rate0):

| Hypothesis | Verdict at this point |
|------------|------------------------|
| **H0** | **SUPPORTED** (energy at BB≈0 dominates; ±25/±30 islands negligible) |
| **H25** | **NOT_SUPPORTED** |
| **H30** | **NOT_SUPPORTED** |
| Halt±25/30 | **NOT_SUPPORTED** |

**FACT:** With a single external anchor, an absolute affine law `RF = a·LO + b` remains **UNKNOWN**.  
**INFERENCE:** Prior Phase2h “+25 MHz” LO preference is **not** reproduced as a BB≈±25 WLAN island when LO is programmed to 2437 in these RAWs.  
**REJECTED:** Treating H25/H30 as established from this offline set.

At `L=2405`, H25 predicts WLAN near **+57 MHz** (**outside** ±40 MHz rate0 Nyquist) → not testable here; H0’s +32 MHz band is empty of strong energy (see TEST3).

## TEST5 — BLE-tagged RAWs

| LO | class | Use as RF anchor? | Notes |
|---:|-------|:-----------------:|-------|
| 2402 | UNKNOWN | NO | High RMS≈67; peak ≈−535…−539 kHz (same BB spur family as LO2405) |
| 2426 | UNKNOWN | NO | Quiet RMS~10; peaks mixed |
| 2480 | UNKNOWN | NO | Quiet; peak ~−4 MHz |

**FACT:** Not `INTERNAL_NCO_TX`.  
**FACT:** Not confirmed `EXTERNAL_RF` BLE.  
**REJECTED:** Absolute RF mapping from these files.

## TEST6 — ≈−539 kHz component

Observed as peak-excl-DC near −531…−547 kHz on:

- LO2405 rate6/0 (high RMS≈100) — strong local band frac ≈0.32 (rate0)
- BT_ADV_2402 (RMS≈67)
- **Not** dominant on quiet WLAN_CH6@2437 (frac ≈0.034; peaks often ~−5…−6 MHz instead)

| Question | Result |
|----------|--------|
| Constant vs programmed LO? | Appears at **similar BB** on LO2402 & LO2405 when floor is high → **BB-fixed candidate** |
| Constant vs external WLAN RF? | **No** — not the WLAN energy locus at LO2437 (that is near 0 / −6 MHz cloud) |
| Walks with LO? | No second external RF walk test in this set |
| Symmetric +540 kHz image? | Weak / not dominant |
| Present on quiet WLAN@2437? | Only minor fraction |
| Amplitude vs rate? | Strong whenever time-RMS high |

**Classification:** **`FIXED-BB ARTIFACT` candidate** (with possible **AMBIENT** mixture when RMS high).  
**REJECTED:** Calling it proven LO leakage / proven external RF / proven IQ-imbalance without further A/B.  
**UNKNOWN:** Physical root cause.

## TEST7 / TEST8 — TX/idle & Total Energy

**FACT:** This RAW set has **no** paired SLZB TX vs idle IQ.  
ΔPSD TX−idle: **NOT APPLICABLE** here.

Cross-condition comparison (WLAN@2437 quiet vs LO2405 loud) shows Total Energy / RMS differ by ~10× while spectral mass stays near DC/−540 kHz on the loud set → Total Energy remains a **poor attribution metric** when floors differ (consistent with floor-forensics).

## TEST9 — Decision matrix

| Frage | Ergebnis |
|-------|----------|
| RAW-Pipeline korrekt? | **PASS** (prior audit e6de2d5) |
| Externe Anchor-Quelle BLE bestätigt? | **NO** (`UNKNOWN`) |
| WLAN CH6 extern bestätigt? | **YES** (EXTERNAL_RF @2437) |
| WLAN-Lobe bei LO2437 lokalisiert? | **YES — near BB≈0** (Fall A) |
| WLAN-Lobe bei LO2405 lokalisiert? | **NO** (not at ±32 MHz; floor-dominated) |
| ±25 MHz unterstützt? | **NOT_SUPPORTED** (at LO=2437 external point) |
| ±30 MHz unterstützt? | **NOT_SUPPORTED** (same) |
| −539 kHz klassifiziert? | **FIXED-BB ARTIFACT candidate** |
| SLZB-RF bei LO2405 nachweisbar? | **NOT_PROVEN** / **N/A** (no SLZB TX in these RAWs) |
| Zweiter externer RF-Anchor notwendig? | **YES** (for affine mapping) |
| Neuer LO-Sweep notwendig? | **DEFERRED** until 2nd external anchor + raw TX/idle discipline |

## TEST10 — What measurement is actually needed later

Priority (do **not** run in this task):

1. ~~Offline RAWs~~ — done here.
2. **Second EXTERNAL_RF anchor** with forced RAW save, e.g. move Fritz to **CH1=2412** (or confirmed phone BLE adv) and capture at LO=RF and LO=RF±25.
3. Only then a controlled LO sweep / SLZB attribution with paired idle+TX IQ persistence.
4. Optional: characterize −540 kHz with LO steps while holding a confirmed external tone/AP.

## Classification summary

### FACT
- Decode/FFT path PASS (prior).
- Only EXTERNAL_RF anchor here: WLAN CH6=2437 with LO=2437.
- At that point, PSD mass is near BB 0, not ±25/±30 MHz.
- BT_* / LO2405 ambient are not confirmed external anchors; no NCO TX in set.
- LO2405 ambient dominated by near-0 / −540 kHz high-RMS floor; no strong ±32 MHz WLAN lobe.

### INFERENCE
- H25/H30 are poor explanations of the LO=2437 WLAN observation in these files.
- −540 kHz behaves like a BB-fixed high-floor feature, not the WLAN CH6 lobe.

### HYPOTHESIS
- A second external AP/BLE frequency will be required to bound any residual affine LO error.
- LO2405 may still show WLAN at +32 MHz under quieter conditions / longer capture — untested here.

### UNKNOWN
- Absolute `RF(LO)` affine mapping.
- Root cause of −540 kHz.
- Whether SLZB energy exists under the LO2405 floor.

### REJECTED
- BLE tags as RF anchors.
- NCO as external anchor (absent).
- H25/H30 as established.
- Absolute calibration from one external point.
- “SLZB not received” from this ambient-only set.

## Artifacts

| Path | Role |
|------|------|
| `freq_anchor/summaries/frequency_anchor_latest.json` | numbers |
| `freq_anchor/plots/wlan_ch6_r{0,6}_psd.png` | WLAN @2437 |
| `freq_anchor/plots/lo2405_r{0,6}_psd.png` | LO2405 ambient |
| `freq_anchor/plots/overlay_lo2405_vs_wlan2437_r0.png` | shape overlay |

## Git

COMMIT: (pending)
