# A-2026-134 — RAW IQ Decode / FFT Pipeline Audit + WLAN/BT Raw Capture

```yaml
audit_id: A-2026-134
phase: 2i-raw-pipeline-audit
title: CAP16→wire→decode_cap16→FFT path verification + persisted WLAN/BT IQ
date: 2026-12-02
status: PASS (host decode/FFT synthetic); LIVE RAW SAVED (WLAN/BT/LO2405)
product_repo: ESP32.esp-iq
```

## Scope

Software-path forensics only for decoder/FFT correctness, then **persist raw IQ** for known ambient sources (Fritz WLAN Ch6, BLE adv LOs). No Zigbee attribution claim. No LO-mapping claim.

Motivation after floor forensics: Nearfield IQ was not saved; do not keep interpreting LO2405 physics until (a) the parser/FFT path is proven and (b) new raw IQ exists.

## Documented wire format (code FACT)

| Stage | Behavior | Source |
|-------|----------|--------|
| ESP dump word | 10-bit I/Q in uint32 | esp-sdr pin `3ab3b65` |
| `pack_iq8_to` | `out[2j]=(w>>2)&255` = I[9:2]; `out[2j+1]=(w>>12)&255` = Q_wire | `EspSdrCaptureAdapter.cpp` |
| Wire convention | Q_wire = **−Q_math** | PHASE4 + adapter comment |
| Host `decode_cap16` | `I=int8(b0)`, `Q=-int8(b1)`, `z=I+jQ` | `tools/iqviz.py` |
| Rates | 0→80 MS/s, 1→40 MS/s, 6→16 MS/s | `IqCaptureTypes` |
| FFT (`spectrum`) | Hann, radix-2, fftshift dBFS axis, peak on unshifted bins | `iqviz.spectrum` |

Interleaving: **I then Q_wire**, 8-bit signed after decode, little-endian byte stream (single bytes — endianness N/A per sample).

## TEST A — Exact vector roundtrip

### Safe / user-like vector (with Q=−127 edge)

Mathematical samples packed as wire `(I, −Q)` then decoded:

| want (I,Q) | wire | got | OK |
|------------|------|-----|----|
| (127,−127) | `7f7f` | (127,−127) | yes |
| (1,−1) | `0101` | (1,−1) | yes |
| (0,0) | `0000` | (0,0) | yes |
| (−1,+1) | `ffff` | (−1,+1) | yes |
| (−127,+127) | `8181` | (−127,+127) | yes |

**Trap:** This vector is **antisymmetric** (`Q=−I`), so wire bytes are identical pairs; a mistaken I/Q swap can still “pass”. Not sufficient alone.

### Asymmetric vector (order-discriminating)

| want (I,Q) | OK after decode |
|------------|-----------------|
| (127,−50), (3,5), (0,0), (−7,20), (−100,40), (10,−3) | **PASS** |

Wrong parsers on same wire:

| Parser mutation | Matches vector? |
|-----------------|-----------------|
| no Q negation | **no** |
| treat byte0 as Q_wire / byte1 as I | **no** |
| Q,I order without neg | **no** |
| uint8−128 bias | **no** |

**NOTE:** `Q_math=−128` cannot round-trip through int8 `(−Q)` packing (overflow). Use −127 for rail edge tests.

Raw: `raw/synth_asymmetric_vector.bin`.

## TEST B — Synthetic complex tone → FFT peak

`make_synthetic_tone` packs `exp(j2π f n/Fs)` as CAP16 wire; `decode_cap16` + `spectrum()`.

| fs | tone | observed peak | PASS |
|----|-----:|--------------:|:----:|
| 80 MS/s | +1 MHz | +996093.75 Hz | yes (≤1.5 bin) |
| 80 MS/s | −1 MHz | −996093.75 Hz | yes |
| 16 MS/s | +1 MHz | +1 000 000 Hz | yes |
| 16 MS/s | −1 MHz | −1 000 000 Hz | yes |
| 80 MS/s | +540 kHz | within bin | yes |
| 80 MS/s | −540 kHz | within bin | yes |

Negative control: same +1 MHz wire decoded **without** Q negation → peak at **−996 kHz** (conjugate). Confirms Q sign is load-bearing for frequency sign.

Plot: `plots/synth_p1mhz_psd.png`.

