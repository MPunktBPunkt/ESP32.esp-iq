# Phase 2H Timing Model

```yaml
phase: 2H-rx-decision
audit_id: A-2026-134
EXACT_RF_TIMESTAMP: UNKNOWN
MAC_TX_ATTEMPT_WINDOW: PROVEN (when DataConfirm received)
```

## Events

| Symbol | Meaning | Source |
|--------|---------|--------|
| `t_request` | Host starts `AF.DataRequest` | host `time.time()` |
| `t_SREQ` | ZNP SREQ/SRSP accept (stack queued TX) | host clock after `request` returns / during `request_callback_rsp` |
| `t_MAC_TX_window` | Interval containing MAC TX attempts + retries | **`[t_request, t_DataConfirm]`** |
| `t_DataConfirm` | `AF.DataConfirm` received (e.g. `MAC_NO_ACK`) | host `time.time()` |
| `t_CAP16_cmd` | Host sends `CAP16` | LabRx `stamps.t_dump_start` |
| `t_CAP16_est_start` | Estimated RF aperture start | `t_CAP16_cmd` (device delay UNKNOWN) |
| `t_CAP16_est_end` | Estimated RF aperture end | `t_CAP16_est_start + N/Fs` |
| `t_header` / `t_done` | Serial DATA header / payload complete | **after** RF; not RF end |

## Hard rules

1. **`t_DataConfirm` ≠ `t_MAC_TX_start`.** Confirm closes the attempt window; RF may have occurred earlier during retries (~12 s observed for `MAC_NO_ACK`).
2. **`EXACT_RF_TIMESTAMP = UNKNOWN`.** No ZNP PHY timestamp is available in this path.
3. **`MAC_TX_ATTEMPT_WINDOW = PROVEN`** iff DataConfirm is observed for that request.
4. CAP16 device scheduling delay after UART command is **UNKNOWN** (bounded loosely by time-to-header; typically ≪1 s but not proven).

## Overlap classes

Using host-wall intervals:

- **A MAC-TX-overlap:** `[t_CAP16_est_start, t_CAP16_est_end]` intersects `[t_request, t_DataConfirm]`
- **B near-overlap:** no intersect, but gap ≤ **100 ms** to window
- **C no-overlap:** gap > 100 ms
- **D unknown:** missing timestamps

Uncertainty budget (INFERENCE): host scheduling + UART + firmware CAP latency → class **B** absorbs edge ambiguity; do not upgrade B→A without better clocks.
