# Instrument UI on the existing CAP16 chain

Host page after esp-iq `a139b8a`, exercised on 2026-12-07. Firmware stayed 0.4.0 and was not flashed. esp-capability stayed `ae7d2cb`.

The spectrum page calls `POST /api/spectrum/acquire`. That is one CAP16, then `iqviz.spectrum` of those samples: 8192 bins, Hann, resolution 1953.125 Hz, from -8000000 Hz to 7998046.875 Hz. Center and span only crop that drawing. The command label 2412 is still sent and is not the axis.

Absolute RF, dBm and EIRP stay UNKNOWN. PHY stays NOT_PROVEN.

Single burst is NOT_IMPLEMENTED. `TX START` repeats the loaded block until `TX STOP`. Power and hardware trigger are NOT_IMPLEMENTED on this acquire. Free run takes the window immediately.

Browser click and a resized viewport: NOT_TESTED. This host has no browser. The layout stacks the settings under the plot below 860 px in CSS.

## Spectrum, .88, no transmitter running

| Capture | Time role | Samples | Fs | CRC | Peak | Bin |
|---|---|---|---|---|---|---|
| `1dcc99c7-b38a-47a4-9ab8-932b1c7c0884` | first window | 16380 | 16000000 | `e1aaded2` | -7337890.625 Hz | 4435 |
| `4704ac51-0079-4f81-908a-7cd301caa9d3` | second window | 16380 | 16000000 | `fe672114` | 1158203.125 Hz | 593 |

The two ids differ, so the second window is a new capture. The peak is the strongest FFT bin with `|f| >= 200 kHz`. With no tone on the air, that bin is whatever the receiver recorded. It is not a drawn 1 MHz marker.

## Signal generator, .89

`TX CONFIG` channel label 1 at 40 MS/s, load of the 1 MHz IQ10 tone, 2560 words, amplitude 400, CRC `96d8d611`, radio release, then `STARTED`. Status while running: `state=playing running=1`. Then `STOPPED running=0 radio_owner=tx state=stopped`.

## Loopback

| Direction | Capture | Samples | CRC | Peak | Bin |
|---|---|---|---|---|---|
| `.89` TX → `.88` RX | `23e227bc-1444-44a0-9c81-2b9804117fed` | 16380 | `9e83b79c` | 1000000 Hz | 512 |
| `.88` TX → `.89` RX | `273afad4-ec3d-409b-b36b-e7ac227f0ef1` | 16380 | `ecea4c4d` | 1000000 Hz | 512 |

Both peaks are the frequency stored at FFT bin 512. Both verdicts are PASS. TX was stopped after each direction.
