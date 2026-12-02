# Phase 2j′ — CH6-fixed multi-LO RX bandwidth & mapping (no Fritz channel change)

```yaml
audit_id: A-2026-134
phase: 2j-prime
title: EXTERNAL_RF Fritz CH6 @2437 with LO∈{2437,2412,2405,2462} × rate 0/1/6 RAW IQ
date: 2026-12-02
status: PARTIAL — near-LO WLAN lobe PASS; offset LOs show no WLAN lobe → analog RX BW ≪ digital Nyquist
product_repo: ESP32.esp-iq
head_before: 3460c5b
note: Original Phase2j asked Fritz CH1; channel change blocked → CH6-fixed multi-LO substitute
```

## 1. Setup

| Item | Value |
|------|-------|
| ESP `.88` | `/dev/ttyACM0`, MAC `68B6B329339C`, FW **0.3.1** |
| Git HEAD at capture | `3460c5b` |
| EXTERNAL_RF | Fritz WLAN AP, STA `WIFICH chan=6 mhz=2437` (pre+post) |
| RSSI | ≈−44 dBm |
| N | 4096 samples / capture |
| Rates | 0→80 MS/s (±40 MHz), 1→40 MS/s (±20), 6→16 MS/s (±8) |
| LOs | 2437, 2412, 2405, 2462 |
| Reps | 3 (some `ERR incomplete` retries skipped) |
| NCO / `.89` | **not used** |
| Zigbee / SLZB | **not used** |

**FACT:** `CH1_EXTERNAL_RF` was **not** available (Fritz stayed CH6). This run uses **same RF=2437** at **multiple programmed LOs** — valid for RX bandwidth / near-LO mapping, not a second RF carrier.

## 2. WLAN verification

| Check | Result |
|-------|--------|
| `IQ WIFICH` pre | `ok=1 chan=6 mhz=2437` |
| `IQ WIFICH` post | `ok=1 chan=6 mhz=2437` |
| Anchor class | **EXTERNAL_RF** |

## 3. Capture matrix

| LO | rate0 | rate1 | rate6 |
|---:|:-----:|:-----:|:-----:|
| 2437 | 3 OK | 1 OK (2 incomplete) | 3 OK |
| 2412 | 3 OK | 3 OK | 3 OK |
| 2405 | 3 OK | 3 OK | 3 OK |
| 2462 | 3 OK | 3 OK | 1 OK (2 incomplete) |

**Totals:** 32 RAW OK, 4 incomplete, **262144** bytes IQ payloads (+ JSON sidecars/plots → tree ≈1.6 MiB).

## 4. RAW files + SHA256

Primary index: `metadata/capture_index.json` (per-file `raw_sha256`, path, LO, rate, stamps).  
Layout: `ch6_lo{LO}/rate{R}/CH6_RF2437_LO…_{sha12}.bin` + matching `.json`.

## 5. CH6 @ LO2437 (reference)

| Rate | lobe | measured BB centroid | OBW90 | −3 dB BW | −6 dB BW | RMS |
|-----:|:----:|---------------------:|------:|---------:|---------:|----:|
| 0 | **YES** | ≈−0.22 MHz | ≈9.12 MHz | ≈7.8 MHz | ≈8.8 MHz | ≈9.4 |
| 1 | **YES** | ≈−0.14 MHz | ≈9.31 MHz | ≈7.8 MHz | ≈9.6 MHz | ≈9.9 |
| 6 | **YES** | ≈−0.20 MHz | ≈9.22 MHz | ≈8.0 MHz | ≈8.0 MHz | ≈9.4 |

**FACT:** With LO=RF=2437, WLAN-compatible energy is **near BB≈0** (prior Fall A confirmed on new RAWs).  
**FACT:** Occupied width ≈**9 MHz** and is **essentially the same** at rate0/1/6 despite Nyquist ±40/±20/±8 MHz.

## 6. CH6 @ LO2412 / LO2462 / LO2405 (offset LOs)

H0 expectations (not enforced): LO2412 → +25 MHz; LO2462 → −25 MHz; LO2405 → +32 MHz.

| LO | rate0 energy frac in ±5 MHz of H0 BB | lobe YES? | median RMS |
|---:|--------------------------------------:|:---------:|-----------:|
| 2412 | ≈0.0004 | **NO** | ≈9.3 |
| 2462 | ≈0.0004 | **NO** | ≈9.6 |
| 2405 | ≈0.0002 | **NO** | ≈**100** |

**FACT:** No WLAN-scale lobe at the H0-predicted ±25/±32 MHz offsets.  
**INFERENCE (Ergebnis B):** CAP16 path does **not** provide a usable ~±40 MHz RF observation window around the programmed LO for this WLAN AP. Effective RF acceptance is **near-LO only**.  
**REJECTED:** Planning Zigbee/SLZB searches assuming rate0 implies ±40 MHz RF coverage.

## 7. Rate 0/1/6 comparison

At LO2437 (only LO with clear WLAN lobe):

| Metric | rate0 | rate1 | rate6 |
|--------|------:|------:|------:|
| Nyquist | ±40 | ±20 | ±8 |
| OBW90 (near0 window) | 9.12 | 9.31 | 9.22 |

