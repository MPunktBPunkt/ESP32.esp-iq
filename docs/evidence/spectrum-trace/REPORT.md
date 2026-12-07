# Spectrum trace on CAP16

Recorded 2026-12-07 on the product analyzer at `http://192.168.178.187:8746/`. Parent commit `4a0b93f`. Firmware stayed 0.4.0 and was not flashed. esp-capability stayed `ae7d2cb`.

The spectrum curve is a trace over CAP16 FFTs. Constellation and I/Q stay the last capture. No I/Q filter is implemented.

## Definition

Average is the arithmetic mean of fftshifted `|FFT(Hann * samples)|^2`. The displayed dB is `10*log10(power / max power)` of that trace. dB values are not averaged. 0 dB is the strongest bin of the visible trace, not dBm.

Max hold keeps the binwise maximum of that linear power. Min hold keeps the binwise minimum. Both convert to dB once. Min hold is a trace mode. It is not a noise filter.

A trace is replaced when the FFT axis changes. The axis key is sample rate, FFT size, bin count, and the first and last baseband frequencies. View center and view span only crop the drawing. They do not mix bins and they do not reset the trace.

The processing order is CAP16, I/Q, `iq_filter`, FFT, trace, views. `iq_filter` is `NOT_IMPLEMENTED` and `future: true`. There is no FIR, IIR, low pass, high pass, band pass, or notch.

## Host tests

`host/analyzer/tests/test_spectrum_trace.py` passed with the product spectrum and analysis tests.

- Mean of `[[1,1],[3,5],[7,1],[9,1]]` is `[5,2]`.
- Power-mean dB of `[1,100]` and `[100,1]` is `[0,0]`, which is not the mean of the dB vectors.
- Average 1 matches Normal. Average 4 of those four vectors is count 4 and power `[5,2]`.
- Max hold of `[1,5,3]` then `[2,4,6]` is `[2,5,6]`. Min hold is `[1,4,3]`. The peak follows the held curve.
- Clear, then the next vector, drops the old hold.
- A 16 MS/s max hold followed by 80 MS/s resets and keeps only the second vector.
- A synthetic 2 MHz tone's normal trace matches the Hann FFT within `1e-9`. `iq_filter` is `NOT_IMPLEMENTED`.

## Hardware, USB 54CE026242

READ reported firmware 0.4.0, match true. Every capture below is 16380 samples, FFT 8192 Hann. At 16 MS/s the resolution is 1953.125 Hz. The numbers are in `hardware.json`.

| Step | Captures | Trace | Peak follows the trace |
|---|---|---|---|
| Normal, single, 16 MS/s | 1, `59f6c5aa-e037-47bf-a131-dd25786029a9`, CRC `81c68758` | count 1 | yes, 2623046.875 Hz, bin 1343 |
| Average 8, 16 MS/s | 8, last `5aecf968-e1bb-4181-954e-e89d992f1463`, CRC `8419448e` | 1/8 through 8/8, no axis reset | at 8/8 the trace peak stayed −7132812.5 Hz, bin 4540, while the last capture peak was 7199218.75 Hz |
| Max hold, 16 MS/s | 3, last `a8a1fe92-93e0-4463-8a67-1890cbe25582`, CRC `652256ee` | count 3 | trace peak stayed 7199218.75 Hz after a later capture peaked at −7921875 Hz |
| Clear, then one max-hold capture | clear count 0, then `b70fdb85-6a2e-4579-af49-199c31e592cf`, CRC `3e5d2a5b` | count 1 | yes, 1160156.25 Hz. The previous hold is gone |
| Min hold, 16 MS/s | 3, last `7ae9ac9a-d7e1-4fdd-ba08-ae7c8cd0204b`, CRC `b39cc3d1` | count 3 | at count 2 the trace peak stayed −7921875 Hz while that capture peaked at 1160156.25 Hz |
| 80 MS/s, mode changed to Normal | `d3dbafb7-efee-4a7e-9f44-4e166144c6b3`, CRC `08660fd5` | count 1, axis_reset false | The mode change had already cleared the key |
| 16 MS/s, still Normal | `b58dfa8f-f830-40e3-bb28-5989debdb371`, CRC `deb2a8b5` | count 1, axis_reset true | yes, 1160156.25 Hz. The 80 MS/s bins were not kept |

The spread of the displayed relative-dB bins was 5.941 on the single Normal capture and 4.793 on the finished 8-average. Those are two different traces. This is not a measured noise floor and it is not dBm.

Average reduces the random part of the averaged spectral values. It does not filter RF noise and it is not an I/Q digital filter.

## Browser

Headless Chromium at 1280×900 on USB `54CE026242`, firmware 0.4.0, 16 MS/s, 16380 samples, FFT 8192 Hann.

| View | Status | Capture shown | Trace peak |
|---|---|---|---|
| Normal | `NORMAL` | `112b5865-8f14-4576-97d1-77ab7d76d7b8` | −7923828.125 Hz, bin 4135, same as that capture |
| Average | `AVERAGE 8 / 8` | `6b983eeb-c13c-4dae-ae1a-e0e34b51ccb4` | −7921875 Hz, bin 4136 |
| Max hold | `MAX HOLD 3` | `7d110dc7-15a3-4851-98e2-6dfdc51f0b60` | 1160156.25 Hz, bin 594, same as that capture |
| Min hold | `MIN HOLD 3` | `76ab0742-cb02-470c-9c01-397a713371e3` | −7921875 Hz, bin 4136, same as that capture |
| After Clear and a later Normal acquire | `NORMAL` | `29aa119b-3dc9-44e8-90ba-bd42a4464f5e`, CRC `ba67e154` | 7199218.75 Hz, bin 3686, same as that capture |

CLEAR TRACE posted `/api/trace/clear` and did not post an acquire. The status was `CLEARED`. Constellation and I/Q then showed capture `29aa119b-3dc9-44e8-90ba-bd42a4464f5e` and the text that the spectrum trace does not change that view. The tail session posted no `/api/session/close`. At 390×844 the settings sat under the plot.

The operator then reloaded the page and confirmed Single with Average 4. One ACQUIRE clears the trace and takes four captures. The button counts `ACQUIRE 1/4` through `ACQUIRE 4/4`. A view span of 80 MHz only crops the drawing.

## Loopback

Both directions were run again on this server. Each passed on the first attempt. The historical `docs/evidence/loopback-web` files were restored and are not part of this record.

| Direction | Capture | CRC | Peak | Verdict |
|---|---|---|---|---|
| `54CE025095` TX → `54CE026242` RX | `250b4d6d-24c5-474b-bdee-c7ab8cbe5cf7` | `ff8a0975` | 1001953.125 Hz, bin 513 | PASS |
| `54CE026242` TX → `54CE025095` RX | `a1dcc827-a62d-45c7-8137-e4414c4ac648` | `cd3bfcd6` | 1000000.0 Hz, bin 512 | PASS |

Both are 16380 samples at 16 MS/s, FFT 8192 Hann, resolution 1953.125 Hz. Absolute RF, dBm, and EIRP stay UNKNOWN. PHY stays NOT_PROVEN.

## Not claimed

Physical noise power, absolute RF, dBm, and EIRP were not measured. The digital I/Q filter is `NOT_IMPLEMENTED` / `FUTURE`.
