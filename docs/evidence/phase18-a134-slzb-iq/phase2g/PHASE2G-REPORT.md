# Phase2g — On-Device Sentinel / Dump Cadence

```yaml
audit_id: A-2026-134
phase: 2g
title: On-device CAP16 cadence + energy latch (WSDCGQ primary ground truth)
date: 2026-12-02
status: PASS — measurement chain / sensor attribution FAIL interim (0 coincidences) / 4h rearm ARMED
product_repo: ESP32.esp-iq
```

## Verdict

| Gate | Result |
|------|--------|
| **PASS — measurement chain** | **YES** (critical ≤2 ms `.89` pulse) |
| Dump cadence without WiFi teardown | **PARTIAL** (dense OK, soak rails at high N) |
| Sensor / Aqara attribution | **FAIL interim** — 0× `|Δt|<2 s` despite live WSDCGQ; **4 h rearm ARMED** |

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

## Sensor attribution (interim 2026-12-02 ~11:23 local)

Primary stimulus: WSDCGQ `msg_from_zigbee` edges while on-device Sentinel armed (`mult_x100=800`, LO label **2405** / Zigbee Ch11).  
Pass rule (unchanged): ≥2 RF ENERGY events with `|host_s − nearest_coord_host_s| < 2 s`.

| Run | Window (local) | COORD | RF | `|Δt|<2 s` | Verdict |
|-----|----------------|------:|---:|----------:|---------|
| Overnight partial | 06:55→09:21 (stopped early) | 12 | 7 | **0** | FAIL path |
| Guided 45 min | 09:21→10:07 | 2 | 1 (`delta=None`) | **0** | **FAIL** (`sensor_20261202T090744…json`) |
| Rearm 4 h | 11:22→~15:22 | (live) | (live) | — | **ARMED** `/tmp/phase2g_sensor_rearm.log` |
| **Closed combined** | | **14** | **8** | **0** | **FAIL interim** |

**FACT:** WSDCGQ stayed live (LQI 255; last msg at push ~11:19, 25.6 °C). Coordinator edges and ambient/unrelated RF trips both exist; they do **not** coincide within 2 s.  
**FACT:** WXKG presses ~07:10 were **not** ground-truthed — arm polls only WSDCGQ; iob last WXKG `action` remains 2026-12-01 20:40, LQI=10.  
**FACT:** Initial `mult=300` false-tripped; `mult=800` + 8-dump baseline is the armed threshold.

RF Δt samples (overnight, seconds): `None, None, ~98, ~390, ~1001, ~850, ~940` — all outside attribution window.

Parallel-eval pack: `summaries/sensor_interim_latest.json` + `logs/sensor_*.log` + `events/sensor_evt_*.bin`.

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
- Absolute RF Hz/dBm; SRAM_OWNER fine bits; why on-device latch misses WSDCGQ air time (channel/SNR/duty/threshold class still open)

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
| `summaries/sensor_interim_latest.json` | Attribution interim counts |
| `summaries/sensor_20261202T090744.033726Z.json` | Guided FAIL summary |
| `logs/sensor_overnight_partial.log` | Overnight arm transcript |
| `logs/sensor_guided_45min.log` | Guided arm transcript |
| `events/sensor_evt_*.bin` | Latched CAP16 on RF trip |
| `raw/short89_*` | Latched CAP16 (`.89`) |
| `host/analyzer/tests/live_a134_phase2g_ondevice.py` | Host script |

## Impact on A-134

| Claim | Status |
|-------|--------|
| CAP16 trust (2e) | retained |
| Host Sentinel (2f) | superseded for ms pulses |
| On-device ms detection | **PASS** under controlled `.89` |
| WSDCGQ RF attribution | **FAIL interim** (0 coincidences); 4 h rearm armed |
| Decoder | not started |

## Next Step

Finish/evaluate 4 h rearm (`/tmp/phase2g_sensor_rearm.log`). If still 0× `|Δt|<2 s`: diagnose miss class (LO/true Hz vs Ch11, threshold, inter-command gap, WiFi restore gap) before any decoder. Do not invent Zigbee decode from unattributed energy trips.

## Git

COMMIT: (set after this interim push)
