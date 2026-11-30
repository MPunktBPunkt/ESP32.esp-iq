# Phase 16 evidence

Trust SoT: A-2026-127 (referenced, not duplicated).  
Architecture claims: A-2026-126 (extended with C-AN-009…012).

## Offline

| File | Role |
|------|------|
| `offline/TRIG-TESTS.json` | TRIG-01…12 + state/trust gates — **18/18 PASS** |
| `offline/event_export.iqcap` | Event extract roundtrip |

```text
sha256 offline/event_export.iqcap
9b412cf40955d5c1d02122fc2e61a6274c104048e77dc2da5a608d11a7a5787c
sha256 offline/TRIG-TESTS.json
aff53191b88db08968ba7e8eb9c85ffa5874fffe744a1ce895702c5320183c1d
```

## Live controlled RF (.89 → .88)

| File | Role |
|------|------|
| `live/CONTROLLED-RF-TRIGGER.json` | Matrix + gates + timings |
| `live/controlled_event.iqcap` | Forensic event export |

```text
sha256 live/controlled_event.iqcap
fa03ab8dcd012583e5d77acc5a9aef88a17ad78a9b5cb89b464222a0f9ce61a2
sha256 live/CONTROLLED-RF-TRIGGER.json
4b7a226fe9adee7d7136a857b6b5965ebc78cd877305a95bb8f64a2a79d426d7
```

Geometry note (FACT): reuse `SerialLabRx`; TX ch=1 + 2 MHz BB tone observed at RX LO 2404 MHz, rate_code=6.
