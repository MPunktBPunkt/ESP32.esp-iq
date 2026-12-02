# Phase2h — Independent WLAN Frequency Anchor & Near-Field WSDCGQ Attribution

```yaml
audit_id: A-2026-134
phase: 2h
title: WLAN LO→RF anchor (Fritz STA) + derived Zigbee CH11 LO search
date: 2026-12-02
status: PARTIAL — frequency anchor PASS (1 WLAN point); mapping INFERENCE; WSDCGQ NOT PROVEN
product_repo: ESP32.esp-iq
head_before: 50176a8
```

## 1. Objective

Empirically relate ESP32-S3 `.88` **LO labels** to a **known external RF** (Fritzbox WLAN), then derive a Zigbee CH11 (2405 MHz) observation region. Do **not** assume a 30 MHz offset. No decoder. RTL-SDR/C6/H2 not required.

## 2. Hardware / software inventory

| Item | Value |
|------|-------|
| RX `.88` | `/dev/ttyACM0`, FW **0.3.1** (+ `IQ WIFICH`) |
| TX `.89` | `/dev/ttyACM2` (relative control / TEST0 only) |
| WLAN AP | FRITZ!Box 7490MA |
| Known RF source | STA association channel via `IQ WIFICH` |
| WSDCGQ | `0x00158d0005447a81`, ioBroker zigbee.0 |
| Coordinator | SLZB-06 `192.168.178.133:6638`, Zigbee Ch11 historically |
| C6/H2 | **NOT AVAILABLE / NOT USED** |
| RTL-SDR | **OPTIONAL / UNAVAILABLE** (prior `usb_open -4`) |
| Fritz TR-064 SetChannel | **blocked** (401 without `FRITZ_PASSWORD`) → multi-channel PARTIAL |

## 3. Phase2g baseline (TEST0)

| Gate | Result |
|------|--------|
| Pre-flash `.89` ≤2 ms HOLD (unchanged Phase2g script) | **PASS** (3/3 @ 2 ms, 3/3 @ 50 ms) — `logs/test0_short89_preflash.log` |
| Post-flash TEST0 in Phase2h harness | **PASS** — `summaries/test0_latest.json` |
| Measurement chain regression | **retained** |

`.89→.88` loopback remains **relative/internal consistency only** — **REJECTED** as absolute RF calibration.

### Duty cycle (FACT from CADENCE host wall time)

At rate=1 (40 MS/s), N=4096, count=30: `effective_observation_duty ≈ 0.01`  
(`obs = ok·N/fs` / host elapsed). Dense dumps still leave **low RF observation fraction** vs wall clock — separate blocker class from frequency.

## 4–7. WLAN setup, sweep, mapping

### Known WLAN point (FACT)

```
WIFICH ok=1 chan=6 mhz=2437
```

ESP `.88` associated to Fritz on **2.4 GHz channel 6 → 2437 MHz** (STA primary channel). This is the independent RF anchor for Phase2h (not `.89`).

### LO sweep (TEST1) — rate=1 (40 MS/s), N=4096, LO 2410…2464 step 2

Metric preference: **candidate-band energy ratio** `|f|<12 MHz` vs outside (OFDM-wide), not single-bin peak.

| Result | Value |
|--------|-------|
| Trusted CAP16 rows | 27 |
| Rail contamination excluded | yes (constant-rail rejected) |
| Best LO by candidate/outside **ratio** | **2462 MHz** (ratio≈389, E≈3496) |
| Δ(best_LO − known_RF) | **+25 MHz** |
| Best LO by **total energy** | **2410 MHz** (E≈9689, rms≈98) |
| Δ(energy_best − known_RF) | **−27 MHz** |

**FACT:** Trusted LO-dependent WLAN response exists; strongest *ratio* peak at label 2462 for known RF 2437.  
**FACT:** Total-energy maximum is **not** at the same LO (2410) — metrics disagree.  
**INFERENCE (single point, ratio metric):** RF ≈ label − 25 MHz, i.e. label ≈ RF + 25 MHz.  
**UNKNOWN:** which metric tracks true LO↔RF alignment; image/alias/saturation contributions; absolute Hz.  
**REJECTED:** “LO label equals absolute RF because `.89` loopback works.”

### Multi-channel mapping (TEST1B)

| | |
|--|--|
| Fritz SetChannel CH1/6/11 | **not performed** (no `FRITZ_PASSWORD`) |
| Independent WLAN points | **1** |
| Mapping verdict | **PARTIAL** |
| Model | constant-offset hypothesis `b≈−25 MHz` (RF≈label+b) — **INFERENCE only** |
| ~30 MHz offset claim | remains **HYPOTHESIS** (median RF−bestLO ≈ −25 MHz on ratio metric; **not** multi-point MEASURED) |

## 8. Derived Zigbee CH11 observation region (TEST2)

