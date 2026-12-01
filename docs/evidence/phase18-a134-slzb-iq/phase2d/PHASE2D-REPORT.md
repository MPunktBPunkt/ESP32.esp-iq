# A-2026-134 Phase 2d — CH25 RF Attribution & Timing Validation

```yaml
audit_id: A-2026-134
phase: 2d
title: CH11 vs CH25 baseline + armed WXKG CAP16 (no decoder)
date: 2026-12-01
status: FAIL
product_repo: ESP32.esp-iq
```

## Objective

Test whether Phase 2c CAP16 saturation / non-attribution is dominated by the CH11 / LO≈2405 MHz RF neighborhood by comparing idle baselines at nominal Zigbee CH11 (2405) vs CH25 (2475), then attempting an **armed** WXKG11LM single-press capture on CH25.

## Previous state

- Phase 2 AF.DataRequest A/B/A: **FAIL**
- Phase 2b/2c real WXKG: **PARTIAL** (5/5 coordinator events; 0/5 RF attribution; best trusted Cap +0.93 s)
- Commit before this phase: `dfe78d3`
- Report: `phase2c/PHASE2C-REPORT.md`

## CH11 baseline

Script: `host/analyzer/tests/live_a134_phase2d_ch25.py ch11-baseline`  
Evidence: `phase2d/ch11-baseline/` · `summaries/ch11-baseline_summary.json`

| Metric | Value |
|--------|-------|
| LO configured | 2405 MHz (label) |
| N / rate | 2048 / 6 (16 MS/s) |
| reps | 8 |
| sat_frac | **0.75** (6/8) |
| n_trust | 1 |
| rms median (all) | ~179.6 (sat-dominated) |
| rms trust | ~44.9 (n=1) |

Coordinator before change: `native.channel=11`, panID `5706`, extPanID `46ced2f6532b931e`, WXKG available LQI 214 (`summaries/channel_verify.json`).

## Channel change

Via ioBroker admin socket `:8082` `getObject`/`setObject` on `system.adapter.zigbee.0` (bounce enabled false→true). **No** direct ZNP/`AF.DataRequest`.

FACT (`summaries/channel_change.json`):

| Field | Before | After |
|-------|--------|-------|
| channel | 11 | **25** |
| panID | 5706 | 5706 |
| extPanID | 46ced2f6532b931e | 46ced2f6532b931e |
| connection | true | true (~60 s) |

## CH25 verification

- Adapter native.channel **25** confirmed by admin getObject after bounce.
- WXKG still listed `available=true` but **LQI dropped to 10**; `action`/`msg_from_zigbee` ages ~24 min — not a live RF link on CH25.
- `device_query` did not refresh LQI.
- PairingMode set attempted; countdown remained 0 for most of session (join open not confirmed as effective).

After Phase 2d RF work, channel restored to **11** for home-network continuity (`summaries/channel_restore_ch11.json`).

## CH25 baseline

Evidence: `phase2d/ch25-baseline/` · `summaries/ch25-baseline_summary.json`

| Metric | CH11 | CH25 |
|--------|------|------|
| LO configured | 2405 | 2475 |
| sat_frac | 0.75 | **0.75** |
| n_trust | 1 | 1 |
| rms median all | ~179.6 | ~179.6 |
| band_med trust | ~11.8 | ~17.4 |

`summaries/baseline_compare.json` → **CH25_RF_environment: NOT IMPROVED**

## RX configuration

| Param | Value |
|-------|-------|
| Port | `/dev/ttyACM0` SerialLab CAP16 |
| rate_code | 6 → 16 MS/s |
| N baseline/press | 2048 (~0.13 ms RF aperture) |
| LO labels | 2405 / 2475 (also probe 2465–2480) |
| Trust | RMS≥170 untrusted; flat-DC flagged |

**UNKNOWN:** absolute RF Hz/dBm; LO label ≠ proven RF carrier.

## Saturation investigation

`summaries/saturation_probe.json`:

- Dwell at 2475: first frame often unsaturated, then **flat_dc_artifact** RMS≈179.6 sticks (5/6 sat).
- 1 s pause between caps: still sat-dominated.
- Reopen SerialLab: briefly improves trust (2/3) then sat returns.
- LO sweep 2465–2480: mixed; not a quiet island.
- N=16380 @ 2475: still sat-dominated.

**INFERENCE:** dominant failure mode looks like CAP16/RX **flat-DC saturation artifact**, not CH11-specific ambient alone. Moving to CH25 did not clear it.

