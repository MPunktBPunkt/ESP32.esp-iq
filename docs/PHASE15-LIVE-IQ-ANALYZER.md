# Phase 15 — Live IQ Analyzer Core, Capture Model & Measurement Trust

Status: **PASS**  
Date: 2026-11-30  
Prior: Phase 14 `ac53c91` · A-2026-126 · A-2026-127 (RX trust SoT)  
Code: `host/analyzer/` · UI: `host/analyzer-web/`  
Evidence: `docs/evidence/phase15/`

## 1. Ausgangszustand

Phase-14 Web UI: offline IQCAP + Spectrum/I/Q/Constellation + SelectionRange linking.  
A-127 verbindlich: trusted BB **±5 MHz**, RMS≥170 → spectrum not trusted, abs RF/dBm UNKNOWN, continuous 80 MS/s REJECTED.

## 2. Architektur

```text
IQCAP File ──┐
             ├──► Capture Model ──► Quality/Trust Gate ──► Analyzer Core ──► Results ──► UI
ESP32 CAP16 ─┘
```

Analyzer Core is **UI-independent** (`host/analyzer/analyzer.py`).

## 3. Capture Model

`Capture` holds wire CAP16 payload + decoded I/Q/z, sample_rate, epistemic `center_frequency` (`known|unknown|derived`). Absolute RF never invented from BB peaks.

## 4. Measurement Quality Model

`MeasurementQuality`: rms, peak, saturation, dc_contaminated, spectrum_trust, frequency_trust, labels:

| Label | Meaning |
|-------|---------|
| TRUSTED | clean + peak inside A-127 ±5 MHz |
| VISIBLE_NOT_TRUSTED | visible energy / peak outside trust or near-DC |
| INVALID_SATURATED | RMS≥170 — capture exists, spectrum not trusted |
| UNKNOWN | missing info |

## 5. Trust Region

Loaded from A-127 SoT (`host/analyzer/a127_sot.py` → `A127_VERDICT.json` + C-RX-005/007):

- `trusted_bb_hz = ±5e6`
- `saturation_rms = 170`
- Near-DC: C-RX-006 — peak within one FFT bin of DC → frequency not trusted (no invented wider zone)

## 6. Analyzer Core

`analyze_capture`, `calculate_spectrum`, `calculate_iq`, `calculate_constellation`, `calculate_waterfall`, `detect_events`, `evaluate_quality`.

## 7–8. Sources

- `sources/iqcap_source.py` — IQCAP → Capture  
- `sources/cap16_source.py` — SerialLab CAP16 → Capture (reuse `SerialLabRx`)  
- `export_iqcap.py` — Freeze → IQCAP

## 9. Live Analyzer

Burst ARM→CAP16→Analyze→Display→Freeze→Export. No continuous stream.

## 10. UI

Phase-15 web host: Live CAP16, Freeze/Unfreeze, Export IQCAP, trust badge, ±5 MHz guides, waterfall history, cross-view selection by sample indices.

## 11. Tests

`host/analyzer/tests/test_phase15.py` + `live_runner.py`

| ID | Result |
|----|--------|
| CAP-01/02 | PASS |
| Q-01/Q-02 | PASS |
| FREQ-01/02/03 | PASS |
| AXIS-01, LINK-01 | PASS |
| LIVE-01/02/03 | PASS |
| REG-01 | PASS |

## 12. Evidence

- `docs/evidence/phase15/regression/TEST-RESULTS.json`
- `docs/evidence/phase15/live/LIVE-SUMMARY.json`, `live_freeze.iqcap`

## 13. Bekannte Grenzen

Abs RF/dBm UNKNOWN · trusted ≠ Nyquist · burst-only · protocol modes only prepared · HOLD/CAP TX empty class unchanged (TX path).

## 14. Vorbereitung Phase 16

Trigger engine (power/freq/band/mask) on Capture+Quality; Pre/Post as selection/burst-loop; Burst Explorer consumes Event model.

## DoD

All Phase-15 Definition-of-Done items met (Capture model, dual sources, trust gates, live CAP16, freeze/export, linking, waterfall history, tests, evidence, docs, push).
