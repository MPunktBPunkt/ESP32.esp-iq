# A-2026-134 Phase 2c — interim evaluation

```yaml
audit_id: A-2026-134
phase: 2c
title: Real Aqara Zigbee RF vs esp-iq CAP16 (no AF.DataRequest)
date: 2026-12-01
status: INCOMPLETE (infra + sensor cadence characterized; press↔IQ attribution not yet run with real press)
product_repo: ESP32.esp-iq
```

## Objective

With **ioBroker zigbee.0 owning SLZB-06 ZNP `:6638`**, attribute a real end-device RF burst in CAP16 using:

1. controllable stimulus: **WXKG11LM** presses (primary)
2. opportunistic: **WSDCGQ11LM** natural reports (secondary)

Hard constraint: **no** zigpy-znp / `AF.DataRequest` / exclusive `:6638` socket. Observe Zigbee only via ioBroker Simple-API `:8087`; RF only via ESP-IQ `.88` CAP16.

## Hardware / geometry

| Role | Device |
|------|--------|
| Coordinator | SLZB-06 `192.168.178.133:6638`, owned by zigbee.0 |
| Event bus | ioBroker Simple-API `192.168.178.113:8087` |
| RX | ESP32-S3 `.88` SerialLab CAP16 `/dev/ttyACM0` |
| Optional CW | ESP32-S3 `.89` `/dev/ttyACM2` (not used for attribution in this interim) |
| ED switch | WXKG11LM IEEE `00158d000af29d9b` |
| ED sensor | WSDCGQ11LM IEEE `00158d0005447a81` |

Script: `host/analyzer/tests/live_a134_phase2c_aqara.py`  
Evidence root: `docs/evidence/phase18-a134-slzb-iq/phase2c/`

## CAP16 config (Phase 2c defaults)

| Param | Value |
|-------|-------|
| LO sweep | 2400 / 2405 / 2410 MHz (configured) |
| rate_code | 6 → 16 MS/s |
| N | 2048 (~0.13 ms RF aperture; faster USB cadence vs Phase-2 N=16380) |
| Trust | RMS≥170 → saturated/untrusted (A-127) |

Timebases stored raw, **not** force-synced: `host_wall_s`, `iob_lc_ms`, CAP16 `t_cmd`/`t_header`/`t_done`.

## What ran (FACT)

### Infra

`summaries/infra_timebases.json`: zigbee connection alive; SLZB ownership policy recorded; observable WXKG/WSDCGQ states listed.

### Baseline LO characterization

`summaries/baseline_summary.json` — 12 idle CAP16 (4×3 LOs):

| LO cfg | spectrum_trust | total | rms_med |
|--------|----------------|-------|---------|
| 2400 | 2 | 4 | ~102 |
| 2405 | 1 | 4 | ~180 (sat) |
| 2410 | 0 | 4 | ~180 (sat) |

**FACT:** ambient saturation dominates many windows; LO **2405/2410** often unusable at this desk geometry. LO **2400** yields the best trust rate in baseline.

### WXKG11LM S01 single-press dry run

`wxkg11lm/single/S01_trial.json` (+ IQ/plots):

- requested: `single`
- `coordinator_event: false`, `n_edges: 0` — **no press observed** (operator not present / countdown expired)
- 16 CAP16 (pre 4 / press-window 8 / post 4); only **2** spectrum_trust
- contrast trust: press `n_trust=1` rms_med≈27; post `n_trust=1` rms_med≈18; pre `n_trust=0`
- no event↔RF window coincidence possible without coordinator edge

A second guided attempt left partial `S_20261201T145319_*` captures without a completed trial JSON (session aborted).

### WSDCGQ11LM watch (180 s)

`summaries/sensor_watch.json` + `summaries/sensor_cadence_note.json`:

- 60 CAP16, **13** spectrum_trust (by LO trust: 2400:6, 2405:4, 2410:3 of 20 each)
- **0** natural zigbee state edges in 180 s
- `device_query=true` accepted by ioBroker but produced **0** `lc` changes in a follow-up probe window
- last attributeReport age was ~636 s at cadence probe time

**INFERENCE:** sleepy ED reports on change/long interval (minutes), not multi-Hz beaconing; coincidence with short CAP16 apertures remains hard without an event-triggered denser capture.

### Natural temperature edge (post-wait)

`summaries/sensor_edge.json`:

- edge: `temperature` → `26.27` after ~112.6 s wait (`lc` stamped)
- 24 **post-edge** CAP16; **3** spectrum_trust (all LO 2400; rms≈18.7–19.4)
- `event_in_cmd_done_window: false` for all 24
- note recorded in evidence: air TX likely **before** `edge.lc`; coincidence for that frame **NOT claimed**

## Attribution verdict (interim)

**VERDICT: INCOMPLETE**  
**Aqara-attributed RF burst: NOT PROVEN**  
**WXKG guided press with live coordinator edge: NOT COMPLETED**  
**WSDCGQ report↔IQ coincidence: NOT CLAIMED** (post-edge only; no in-window event)

## FACT / INFERENCE / HYPOTHESIS / UNKNOWN / REJECTED

| Class | Statement |
|-------|-----------|
| FACT | zigbee.0 owns SLZB ZNP; Phase 2c did not open `:6638` |
| FACT | CAP16 LO sweep + N=2048 path runs; trust/sat metrics stored |
| FACT | LO 2405/2410 often saturated at this geometry; LO 2400 less so |
| FACT | WSDCGQ natural reports are sparse (~minutes); `device_query` did not force a report in probe |
| FACT | One natural temp `lc` edge observed; only post-edge CAP16 collected |
| FACT | S01 recorded no WXKG coordinator event |
| INFERENCE | Controllable stimulus for Phase 2c remains WXKG press, not sensor polling |
| HYPOTHESIS | Event-triggered CAP16 burst immediately around press/`lc` edge may still catch air TX despite ambient sat |
| UNKNOWN | Whether a real single-press yields unsaturated LO-local energy contrast vs pre/post |
| REJECTED | Claiming sensor-edge attribution from post-edge-only captures |

## Next (when operator present)

1. Guided **WXKG11LM** `single-once` / `single-series` — press on `PRESS NOW`
2. Then double/hold series if single shows any RF contrast
3. Optional: event-triggered denser CAP16 on next WSDCGQ `lc` edge (capture *around* edge, not only after)
4. Finalize verdict + commit follow-up if attribution criteria met

## Evidence paths

- `docs/evidence/phase18-a134-slzb-iq/phase2c/summaries/`
- `docs/evidence/phase18-a134-slzb-iq/phase2c/baseline/`
- `docs/evidence/phase18-a134-slzb-iq/phase2c/wxkg11lm/single/`
- `docs/evidence/phase18-a134-slzb-iq/phase2c/wsdcgq11lm/`
- Join snapshot (Phase 2 addendum): `docs/evidence/phase18-a134-slzb-iq/phase2/sensor_wsdcgq11lm/join_snapshot.json`
