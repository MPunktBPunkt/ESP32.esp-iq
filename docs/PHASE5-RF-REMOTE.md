# Phase 5 — RF-Referenz und Remote-IQ-Capture über WLAN

Status: **PASS** (RF reference = **UNKNOWN**)  
Date: 2026-11-29  
Firmware: **0.3.0** (CAP16 dump/pack **unchanged**; adds IQTX TCP server)  
Audit: A-2026-125 · priors A-2026-121 / A-2026-124

## Goals

| Goal | Result |
|------|--------|
| A — Controlled RF → baseband relation | **UNKNOWN** (no generator/SA in this lab session) |
| B — Remote CAP16 over WLAN → host IQCAP/FFT | **PASS** |

## Milestone

```text
RF (optional) → ESP32-S3 CAP16 → IQTX/TCP/WLAN → PC → IQCAP → FFT/Spectrum/Waterfall
```

ESP32.esp-iq operates as a **spatially separable IQ burst probe**. USB is not required for IQ delivery after flash/boot.

---

## 5A–5D — RF reference

Lab check: no RF signal generator, no conducted path, no SA comparison, no ready second-board WiFi-tone TX for this run.

| Item | Class |
|------|-------|
| Controlled RF input frequency | **UNKNOWN** |
| Observed baseband vs known RF | **UNKNOWN** (not measured) |
| Absolute RF frequency semantics | **UNKNOWN** |
| Relative level / dBm | **UNKNOWN** (no calibration; AGC path unchanged) |
| Ambient remote captures still show ~+6 MHz peak class | FACT as observation only — **not** absolute RF ID |

Evidence: `docs/evidence/phase5/rf_reference_unknown.json`

When a generator is available, re-run: known `f_RF` → CAP16 → FFT peak table (sweep) → classify FACT/INFERENCE only with multi-point evidence.

---

## 5E–5K — Remote IQ (PASS)

### Protocol

See `docs/IQTX-TRANSPORT.md`.

- Envelope over **bit-exact CAP16**
- Host wraps **IQCAP v1** (no competing sample format)
- Default port **8745/tcp**
- Commands: `PING`, `LAST`, `CAP n rate freq`

### Firmware

- `IqRemoteTcp` serves finished buffers only
- Capture still: dump → pack_iq8 → CRC → WiFi stop/start recovery
- TCP session does **not** survive dump; host reconnects + `LAST`
- HTTP remains metadata-only (no bulk IQ over HTTP/SSE)

### Host tools

| Tool | Role |
|------|------|
| `tools/iqtx_proto.py` | frame codec + CAP/LAST client |
| `tools/iqtx_recv.py` | CLI receiver → IQCAP |
| `tools/iq_remote_gate.py` | acceptance gates |

### Measured gates (`.88` @ 192.168.178.88)

| Gate | Result |
|------|--------|
| PING/PONG | PASS |
| Status advertises `remoteTcpPort=8745` | PASS |
| 10 consecutive CAP→reconnect→LAST | PASS (IDs 1…10, unique, CRC ok) |
| Dual LAST bit-identity (SHA/CRC/FFT/RMS) | PASS |
| HTTP trigger → WiFi recovery → status+LAST | PASS (POST body often lost mid-WiFi-restart — expected) |
| Remote burst waterfall via existing analyzer | PASS |

Evidence: `docs/evidence/phase5/remote/remote_gate_summary.json`

### Offline vs remote

Same finished buffer fetched twice via IQTX `LAST`:

- identical payload bytes / SHA-256 / CRC
- identical FFT peak and complex RMS after IQCAP analysis

⇒ **WLAN transport does not alter IQ samples.**

### Capture sequencing

10 captures, IDs contiguous unique, each CRC-valid, host order preserved. Content RMS varies (ambient) — expected from Phase 4.

---

## 5L — Display feedback (design only)

Hub product tree has **no** OLED/TFT/LVGL display abstraction in `esp-iq` core.

| Option | Bandwidth | Fit |
|--------|-----------|-----|
| Compact spectrum bins (e.g. 128×int8 dBFS) | ~0.1 KiB | Preferred later |
| Waterfall strip (N×bins) | low–medium | Possible |
| PNG/JPEG full plot | tens of KiB + decode RAM | Avoid on ESP |
| Analysis parameters only (peak Hz, RMS, DC) | tiny | Useful status |

**Decision (Phase 5):** do not invent display infrastructure. Prefer PC→ESP **compact spectrum vectors** over PNG round-trip when a display exists.

---

## 5M — BLE

Not implemented (by design).

---

## Architecture rules upheld

- CAP16 behaviour unchanged (pack/dump path)
- Analyzer host-side only
- No continuous 80 MS/s WiFi stream
- No HTTP/SSE bulk IQ
- No Debian dependency in firmware
- Capture independent of transport latency

## Claims (summary)

| ID | Class | Statement |
|----|-------|-----------|
| C-IQMOD-028 | FACT | IQTX TCP delivers CRC-valid CAP16 remotely |
| C-IQMOD-029 | FACT | 10 sequenced remote captures PASS |
| C-IQMOD-030 | FACT | Dual-fetch bit-identity PASS |
| C-IQMOD-031 | FACT | Remote IQCAP uses same host analyzer/waterfall |
| C-IQMOD-032 | UNKNOWN | Absolute RF / controlled generator relation |
| C-IQMOD-033 | UNKNOWN | dBm |
| C-IQMOD-034 | INFERENCE | HTTP POST response loss during dump is WiFi-recovery side effect |
| C-IQMOD-035 | HYPOTHESIS | Compact spectrum return path for future display |

## Reproduce

```bash
python3 tools/iqtx_recv.py --host 192.168.178.88 ping
python3 tools/iq_remote_gate.py --host 192.168.178.88 --out docs/evidence/phase5/remote --n 10
```

## Acceptance checklist

- [x] RF reference investigated → **UNKNOWN** documented
- [x] Absolute RF only if evidenced → not claimed
- [x] dBm UNKNOWN
- [x] CAP16 unchanged; TCP transport; CRC/ID/length checks
- [x] 10+ consecutive captures
- [x] Offline/remote bit-identical
- [x] Same analyzer + remote waterfall
- [x] Display return path assessed
- [x] Audit + evidence + commit/push
