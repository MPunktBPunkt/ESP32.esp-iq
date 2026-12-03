# Phase 2H — Controlled Unicast TX ↔ CAP16 RX Decision

```yaml
audit_id: A-2026-134
phase: 2H-rx-decision
date: 2026-12-03
product_repo: ESP32.esp-iq
head_before: a4a5842
status: PASS
```

## Status

```text
PHASE2H: PASS (decision FALL_B)
MAC_TX_ATTEMPT: PROVEN
EXACT_RF_TIMESTAMP: UNKNOWN
CAP16_OVERLAP: PROVEN
ZIGBEE_BAND_EFFECT: NOT_OBSERVED
SLZB_CH11_RF: NOT_PROVEN
SLZB_RF_AT_CAP16: NOT_OBSERVED
RX_SIDE_HYPOTHESIS: STRONGLY_SUPPORTED
RX_BLANKING: NOT PROVEN (alternatives remain)
3B_RING: NOT_IMPLEMENTED
CONTROL_89: NOT_RUN
```

## 1. Objective

Decide whether ESP32-S3 `.88` CAP16 sees SLZB CH11 energy during **MAC-proven** unicast TX attempts (`0x6DE4`, `DataConfirm=MAC_NO_ACK`), without claiming `DataConfirm` as exact RF time.

## 2. Timing Model

See `TIMING-MODEL.md`.

| Symbol | Use |
|--------|-----|
| `MAC_TX_window` | `[t_request, t_DataConfirm]` |
| CAP16 RF estimate | `[t_dump_start, t_dump_start + N/Fs]` |
| Exact RF time | **UNKNOWN** |

Overlap classes A/B/C/D as defined there (near margin 100 ms).

## 3. Stimulus

| Item | Value | Class |
|------|-------|-------|
| Dest | Unicast `0x6DE4` EP1 | FACT |
| Payload | Phase-2G 100 B | FACT |
| LO2403 | 15 requests, **15/15 `MAC_NO_ACK`**, ~12.02 s | FACT |
| LO2407 | 8 requests, **8/8 `MAC_NO_ACK`**, ~12.02 s | FACT |
| Absolute TX dBm | UNKNOWN (`StatusOrPower=0`) | UNKNOWN |

Harness: `host/analyzer/tests/live_a134_phase2h_rx_decision.py`.

## 4. CAP16 Configuration

| Item | Value |
|------|-------|
| Device | `.88` `/dev/ttyACM0` |
| N | **16380** |
| rate | 6 → 16 MS/s |
| Aperture | ≈1.02375 ms |
| Format gate | **90/90** OK |
| Geometry | nearfield (operator-confirmed prior) |

## 5. MAC Evidence

`MAC_TX_ATTEMPT: PROVEN` via unicast `AF.DataConfirm` status **233 / MAC_NO_ACK** (not delivery success; TX attempt closed by MAC).

## 6. CAP16/MAC Correlation

| LO | IDLE | TX dumps | class A | B | C | D |
|----|-----:|---------:|--------:|--:|--:|--:|
| 2403 | 30 | 30 | **29** | 0 | 1 | 0 |
| 2407 | 15 | 15 | **14** | 0 | 1 | 0 |

`CAP16_OVERLAP: PROVEN` — dense CAP16 falls inside the ~12 s MAC windows.  
Class **C is sparse** by construction; **IDLE** is the primary no-stimulus control.

## 7. LO2403 Results

Primary metrics use `tools/cap16_offdc.py` (artifact −540 kHz and +540 kHz mirror excluded from Off-DC).

Zigbee candidate bands (relative to LO):

1. **IEEE ch11 2405 MHz** → BB ≈ **+2 MHz** band [+1,+3] MHz — FACT for ch numbering; LO→RF map not absolute PROVEN  
2. Prompt **2410 MHz** → BB ≈ **+7 MHz** — listed separately, not FACT

| Compare | Result |
|---------|--------|
| A vs IDLE `E_zigbee_ieee` | A p50 **0.019** < IDLE p50 **0.022**; only **1** A > IDLE_max |
| A vs IDLE `E_offdc` | A p50 **0.117** < IDLE p50 **0.128**; only **1** A > IDLE_max |
| Reproducible A-only structure | **NO** |

Single A outlier (`…152615…`, E_ieee≈0.29) peaks ~1.02 MHz — not a reproducible ~2 MHz Zigbee lobe vs IDLE. **NOT** treated as Zigbee proof.

**ZIGBEE_BAND_EFFECT: NOT_OBSERVED** → Fall **B**.

## 8. LO2407 Results

Control (smaller): 8× MAC_NO_ACK, 14 class A, 0 A > IDLE_max on ieee/offdc.  
Same decision: **NOT_OBSERVED**.

## 9. Artifact Separation

| Band | Role |
|------|------|
| −540 kHz ±250 kHz | artifact (not Zigbee) |
| +450…+650 kHz | mirror (not Zigbee) |
| Off-DC / IEEE candidate | computed without those bands |

## 10. FACT / INFERENCE / UNKNOWN / REJECTED

| Class | Content |
|-------|---------|
| FACT | N=16380 format-gated 90 RAWs; 23× MAC_NO_ACK; CAP16⊂MAC windows (A=43); A medians ≤ IDLE; Fall B |
| INFERENCE | Long MAC_NO_ACK windows make class C rare; RX-side / coupling / blanking more plausible than “no TX” |
| UNKNOWN | Exact RF time inside window; absolute TX dBm; whether PHY blanking is the mechanism |
| REJECTED | DataConfirm=RF start; MAC_NO_ACK as power proof; +540 kHz as Zigbee; single peak as Zigbee; RX_BLANKING_PROVEN |

## 11. Decision

```text
FALL B — KEIN SIGNAL

MAC_TX_ATTEMPT: PROVEN
EXACT_RF_TIMESTAMP: UNKNOWN
CAP16_OVERLAP: PROVEN
ZIGBEE_BAND_EFFECT: NOT_OBSERVED
SLZB_RF_AT_CAP16: NOT_OBSERVED
SLZB_CH11_RF: NOT_PROVEN
RX_SIDE_HYPOTHESIS: STRONGLY_SUPPORTED
RX_BLANKING_PROVEN: NO
3B_RING: NOT_IMPLEMENTED
```

## 12. Next Step

RX-PHY / coupling / blanking forensics — **not** larger CAP16 volume and **not** Stage-2 ring until an independent on-air peer or RX-path proof changes the picture.

## Artifacts

| Path | Role |
|------|------|
| `summaries/phase2h_live_lo{2403,2407}.json` | live |
| `summaries/phase2h_analysis_lo{2403,2407}.json` | analysis |
| `raw/` | 90 × `.bin`+sidecar |
| `logs/` | transcripts |
| `TIMING-MODEL.md` | timing SoT |
