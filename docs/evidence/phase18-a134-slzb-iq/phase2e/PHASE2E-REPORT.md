# Phase2e — CAP16 RX/Buffer Forensics

```yaml
audit_id: A-2026-134
phase: 2e
title: CAP16 RX/Buffer Forensics & Trust Recovery
date: 2026-12-01
status: PASS
product_repo: ESP32.esp-iq
```

## Verdict

**PASS**

CAP16 acquisition trust restored under controlled SerialLab regression. Pre-fix matrix proved exact sticky constant-rail replay (`sha256=19d396bc…`, `I=−127/Q_bb=127`, `RMS≈179.6`). Post-fix firmware on `.88` produces consecutive byte-different, CRC-valid, non-flat trusted payloads (5/5 Matrix A). No Zigbee RF attribution is claimed.

## Scope

Measurement-chain forensics only:

- fingerprint raw CAP16 payloads
- classify exact replay vs RX stuckness
- reopen / reset matrix
- minimal evidence-backed firmware fix + regression

Explicitly **out of scope**: Aqara presses, channel changes, WXKG re-pair, WSDCGQ, decoder, preamble correlator, RTL-SDR primary path, Sentinel.

## Current CAP16 Path

```
Host CAP16 N rate
  ↓
IqSerialLab (ACM0 /dev/ttyACM0)
  ↓
CaptureController → EspSdrCaptureAdapter::capture
  ↓
wait_sta_assoc → prepare_rx(set_chanfreq/pbus/rx_gain)
  ↓
dump_once @ IQ_BUFFER 0x3fcd0000
  (SRAM_OWNER 0x600c101c, DUMP_CTRL 0x60033d5c, DUMP_LANE 0x60033d90)
  ↓
pack_iq8 → CRC32 → DATA header + payload
  ↓
wifi disconnect/stop/start/set_channel/connect
  ↓
host fingerprint (SHA256/CRC/first-last/RMS/flat_dc/trust)
```

FACT (source + A-121/A-124 pin): dump buffer is fixed SRAM bank `0x3fcd0000`; CAP16 always re-enters `capture()` (IQ DUMP alone resends last payload). Register bitfield names beyond those used by the esp-sdr-derived sequence remain **UNKNOWN** as product semantics — only the measured dump sequence is relied on.

## Raw Capture Fingerprints

Script: `host/analyzer/tests/live_a134_phase2e_cap16_forensics.py`  
Evidence: `phase2e/raw/*.bin` + matching `.json`; summaries under `phase2e/summaries/`.

Each capture records sequence, host UTC, LO/rate/N, payload length, SHA256, CRC32, first/last 32 raw bytes, first/last sample, RMS/DC/min/max, sat/flat_dc/trust, and host↔device CRC match **before** float/FFT interpretation.

## Replay Analysis

### Pre-fix (HEAD firmware before Phase2e fix)

Summary: `summaries/forensics_20261201T202334.221125Z.json`

| Matrix | Case | Notes |
|--------|------|-------|
| A continuous ×5 | **A_PARTIAL_EXACT_REPLAY** | 3/4 consecutive pairs SHA-identical; sticky `19d396bc…` / CRC `695742ab` |
| B reopen | partial exact replay after open | first post-reopen ≠ pre SHA (`pre_equals_post0=false`) |
| C RTS reset | C_GENUINELY_DIFFERENT | some trusted frames; not sticky forever |
| E settle 3 s | partial exact replay | one trusted then sticky sat again |

Sticky payload FACT: raw bytes are the constant rail `0x81,0x81,…` → decoded `I=−127`, `Q_bb=+127`, `RMS≈179.605`, `flat_dc=true`, `uniqI=1`.

**Classification:** Case A (exact replay) for the sticky saturated frames — not “similar RMS only”.

### Post-fix regression

Summary: `summaries/forensics_20261201T202859.420449Z.json` (= `forensics_latest.json`)

