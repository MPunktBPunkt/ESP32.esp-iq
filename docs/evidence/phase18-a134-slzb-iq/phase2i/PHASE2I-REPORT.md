# Phase2i — Controlled SLZB 802.15.4 Stimulus, Rate/BW Check, Sentinel Sensitivity

```yaml
audit_id: A-2026-134
phase: 2i
title: SLZB CH11 controlled TX + digital BW check + LO search (no decoder)
date: 2026-12-02
status: PARTIAL — digital BW selectable FACT; SLZB stack TX confirmed; ESP RF contrast NOT PROVEN
product_repo: ESP32.esp-iq
head_before: 5783f0d
```

## Objective

Follow the prioritised plan (user §4 / §15): use **SLZB-06 as controllable 802.15.4 source on Zigbee CH11**, search where ESP CAP16/SENTINEL sees it, and answer whether **sample-rate / digital bandwidth is actually settable** — without treating Phase2h ±25 MHz as fact and without starting a decoder.

## Hardware / constraints

| Item | Value |
|------|-------|
| RX `.88` | `/dev/ttyACM0` FW 0.3.1 |
| TX `.89` | relative regression only |
| SLZB-06 | `socket://192.168.178.133:6638`, CC2652 |
| ioBroker | `zigbee.0` temporarily **disabled** for exclusive ZNP |
| Fritz WLAN | still ambient (STA was Ch6 / 2437 in Phase2h) |
| C6/H2 / RTL-SDR | not used |

## TEST — Digital bandwidth / rate (Punkt „Bandbreite“)

| Rate code | Sample rate | Nominal digital Nyquist |
|----------:|------------:|------------------------:|
| 0 | 80 MS/s | ±40 MHz |
| 1 | 40 MS/s | ±20 MHz |
| 6 | 16 MS/s | ±8 MHz |

**FACT:** Firmware accepts only these three codes (`IqCaptureTypes` / `dump_once`).  
**FACT:** At LO 2437 (ambient WLAN), rate=0 showed **energy beyond ±8 MHz**; rate=6 showed **0** beyond ±8 MHz → digital observation span **follows the rate code**.  
**FACT:** There is **no separate CAP16 register** for analog channel filter BW — “Bandbreite einstellen” means **choose sample rate (0/1/6)**, not an independent RF frontend BW knob.  
**UNKNOWN:** Exact analog anti-alias / channel-filter response of the S3 PHY path.

Evidence: `summaries/bw_latest.json`.

## TEST — `.89` regression

| Run | 2 ms gate | Notes |
|-----|-----------|-------|
| Immediate after BW stress | FAIL (1/3) | RX rail soak after rate-0 CAP16 |
| Retry | **PASS** (2/3 @ 2 ms) | 50 ms still rail-soak FAIL |

**FACT:** Controlled ≤2 ms `.89` path still works after recovery.  
**INFERENCE:** High-rate / long CAP16 sequences can leave soak-rail state that hurts subsequent SENTINEL until settle.

## TEST — SLZB controlled CH11 stimulus (Priorität 1)

### Confirmed stack TX (FACT)

After disabling `zigbee.0`:

| Field | Value |
|-------|-------|
| channel | **11** |
| PAN | 5706 |
| IEEE | `00:12:4b:00:2f:8e:55:d1` |
| nominal Fc | **2405 MHz** |
| `AF.DataRequest` accepts | **tx_ok=6396, tx_fail=0** |

ZNP Status.SUCCESS ≠ air proof, but accepts are a necessary stack-side confirmation (better than the aborted first attempt with `network={}`).

### LO search @ rate=0 (80 MS/s), N=4096, SENTINEL mult=500

| LO | median E (TX) | cand/out ±2 MHz | OBW90 | SENT latch | notes |
|---:|--------------:|----------------:|------:|:----------:|-------|
| **2405** | **~9953** | ~4.49 | ~12.4 MHz | no | highest energy |
| 2410 | ~9 | ~0.15 | ~33 MHz | no | collapsed |
| 2425 | ~268 | ~0.28 | ~18.8 MHz | **yes** | |
| 2430 | ~257 | ~0.23 | ~18.5 MHz | no | |
| 2445 | ~133 | ~0.26 | ~18.7 MHz | **yes** | |
| 2462 | ~243 | ~0.26 | ~18.5 MHz | **yes** | |
| 2465 | ~484 | ~0.37 | ~17.7 MHz | **yes** | |

### TX vs idle contrast (decisive)

At LO **2405** (best energy, nominal CH11):

| | TX | Idle (after flood stop) | TX/idle |
|--|---:|------------------------:|--------:|
| total energy | ~9953 | ~9418 | **≈1.06** |

**FACT:** With thousands of accepted CH11 DataRequests, ESP total energy at LO 2405 does **not** rise meaningfully above the already-high idle floor.  
**FACT:** OBW90 ≈12 MHz at LO 2405 is **not** Zigbee-typical (~2 MHz) — ambient/broadband/saturation-class energy dominates.  
**FACT:** SENTINEL latches at 2425/2445/2462/2465 occur **without** TX>idle energy contrast (ratios ≪1) → consistent with **ambient WLAN** (Fritz ~2437) false trips, not SLZB attribution.  
**INFERENCE:** This run matches plan **Fall C/D**: stack TX confirmed, but no ESP evidence that distinguishes SLZB 802.15.4 from ambient at the tested LOs.  
**REJECTED:** Claiming Phase2i PASS on SLZB RF detection from sentinel latch alone.  
**REJECTED:** Using this run to prove LO 2430 or a 25/30 MHz offset.