| | |
|--|--|
| Zigbee CH11 RF (nominal) | 2405 MHz |
| Phase2g LO used | **2405** (label = nominal RF) |
| Empirically corrected LO (ratio/offset INFERENCE) | **2430 MHz** (= 2405 + 25) |
| Uncertainty | **±10 MHz** (single-point placeholder) |

**INFERENCE:** If the ratio-based +25 MHz label offset holds, Phase2g overnight/guided arms at LO **2405** were looking **~25 MHz beside** the Zigbee CH11 RF region — a plausible “blind LO” contributor.  
**NOT FACT:** absolute proof of 25 MHz LO error (energy metric and single WLAN channel disagree / underdetermine).

Wideband probes (rate 0/1/6 around 2405/2430) produced trusted captures — diagnostic only.

## 9–10. Near-field WSDCGQ + threshold (TEST3)

Armed at derived LO **2430**, mults 500→650→800, ~6 min/slot (`--sensor-hours 0.30`).  
At report freeze: TEST3 **still running / interim** — many RF ENERGY latches with `delta=None` (no coord coincidence in window); coordinator edges sparse.  
**WSDCGQ RF attribution: NOT PROVEN** (no repeatable trusted CAP16 ↔ WSDCGQ stimulus chain closed under corrected LO in the frozen interim).

Lower mult alone ≠ Zigbee reception (ambient/WLAN near 2437 can trip energy at LO 2430).

## 11. Timing / duty

See TEST0 duty rows in `summaries/test0_latest.json`. Observation duty ≪ 1 even with on-device cadence — **blocker class 3** remains open alongside frequency.

## 12. `.89` regression

| | |
|--|--|
| Pre-flash Phase2g short89 | **PASS** |
| Post-flash Phase2h TEST0 | **PASS** |

## 13. Classification matrix

### FACT
- Fritz STA channel via `IQ WIFICH` = **6 / 2437 MHz**
- Trusted CAP16 WLAN response varies with LO label
- Ratio-max LO label = **2462** for that known RF (Δ +25 MHz)
- Energy-max LO label = **2410** (Δ −27 MHz) — different optimum
- Phase2g `.89` ≤2 ms path still PASS after FW 0.3.1
- Effective CAP16 observation duty can be ~1 % class at 40 MS/s / N=4096 under host cadence timing

### INFERENCE
- Single-point offset model: observe RF F with LO label ≈ F+25 MHz (ratio metric)
- Phase2g LO=2405 for Zigbee 2405 may have been systematically off by ~25 MHz **if** that model holds

### HYPOTHESIS
- Systematic ~30 MHz LO offset (not multi-point confirmed; ratio Δ=+25 MHz is nearby but not identical)
- Energy peak at 2410 is WLAN/image/saturation artifact rather than true alignment

### UNKNOWN
- Absolute RF calibration; multi-channel linearity (a,b); true Zigbee air frequency vs label under load
- Whether frequency alone explains attribution FAIL vs duty / SNR / timing

### REJECTED
- LO label = absolute RF from `.89` loopback alone
- Claiming MEASURED 30 MHz offset from this single WLAN point
- Zigbee decode / O-QPSK (not started)

## 14. Verdict

| Gate | Result |
|------|--------|
| Frequency anchor (repeatable WLAN vs LO) | **PASS** (1 known RF point) |
| Multi-point mapping | **PARTIAL** |
| Near-field WSDCGQ attribution | **NOT PROVEN** / FAIL path interim |
| Overall Phase2h | **PARTIAL** |

## 15. Exact remaining blocker

Cannot yet separate **(1) wrong LO** vs **(3) duty** vs **(2) SNR** vs **(4) coarse coordinator time** as *the* WSDCGQ blocker. Frequency is now a **supported INFERENCE** (~+25 MHz label vs RF on ratio metric), not a closed FACT. Multi-channel Fritz lock + repeat attribution at LO∈{2405,2430,2462} still required.

## 16. Recommended next experiment

1. Set Fritz 2.4 GHz to fixed CH1/6/11 (`FRITZ_PASSWORD`) and repeat LO sweeps → confirm/reject constant +25 MHz.  
2. Short WSDCGQ near-field A/B at LO **2405 vs 2430 vs 2462** with identical mult/duty.  
3. Only after ≥1 trusted temporally plausible WSDCGQ latch: consider decoder.

## Evidence paths

| Path | Role |
|------|------|
| `summaries/wifich_latest.json` | STA channel anchor |
| `summaries/wlan_sweep_latest.json` | LO sweep rows |
| `summaries/wlan_map_latest.json` | mapping + hyp30 |
| `summaries/zigbee_target_latest.json` | derived LO 2430 |
| `summaries/test0_latest.json` | `.89` + duty |
| `logs/phase2h_run.log` | full run transcript |
| `host/analyzer/tests/live_a134_phase2h_wlan_anchor.py` | harness |
| FW | `IqSerialLab` `IQ WIFICH`, version 0.3.1 |

## Git

COMMIT: (set on push)
