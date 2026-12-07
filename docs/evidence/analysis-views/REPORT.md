# One capture, one analysis, several views

Recorded 2026-12-07 on the product analyzer at `http://192.168.178.187:8746/`. Parent commit `660f6d4`. Firmware stayed 0.4.0 and was not flashed. esp-capability stayed `ae7d2cb`.

ACQUIRE takes one CAP16 and builds one AnalysisResult. Spectrum, Constellation, I/Q, I Spectrum, and Q Spectrum read that result. Changing the view does not POST `/api/spectrum/acquire`. Symbols are NOT_IMPLEMENTED. The result summary has no numeric EVM, MER, or power.

## Browser

Headless Chromium, desktop 1280×900 and a 390×844 viewport. The empty page showed NO CAPTURE. View changes before ACQUIRE did not capture. READ on USB `54CE026242` reported `USB · FW 0.4.0`.

| Step | Capture | POST /api/spectrum/acquire |
|---|---|---|
| First ACQUIRE, then Spectrum, Constellation, I/Q, I Spectrum, Q Spectrum, Result summary, back to Spectrum | `004862ca-353b-43ff-bcf3-7998b6734285` | 1 |
| Second ACQUIRE, then Constellation and I/Q | `e30633d4-bce1-48b8-8e29-21ab19603ae6` | 2 |

The channel line after the second acquire: RX `54CE026242`, FW 0.4.0, CAP16, 16 MS/s, 16380 samples, CRC OK, View 0.000 MHz, Span 16.000 MHz, CH 1 · 2412 MHz cmd, SINGLE, FREE RUN. View center is the baseband window. The 2412 MHz text is the mix-down command.

At 390 px the plot stayed above the Frequency, Sweep, Trigger, Display, and RX groups. A view change there kept capture `e30633d4-bce1-48b8-8e29-21ab19603ae6` and did not acquire. Screenshots are in this directory.

## Capture e30633d4-bce1-48b8-8e29-21ab19603ae6

RX USB `54CE026242`. 16380 samples at 16 MS/s. CRC `d78fb3d2`. FFT 8192, Hann, resolution 1953.125 Hz. Peak −7921875 Hz, bin 4136, relative dB −5.751440035218795. The peak is that FFT bin. It is not 2412 MHz and it is not a transmitter setting.

The constellation I and Q arrays are the same objects as the I/Q view and have 16380 samples. Modulation is null. I Spectrum and Q Spectrum use the same capture id. Their peaks, −7486328.125 Hz and −7921875 Hz, are FFTs of one real component with the other held at 0. They are not new captures.

Symbols: NOT_IMPLEMENTED, no rows. Every result-summary value is null. Statuses: EVM and MER REQUIRES_VSA_MODEL, phase and magnitude error REQUIRES_REFERENCE, carrier frequency error REQUIRES_VSA_MODEL, I/Q offset NOT_IMPLEMENTED, I/Q imbalance, gain imbalance, and quadrature error REQUIRES_REFERENCE, power UNKNOWN. Absolute RF, dBm, and EIRP stay UNKNOWN. PHY stays NOT_PROVEN.

## Loopback

The loopback path was run again after the view change. The first `.89` TX (`54CE025095`) to `.88` RX (`54CE026242`) returned `ERR incomplete`, no capture, verdict FAIL. The repeat passed.

| Direction | Capture | Samples | Fs | CRC | FFT | Peak | Verdict |
|---|---|---|---|---|---|---|---|
| `54CE025095` TX → `54CE026242` RX, first | none | none | none | none | none | none | FAIL `ERR incomplete` |
| `54CE025095` TX → `54CE026242` RX, repeat | `5eb2f0bf-b8f5-4f16-baa9-50a86e4050cc` | 16380 | 16 MS/s | `e872bbdd` | 8192 Hann, 1953.125 Hz | 998046.875 Hz, bin 511 | PASS |
| `54CE026242` TX → `54CE025095` RX | `dc34bdcb-0506-493c-82cf-d981b47f35ad` | 16380 | 16 MS/s | `7661c24c` | 8192 Hann, 1953.125 Hz | 1003906.25 Hz, bin 514 | PASS |

Absolute RF, dBm, and EIRP stay UNKNOWN on those runs. PHY stays NOT_PROVEN.
