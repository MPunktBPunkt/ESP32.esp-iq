# Phase 2G-STIMULUS-CONFIRM — ZNP MAC-Level TX

```yaml
audit_id: A-2026-134
phase: 2G-STIMULUS-CONFIRM
date: 2026-12-03
product_repo: ESP32.esp-iq
parent: PHASE2G-STIMULUS-AUDIT @ 8536f86
status: COMPLETE
```

## Status block

```text
BROADCAST_MAC_TX: NOT_PROVEN
MAC_TX_ATTEMPT: PROVEN
UNICAST_DELIVERY: NOT_OBSERVED
SLZB_RX_ZNP: NOT_OBSERVED
TX_POWER_ABSOLUTE: UNKNOWN
STIMULUS_PHANTOM: REJECTED
PHASE2G_MEASUREMENT: COMPLETE (unchanged)
SLZB_CH11_RF: NOT_PROVEN
3B_RING: NOT_IMPLEMENTED (still gated — see verdict)
OFFDC_METRIC: FIXED (+540 kHz mirror excluded)
```

## 1. Method

Harness: `host/analyzer/tests/live_a134_phase2g_confirm.py`  
Evidence: `summaries/phase2g_confirm_latest.json`, `logs/phase2g_confirm.log`, `summaries/phase2g_confirm_bcast15s.json`

- Disable `zigbee.0`, wait `smlight_socket_clients=0` (+12 s settle)
- `SYS.SetTxPower(TXPower=5)`; log `StatusOrPower`
- Broadcast / unicast `AF.DataRequest` via `request_callback_rsp` → `AF.DataConfirm`
- AF.IncomingMsg listener for RX proof
- Restore `zigbee.0` and verify connection

## 2. TEST 1 — Broadcast DataConfirm

| Item | Result | Class |
|------|--------|-------|
| n | 40 | FACT |
| timeout | 3 s | FACT |
| DataConfirm SUCCESS | **0 / 40** | FACT |
| Retest 15 s | **0 / 20** confirms | FACT |
| `BROADCAST_MAC_TX` (SUCCESS≥95 % gate) | **NOT_PROVEN** | FACT vs gate |

INFERENCE: This Z-Stack build (`CodeRevision=20240710`, SYS.Version MajorRel=2) may not emit AF.DataConfirm for NWK broadcast `0xFFFF`, or broadcast confirms are otherwise suppressed. **Do not** equate missing broadcast confirm with “no RF”.

## 3. TEST 2 — Unicast + long window

| Item | Result | Class |
|------|--------|-------|
| dst | `0x6DE4` EP1 (WSDCGQ) | FACT |
| n | 40 | FACT |
| SREQ accept | 40 / 40 | FACT |
| DataConfirm received | **40 / 40** | FACT |
| Confirm status | **233 = `MAC_NO_ACK`** | FACT |
| Latency SREQ→Confirm | ≈ **12.02 s** (all) | FACT |
| End-to-end delivery / ACK | **NOT_OBSERVED** | FACT |
| `MAC_TX_ATTEMPT` | **PROVEN** | FACT + IEEE semantics |

**FACT:** ZNP returned `AF.DataConfirm` with `Status.MAC_NO_ACK` after ~12 s for every unicast.  
**FACT (protocol):** `MAC_NO_ACK` means the MAC completed a data-frame TX attempt and did not receive a peer ACK (retries exhausted).  
⇒ **The CC2652 MAC did transmit** on the unicast path. Stimulus is **not** a pure SREQ phantom.

Sleepy-ED caveat remains for *delivery*; it does **not** erase the TX-attempt proof.

## 4. TEST 3 — TX power

| Item | Result | Class |
|------|--------|-------|
| zigpy-znp `TXPower` | documented **dBm** (`int8s`) | FACT (`commands/sys.py`) |
| `StatusOrPower` | union: Z-Stack 3.30+ status **or** older applied power | FACT (comment in same file) |
| Observed rsp | `0` | FACT |
| Effective RF dBm | — | **UNKNOWN** |

No speculative dBm assigned.

## 5. TEST 4 — Off-DC metric fix

Central lib: `tools/cap16_offdc.py`

- Off-DC positive band now **`[+0.7, +3.0] MHz`**
- Mirror band `[+0.45, +0.65] MHz` tracked separately
- Artifact remains `−540 kHz ±250 kHz`

Recheck of prior LO2403 “8 outliers” (`summaries/stimulus_confirm_offdc_recheck.json`):

| Result | Class |
|--------|-------|
| 7 / 8 fall below IDLE_p99 after fix | FACT |
| 1 remains (`…d3e2724ad857`, peak ≈ +941 kHz) | FACT |
| Prior p99 elevation was largely **+540 kHz mirror bleed** | INFERENCE |

## 6. TEST 5 — RX listener

| Item | Result |
|------|--------|
| `AF.IncomingMsg` during ZNP hold | **0** |
| `SLZB_RX_ZNP` | **NOT_OBSERVED** |

Does not prove RX broken (sleepy sensor; short listen window).

## 7. Restore

| Check | Result |
|-------|--------|
| `zigbee.0.info.connection` | true |
| WSDCGQ available | true |
| `smlight_socket_clients` | 1 |

## 8. Classification register

| Class | Content |
|-------|---------|
| FACT | Unicast DataConfirm MAC_NO_ACK ×40; broadcast confirm 0/40+0/20; Off-DC band fix; TXPower API docs; zigbee restored |
| INFERENCE | MAC_NO_ACK ⇒ on-air unicast TX attempt; broadcast confirm absence ≠ no TX; corrected Off-DC weakens prior “8 outliers” story |
| UNKNOWN | Absolute TX dBm; why broadcast confirms absent; whether CAP16 should have seen those unicasts |
| REJECTED | “Stimulus is pure SREQ phantom / radio never TX”; `tx_ok`⇒ACK; absolute 5 dBm from request |

## 9. Decision (vs prompt branches)

Prompt branch A required **`BROADCAST_MAC_TX: PROVEN` (SUCCESS≥95 %)** to free 3B.  
That gate is **not** met.

However branch B (“stimulus phantom → 3B locked because ZNP never TX”) is **REJECTED** by unicast `MAC_NO_ACK` confirms.

```text
NEXT:
- Do NOT claim phantom stimulus.
- Do NOT auto-start 3B solely on BROADCAST SUCCESS gate (failed).
- MAC-level TX on unicast path is PROVEN → Phase 2G Off-DC NOT_OBSERVED
  more strongly implicates aperture / .88 RX coupling / blanking than “no TX”.
- Next informative step remains RX/stimulus-timing forensics or a deliberate
  non-sleepy on-air peer — not blind CAP16 volume, not 3B yet unless operator
  explicitly opens Stage-2 after accepting MAC_TX_ATTEMPT as sufficient TX proof.
```

## 10. Artifacts

| Path | Role |
|------|------|
| `summaries/phase2g_confirm_latest.json` | full run |
| `summaries/phase2g_confirm_bcast15s.json` | broadcast 15 s retest |
| `summaries/stimulus_confirm_offdc_recheck.json` | Off-DC recheck |
| `logs/phase2g_confirm.log` | transcript |
| `tools/cap16_offdc.py` | metric SoT |
| `host/analyzer/tests/live_a134_phase2g_confirm.py` | harness |