First aborted attempt (`slzb_ambient_without_znp_TX.json`) had **no ZNP TX** and must not be used as SLZB evidence.

## Classification matrix

### FACT
- Rate codes 0/1/6 set digital Nyquist (±40/±20/±8 MHz); empirically distinguishable beyond-8 MHz energy rate0 vs rate6
- No independent analog BW control exposed on CAP16 path
- `.89` ≤2 ms detection recoverable PASS
- SLZB ZNP on CH11 with 6396 DataRequest accepts
- LO 2405 TX/idle energy ratio ≈1.06 under that flood
- SENTINEL can latch on ambient near WLAN LOs without SLZB contrast

### INFERENCE
- Ambient floor at LO 2405 masks weak/short 802.15.4 energy in CAP16 aperture
- CSMA/air occupancy of AF.DataRequest may be far below stack accept count
- Duty-cycle / aperture mismatch remains a co-blocker even with strong stimulus intent

### HYPOTHESIS
- Higher TX power / denser air time / quieter WLAN / synchronized CAP16NW during known-on-air bursts could reveal CH11
- Phase2h ±25 MHz label offset still unproven (unchanged)

### UNKNOWN
- Fraction of DataRequests that actually radiated
- Absolute SLZB conducted power
- Whether a true 802.15.4 lobe is present under the ambient floor

### REJECTED
- “SLZB detected” from ambient sentinel latches
- Fixed 25/30 MHz correction as MEASURED from this phase
- Decoder start

## Verdict

| Gate | Result |
|------|--------|
| Digital BW / rate selectable | **PASS** (sample-rate only) |
| `.89` 2 ms regression | **PASS** (after settle) |
| SLZB stack TX on CH11 | **PASS** (accepts) |
| ESP RF detection of SLZB vs idle | **NOT PROVEN** / **FAIL** for attribution |
| Overall Phase2i | **PARTIAL** |

## Nearfield reposition short (2026-12-02)

User moved SLZB+ESP farther from Fritz; WSDCGQ/WXKG nearby; parallel button presses during TX window.

| Item | Result |
|------|--------|
| ESP WIFICH | Ch6 / 2437 MHz STA |
| ESP RSSI | −37 dBm (was ≈−26 near router) |
| ZNP | CH11, `tx_ok`≈4073 after waiting for `zigbee.0` socket release |
| Idle E @LO2405 | ≈9872 (rate6) / ≈9849 (rate0) |
| TX E @LO2405 | ≈8798 / ≈9721 → **TX/idle ≈0.89 / 0.99** |
| SENTINEL @2405 | `triggered=0` |
| Verdict | **FAIL** — no TX/idle energy contrast; peak stays ≈−540 kHz |

Note: first attempt aborted (wrong ESP); ZNP connect needs ~12 s after disable until `smlight_socket_clients=0`.

## Remaining blocker

Nearfield geometry + confirmed SLZB CH11 TX still yields **no** CAP16 contrast at LO2405. Floor forensics (`PHASE2I-FLOOR-FORENSICS-REPORT.md`) show available LO2405 IQ is **not** Phase‑2e rail; TX vs ambient proxy lacks a discriminating Δ(f) lobe; dominant shared feature ≈−540 kHz; WLAN@+32 MHz is not the dominant PSD mass. **LO sweep deferred** until paired TX/idle IQ is saved and a non-total-energy metric is used.

## Evidence

| Path | Role |
|------|------|
| `summaries/bw_latest.json` | rate/BW |
| `summaries/short89_latest.json` | `.89` retry |
| `summaries/slzb_latest.json` | confirmed-TX LO search |
| `summaries/slzb_ambient_without_znp_TX.json` | aborted non-TX run (negative control) |
| `summaries/nearfield_reposition_short.json` | nearfield TX/idle FAIL |
| `PHASE2I-FLOOR-FORENSICS-REPORT.md` | floor/rail/TX−idle forensics |
| `forensics/summaries/floor_forensics_latest.json` | machine summary |
| `RAW-PIPELINE-AUDIT-REPORT.md` | CAP16 decode/FFT audit + WLAN/BT raw IQ |
| `raw_pipeline_audit/` | synthetic + live raw bins/sidecars |
| `raw_pipeline_audit/PHASE2I-FREQUENCY-ANCHOR-REPORT.md` | offline EXTERNAL_RF anchor / H25 / −540 kHz |
| `../phase2j/PHASE2J-REPORT.md` | CH6-fixed multi-LO BW (analog ≪ Nyquist) |
| `logs/nearfield_reposition_short.log` | transcript |
| `logs/slzb_run2.log` | transcript |
| `host/analyzer/tests/live_a134_phase2i_slzb_stimulus.py` | harness |

## Git

COMMIT: 065808a
