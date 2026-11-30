# Phase 14 — Trigger Architecture

## Role

Trigger is a **first-class host component**, not a checkbox on the Capture button. It decides *when* a burst is kept, segmented, or promoted to a Forensic Freeze.

## Honest hardware baseline (FACT)

| Capability | Status |
|------------|--------|
| ESP32 CAP16 snapshot on command | **FACT** |
| Host-timed “arm, then CAP after delay” | **FACT** (Phase 12 HOLD+delay pattern) |
| On-chip pretrigger ring for IQ to host | **UNKNOWN / not proven** |
| Continuous IQ stream for software trigger | **REJECTED** at 80 MS/s; IQS path not in esp-iq |
| Protocol trigger after full decode | **Host-side only** (post-capture or burst-loop gate) |

**V1 rule:** Prefer **arm → burst-loop CAP16 → software Evaluate → keep/discard**, plus optional **post-hoc trigger** on a loaded IQCAP (offline forensics).

## Trigger kinds

### Power / |IQ| Trigger
`rms(IQ) ≥ T` or `max(|IQ|) ≥ T` on capture (or sliding window inside capture).

### Frequency / Band Trigger
Energy in baseband bin range `[f0,f1]` above threshold (FFT of burst).

### Frequency-Mask Trigger
Mask polygon/bins: trigger on **mask violation** (energy where forbidden). Offline-friendly.

### Protocol Trigger (BLE example)
After demod+decode attempt:

```text
channel_profile == BLE_ADV_37
AND aa == 0x8E89BED6
AND pdu_type == ADV_IND   # optional
AND crc_ok == true        # optional
```

Only then: Keep segment / Freeze forensic bundle.

## Pretrigger / Posttrigger

Ideal model:

```text
<---- PRE ---->< EVENT ><---- POST ---->
                 ▲ Trigger
```

**With CAP16 today:**

| Approach | Feasibility |
|----------|-------------|
| A. Single long CAP; software marks event index; “pre/post” = sample indices | **V1** |
| B. Burst-loop; keep N captures before hit in ring (host RAM) | **V1 segmented** |
| C. True RF front-end pretrigger DMA to host | **Not claimed** |

Parameters in Measurement: `pre_samples`, `post_samples`, `total_samples` (clamped to device max).

## Segmented capture

```text
“Next N relevant bursts”
 → arm trigger
 → loop CAP until N keeps or timeout
 → each CaptureSegment { timestamp, trigger_hit, iqcap_ref, decode? }
```

Enables statistics (CRC pass rate, empty rate — Phase 13 classes).

## Burst Explorer vs Trigger

- **Trigger** decides acquisition keep.  
- **Burst detection** finds energy islands *inside* a kept capture for Explorer/Timeline.  
Both emit `Event` records that can share ids with DecodeResults.

## State machine (Forensic mode)

```text
IDLE → ARM → WAIT → HIT → CAPTURE/KEEP → FREEZE → ANALYZE → SAVE → IDLE
              ↑_______________| discard
```

UI shows state; cancellation cooperative (no UI-thread block).

## Plugin interface (sketch)

```text
TriggerContext { capture, spectrum?, demod?, decode? }
TriggerHit { t_sample, score, reason, mask_id? }
ITriggerPlugin.Evaluate(ctx) → TriggerHit | None
```

Composition: AND/OR trees of plugin results (V2+).
