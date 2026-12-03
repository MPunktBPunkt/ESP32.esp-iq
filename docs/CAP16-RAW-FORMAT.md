# CAP16 RAW format contract (esp-iq)

```yaml
schema: esp-iq.cap16_raw_format.v1
status: SoT for Phase-3+ RAW .bin + sidecar
implements: tools/cap16_raw_format.py
firmware_pack: esp-iq/src/iq/EspSdrCaptureAdapter.cpp::pack_iq8_to
upstream_pack: esp-sdr burst_capture.h::pack_iq8 @ 3ab3b65
host_decode: tools/iqviz.py::decode_cap16
pipeline_proof: docs/evidence/phase18-a134-slzb-iq/phase2i/RAW-PIPELINE-AUDIT-REPORT.md
```

## Full conversion chain (FACT from code)

### 1. PHY dump word (uint32)

Each sample in `IQ_BUFFER` is one `uint32_t` word after the S3 modem dump (`DUMP_CTRL` path).

Bit layout implied by `pack_iq8` / `pack_iq8_to`:

| Field | Bits in word | Width |
|-------|-------------:|------:|
| I (10-bit field) | [9:0] | 10 |
| Q (10-bit field) | [19:10] | 10 |

Upstream comment (`burst_capture.h`): *“IQ8 (CAP16): signed I then Q, the upper eight bits of each 10-bit field.”*

### 2. Pack to wire bytes (`pack_iq8_to`)

Exact firmware code:

```cpp
out[2 * j]     = (uint8_t)((w >> 2) & 255);   // I[9:2]
out[2 * j + 1] = (uint8_t)((w >> 12) & 255);  // Q[19:12]  (= upper 8 of Q[19:10])
```

So for each 10-bit field the packer keeps **bits [9:2] of that field** (discard lowest 2 bits = ÷4 truncation of the field’s bit pattern).

There is **no** `+128` / `−128` arithmetic bias in the packer. The operation is bit extract → `uint8_t` store.

### 3. Wire byte meaning

| Byte | Content |
|------|---------|
| `b0` | bit pattern of I[9:2] |
| `b1` | bit pattern of Q[19:12] — named **Q_wire** in esp-iq |

Layout on disk/UART: **interleaved I then Q_wire**, 2 bytes per sample.

### 4. Signed interpretation (host + device energy)

Host (`iqviz.int8` / `decode_cap16`):

```text
I_s     = int8(b0)          # reinterpret uint8 bit pattern as two's-complement int8
Q_wire  = int8(b1)          # same reinterpret — NOT (b1 - 128)
Q_math  = -Q_wire           # ADDITIONAL polarity step (see below)
z       = I_s + j·Q_math
```

Device Sentinel energy (`packed_mean_energy`) casts both bytes with `(int8_t)` as well — same two’s-complement reinterpret, no bias. Energy uses `I²+Q_wire²` (negation irrelevant for energy).

**Answers:**

| Question | Answer | Source |
|----------|--------|--------|
| Is `>>2` result already two’s-complement signed? | The **bit pattern** of the upper 8 of a signed 10-bit field is stored as a byte; **signedness is applied by reinterpreting that byte as `int8_t` / `int8()`**, not by a separate bias. | `burst_capture.h` “signed I then Q”; host `int8()`; FW `(int8_t)` |
| Is there a bias? | **No.** Rejected: `uint8 − 128` parsers fail RAW-PIPELINE-AUDIT. | Audit wrong-parser table |
| Is unsigned8 after `>>2` shifted by 128 again? | **No.** | pack + decode code |
| Where does sign interpretation occur? | At **read time**: cast/reinterpret wire byte → int8. | `decode_cap16`, `packed_mean_energy` |
| Identical for I and Q_wire bytes? | **Yes** for the int8 reinterpret. | same cast both lanes |
| Is `Q_wire = −Q` part of packing or extra? | **Extra host polarity** after int8(Q_wire). Pack stores Q field MSBs as Q_wire; mathematical Q uses `Q = −int8(b1)`. | adapter comment; `decode_cap16`; conjugate trap |

### 5. `Q_wire = −Q` (polarity)

- Adapter comment: wire Q byte “(= −Q convention)”.
- Host always applies `Q = -Q_wire` after int8 decode.
- Synthetic tone packer writes `q_wire = -q` then host recovers `q` (`make_synthetic_tone`).
- Missing negation flips FFT peak sign (conjugate trap) — MEASURED in RAW-PIPELINE-AUDIT.

### 6. Numeric examples (code-derived / audit-verified)

**A. Bit extract (follows pack formulas; not an RF capture):**

| Step | I path | Q path |
|------|--------|--------|
| 10-bit field bits | `I[9:0] = 0b01_1111_1100` (508 as unsigned pattern) | `Q[19:10]` such that `Q[19:12] = 0b0011_0010` |
| `>>` extract | `(w>>2)&255` → `0x7F` | `(w>>12)&255` → `0x32` |
| int8 reinterpret | `127` | Q_wire `50` |
| after host `Q=-Q_wire` | I `127` | Q_math `-50` |

**B. Audit round-trip (MEASURED vector; pack as wire `(I,−Q)`):**

| want (I, Q_math) | wire bytes | decode |
|------------------|------------|--------|
| (127, −50) | `7f 32` | (127, −50) |
| (−1, +1) | `ff ff` | (−1, +1) |
| (0, 0) | `00 00` | (0, 0) |

**C. Rejected wrong parsers (MEASURED):** no Q negation; swap I/Q; `uint8−128` bias — all fail asymmetric vector.

**D. Note:** `Q_math = −128` cannot round-trip through int8 `Q_wire = −Q` (overflow). Use ±127 for rail tests.

## Rate / aperture

| code | sample_rate_hz | Nyquist |
|-----:|---------------:|--------:|
| 0 | 80 000 000 | ±40 MHz |
| 1 | 40 000 000 | ±20 MHz |
| 6 | 16 000 000 | ±8 MHz |

`aperture_s = sample_count / sample_rate_hz`  
N=4096 @ rate6 → **256 µs**; N=16380 @ rate6 → **≈1.02375 ms**.

Firmware ceiling: `IQ_CAP16_MAX_SAMPLES = 16380` (`DUMP_CTRL` packs `n` with rate bits).

## Sidecar requirements (new dumps)

Every new RAW `.bin` sibling `.json` must include `format` + `format_check` via `tools/cap16_raw_format.py` (`write_raw_pair` / `attach_format_to_sidecar`), including:

- `Q_wire = -Q`, aperture, device, device_port, rate, LO, metric units, timestamp, TX/IDLE, source

`format_check.ok` required before accepting the dump into evidence.

### Metric units (Phase 3+)

| Metric | Definition |
|--------|------------|
| `E_total` | `mean(\|z\|²)` after decode; `adc_counts²` |
| `E_band` | Hann-FFT `sum\|X\|²` in band / total; fraction |
| `rms` | `sqrt(E_total)` |
| `clip_frac` | fraction with `\|I\|≥126` or `\|Q\|≥126` |

Legacy `windows.*.energy` / `peak_db`: **UNSPECIFIED** — recompute from `.bin`.

## Offline check

```bash
.venv-lab/bin/python tools/cap16_raw_format.py path/to/dump.bin --json
```

## Parser foot-guns (REJECTED)

- unsigned 8-bit as magnitude without int8 reinterpret  
- `b - 128` bias  
- I/Q swap  
- omitting `Q = -Q_wire` (artificial conjugation)  
- claiming absolute volts/dBm from int8 counts  
