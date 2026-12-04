# PLL probe after A-2026-135

FW 0.3.2 on the RX (`/dev/ttyACM0`, ESP32-S3, MAC `68:b6:b3:29:33:9c`).
Stimulus TX is the NCO-IQ-TX harness on `/dev/ttyACM1`.
STA was associated on channel 11 (2462 MHz) and was restored after each tune.
CAP16 itself is unchanged. `PLLPROBE` and `PLLCAP` are extra lab commands.

## Register reads

| path | request | chanfreq call | offset call | W host 1 | 0x63:0 | 0x62:7 | 0x62:12 | 0x65:0 bit4 | 0x67:4/5 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| product | 2405 | 2405 | no | `306666` | `17` | `03` | `00` | 0 (`63`) | `20` / `20` both hosts |
| product | 2437 | 2437 | no | `313bbb` | `17` | `03` | `00` | 0 (`63`) | `20` / `20` both hosts |
| offset | 2405 | 2412 | yes | read `000000` | `00` | `00` | `00` | 0 (`00`) | `20` / `20` both hosts |

`306666` is the 2412 word, on both I2C hosts. `313bbb` is one count under eSpDR `lo_plan.h` round (`313bbc`) and equal to integer truncation. `0x62:12` bits 3:2 are 0. `0x62:7` bit 1 is set. CKGEN `0x65` bit 4 is clear, so 5/6 mode is off. `0x67:4` and `:5` are `0x20` (table code 32, listed there as about 21 MHz full width).

The offset row's zeros are not a PLL word of zero. Block `0x67` still returned `0x20` on the same read. `set_rf_freq_offset` returns from `set_rfpll_freq`, which ends in the capacitor search. `set_chanfreq` continues through `chip_v7_set_chan` after that call, and only that longer path left `0x63:0 = 0x17` with the SDM bytes readable.

## Same CW, two RX calls

TX: `FREQ 2412`, NCO clear, 1024-sample IQ tone at +500 kHz, amplitude 400, `START`.
RX: `PLLCAP` rate 6 (16 MS/s), N=4096, bin 3906.25 Hz. Decode is CAP16 I and −Q.

| RX path | peak |
| --- | --- |
| product `set_chanfreq(2405)` | +507812.5 Hz |
| offset `set_chanfreq(2412)` + `set_rf_freq_offset(0, 2405, 0)` | +7503906.25 Hz |

Difference: 6996093.75 Hz, one bin under 7 MHz. Both peaks sit two bins above the ideal +0.5 MHz and +7.5 MHz marks; that common offset cancels in the difference. The +507812.5 Hz peak is the +500 kHz tone, not a separate LO error. The product call left the LO on the 2412 parking. On this one CW the offset call moved the peak 7 MHz up.

The TX is the same ROM class as the RX. This is a differential result. Absolute hertz of either radio stays unknown. It does not carry over to the later held-on softap: `rfpll-vco-calibration/AIR-HOLD.md`, where every valid offset capture already reads `W=302aaa` and cap 224, and the loud captures are not reproducibly 7 MHz above the product path.

## What the PHY blob does

Disassembled because the product-path words did not match `lo_plan.h` round(). Sources: `libphy.a` `phy_rfpll.o` from esp32 core 3.3.11, as linked in `esp-iq.ino.elf`, and `rom_chan_to_freq` in `esp32s3_rev0_rom.elf` at `0x40035e3c`.

`set_chanfreq(mhz, second)` does not pass `mhz` into the SDM formula. It calls `g_phyFuns[0] + 92`, sign-extends that result to 8 bits, and calls `chip_v7_set_chan`. That calls `set_channel_rfpll_freq`, which turns the channel number into a megahertz value and then calls `set_rf_freq_offset`.

`rom_chan_to_freq` is the channel map used on that second hop:

- channel 0 or greater than 14 returns 2412
- channel 14 returns 2484
- channel n in 1..13 returns `2412 + (n-1)*5`

2405 is not a channel 1..14. The live word is the 2412 word. The product `FREQ 2405` path therefore tunes channel 1.

`set_rf_freq_offset(crystal, mhz, offset_khz)` calls `set_rfpll_freq` with the megahertz value. `rfpll_set_freq` (`0x420c6958` in this ELF):

- crystal selector 1 → 26, selector 2 → 32, any other value including 0 → 40
- `divisor = crystal * 3000`
- `numer = (mhz * 1000 + offset_khz) * 4 - divisor * 32`
- three bytes by truncating division, then the remainder shifted by 8, twice

Selector 0 is the 40 MHz crystal path. That reduces to

`W = trunc(f_Hz * 65536 / 30000000) - 32*65536`

| MHz | this formula | eSpDR round | measured product path |
| --- | --- | --- | --- |
| 2405 | `302aaa` | `302aab` | `306666` (the 2412 word) |
| 2412 | `306666` | `306666` | — |
| 2437 | `313bbb` | `313bbc` | `313bbb` |
| 2462 | `321111` | `321111` | — |

The 2437 miss against `lo_plan.h` is truncation versus round, one SDM count, about 458 Hz. The 2405 miss is the channel map, not the formula. The offset call's predicted word is `302aaa`. The bus did not present it after that call; the CW peak is what shows the tune moved.

`set_rfpll_freq` also runs `rfpll_cap_init_cal` (a capacitor-bank walk on I2C block `0x62`). The application source still does not scan. The scan is inside the PHY blob on every `set_rfpll_freq`. The code it kept was not read back.

## What this changes for the product

`prepare_rx(2405)` still calls `set_chanfreq(2405, 0)`. On this chip that is channel 1, 2412 MHz, W=`306666`. An off-grid label is not an LO frequency. Grid labels 2437 and 2462 do reach the 30 MHz truncating formula, with 5/6 off and filter code 32.
