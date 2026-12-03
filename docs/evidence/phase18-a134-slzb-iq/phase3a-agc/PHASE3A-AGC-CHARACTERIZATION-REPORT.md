# Phase 3A — AGC / Gain Characterization (offline)

```yaml
audit_id: A-2026-134
phase: 3a
title: .89 amp response, clipping, floor-mode vs AGC coupling
date: 2026-12-03
status: COMPLETE (offline)
product_repo: ESP32.esp-iq
metric_contract: docs/CAP16-RAW-FORMAT.md
summary: docs/evidence/phase18-a134-slzb-iq/phase3a-agc/summaries/phase3a_agc_latest.json
script: docs/evidence/phase18-a134-slzb-iq/phase3a-agc/scripts/analyze_phase3a_agc.py
```

## Scope

Offline only. Recompute metrics from existing RAW `.bin` files with the Phase‑3 format contract (`E_total = mean(|z|²)` in `adc_counts²`; `E_band` = Hann-FFT power fraction; `clip_frac`). **Do not** use legacy sidecar `windows.*.energy` / Char‑D `metrics.energy` for slope fits (UNSPECIFIED pre-format).

## Data

| Source | Role |
|--------|------|
| Char‑D `LEVEL_TX_amp{50…500}` @ LO2437, Δf+3 MHz | Amp-response + clipping |
| Char‑A `CW_LO2437_TX_df±{0…8}` | Frequency dependence at fixed amp500 |
| Phase 2k‑D LO2437 / LO2405 primary_p3 | Compression / floor interaction |
| EXTERNAL_RF WLAN 2437/2462 anchors | Strong external vs ADC headroom |

All Char‑D / 2k‑D bins: `format_check` size/rail/asym/conjugate-trap **PASS** (offline).

## FACT — Amp-response (Char‑D)

| amp | E_total | rms | clip_frac | E_tone | SNR_rel_dB | tone peak_db_fs |
|----:|--------:|----:|----------:|-------:|-----------:|----------------:|
| 50 | 780.3 | 27.9 | 0 | 0.984 | 38.5 | −16.2 |
| 100 | 711.0 | 26.7 | 0 | 0.997 | 42.1 | −14.4 |
| 150 | 128.2 | 11.3 | 0 | 0.986 | 37.6 | −24.3 |
| 200 | 166.3 | 12.9 | 0 | 0.989 | 38.5 | −22.8 |
| 300 | 843.5 | 29.0 | 0 | 0.996 | 43.9 | −14.1 |
| 400 | 684.8 | 26.2 | 0 | 0.991 | 40.2 | −16.5 |
| 500 | 3805.5 | 61.7 | **0.094** | **0.384** | 15.6 | −15.4 |

- Deep **dip at amp 150–200** (E_total ≈6× below neighbors) then recovery — continuous valley, not a single binary AGC step.
- Log‑log slope `E_total(amp)` over all points ≈ **0.48** (r²≈0.12) — **not** ≈2.
- Restricted amp≥300: slope ≈2.78 but r²≈0.58 and amp400 still dips vs 300 — **not** a clean linear power law.
- At amp500, clipping onset (`clip_frac≈9.5%`, `|I|` reaches int8 rail) and tone band fraction collapses (energy spreads) even though a tone peak remains near +3 MHz.

## FACT — Clipping / headroom

- Char‑D: first `clip_frac > 1%` at **amp 500**.
- WLAN EXTERNAL_RF anchors (rate0): RMS up to ~45, **clip_frac = 0** on sampled dumps — strong on-air WLAN ≠ automatic full-scale.
- 2k‑D LO2405 TX: `clip_frac ≈ 0.29` typical (high-floor / saturated regime), LO2437 TX usually ≪1%.

## FACT — Floor-mode vs amp (AGC coupling test)

| Set | high_floor rate |
|-----|----------------:|
| Char‑D all amp @ LO2437 | **0 / 7** |
| 2k‑D IDLE @ LO2437 | **0** |
| 2k‑D IDLE @ LO2405 | **1.0** |

High-floor / −540 kHz-dominated captures are **LO2405-regime**, not produced by stepping `.89` amp at LO2437.

## INFERENCE — Usable amp scale

- `.89` amp is a **relative stimulus knob with strong non-monotonicity**, not a calibrated attenuator.
- Prefer amp ∈ {50,100,300,400} for “visible tone, no clip” work; treat **150–200 as a dead/fragile zone**; treat **500 as near/into clipping**.
- Never convert amp→dBm. Never assume E ∝ amp² globally.

## REJECTED / CONFIRMED

| Claim | Verdict |
|-------|---------|
| E_total ∝ amp² over Char‑D grid | **REJECTED** |
| Clean linear amp subrange 300–500 | **REJECTED** (400 dip; 500 clips) |
| Amp steps @2437 switch High-Floor mode | **REJECTED** |
| High-Floor correlates with LO≈2405 capture regime | **CONFIRMED** (this dataset) |
| Tone still relatively detectable across Char‑D amps (E_tone≃1 until clip) | **CONFIRMED** |
| amp500 “higher amp ⇒ always cleaner detection” | **REJECTED** (clip + E_tone collapse) |

2k‑D cross-LO: with the Phase‑3 `E_band` metric, median TX tone fraction @2405 is **not** elevated vs idle (floor/clip dominate). That does **not** reopen Phase‑2k‑D’s peak-to-floor PASS under its own windowed metric; it means **level comparisons across LO/floor regimes are unsafe** without matched floor mode.

## Char‑A (amp500, Δf sweep) — brief

Tone remains near the commanded Δf across ±8 MHz, but `E_total` / `E_tone` / SNR vary strongly with offset (and amp500 clipping risk). Frequency-dependent apparent gain is real; do not fold it into an amp-only calibration.

## Consequence block (rules for later phases)

1. **Level compares** only within the same LO, rate, N, and floor-mode class; quote `E_total` + `clip_frac` + `E_tone` (format contract).
2. **No amp→dBm**, no global slope‑2 assumption.
3. Avoid amp 150–200; avoid amp≥500 unless clipping is the object of study.
4. LO2405 high-floor dumps are a **different gain/ADC regime** — do not pool with LO2437 Char‑D curves.
5. Phase‑3B / TX-power sweeps inherit these rules; SLZB “max power” comparisons need aperture/duty controls first (Phase 2G/3B), not amp folklore.

## Classification register

| Class | Content |
|-------|---------|
| FACT | Char‑D table; clip onset amp500; LO2405 high-floor frac; format_check PASS on used bins |
| INFERENCE | No clean linear amp scale; relative knob only |
| REJECTED | E∝amp²; amp-driven high-floor @2437; amp500 always better |
| UNKNOWN | True AGC register state; absolute coupling gain; whether dip is TX NCO vs RX AGC |

## Git

COMMIT: (pending)