## WXKG11LM state (during CH25)

| Item | Value |
|------|-------|
| IEEE | `00158d000af29d9b` |
| available | true (stale listing) |
| LQI | 10 |
| live press on CH25 | **not observed** |

WSDCGQ11LM not used (per Phase 2d rules).

## Single press test (armed)

Mode `single-armed`: continuous CAP16 during ARM → countdown → press window → post @ LO 2475.  
Trial: `ch25-single-press/P2D_20261201T200637.884033Z_trial.json`

| Item | Result |
|------|--------|
| Capture active before cue | yes (arm + countdown CAP16) |
| Coordinator `single` | **false** (0 edges) |
| n_caps | 21 |
| sat during press | 12/14 press tags |
| band press/idle ratio | ~0.05 (not elevated) |

## Timing analysis

No coordinator event → no Δt(coordinator→capture) for this trial.

Phase 2c ~+0.93 s class remains explained as **host CAP16 cadence / post-`lc` correlation**, not RF air latency (`timing/` notes in trial JSON). Arming before press removes “start capture after event” as the sole cause, but without a live CH25 ED event it cannot be re-measured here.

## CAP16 aperture

- Primary: N=2048 @ 16 MS/s ≈ **0.128 ms** RF aperture; USB transfer still ~0.4 s/command.
- Probe N=16380 ≈ 1.02 ms: still saturates; no architecture change made.

## Power / Spectrum / Waterfall

Generated via reused Phase 2c `plot_bundle` for trusted/early frames under `ch11-baseline/`, `ch25-baseline/`, `ch25-single-press/` (power, full FFT, burst FFT, STFT, IQ).

No press-correlated burst identified.

## Band-energy analysis

Trusted press band median ≪ post idleish median in the armed trial (ratio ≪ 1). No press/idle elevation.

## 5× repeatability

**Not run.** Gate failed: CH25 baseline not improved; WXKG not live on CH25; no single-press coordinator event.

## Attribution verdict

**VERDICT: FAIL**

```
CH25 RF environment: NOT IMPROVED
WXKG11LM RF burst: NOT PROVEN
Temporal attribution: NOT PROVEN
802.15.4-like structure: NOT OBSERVED
PHY decode: NOT ATTEMPTED
RTL: NOT USED
```

## FACT / INFERENCE / HYPOTHESIS / UNKNOWN / REJECTED

| Class | Content |
|-------|---------|
| FACT | zigbee.0 native.channel changed 11→25 (PAN/extPAN unchanged) and later restored to 11 |
| FACT | CH11 and CH25 idle CAP16 both sat_frac=0.75 under same N/rate |
| FACT | Saturation frames show flat-DC / RMS≈179.6 pattern |
| FACT | Armed CAP16 ran before press cue; no CH25 coordinator edge |
| INFERENCE | CH25 does not fix the CAP16 saturation duty cycle in this lab |
| INFERENCE | WXKG did not follow the channel change as a live RF peer (LQI 10 / no actions) |
| HYPOTHESIS | Flat-DC sat is RX/CAP16 path state, not solely 2405 MHz ambient Wi‑Fi |
| UNKNOWN | Absolute RF calibration; true on-air time of Aqara frames; whether a rejoined CH25 WXKG would attribute under lower sat |
| REJECTED | “LO=2475 ⇒ RF=2475”; “channel change alone proves quieter Zigbee”; “2× contrast = burst”; coordinator event ⇒ IQ event; PASS from baseline-only improvement |

## Evidence paths

- `docs/evidence/phase18-a134-slzb-iq/phase2d/PHASE2D-REPORT.md`
- `phase2d/summaries/{channel_verify,channel_change,channel_restore_ch11,ch11-baseline_summary,ch25-baseline_summary,baseline_compare,saturation_probe}.json`
- `phase2d/ch11-baseline/`, `phase2d/ch25-baseline/`, `phase2d/ch25-single-press/`, `phase2d/timing/`
- Script: `host/analyzer/tests/live_a134_phase2d_ch25.py` (reuses `live_a134_phase2c_aqara.py`)

## Commit

```
VERDICT: FAIL
CH25 RF environment: NOT IMPROVED
WXKG11LM RF burst: NOT PROVEN
Temporal attribution: NOT PROVEN
802.15.4-like structure: NOT OBSERVED
PHY decode: NOT ATTEMPTED
RTL: NOT USED
COMMIT: 2ed2c17
PUSH: YES
```
