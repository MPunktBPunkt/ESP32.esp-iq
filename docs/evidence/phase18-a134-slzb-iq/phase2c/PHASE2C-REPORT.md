# A-2026-134 Phase 2c

```yaml
audit_id: A-2026-134
phase: 2c
title: Real Aqara Zigbee RF vs esp-iq CAP16 (no AF.DataRequest)
date: 2026-12-01
status: PARTIAL (coordinator edges proven; RF burst attribution NOT PROVEN)
product_repo: ESP32.esp-iq
```

## Objective

With **ioBroker zigbee.0 owning SLZB-06 ZNP `:6638`**, attribute a real end-device RF burst in CAP16 using:

1. controllable stimulus: **WXKG11LM** presses (primary)
2. opportunistic: **WSDCGQ11LM** natural reports (secondary)

Hard constraint: **no** zigpy-znp / `AF.DataRequest` / exclusive `:6638` socket.

## Hardware

| Role | Device |
|------|--------|
| Coordinator | SLZB-06 `192.168.178.133:6638`, owned by zigbee.0 |
| Event bus | ioBroker Simple-API `192.168.178.113:8087` |
| RX | ESP32-S3 `.88` SerialLab CAP16 `/dev/ttyACM0` |
| ED switch | WXKG11LM IEEE `00158d000af29d9b` |
| ED sensor | WSDCGQ11LM IEEE `00158d0005447a81` |

Script: `host/analyzer/tests/live_a134_phase2c_aqara.py`  
Evidence: `docs/evidence/phase18-a134-slzb-iq/phase2c/`

## CAP16 config

| Param | Value |
|-------|-------|
| LO | guided live runs: **2400 MHz**; early baseline/S01 also 2405/2410 |
| rate_code | 6 → 16 MS/s |
| N | 2048 |
| Trust | RMS≥170 → saturated/untrusted (A-127) |

## What was captured (FACT)

### Infra / baseline / sensor

- `summaries/infra_timebases.json` — SLZB ownership + timebases
- `summaries/baseline_summary.json` — idle LO sweep; 2405/2410 often sat
- Sensor watch + natural temp edge — sparse reports; post-edge-only CAP16; **no** sensor↔IQ coincidence claimed (`summaries/sensor_*.json`)

### Guided WXKG11LM single-press series

Machine summary: `summaries/wxkg_guided_summary.json`  
IQ/trials: `wxkg11lm/single/`

| Trial | Coord `single` | n_single | LO | Nearest CAP16 vs `action.lc` | Trust nearest | Press trust rms_med |
|-------|----------------|----------|----|------------------------------|---------------|---------------------|
| S01 | no (dry) | 0 | 2400/05/10 | — | — | 27.1 (n=1) |
| S_…193304 | yes | 13 | 2400/05/10 | −0.67 s (pre) | no | — (0 trust) |
| S_…193409 | yes | 3 | 2400 | −2.10 s (press, sat) | no | 38.0 (n=2) |
| S_…193606 | yes | 2 | 2400 | **+0.93 s (press)** | **yes** rms 52.7 | 38.7 (n=3) |
| S_…193730 | yes | 1 | 2400 | −0.84 s (press, sat) | no | 18.2 (n=1) |
| S_…193937 | yes | 6 | 2400 | +1.67 s (press, sat) | no | — (0 trust) |

Live guided: **5/5** coordinator events. Strict `event_in_rf_window` / `event_in_cmd_done_window`: **0/5**.

Best proximity: **S_20261201T193606** — trusted unsaturated CAP16 ~0.93 s after first `action.lc`. Two trials show press/pre trust rms_med ≈ **2.1×**; not reproducible uniquely (193730 ≈1.0×; several press windows fully saturated).

## Attribution verdict

**VERDICT: PARTIAL**  
**Coordinator Aqara press observation: PROVEN** (ioBroker `action=single` while zigbee.0 owns ZNP)  
**Aqara-attributed RF burst in CAP16: NOT PROVEN**  
**802.15.4-like structure / PHY decode: NOT CLAIMED**

## FACT / INFERENCE / HYPOTHESIS / UNKNOWN / REJECTED

| Class | Statement |
|-------|-----------|
| FACT | Live presses produce zigbee.0 edges without opening SLZB `:6638` from this script |
| FACT | CAP16 around presses is frequently RMS≈179.6 saturated even at LO 2400 |
| FACT | No trial placed `action.lc` inside estimated RF/`t_cmd`–`t_done` coincidence windows |
| FACT | Closest trusted CAP16 is +0.93 s (S_…193606) |
| INFERENCE | `action.lc` lags air TX; short RF aperture + multi-second USB cadence makes hard coincidence rare |
| INFERENCE | Mild press-window RMS elevation is ambient-compatible, not unique ED attribution |
| HYPOTHESIS | Event-triggered denser CAP16 (or longer N / continuous ring) starting *before* press cue would raise hit rate |
| UNKNOWN | True RF on-air time vs host/`lc` skew on this desk |
| REJECTED | Claiming SLZB/Aqara-attributed IQ burst from Phase 2c guided set |

## Blocking issues

1. Ambient saturation duty cycle at LO near Zigbee Ch11
2. CAP16 coincidence duty vs short on-air frames
3. Event timestamp is post-decode `lc`, not air start

## Evidence paths

- `phase2c/PHASE2C-REPORT.md` (this file)
- `phase2c/summaries/{infra_timebases,baseline_summary,sensor_*,wxkg_guided_summary}.json`
- `phase2c/baseline/`, `phase2c/wxkg11lm/single/`, `phase2c/wsdcgq11lm/`
- Join snapshot: `phase2/sensor_wsdcgq11lm/join_snapshot.json`
