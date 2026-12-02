# Phase2g — On-Device Sentinel / Dump Cadence

```yaml
audit_id: A-2026-134
phase: 2g
title: On-device CAP16 cadence + energy latch (WSDCGQ primary ground truth)
date: 2026-12-02
status: PASS — measurement chain (cadence PARTIAL) / sensor overnight ARMED
product_repo: ESP32.esp-iq
```

## Verdict

| Gate | Result |
|------|--------|
| **PASS — measurement chain** | **YES** (critical ≤2 ms `.89` pulse) |
| Dump cadence without WiFi teardown | **PARTIAL** (dense OK, soak rails at high N) |
| Sensor / Aqara attribution | **ARMED overnight** (WSDCGQ); not closed at report time |

No Zigbee decode. No absolute dBm.

## Scope

Solve host duty-cycle miss by moving Sentinel onto `.88`:

1. Link check (WSDCGQ preferred over WXKG)
2. Dump cadence without per-dump WiFi cycle
3. On-device energy latch + Phase2e rail reject
4. Validate with **1–2 ms** `.89` HOLD (not 2 s CW)
5. Arm WSDCGQ coincidence overnight

## Implementation map

```
SerialLab: IQ CADENCE / IQ SENTINEL / CAP16NW
  ↓
EspSdrCaptureAdapter::cadence
  prepare_rx once-per-attempt
  dump_once + pack + rail-retry (no WiFi teardown between dumps)
  relative energy = mean(I²+Q²)
  baseline = mean(first 8 OK dumps)
  trip if energy ≥ baseline × (mult_x100/100)
  wifi_cycle_restore at end
  ↓
DATA payload only if SENTINEL triggered
```

FACT: still **no true continuous IQ stream** — dense dump loop only.

## Link check

| Device | LQI | Live gate |
|--------|-----|-----------|
| WSDCGQ11LM `00158d0005447a81` | ~189–200 | **YES** (primary) |
| WXKG11LM `00158d000af29d9b` | 10 | NO |

## Cadence experiment

Command: `IQ CADENCE n rate freq count`

| count | ok | rail | elapsed_ms | notes |
|------:|---:|-----:|-----------:|-------|
| 30 | 30 | 0 | ~189 | after rail-retry fix |
| 20 | 15 | 5 | 173 | |
| 50 | 49 | 1 | 300 | ~163 OK dumps/s peak |
| 100 | 0 | 100 | 1676 | soak collapse → PARTIAL |

**FACT:** Without per-dump rail-retry/re-prepare, multi-dump CADENCE collapsed to constant-rail from dump0 (while `CAP16`/`CAP16NW` still worked).  
**FACT:** With re-prepare + ≤3 rail retries **and no WiFi teardown**, dense OK dumps are possible for tens of dumps.  
**UNKNOWN:** exact mechanism of soak rail at N≈100.

## Short `.89` validation (critical)

Geometry: TX `FREQ 2412` ch=1 + 2 MHz CW; RX LO label 2412; on-device `IQ SENTINEL`.

| HOLD ms | detection_rate | capture_success_rate |
|--------:|---------------:|---------------------:|
| **2** | **1.0** (4/4 then 3/3 recheck) | **1.0** |
| 50 | 1.0 | 1.0 |
| 200 | 0.75 | 0.75 |
| 2000 | 0.75 | 0.75 |

Median host latency ~4.4 s includes on-device baseline dumps before trip (not RF air latency).

**FACT:** ≤2 ms controlled RF pulse **can** trip on-device Sentinel and latch trusted CAP16 — the Phase2f 2 s HOLD limitation is addressed for the measurement chain.

## Sensor overnight

Primary stimulus: WSDCGQ reports (minute-scale) while Sentinel armed (`mult_x100=800`, LO label 2405).  
Process started under `/tmp/phase2g_sensor_overnight.log` for 8 h. Attribution Δt vs coordinator `msg_from_zigbee` to be evaluated when the run finishes (user returns).

Initial overly sensitive `mult=300` produced ambient false trips; baseline=8-dump mean + `mult=800` idle SENTINEL showed `triggered=0` on 40 dumps.

## Root-Cause Classification

### FACT
- WSDCGQ LQI≈200; WXKG LQI=10
- Dense dumps without WiFi cycle are possible after rail-retry/re-prepare
- 2 ms `.89` HOLD → Sentinel trigger rate 1.0 with CRC-valid CAP16
- Rail dumps never become energy events

### INFERENCE
- On-device path is the right layer for Zigbee-length pulses
- Host-only Sentinel remains inadequate for ms bursts

### HYPOTHESIS
- Soak rails at high N share Phase2e dump-state class; periodic WiFi restore or longer settle may be needed for multi-hour arms

### UNKNOWN
- Absolute RF Hz/dBm; SRAM_OWNER fine bits; overnight WSDCGQ Δt distribution (pending)

### REJECTED
- Continuous DMA stream invention
- Further host-only polling as primary ms-burst detector
- Decoder before attributierten Bursts

## Fix / code

- `EspSdrCaptureAdapter::{capture restoreWifi, cadence}`
- `IqCaptureController::cadence`
- SerialLab: `CAP16NW`, `IQ CADENCE`, `IQ SENTINEL`
- Host: `host/analyzer/tests/live_a134_phase2g_ondevice.py`

## Evidence

| Path | Role |
|------|------|
| `summaries/cadence_latest.json` | Dump cadence |
| `summaries/short89_latest.json` | ≤2 ms validation |
| `summaries/link_check_latest.json` | Device LQI |
| `summaries/phase2g_latest.json` | Rollup |
| `raw/short89_*` | Latched CAP16 |
| `scripts/live_a134_phase2g_ondevice.py` | Frozen script |

## Impact on A-134

| Claim | Status |
|-------|--------|
| CAP16 trust (2e) | retained |
| Host Sentinel (2f) | superseded for ms pulses |
| On-device ms detection | **PASS** under controlled `.89` |
| WSDCGQ RF attribution | overnight armed |
| Decoder | not started |

## Next Step

In the morning: evaluate `/tmp/phase2g_sensor_overnight.log` + `phase2g/summaries/sensor_*.json` for coordinator↔RF Δt. If candidates ≥2 with small Δt → PARTIAL/PASS sensor attribution; else tighten thr / LO / settle and retry. Only then consider decoder.

## Git

COMMIT: _(filled after commit)_
