# Phase 2 — Real CAP16 Capture

**Status: PASS** (2026-11-29)  
**FW:** 0.2.0 · **Board:** ESP32-S3 `.88` (`68:b6:b3:29:33:9c`)  
**Upstream pin:** `ESPARGOS/esp-sdr@3ab3b65bb62f2d9427ee33c2c3b627427e729294`

## Architecture

```text
IqModule
  └── IqCaptureController          configure / capture / last()
        └── EspSdrCaptureAdapter   S3 dump regs + pack_iq8 + CRC
              └── IQ_BUFFER 0x3fcd0000
IqSerialLab  ── CAP16 / IQ CAP / DATA framing over UART
tools/cap16_host.py ── host CRC + .raw save (no FFT)
```

No full esp-sdr firmware copy. Register sequence and `pack_iq8` match `receiver.c` / `burst_capture.h` @ pin.

## CAP16 contract (unchanged)

| Field | Value |
|-------|--------|
| Header | `DATA <n> <crc32-hex> <us>\n` |
| Payload | `n * 2` bytes |
| Packing | `(w>>2)&255`, `(w>>12)&255` per word |
| Wire | `cap16_i_negq_int8` |
| CRC | `esp_rom_crc32_le(0, payload, n*2)` ≡ zlib |

## Lab results

| Test | Result | Evidence |
|------|--------|----------|
| IQ-CAP-01 4096@80e6 | **PASS** | `us=56`, CRC valid |
| IQ-CAP-02 CAP16 CRC | **PASS** | host zlib matches header |
| IQ-CAP-03 sample count | **PASS** | 4096 |
| IQ-CAP-04 encoding | **PASS** | pack_iq8 path; non-degenerate samples observed |
| IQ-CAP-05 consecutive | **PASS** | two distinct SHA-256 |
| IQ-CAP-06 16380@80e6 | **PASS** | `DATA 16380 … 209`, 32760 B |
| IQ-CAP-07 transport | **PASS** | UART ACM0 DATA+payload |
| IQ-CAP-08 host CRC | **PASS** | `tools/cap16_host.py` |

Example host result:

```json
{"ok": true, "header": "DATA 4096 bd2278f0 56", "samples": 4096,
 "crc_ok": true, "cap_us": 56, "got": 8192}
```

Artefacts: `docs/evidence/phase2/`.

## Errors exercised

| Case | Result |
|------|--------|
| `CAP16 10 0` | `ERR bad_samples` |
| `CAP16 4096 2` | `ERR bad_rate` |
| Scheduler suspend around PHY | **REJECTED** approach — asserts; fixed via PHY lock only |

## WiFi coexistence

**FACT:** `set_chanfreq` / PBUS prep disrupts STA. Soft `esp_wifi_connect` alone insufficient.  
**FACT:** `esp_wifi_stop` → `start` → `connect` restores Hub HTTP within ~seconds after capture.  
**INFERENCE:** Capture windows should tolerate brief Hub heartbeat gaps.

## Classification

| Tag | Item |
|-----|------|
| FACT | 4096 & 16380 CAP16 CRC-valid via ESP32.esp-iq on `.88` |
| FACT | Host roundtrip preserves CRC |
| FACT | Distinct captures → distinct SHA-256 (not canned buffer) |
| INFERENCE | Adapter boundary sufficient for burst CAP16 |
| HYPOTHESIS | Later continuous/DMA path possible without changing controller API |
| UNKNOWN | Max sustained capture rate; calibrated RF content |
| REJECTED | Continuous lossless 80 MS/s host stream; HTTP bulk IQ; fake IQ PASS |

## Not in Phase 2

FFT, Waterfall, IQCAP container UI, BLE demod, TX, Debian services.

## Next

**Phase 3 — IQCAP + first visualization** on host (still no FW demod).