**FACT:** Host CAP16 unpack + FFT frequency axis recovers known tone frequency and sign.  
**INFERENCE:** The software chain after RAW bytes is not inventing a spurious −540 kHz from a +tone packing bug.  
**UNKNOWN:** Whether an on-air / PHY artifact creates −540 kHz (needs RF A/B; now have new LO2405 raws).

## TEST C — Live raw IQ capture (persisted)

Session `IQ WIFICH`: STA **chan=6 / 2437 MHz**.

Captures under `raw_pipeline_audit/raw/` (≈213 KiB bins + sidecars; total tree ≈848 KiB — GitHub-OK).

| Tag | LO | rate | reps OK | notes |
|-----|---:|-----:|--------:|-------|
| WLAN_CH6 | 2437 | 6 | 4/4 | RMS varies 9–69 (duty/ambient) |
| WLAN_CH6 | 2437 | 0 | 3/4 | 1× `ERR incomplete` (rail reject path) |
| WLAN_CH1 | 2412 | 6 | 2/2 | one high-RMS frame |
| BT_ADV_2402 | 2402 | 6 | 2/3 | 1× incomplete; peaks near **−539 kHz** on OK frames |
| BT_ADV_2426 | 2426 | 6 | 3/3 | mixed |
| BT_ADV_2480 | 2480 | 6 | 2/3 | 1× incomplete |
| ZIGBEE_CH11_LABEL | 2405 | 6 | 2/2 | RMS≈100, peak_excl **−539.1 kHz** |
| ZIGBEE_CH11_LABEL | 2405 | 0 | 2/2 | one ≈100 RMS / −547 kHz; one quieter |

Each OK capture has:

- `*.bin` — exact CAP16 packed payload
- `*.bin.json` — header, SHA256, CRC32, RMS, peaks, stamps

Plots: `wlan_ch6_r{6,0}.png`, `bt_2402_r6.png`, `lo2405_r{6,0}.png`.

**FACT:** Raw IQ for WLAN-centered and BLE-adv LOs is now on disk for offline analysis.  
**FACT:** New LO2405 raws again show the ≈−540 kHz peak with RMS≈100 (not Phase2e rail).  
**REJECTED:** Continuing LO2405 RF interpretation without these raws (prior nearfield gap closed for *new* captures; old nearfield still missing).

## Pipeline verdict

| Check | Result |
|-------|--------|
| Byte order I then Q_wire | PASS (code + asymmetric vector) |
| Signed int8 | PASS |
| Q negation on decode | PASS (tone sign / wrong-parser fail) |
| Sample-rate → FFT axis | PASS (synthetic ±1 MHz @ 16 & 80 MS/s) |
| FFT shift / peak | PASS |
| Persistence of live RAW | PASS (this run) |
| Absolute RF calibration | UNKNOWN (unchanged) |
| −540 kHz physical cause | UNKNOWN (not a host +1 MHz↔−540 kHz decode bug) |

## Implications for Phase 2i floor forensics

1. Prior conclusion “nearfield RAW missing” remains FACT for that session.  
2. Decoder/FFT host path is **not** the likely source of a false −540 kHz from a known +tone.  
3. Further RF claims at LO2405 should use these **new** raws (or a dedicated TX/idle pair with forced save) and metrics beyond Total Energy.  
4. `LO_MAPPING` still **UNKNOWN**; `SLZB_RF_AT_LO2405` still **NOT_PROVEN**.

## Recommended next (not done here)

- Offline PSD Δ on new LO2405 raws vs WLAN_CH6 raws.
- Controlled TX/idle pair with mandatory `raw/` write in the harness.
- Optional NCO/.89 tone loopback when ACM2 TX available (was flaky this session).

## Evidence paths

| Path | Role |
|------|------|
| `summaries/raw_pipeline_audit_latest.json` | full machine report |
| `raw/synth_*.bin` | synthetic wire vectors/tones |
| `raw/WLAN_CH6_*.bin(+json)` | Fritz Ch6 LO2437 IQ |
| `raw/BT_ADV_*.bin(+json)` | BLE-adv LO captures |
| `raw/ZIGBEE_CH11_LABEL_lo2405_*.bin(+json)` | LO2405 with RAW saved |
| `plots/*.png` | synth + live PSD |

## Git

COMMIT: (pending)
