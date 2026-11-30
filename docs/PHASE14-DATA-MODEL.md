# Phase 14 — Data Model

## Principles

1. **IQCAP remains the bit-exact IQ SoT** — do not invent a competing raw IQ file format.  
2. **Measurement JSON** describes setup, selection, triggers, and view state.  
3. **Derived artefacts** (spectrum arrays, PNGs) are cacheable, never authoritative over IQCAP.  
4. Shared `IQSampleBlock` — views hold references + `SelectionRange`, not private IQ copies.

## Types

### Measurement
```json
{
  "id": "uuid",
  "source": { "type": "iqcap|serial_cap16|iqtx", "path_or_endpoint": "..." },
  "center_frequency_hz": null,
  "center_frequency_note": "LO programmed MHz only; absolute RF UNKNOWN unless calibrated",
  "lo_programmed_mhz": 2412,
  "span_hz": null,
  "sample_rate_hz": 16000000,
  "capture_length_samples": 16380,
  "channel_profile_id": "BLE_ADV_37",
  "trigger": { "plugin": "protocol_ble", "params": {} },
  "pre_samples": 0,
  "post_samples": 0,
  "decoder_id": "ble_adv_1m",
  "demod_id": "gfsk_1m",
  "selection": { "i0": 0, "i1": 16380, "t0_s": 0.0, "t1_s": 0.00102375 },
  "views": ["spectrum", "iq", "protocol"]
}
```

### Capture / CaptureSegment
- `Capture`: one IQCAP (or in-memory CAP16) + metadata.  
- `CaptureSegment`: member of a segmented run; points to Capture id + trigger reason.

### IQSampleBlock
Decoded complex64 (or int8 I/Q pairs) from CAP16 via `(I,-Q)` rule. Immutable after decode; slicing returns views.

### TriggerEvent / Burst / ProtocolFrame / DecodeResult / DemodulationResult
```text
Burst {
  id, capture_id, i0, i1, t0_s, t1_s,
  peak, rms, bb_center_hz?, bandwidth_hz?,
  decoder_id?, decode_result_id?, crc_status?
}

DecodeResult {
  id, burst_id?, protocol: "BLE",
  access_address, channel_index?, crc_ok, crc_init?,
  payload_hex, pdu_and_crc_hex, confidence, note,
  classification: "FACT|INFERENCE|..."
}

DemodulationResult {
  id, modulation, cfo_hz_est, timing_offset,
  symbols_ref?, bits_ref?, metrics: { snr_rel?, ... }
}
```

### ChannelProfile
```json
{
  "id": "BLE_ADV_37",
  "protocol": "BLE",
  "channel": 37,
  "lo_mhz": 2402,
  "recommended_sample_rate_hz": 16000000,
  "expected_bandwidth_hz": 1000000,
  "phy": "BLE_1M",
  "demodulator_id": "gfsk_1m",
  "decoder_id": "ble_adv_1m",
  "trigger_defaults": { "plugin": "iq_power", "rms_min": 0.05 }
}
```

Presets: BLE 37/38/39 + data 0..36 (LO table); Wi-Fi 1/6/11; Zigbee 11..26 — Wi-Fi/Zigbee profiles may set `decoder_id: null` until implemented.

### SpectrumFrame
Derived: `{ freqs_bb_hz[], dbfs[], fft_size, window, capture_id, selection }`.

## IQCAP mapping

| IQCAP header | Model field |
|--------------|-------------|
| `sample_rate_hz` | Measurement / Capture |
| `sample_count` | Capture |
| `wire_format` / `q_negated_on_wire` | IQSampleBlock decode |
| `center_frequency_hz` | May be number or `"UNKNOWN"` — UI must honor |
| payload bytes | CAP16 wire SoT |

Optional IQCAP header extensions (non-breaking): `measurement_id`, `channel_profile_id`, `segment_index`.

## Forensic bundle

```text
*.iqbundle/   (directory or zip)
  capture.iqcap
  measurement.json
  events.json          # Burst + TriggerEvent
  decode.json          # DecodeResult[]
  README.md
```

## Error / status classes (from Phase 13)

Persist on segments: `empty_capture | aa_miss | aa_hit_crc_fail | crc_pass | decode_skip`.
