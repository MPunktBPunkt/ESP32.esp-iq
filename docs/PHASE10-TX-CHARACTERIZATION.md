# Phase 10 — Quantitative Raw-IQ-TX Characterization

Status: **PASS**  
Date: 2026-11-29  
TX: `.89` `lab/nco_iq_tx_idf` (research/iq-tx + NCO-clear)  
RX: `.88` esp-iq 0.3.0 CAP16 USB SerialLab  
Runner: `tools/nco_iq_characterize.py`  
Evidence: `docs/evidence/phase10/`  
Prior: Phase 9 PASS (`102c713`); Phase 8 ESP32SDR PARTIAL preserved

## Research question

> How reproducible, frequency-accurate, amplitude-stable, and temporally controllable is the proven Raw-IQ TX burst on real S3 hardware?

## Verdict (one line)

**Relative BB frequency tracks commanded IQ tones with ~kHz error (~1 FFT bin); MCU re-HOLD of the same SRAM buffer is reproducible; amplitude is weakly monotone in RX RMS; 30 min peak drift stays within bin tolerance. Absolute RF Hz / dBm / continuous stream remain UNKNOWN.**

## Phase boundary (do not rewrite)

| Phase | Path | IQ→RF |
|-------|------|-------|
| 8 | ESP32SDR/TXDMA | NOT OBSERVED (PARTIAL: PA energy only) |
| 9 | research/iq-tx + NCO-clear | FACT, scoped |
| 10 | same as Phase 9 | quantitative characterization |

## Setup

| Item | Value |
|------|-------|
| Packing | IQ10 LE; N=4096; Fs=40 Msps; NCO clear ON |
| Hold | 350 ms; CAP delay ~120 ms |
| RX | CAP16 8192 @ rate 0 (80 MHz BB); TX=RX=2412 MHz |
| Bin resolution | 9765.625 Hz |
| Lock tol | 50 kHz |

## Results

### Frequency accuracy — **PASS / FACT (relative BB)**

Sweep f ∈ {0.5, 1, 2, 3, 4, 5} MHz × 5 reps:

| Metric | Value |
|--------|-------|
| Error mean | **−2.93 kHz** |
| Error σ | **5.22 kHz** |
| Error min/max | −11.7 … +3.9 kHz |
| Linear fit R² | **0.999995** (slope ≈ 1.001) |

Absolute RF carrier Hz: **UNKNOWN** (no external RF reference).

### Repeatability — **PASS / FACT**

f₀=2 MHz, N=10, identical vector/config:

| Metric | Value |
|--------|-------|
| Lock rate | **1.0** |
| Peak mean | 2.0068 MHz |
| Error σ | 5.15 kHz |
| RMS σ | low (stable) |

### Amplitude — **PASS / FACT (relative, limited)**

amps {50,100,150,250,350,450} @ 2 MHz:

- Approx **monotone** RX RMS vs TX amp for locked levels  
- amp=150: lock=0 (anomaly / CW contamination) — documented, not forced  
- **Not** a dBm calibration curve  

### Phase / IQ — **PASS / qualitative FACT**

phase 0° vs 90° @ 2 MHz: same locked BB frequency (`same_frequency=true`). Absolute RX phase **not** calibrated.

### Burst duration — **PASS (presence), LIMITED (timing)**

| Item | Value |
|------|-------|
| Theoretical one-shot | N/Fs ≈ **102.4 µs** |
| Actual RF window | software **HOLD 350 ms** with HW loop (BIT19) |
| During HOLD | lock 5/5 @ ~2 MHz; median RMS ~70 |
| After STOP | ambient (clean); occasional CW-bleed frames excluded |

CAP16 cannot precision-time the envelope — **LIMIT**.

### Retrigger / seam — **PASS / FACT (scoped)**

Load once; re-HOLD with gaps {200, 50, 0} ms × 8:

| Gap | Lock rate | Error σ |
|-----|-----------|---------|
| 200 ms | 1.0 | ~4.5 kHz |
| 50 ms | 1.0 | ~3.5 kHz |
| 0 ms | 1.0 | ~3.5 kHz |

**FACT:** MCU retrigger of the **same** preloaded buffer yields reproducible IQ RF.  
**NOT claimed:** continuous new-sample 80 Msps stream.

### Thermal timeline — **FACT: no significant peak drift (cause UNKNOWN)**

t = 0 / 5 / 10 / 20 / 30 min @ 2 MHz (N=5 each):

| t (min) | Peak mean (Hz) | RMS mean |
|---------|----------------|----------|
| 0 | 2 003 906 | 70.5 |
| 5 | 1 992 188 | 70.5 |
| 10 | 1 998 047 | 72.8 |
| 20 | 1 996 094 | 70.1 |
| 30 | 1 996 094 | 72.0 |

Peak span ≈ **11.7 kHz** (~1 bin) → within tol; **no independent temperature** → cause **UNKNOWN**.

## Phase 9 comparison

| Parameter | Phase 9 | Phase 10 |
|-----------|---------|----------|
| IQ format | IQ10 | IQ10 |
| NCO | clear ON (vs OFF) | clear ON |
| N | 4096 | 4096 |
| Amp | 350 | 350 (default); sweep 50–450 |
| Expected f | 1/2/3 MHz discrim | 0.5–5 MHz + 2 MHz repeat |
| Lock | clean-frame ≥60% | sweep/repeat lock high |
| Drift | — | ≤1 bin / 30 min |
| Retrigger | — | FACT scoped |

## Claims (A-2026-123)

| Claim | Status after Phase 10 |
|-------|----------------------|
| C-TX-005 | **FACT, scoped** (unchanged; quantified) |
| C-TX-014 | **FACT** (unchanged) |
| C-TX-009 | **FACT, scoped** — MCU re-HOLD bursts; **not** continuous stream |
| Absolute RF Hz / dBm / BLE | **UNKNOWN / HYPOTHESIS** |

## Still UNKNOWN / not claimed

- Absolute RF frequency without external reference  
- dBm / calibrated TX power  
- Continuous 80 Msps new-sample stream  
- BLE / GFSK / CRC  
- Thermal causality without temperature sensor  

## Artifacts

- `docs/evidence/phase10/phase10_summary.json`  
- `frequency/`, `repeatability/`, `amplitude/`, `phase/`, `burst/`, `retrigger/`, `thermal/`  
- Runner: `tools/nco_iq_characterize.py`
