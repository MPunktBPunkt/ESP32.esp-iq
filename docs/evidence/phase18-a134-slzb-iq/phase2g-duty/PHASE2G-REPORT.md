# Phase 2G — Dimensioned SLZB Duty Test (N=16380)

```yaml
audit_id: A-2026-134
phase: 2G
title: SLZB CH11 duty test @ LO2403/2407, N=16380 (~1.02 ms), format-gated RAWs
date: 2026-12-03
status: COMPLETE
product_repo: ESP32.esp-iq
head_before: edd3cd1
format_contract: docs/CAP16-RAW-FORMAT.md
geometry: PHYSICALLY_NEARFIELD (.88/.89 adjacent to SLZB-06; operator-confirmed)
```

## Configuration

| Item | Value | Class |
|------|-------|-------|
| RX | `.88` `/dev/ttyACM0` FW 0.3.1 | FACT |
| Rate | 6 → 16 MS/s | FACT |
| N | **16380** (PHY max) | FACT |
| Aperture | **≈1.02375 ms** | FACT |
| SLZB | CH11 / nominal RF 2405 MHz, pan 5706 | FACT |
| Payload | 100 B | FACT |
| Request spacing | 10 ms sleep between AF.DataRequest | FACT |
| TX power request | `SYS.SetTxPower(TXPower=5)` (API documents dBm; absolute RF dBm **UNKNOWN**) | FACT request / UNKNOWN absolute |
| TX power rsp | `StatusOrPower=0` (ZNP union: status SUCCESS **or** applied 0 dBm — ambiguous) | UNKNOWN which meaning |
| Stimulus dest | `DstAddr=0xFFFF` NWK **broadcast** (no MAC-ACK expected) | FACT — see `PHASE2G-STIMULUS-AUDIT-REPORT.md` |
| Stimulus assurance | **INCOMPLETE** (`tx_ok` = SREQ accept only; not MAC-ACK / not RF proof) | FACT after stimulus audit |
| Geometry | nearfield, operator-confirmed | FACT |
| Order | IDLE (no flood) then concurrent flood + TX dumps | FACT |

### Flood stats

| LO | tx_ok | tx_fail | window_s | accepts/s | est. duty (INFERENCE) |
|---:|------:|--------:|---------:|----------:|----------------------|
| 2403 | 34107 | 0 | 1240.6 | 27.49 | ~3.3–8.8 % |
| 2407 | 34618 | 0 | ~1262 | 27.43 | ~3.3–8.8 % |

Estimated duty uses prior airtime hypothesis 1.2–3.2 ms/frame × accepts/s. **`tx_ok` ≠ proven on-air frame count** (REJECTED as equivalence).

## RAW

| Item | Value |
|------|-------|
| Count | **600** (200 TX + 100 IDLE × 2 LO) |
| Bytes | 19 656 000 (~18.7 MiB payloads) |
| Format gate | **600/600** `format_check.ok` |
| Rail | **0/600** |
| Inventory | `summaries/raw_inventory.json` (includes format stamp) |

## Statistics (primary = Off-DC)

Off-DC bands: `[+0.5,+3.0] MHz` and `[−3.0,−0.9] MHz` (exclude DC ±200 kHz and −540 kHz±250 kHz artifact).  
Artifact band: −540 kHz ±250 kHz.

### LO2403

| Metric | TX p50 / p95 / max | IDLE p50 / p95 / max | TX>IDLE_max | TX>IDLE_p99 |
|--------|-------------------:|---------------------:|------------:|------------:|
| E_offdc | 0.132 / 0.337 / 0.385 | 0.132 / 0.293 / **0.408** | **0** | 8 |
| E_artifact | 0.218 / 0.255 / 0.265 | 0.231 / 0.257 / 0.267 | 0 | 2 |
| E_total | (see analysis JSON) | | | |

### LO2407

| Metric | TX>IDLE_max (E_offdc) | TX>IDLE_p99 (E_offdc) | TX>IDLE_max (E_artifact) |
|--------|----------------------:|----------------------:|-------------------------:|
| | **0** | **0** | 3 |

Machine detail: `summaries/phase2g_analysis_lo{2403,2407}.json`.

## Visual evidence

| LO | Plot |
|----|------|
| 2403 | `plots/psd_lo2403_bestTX_vs_IDLE.png` |
| 2407 | `plots/psd_lo2407_bestTX_vs_IDLE.png` |

Best-TX selected by max `E_offdc`; IDLE = median-`E_offdc` reference. Pink = artifact band. **No clear TX-only Off-DC lobe** above IDLE envelope in these single-dump PSDs.

## Verdict

```text
PHASE2G:
STATUS: COMPLETE

SLZB_BURST_IN_APERTURE: NOT_OBSERVED
SLZB_CH11_RF: NOT_PROVEN

LO2403: NOT_OBSERVED (0 TX E_offdc > IDLE_max; 8 > IDLE_p99 only — not reproducible elevation)
LO2407: NOT_OBSERVED (0 TX E_offdc > IDLE_max / p99)

OFF_DC_SIGNAL: NOT_OBSERVED
540KHZ_ARTIFACT: PRESENT (TX≈IDLE; not Zigbee attribution)

NEXT: Low-duty/aperture hypothesis is substantially weakened for ~1 ms CAP16 windows
even with ≥200 TX dumps/LO and ~27 accepts/s. Stage-2 multi-dump / longer composed
aperture remains the next RF lever — do not claim “SLZB emits no RF”.
```

## Classification register

| Class | Content |
|-------|---------|
| FACT | N=16380 dumps; CH11 flood tx_ok/fail; format_check 600/600; Off-DC TX≤IDLE_max on both LOs |
| INFERENCE | Estimated duty 3–9 %; aperture still short vs 1–4 ms Zigbee frames |
| HYPOTHESIS | Longer composed aperture (3B Stage2) may still catch bursts; PHY blanking of non-WiFi remains open |
| UNKNOWN | Applied TX power dBm (rsp=0 ambiguous); true on-air duty |
| REJECTED | `tx_ok` ⇒ on-air frames; `tx_ok` ⇒ MAC-ACK (broadcast); `tx_ok` ⇒ RF burst proven; SLZB_CH11_RF PROVEN; −540 kHz as Zigbee; “SLZB emits no RF”; absolute “5 dBm” from request alone |

## Stimulus assurance addendum (2026-12-03)

Measurement results above remain **COMPLETE**. Stimulus chain qualified in `PHASE2G-STIMULUS-AUDIT-REPORT.md`:

- `STIMULUS_RF_ASSURANCE = INCOMPLETE`
- `BROADCAST_ACK_EVIDENCE = NOT_APPLICABLE`
- `TX_POWER_ABSOLUTE = UNKNOWN`
- Unicast to WSDCGQ `0x6DE4`: SREQ ok, **no** DataConfirm → `UNICAST_STIMULUS = NOT_VERIFIED`

## 3B note

Not implemented in this phase. CAP16 single-shot remains **N≤16380**.