| Matrix | Case | n_trust | exact SHA pairs | sticky 19d396 |
|--------|------|---------|-----------------|---------------|
| A continuous ×5 | **C_GENUINELY_DIFFERENT** | **5** | **0** | **0** |
| B reopen | C_GENUINELY_DIFFERENT | 5 post | 0 | 0 |
| E settle 3 s | C_GENUINELY_DIFFERENT | 5 | 0 | 0 |

All post-fix `postfix_A_cont_*` frames: `crc_match=true`, `uniqI∈[13,95]`, `spectrum_trust=true`.

`regression_gates.PASS = true`.

## Reopen vs Reset Matrix

| Condition | Pre-fix FACT | Post-fix FACT |
|-----------|----------------|-----------------|
| Continuous session | first frame often non-sat flat or mild; then sticky exact sat rail | 5 distinct trusted frames |
| SerialLab close/open | changes first-frame SHA; does **not** clear later sticky sat | reopen yields new trusted SHAs; no sticky rail |
| ESP RTS reset | can restore multiple distinct/trusted frames temporarily | not re-run in regression (pre-fix already characterized) |
| Host USB replay | REJECTED — device CRC in DATA header matches host zlib CRC; marker-fill would fail incomplete if dump skipped | same CRC integrity holds |

## RX/DMA/Buffer State Analysis

| Item | Evidence class | Finding |
|------|----------------|---------|
| IQ_BUFFER `@0x3fcd0000` | FACT (source) | Fixed dump bank; pre-filled with MARKER `0xa5a0055a` |
| SRAM_OWNER `@0x600c101c` | FACT (source usage) | `owner=(read&~15)\|4` around dump; restored after; finer bit meaning UNKNOWN |
| DUMP_CTRL `@0x60033d5c` | FACT (source usage) | arm length/rate + bit19 pulse; wait bit18 done; semantics beyond that UNKNOWN |
| Producer/consumer indices | UNKNOWN | Not exposed as software ring indices in this adapter |
| Grant/owner beyond low-4 write | UNKNOWN | No speculative register driver added |
| WiFi cycle after every CAP16 | FACT (source) | disconnect/stop/start/set_channel/connect |
| Sticky constant after WiFi cycle | FACT (pre-fix) | New CAP16 returns identical packed rail despite marker fill + dump completion |
| Host/session-only fault | REJECTED | reopen alone did not explain sticky SHA; device CRC matches |

INFERENCE: failure class is **firmware RX/dump path state after prior capture’s WiFi/PHY cycle**, producing repeated constant-rail dumps that were previously published as valid DATA. Not a host USB payload cache.

## Root-Cause Classification

### FACT

- Pre-fix consecutive CAP16 frames can be **byte-identical** (SHA/CRC/payload equal), specifically the constant rail `0x81×N`.
- That rail decodes to flat-DC saturation `RMS≈179.6` seen in Phase 2d.
- Host CRC matches device CRC ⇒ transport delivers what firmware packed.
- CAP16 invokes a fresh `capture()`; IQ DUMP alone would resend last buffer (not used as primary path here).
- Post-fix Matrix A: 5/5 trusted, 5 unique SHA, 0 exact-replay pairs, 0 sticky `19d396bc`.

### INFERENCE

- Sticky sat was an **acquisition artifact** (constant dump/pack), not a trustworthy observation of ambient RF energy.
- Primary contributing state: dump immediately after insufficient STA/PHY settle and/or accepting constant-rail dumps as OK.
- `wait_sta_assoc(2500)` + constant-IQ retry/reject is sufficient to restore trustworthy CAP16 in this lab.

### HYPOTHESIS

- Deeper UNKNOWN dump-engine / owner bit semantics may still matter under other LO/rate/N stress; not required to explain the Phase2d sat sticky SHA.

### UNKNOWN