**HYPOTHESE A (analog frontend filter dominates):** **SUPPORTED** for this WLAN observation — digital rate changes Nyquist, not the ~9 MHz lobe width.  
**HYPOTHESE B (digital rate sets observed RF BW):** **NOT_SUPPORTED** here.  
Rate6 OBW≈9 MHz is near the full ±8 MHz span → lobe fills the digital window; rate0 does not reveal a much wider RF lobe.

## 8. CH6 reference vs offsets

| Condition | Result |
|-----------|--------|
| CH6 / LO2437 | BB≈0, lobe YES |
| CH6 / LO2412 | no lobe at +25 MHz |
| CH6 / LO2462 | no lobe at −25 MHz |
| CH6 / LO2405 | no lobe at +32 MHz; high floor |

## 9. ≈−540 kHz component

| LO | −540 kHz band frac (rate0) | peak-excl-DC | RMS |
|---:|---------------------------:|-------------:|----:|
| 2437 | ≈0.034 | ~−6.0 MHz (WLAN structure) | ~9 |
| 2412 | ≈0.020 | (quiet) | ~9 |
| 2462 | ≈0.025 | (quiet) | ~10 |
| **2405** | **≈0.36** | **≈−547 kHz** | **≈100** |

**Classification:** **FIXED-BB ARTIFACT CANDIDATE** (dominant when LO=2405 high-floor; minor on quiet WLAN@2437).  
**REJECTED:** Equating −540 kHz with the CH6 WLAN lobe.  
**UNKNOWN:** Root cause (not proven LO leakage).

## 10. Measured RX bandwidth

Operational estimate from CH6@LO2437 lobe + disappearance at |ΔLO|=25 MHz:

| Quantity | Value | Class |
|----------|------:|-------|
| Observed WLAN OBW90 @ LO=RF | ≈**9 MHz** | FACT |
| WLAN visible at \|RF−LO\|=0 | YES | FACT |
| WLAN visible at \|RF−LO\|≈25–32 MHz | NO | FACT |
| Effective RF half-window | **≪ 25 MHz**; order **~±5…±10 MHz** class | INFERENCE |
| Digital Nyquist rate0 ±40 MHz as RF BW | **REJECTED** as RF coverage claim | REJECTED |

## 11. Identity-mapping evaluation

| Statement | Verdict |
|-----------|---------|
| LO=RF=2437 → BB≈0 | **SUPPORTED** |
| Large BB offsets equal RF−LO when \|RF−LO\|≳25 MHz | **NOT TESTABLE / NOT OBSERVED** (signal absent) |
| Prior H25/H30 as required correction at LO=2437 | still **NOT_SUPPORTED** (BB≈0) |
| Absolute affine `RF=a·LO+b` | **UNKNOWN** (need 2nd RF **or** fine LO grid inside analog BW) |

**IDENTITY_MAPPING (near-LO):** **SUPPORTED**  
**IDENTITY_MAPPING (wide BB):** **UNKNOWN** (masked by analog BW)

## 12. Analog-BW hypothesis

**ANALOG_BW_HYPOTHESIS: SUPPORTED** (Hypothesis A) for this CH6 dataset.

## 13. Consequence for future LO sweep / Zigbee

- Do **not** assume CH11@2405 can see energy tens of MHz away.
- Search / attribution LOs should stay **within ~±5…10 MHz** of the intended RF (pending finer calibration).
- For Zigbee CH11 nominal 2405: first characterize whether the high −540 kHz floor is RF or artifact **inside** that narrow window; SLZB tests must use paired RAW idle/TX at LOs near 2405, not wide sweeps first.
- A Fritz CH1 change remains useful later as a **second RF**, but is **not required** to conclude analog BW ≪ Nyquist.

## 14. Next measurement

1. Optional fine LO grid around 2437 (e.g. ±2/5/8/12 MHz) with RAW to map the analog passband edge.  
2. Then SLZB CH11 RAW idle/TX near LO2405 **inside** that window.  
3. Still no decoder; no assumed ±25/±30 offset.

## Classification summary

### FACT
- CH6 EXTERNAL_RF verified throughout.
- 32 RAW IQ captures saved with SHA256 sidecars.
- WLAN lobe at LO2437 near BB0 for rates 0/1/6 with OBW90≈9 MHz.
- No WLAN lobe at LO2412/2462/2405 H0 offsets.
- LO2405 high RMS / −540 kHz dominated.

### INFERENCE
- Analog RX acceptance ≈±5…10 MHz class around programmed LO.
- rate0 ±40 MHz is digital span, not proven RF BW.

### HYPOTHESIS
- Finer LO steps will show a smooth roll-off of CH6 energy vs |RF−LO|.

### UNKNOWN
- Exact −3 dB RF filter edge; −540 kHz physics; absolute affine LO law.

### REJECTED
- rate0 ⇒ ±40 MHz RF coverage.
- Using missing offset lobes to claim H25 required at LO=2437.
- Zigbee attribution from this phase.

## Artifacts

| Path | Role |
|------|------|
| `metadata/setup_pre.json` | pre-flight |
| `metadata/capture_index.json` | all captures + SHA |
| `ch6_lo*/rate*/*.bin(+json)` | RAW IQ |
| `analysis/summaries/phase2j_latest.json` | metrics |
| `analysis/plots/psd_LO*_r*.png` | PSD plots |

## Git

COMMIT: (pending)
