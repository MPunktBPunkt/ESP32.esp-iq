# IQTX v1 — Remote CAP16 Transport

Status: Phase 5  
Port default: **8745/tcp**  
Audit: A-2026-125

## Layering

```text
CAP16 (unchanged dump+pack)
   ↓
finished buffer + payload CRC
   ↓
IQTX envelope (TCP)
   ↓
Host
   ↓
IQCAP v1 → iqviz / iq_quality
```

IQTX is a **transport envelope**, not a second IQ sample format.
Payload bytes are bit-exact `cap16_i_negq_int8`.

## Frame (little-endian)

| Offset | Size | Field |
|--------|------|-------|
| 0 | 4 | magic `IQTX` |
| 4 | 1 | version = 1 |
| 5 | 1 | flags (bit0 = `q_negated_on_wire`) |
| 6 | 2 | reserved = 0 |
| 8 | 4 | capture_id |
| 12 | 4 | sample_rate_hz |
| 16 | 4 | sample_count |
| 20 | 4 | capture_us |
| 24 | 4 | freq_mhz (tuning **metadata** only) |
| 28 | 4 | payload_bytes |
| 32 | 4 | payload_crc32 (zlib/esp_rom of CAP16) |
| 36 | 4 | unix_ts (0 = UNKNOWN) |
| 40 | N | CAP16 payload |
| 40+N | 4 | frame_crc32 (CRC of header\|\|payload) |

## Commands (ASCII, LF-terminated)

| Cmd | Effect |
|-----|--------|
| `PING` | `PONG` |
| `LAST` | IQTX frame of last successful capture, else `ERR …` |
| `CAP <n> <rate> <freqMhz>` | `ACK CAP`, then dump (WiFi restarts). Client reconnects and uses `LAST`. |

## WiFi coexistence

Dump path stops/starts WiFi (C-IQMOD-014). TCP sessions do **not** survive capture.
Host protocol: CAP → reconnect → LAST.

## Rejected

- HTTP/SSE bulk IQ
- Continuous 80 MS/s WiFi stream
- Firmware-side FFT/visualization
