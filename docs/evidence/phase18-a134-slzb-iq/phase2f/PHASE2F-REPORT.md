# Phase2f — Continuous IQ Sentinel → CAP16 Triggered RF Capture

```yaml
audit_id: A-2026-134
phase: 2f
title: CAP16 burst-loop Sentinel → RF ENERGY EVENT → trusted CAP16
date: 2026-12-01
status: PASS — measurement chain / Aqara NOT_REACHED
product_repo: ESP32.esp-iq
```

## Verdict

| Gate | Result |
|------|--------|
| **PASS — measurement chain** | **YES** |
| **PASS — Aqara RF attribution** | **NOT_REACHED** |

Controlled `.89` CW → Sentinel band-energy detect → trusted CAP16: **8/8** detections, **0** false triggers, CRC-valid trusted snapshots. Aqara press campaign not run: WXKG LQI=10 (not live) on CH11.

No Zigbee decode. No absolute dBm.

## Scope

Build continuous observation + energy trigger + CAP16 association for attribution **readiness**.

Out of scope: decoder, preamble correlator, CH25 redo, Phase2e reopen.

## Current CAP16 Path (reuse map)

```
FACT (Phase15/16/2e): no true continuous IQ dump to host.

Host Sentinel loop
  ↓
SerialLab CAP16 burst-loop (.88 ACM0)
  ↓
Phase2e constant-rail → INVALID_CAPTURE (never triggers)
  ↓
iqviz.spectrum band energy [f0,f1] vs idle baseline
  ↓
RF ENERGY EVENT (detecting CAP16 = high-rate snapshot)
  ↓
forensic SHA/CRC/RMS/trust association
```

Reused: `IqSerialLab`/`CAP16`, Phase2e rail reject, Phase16 band-energy pattern, `.89` `NcoIqTx` HOLD+CW (`FREQ 2412` / ch=1, RX LO label 2404, BB 2 MHz).

**Not invented:** continuous DMA stream, on-chip pretrigger ring, absolute RF Hz/dBm.

## Raw Capture Fingerprints / Sentinel baseline

Script: `host/analyzer/tests/live_a134_phase2f_sentinel.py`  
Evidence: `phase2f/raw/`, `summaries/baseline_latest.json`

| Metric | Value |
|--------|-------|
| N / rate / LO label | 2048 / 6 (16 MS/s) / 2404 |
| Band | BB 1–3 MHz |
| Frames | 10 |
| Trusted | **10/10** |
| INVALID_CAPTURE | **0** |
| Unique SHA | 10 |
| Inter-frame gap median | ~10 ms (STA already up; WiFi cycle not multi-second here) |
| RMS median (relative) | ~96.8 (ambient; not dBm) |

## Replay / invalid protection

Constant packed-IQ rail (`I=−127/Q=+127` / sticky SHA `19d396bc…`) classified **INVALID_CAPTURE** and cannot become `RF_ENERGY_EVENT` (Phase2e gate retained).

## Controlled `.89` validation

Summary: `summaries/synthetic_latest.json`

Geometry FACT: TX `.89` `FREQ 2412` ch=1 + 2 MHz CW HOLD → RX `.88` LO label 2404 rate 6.

| Metric | Value |
|--------|-------|
| Transmitted events | 8 |
| Sentinel detections | **8** |
| Trusted CAP16 events | **8** |
| detection_rate | **1.0** |
| capture_success_rate | **1.0** |
| false_trigger_rate | **0.0** (4 idle frames) |
| missed_trigger_count | 0 |
| median_latency_s | ~1.32 (stim HOLD start → DATA header) |
| p95_latency_s | ~1.78 |

Example event: `peak_bb≈2.008 MHz`, `band_frac≈0.97`, `rms≈11.3`, `crc_match=true`, `spectrum_trust=true`, class=`RF_ENERGY_EVENT`.

`trigger_to_capture_delta_s = 0` because the detecting CAP16 **is** the high-rate snapshot (hardware has no separate continuous stream + deferred CAP).

## Aqara

`summaries/aqara_latest.json` / `aqara_live_check.json`

| Check | Result |
|-------|--------|
| Coordinator channel | **11** |
| WXKG available | true |
| WXKG LQI | **10** (gate ≥40 failed) |
| Press campaign | **not started** |
| Attribution | **NOT_REACHED** |

Do not reuse Phase2c `+0.93 s` as RF latency.

## Root-Cause Classification

### FACT

- Sentinel implemented as CAP16 burst-loop (no true continuous dump).
- Idle baseline: 10/10 trusted, 0 invalid rails.
- `.89` CW reliably produces Sentinel `RF_ENERGY_EVENT` + trusted CAP16 when TX `FREQ 2412` is set (8/8).
- False-trigger rate 0 on idle probe.
- Host↔device CAP16 CRC matches on events.
- WXKG LQI=10 on CH11 at attempt time.

### INFERENCE

- Measurement chain is ready for short-band energy attribution experiments.
- HOLD/CAP coincidence remains intermittent without delay retries / correct TX FREQ (Phase16 pattern).

### HYPOTHESIS

- Short Zigbee frames may still miss CAP16 apertures even with a working Sentinel; needs live ED + denser arming.

### UNKNOWN

- Absolute RF Hz/dBm; SRAM_OWNER/DUMP_CTRL fine bits; long-soak Sentinel stability; Aqara RF↔coord timing under live LQI.

### REJECTED

- Building a parallel continuous-stream architecture (unsupported on this path).
- Treating constant-rail as RF energy.
- Merging measurement-chain PASS with Aqara attribution PASS.
- Absolute sensitivity claims.

## Fix

No firmware change in Phase2f. Host Sentinel + gates only. Phase2e CAP16 trust retained.

## Regression Test

```bash
.venv-lab/bin/python host/analyzer/tests/live_a134_phase2f_sentinel.py baseline
.venv-lab/bin/python -u host/analyzer/tests/live_a134_phase2f_sentinel.py synthetic \
  --trials 8 --sentinel-tries 8 --amp 280 --lo 2404
```

Gates observed: detection_rate=1.0, capture_success_rate=1.0, false_trigger_rate=0.0, invalid=0.

## Evidence

| Path | Role |
|------|------|
| `summaries/baseline_latest.json` | Idle Sentinel |
| `summaries/synthetic_latest.json` | `.89` validation |
| `summaries/aqara_latest.json` | Skip / NOT_REACHED |
| `summaries/implementation_map.json` | Architecture facts |
| `raw/*` | Fingerprinted payloads |
| `scripts/live_a134_phase2f_sentinel.py` | Frozen script |
| `host/analyzer/tests/live_a134_phase2f_sentinel.py` | SoT |

## Impact on A-134

| Claim | Status |
|-------|--------|
| CAP16 trust (Phase2e) | unchanged PASS |
| Sentinel → CAP16 measurement chain | **PASS** |
| Aqara RF attribution | **NOT_REACHED** (LQI) |
| 802.15.4 decode | not attempted |

## Next Step

Restore live WXKG (LQI) on CH11, then arm Sentinel for press trials with this chain’s own timestamps. Do not start decoder yet.

## Git

COMMIT: _(filled after commit)_
