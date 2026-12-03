# Source inventory — RF / LO / CAP path

```yaml
schema: esp-iq.source_inventory.v1
esp_iq_head: 3f5cc83
upstream_pin: ESPARGOS/esp-sdr@3ab3b65bb62f2d9427ee33c2c3b627427e729294
desk_clone: technology-audit/audits/esp32-iq-capture-2026-11/desk/esp-sdr
git_submodules_esp_iq: none (esp-sdr not a submodule; logic ported)
```

| file | symbol / focus | repo/source | commit/version | role |
|------|----------------|-------------|----------------|------|
| `esp-iq/src/iq/IqSerialLab.cpp` | `CAP16`, `IQ CFG`, `WIFICH` | ESP32.esp-iq | product HEAD | Host UART command parser → config/capture |
| `esp-iq/src/iq/IqCaptureController.cpp` | `capture()`, `configure()` | ESP32.esp-iq | product HEAD | High-level CAP16 API, payload buffer, CRC check |
| `esp-iq/src/iq/IqCaptureTypes.h` | `IQ_CAP16_MAX_SAMPLES`, `IqRateCode` | ESP32.esp-iq | product HEAD | N≤16380; rates 0/1/6 → 80/40/16 MS/s |
| `esp-iq/src/iq/EspSdrCaptureAdapter.cpp` | `prepare_rx`, `dump_once`, `pack_iq8_to` | ESP32.esp-iq (ported from esp-sdr) | pin `3ab3b65` | LO tune + DUMP_CTRL + pack |
| `esp-iq/src/iq/EspSdrCaptureAdapter.h` | `upstreamPin()` | ESP32.esp-iq | pin string | Provenance |
| `tools/iqviz.py` | `decode_cap16` | ESP32.esp-iq | product | Host decode int8 + `Q_math=-Q_wire` |
| `tools/cap16_raw_format.py` | `write_raw_pair`, `format_check` | ESP32.esp-iq | product | RAW format contract |
| `docs/CAP16-RAW-FORMAT.md` | format SoT | ESP32.esp-iq | product | Wire contract documentation |
| `desk/esp-sdr/main/common/burst_capture.h` | `pack_iq8`, `pack_iq`, `burst_send_capture` | ESPARGOS/esp-sdr desk | `3ab3b65` | CAP16 + **CAP20** packers |
| `desk/esp-sdr/main/common/burst_commands.h` | `CAP16`→rewrite→`CAP20`, `FREQ` | ESPARGOS/esp-sdr desk | `3ab3b65` | Protocol: CAP16 is CAP20 dump + IQ8 pack |
| `desk/esp-sdr/main/targets/esp32s3/receiver.c` | `capture`, `s3_tune`, `DUMP_CTRL` | ESPARGOS/esp-sdr desk | `3ab3b65` | S3 dump engine + tune |
| `desk/esp-sdr/main/common/rx_lo.h` | `rx_lo_plan`, `rx_lo_select` | ESPARGOS/esp-sdr desk | `3ab3b65` | LO naming / alternate divider |
| `desk/esp-sdr/main/common/rx_tuning.h` | `RX_FREQ_MIN/MAX` 100…6000 | ESPARGOS/esp-sdr desk | `3ab3b65` | Software FREQ window |
| `desk/esp-sdr/main/common/rx_bandwidth.h` | `rx_bandwidth_dcap`, S3 curve | ESPARGOS/esp-sdr desk | `3ab3b65` | Analog BW codes |
| `desk/esp-sdr/main/common/burst_limits.h` | `LIMITS?` S3 rates/BW | ESPARGOS/esp-sdr desk | `3ab3b65` | Advertised capabilities |
| `desk/esp-sdr/docs/protocol.md` | CAP16/CAP20 wire | ESPARGOS/esp-sdr desk | `3ab3b65` | Protocol SoT |
| `desk/esp-sdr/docs/how-it-works.md` | DUMP_CTRL bits, word layout | ESPARGOS/esp-sdr desk | `3ab3b65` | Register narrative |
| `audits/esp32-raw-iq-modem-capture-2026-11/REGISTERS.md` | S3 register table | technology-audit | prior audit | Cross-check |
| `lab/nco_iq_tx*` | `FREQ`, `NCO`, `PEEKNCO` | ESP32.esp-iq lab | product | **TX** NCO path (not CAP RX) |

**Not found as submodule in esp-iq:** `esp-sdr` itself. Only ported CAP16 dump/`pack_iq8` path.