- Exact hardware meaning of SRAM_OWNER low bits beyond the esp-sdr-derived write sequence.
- Whether constant rail originates in RF front-end rails vs dump SRAM not updating vs PHY not ready (distinguished only as “constant packed IQ after dump_once returned OK”).
- Long-soak behavior over hours / after many WiFi roams.

### REJECTED

- “Identical RMS ⇒ stale buffer” without SHA compare (insufficient; we required raw equality).
- Host/USB silent replay as root cause.
- Zigbee protocol attribution from this phase.
- Speculative new register poke driver without A-121/source support.

## Fix

File: `esp-iq/src/iq/EspSdrCaptureAdapter.cpp`

Evidence-backed minimal changes:

1. **`wait_sta_assoc(2500)`** before prepare/dump after prior capture’s WiFi cycle.
2. **Retry dump up to 4×** when packed IQ is byte-constant; release PHY lock briefly between retries and re-`prepare_rx`.
3. If still constant → return **`IQ_ERR_INCOMPLETE`** (SerialLab `ERR incomplete`) instead of publishing rail DATA.
4. **`prepare_rx`**: try `set_chanfreq` for 2400–2484 without silently clamping Zigbee labels to 2412 (only out-of-band outside that range falls back).

No new UNKNOWN register semantics introduced.

Flashed to `.88` via `/dev/ttyACM0` UART (`arduino-cli upload`); SerialLab confirmed post-boot.

## Regression Test

Command:

```bash
.venv-lab/bin/python host/analyzer/tests/live_a134_phase2e_cap16_forensics.py --regression --tag-prefix postfix_
```

Gates (`regression_gates`):

- no sticky sat SHA `19d396bc…`
- no constant-rail published as DATA
- no exact byte-replay pairs
- ≥1 trusted payload (observed: 5/5 Matrix A)

Result: **PASS**.

## Evidence

| Path | Role |
|------|------|
| `summaries/forensics_20261201T202334.221125Z.json` | Pre-fix full matrix |
| `summaries/forensics_20261201T202859.420449Z.json` | Post-fix regression |
| `summaries/forensics_latest.json` | Alias of post-fix |
| `raw/A_cont_*_19d396bc65ffecf8.*` | Sticky sat rail |
| `raw/postfix_A_cont_*.*` | Trusted post-fix frames |
| `scripts/live_a134_phase2e_cap16_forensics.py` | Frozen script copy |
| `host/analyzer/tests/live_a134_phase2e_cap16_forensics.py` | SoT test script |
| `esp-iq/src/iq/EspSdrCaptureAdapter.cpp` | Fix |

## Impact on A-134

| Claim | Status |
|-------|--------|
| CAP16 acquisition trust | **RESTORED** under controlled regression |
| Phase 2d sat_frac≈0.75 / RMS≈179.6 | Explained as **acquisition artifact** (sticky constant rail), not CH25-disproven ambient |
| 802.15.4 / Aqara RF attribution | **UNCHANGED — NOT PROVEN** |
| Decoder / Sentinel readiness | Still downstream; do not start from this PASS alone |

## Next Step

Phase 2f / Zigbee RF attribution may resume **only after** using the restored CAP16 path. Do not treat Phase2e PASS as detection of 802.15.4.

## Q answers

| Q | Answer |
|---|--------|
| Q1 byte-identical sat? | **Yes (pre-fix FACT)**; **No (post-fix)** |
| Q2 reopen change? | Changes contents; did not clear sticky sat pre-fix; healthy post-fix |
| Q3 ESP reset? | Pre-fix: can temporarily restore diversity/trust |
| Q4 deterministic transition? | Sticky begins after early frames in continuous session (often after WiFi cycle) |
| Q5 stale buffer reuse? | **Yes** — exact SHA reuse of constant rail pre-fix |
| Q6 host/USB replay? | **No** |
| Q7 flat-DC real RF or artifact? | Dominant Phase2d pattern was **acquisition artifact**; ambient RF may still saturate sometimes, but sticky identical rail is not RF |

## Git

COMMIT: _(filled after commit)_
