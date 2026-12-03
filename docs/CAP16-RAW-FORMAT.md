# CAP16 RAW format contract (esp-iq)

```yaml
schema: esp-iq.cap16_raw_format.v1
status: SoT for Phase-3+ RAW .bin + sidecar
implements: tools/cap16_raw_format.py
pipeline_proof: docs/evidence/phase18-a134-slzb-iq/phase2i/RAW-PIPELINE-AUDIT-REPORT.md
```

## Wire bytes (FACT)

| Field | Value |
|-------|-------|
| Layout | interleaved IQ pairs |
| Order | **I then Q_wire** |
| dtype | signed int8 |
| Pair size | 2 bytes |
| Q convention | **`Q_wire = −Q_math`** → host decode `Q = −int8(b1)` |
| Scale | ADC counts (PHY 10-bit packed `>>2` in `EspSdrCaptureAdapter`) |
| Endianness | N/A per sample (single bytes) |

Host decoder: `tools/iqviz.py::decode_cap16` → `z = I + jQ`.

**Conjugate trap:** decoding without Q negation flips FFT peak sign (e.g. +996 kHz → −996 kHz). `format_check.conjugate_trap_ok` re-runs this synthetic control.

## Rate codes

| code | sample_rate_hz | Nyquist |
|-----:|---------------:|--------:|
| 0 | 80 000 000 | ±40 MHz |
| 1 | 40 000 000 | ±20 MHz |
| 6 | 16 000 000 | ±8 MHz |

`aperture_s = sample_count / sample_rate_hz` (e.g. N=4096 @ rate6 → **256 µs**).

Firmware ceiling today: `IQ_CAP16_MAX_SAMPLES = 16380` (`IqCaptureTypes.h`). Phase 3B long buffers require raising this.

## Sidecar `format` block (required for new dumps)

Every new RAW capture writes a sibling `.json` with at least:

```json
"format": {
  "schema": "esp-iq.cap16_raw_format.v1",
  "layout": "iq_interleaved",
  "dtype": "int8_signed",
  "q_convention": "Q_wire = -Q",
  "bytes_per_iq_pair": 2,
  "scale": "adc_counts",
  "sample_count": 4096,
  "rate_code": 6,
  "sample_rate_hz": 16000000,
  "aperture_s": 0.000256,
  "device": "esp32s3-88",
  "device_port": "/dev/ttyACM0",
  "fft": { "nfft_default": 4096, "window": "hann", "...": "..." },
  "metric_units": { "...": "..." }
},
"format_check": { "ok": true, "rail": false, "conjugate_trap_ok": true, "...": "..." }
```

Helper: `tools/cap16_raw_format.py::write_raw_pair` / `attach_format_to_sidecar`.

### Device fields

| Field | Meaning |
|-------|---------|
| `device` | Logical lab id, e.g. `esp32s3-88` / `ESP.88` |
| `device_port` | Host serial path at capture time (`/dev/ttyACM0`) |

Required since ACM0/ACM1 swaps.

## Metric units (Phase 3+)

| Metric | Definition | Unit |
|--------|------------|------|
| `E_total` | `mean(\|z\|²)` after decode | `adc_counts²` |
| `rms` | `sqrt(E_total)` | `adc_counts` |
| `E_band` | `sum\|X[k]\|²` in band / `sum\|X\|²` (Hann FFT) | fraction ∈ [0,1] |
| `peak_db_fs` | `20·log10(\|X_peak\| / (127 · Σ hann))` | dBFS vs full-scale coherent gain |
| `peak_dbfs_peaknorm` | `iqviz.spectrum` (max bin = 0 dB) | relative only |
| `clip_frac` | fraction with `\|I\|≥126` or `\|Q\|≥126` | 1 |

**Do not** use legacy sidecar fields `windows.*.energy` / `windows.*.peak_db` / `m540.energy` for Phase‑3A amp-response slopes: those pre-format values are **UNSPECIFIED** (not reconstructible from this contract). Recompute from `.bin` with the definitions above.

## Inventory

`raw_inventory.json` should carry a top-level `format` stamp via `inventory_format_block()` plus per-file `{file, sha256, bytes, lo, type, sample_count, rate_code, aperture_s, device, device_port}` when available.

## Offline check

```bash
python3 tools/cap16_raw_format.py path/to/dump.bin --json
```

`format_check.ok` requires: size match, not Phase‑2e rail, I/Q asymmetry, asymmetric vector roundtrip, conjugate trap.

## Legacy dumps (pre-format)

2k-D / Phase‑2F RAW sizes and SHA chains remain valid wire evidence. Missing `format` does **not** invalidate bytes; it means consumers must assume this document + RAW-PIPELINE-AUDIT. New captures (2G / 3A-live / 3B) must not ship without `format` + `format_check`.
