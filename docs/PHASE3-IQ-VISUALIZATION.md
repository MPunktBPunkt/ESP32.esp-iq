# Phase 3 - IQCAP + First RF Visualization

Status: PASS  
Date: 2026-11-29  
Firmware baseline: 0.2.0 unchanged from Phase 2

## Decision

Phase 3 stays host-side. No new firmware feature was required.  
Because no C#/.NET repo scaffold exists yet, this phase uses a small deterministic
Python prototype inside this repo:

- `tools/iqcap_tool.py`
- `tools/iqviz.py`

This is explicitly a prototype for the future `esp32-iq-capture` host/analyzer
path, not a second permanent analyzer product.

## IQCAP specification used

Source of truth: A-2026-124 `IQCAP-FORMAT.md`.

Implemented layout:

```text
0       5      Magic "IQCAP"
5       1      version = 1
6       2      header_len (LE)
8       ...    UTF-8 JSON header
...     N      payload bytes (bit-exact CAP16 wire payload)
...     4      CRC32 zlib of (header_bytes || payload)
```

Required metadata carried:

- `sample_rate_hz`
- `sample_count`
- `capture_us`
- `wire_format = cap16_i_negq_int8`
- `q_negated_on_wire = true`
- `payload_length`
- `payload_crc32`
- `payload_sha256`
- `center_frequency_hz`
- capture source metadata

Unknowns are not invented. The host stores wire bytes unchanged.

## CAP16 -> IQCAP

Reference inputs from Phase 2:

- Capture A: `4096 @ 80 MS/s`
- Capture B: `4096 @ 80 MS/s`
- Capture C: `16380 @ 80 MS/s`

Reference summary: `docs/evidence/phase3/reference_captures.json`

Roundtrip gate:

`SHA(CAP16 payload) == SHA(IQCAP payload)`

This is proven by the stored payload SHA-256 values in both Phase-2 JSON and the
IQCAP inspect/analyze outputs.

## Reference captures

| Capture | Samples | Rate | Payload bytes | CAP16 CRC | Payload SHA-256 |
|---------|---------|------|---------------|-----------|-----------------|
| A | 4096 | 80 MS/s | 8192 | `bd2278f0` | `d1bf4eb96481361ce80d89e9713a4acdfc56c7316250d0e60dd88bca5a39d355` |
| B | 4096 | 80 MS/s | 8192 | `a41b79c9` | `4ed19a60c8f212f8b833232cfbe091dd1d81eb9acbffb0de321865f958ea121d` |
| C | 16380 | 80 MS/s | 32760 | `53ebcf48` | `f126138988771f278a3eccab6314322030888858f0874a21ce8077aed3f5cf08` |

## Numerical validation

Generated analysis:

- `docs/evidence/phase3/analysis/analysis_summary.json`
- per-capture `*.analysis.json`

Examples:

- Capture A shows a flat DC-like payload (still valid CAP16/IQCAP)
- Capture B shows non-trivial spread and an FFT peak near `+5.99609375 MHz`
- Capture C uses `fft_size = 8192` (largest power-of-two <= 16380)

Frequency axis is baseband-only:

- `Fs = 80 MHz`
- Nyquist shown as about `-40 MHz .. +40 MHz`

No absolute RF-power or dBm claim is made.

## Visual outputs

Generated PNGs:

- I/Q time-domain: `*.time.png`
- complex IQ scatter: `*.scatter.png`
- relative spectrum: `*.spectrum.png`
- burst waterfall: `docs/evidence/phase3/analysis/burst_waterfall.png`

These are static artifact images, not a GUI.

## FFT

Implementation:

- Hann window
- radix-2 FFT in pure Python
- relative magnitude only
- output in relative dBFS-like normalized scale (`0 dB` at max bin)

Documented non-claims:

- no calibrated dBm
- no absolute RF-frequency certainty beyond carried center metadata
- no modulation classification

## Synthetic validation

Synthetic test:

- tone: `+10 MHz`
- sample rate: `80 MHz`
- sample count: `4096`

Result:

- expected peak: `+10 MHz`
- observed peak: `+10 MHz`

Artifact:

- `docs/evidence/phase3/synthetic/tone_10MHz_80Msps_4096.synthetic.json`

## Test matrix

| ID | Result | Note |
|----|--------|------|
| IQ-VIZ-01 CAP16 -> IQCAP | PASS | three reference captures converted |
| IQ-VIZ-02 identical IQ payload | PASS | SHA-256 preserved |
| IQ-VIZ-03 I/Q statistics | PASS | per-capture JSON written |
| IQ-VIZ-04 complex IQ scatter | PASS | PNGs generated |
| IQ-VIZ-05 synthetic tone -> FFT | PASS | +10 MHz recovered |
| IQ-VIZ-06 real .88 capture -> FFT | PASS | spectra generated |
| IQ-VIZ-07 frequency axis calculation | PASS | baseband axis from sample rate |
| IQ-VIZ-08 burst waterfall | PASS | PNG generated from burst set |

## Open points

- Capture A appears DC-like; valid but not a rich RF example
- No absolute RF calibration
- No BLE demodulation
- No continuous analyzer claim
- No permanent C# host repo yet

## Audit claim impact

Phase 3 adds host-side evidence for:

- IQCAP preserves CAP16 payload bit-exact
- IQCAP can be rendered as time/scatter/spectrum/waterfall
- FFT frequency axis is correctly derived from sample rate
- synthetic tone peak lands at expected frequency

## Next

Phase 4 can now focus on signal-quality questions and richer host UX:

- more representative RF captures
- optional IQCAP repo extraction
- first qualitative RF comparisons
- later PHY/BLE consumers without changing the CAP16/IQCAP base
