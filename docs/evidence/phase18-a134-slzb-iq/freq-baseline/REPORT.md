# Product-path register baseline, FW 0.3.3

RX `/dev/ttyACM0`, ESP32-S3 MAC `68:b6:b3:29:33:9c`.
Sequence for each row: `WIFICH`, `IQ CFG 4096 6 <mhz>`, `CAP16 4096 6`.
There is no `FREQ` command on this firmware. `IQ CFG` stores the megahertz. `CAP16` runs the existing `prepare_rx` → `set_chanfreq` path.
The `RFBASE` line is extra text. The `DATA` framing is unchanged.
STA was on channel 11 (2462) before each capture and is restored by the existing Wi-Fi cycle.

Registers are read with the existing `rom_chip_i2c_readReg` call, host 1 for blocks `0x62`, `0x63` and `0x65`. Block `0x67` is read on host 0 and host 1. The sample is taken after `prepare_rx` returns and before `dump_once`. The UART line is printed after `capture()` assigns `capture_id`, before the `DATA` line.

No function named PHY-AUTO exists on this path. `prepare_rx` ends with the existing pbus sequence, the existing 3 ms wait, and `rom_rx_gain_force(0, 0)`. No extra delay was added.

`selected_channel_mhz` is the argument passed to `set_chanfreq`. `W` is the concatenation of host-1 `0x63` regs 3, 4 and 5. `BBTOP_67_PACK` is `(reg4 << 8) | reg5` for each host. None of these fields is a frequency in hertz.

## Rows

| capture_id | requested | selected | W | RFPLL_62 | SIGMA_63 | CKGEN_65_0 | bit4 | 0x67:4 | 0x67:5 | CAP16 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | 2412 | 2412 | `306666` | r7 `03`, r12 `00` | r0 `17`, r3 `30`, r4 `66`, r5 `66` | `63` | 0 | h0/h1 `20` | h0/h1 `20` | DATA 4096, PASS |
| 2 | 2437 | 2437 | `313bbb` | r7 `03`, r12 `00` | r0 `17`, r3 `31`, r4 `3b`, r5 `bb` | `63` | 0 | h0/h1 `20` | h0/h1 `20` | DATA 4096, PASS |
| 3 | 2462 | 2462 | `321111` | r7 `03`, r12 `00` | r0 `17`, r3 `32`, r4 `11`, r5 `11` | `63` | 0 | h0/h1 `20` | h0/h1 `20` | DATA 4096, PASS |
| 4 | 2405 | 2405 | `306666` | r7 `03`, r12 `00` | r0 `17`, r3 `30`, r4 `66`, r5 `66` | `63` | 0 | h0/h1 `20` | h0/h1 `20` | DATA 4096, PASS |

Sample rate on every row: 16000000 (rate code 6).

The 2405 row passes 2405 into `set_chanfreq` and returns `W=306666`, the same bytes as the 2412 row. Prior evidence on this chip is that this word is the channel-1 word and that a CW against this call peaked near +0.5 MHz. This run does not add an absolute-hertz measurement.

## set_rf_freq_offset in this repository

Not declared in a header. The only prototype is the local `extern "C"` in `EspSdrCaptureAdapter.cpp`. The CAP16 path does not call it. `tune_rx` path 1 does, and that path is reached from `PLLPROBE` / `PLLCAP` only. The linked ELF (core 3.3.11) defines `set_rf_freq_offset` at `0x420c6d94` from `libphy.a`. `rom_chip_i2c_readReg` is the absolute ROM symbol `0x40005cd0`. esp-sdr and ESP32SDR sources are not in this repository.
