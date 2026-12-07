# Channel labels and display smoothing

Recorded 2026-12-07 on the product analyzer at `http://192.168.178.187:8746/`. Parent commit `69eb210`. Firmware stayed 0.4.0 and was not flashed. esp-capability stayed `ae7d2cb`.

The product tune path is a Wi-Fi channel label. `IQ CFG` accepts 2400..2484 and passes it to `set_chanfreq`. Channels 1..13 are the labels 2412, 2417, …, 2472 MHz. The page offers those thirteen and rejects anything else. A requested 2402 MHz returned HTTP 400 `channel` and was not clamped to 2412. Absolute RF stays UNKNOWN.

BLE and Zigbee presets are not on the page. The product serial path does not expose `set_rf_freq_offset`. An off-grid label such as 2405 MHz is not a separate tune: on this firmware `set_chanfreq(2405)` parks on the channel-1 word. Zigbee 2.4 GHz is channels 11..26. There is no Zigbee channel 7 in that raster.

## RX captures, USB 54CE026242

Every passing capture is 16380 samples at 16 MS/s, FFT 8192 Hann. `freq_abs` stays UNKNOWN.

| Tune | Capture | CRC | Trace | Peak |
|---|---|---|---|---|
| CH1, 2412 MHz label, Normal | `4459babb-ae5a-4f88-888a-467e487c4f89` | `d76e9f79` | count 1 | 1158203.125 Hz, bin 593, same as the capture |
| CH6, 2437 MHz label, Normal | `aec59446-3d31-4729-9492-2d5a405ad5a1` | `82b91ebe` | axis reset, count 1 | −5000000 Hz, bin 5632, same as the capture |
| CH11, 2462 MHz label, first try | none | none | not pushed | `ERR incomplete` |
| CH11, 2462 MHz label, repeat, Average | `459e2aa5-2393-4728-810f-36967dcb29a6` | `6aef4073` | 1/4 | 1255859.375 Hz, bin of that capture |
| CH1 again, same Average mode | `20884e82-88d0-4a05-9767-99672e1a524e` | `99b17995` | axis reset, count 1 | −7921875 Hz. The CH11 bins were not kept |
| CH11, Normal, after another incomplete try | `0797710b-eb03-48bf-9e0b-298c02cccb02` | `7e724d7a` | axis reset from CH1 | label 2462, channel 11 |
| CH11, Normal, same label again | `30fbd16f-4921-4a60-90d7-50aedc9efbaa` | `817229e8` | no axis reset | same label, trace continued |

Changing the channel posts `/api/trace/clear` and does not start a capture. The next capture is the one that measures the new label.

## Display smoothing

VBW is a moving average of the displayed relative-dB bins. Off is 1 bin and leaves the trace unchanged. Low, medium, and high use 3, 7, and 15 bins. Edges use the bins that exist. This is not the capture average, not an I/Q filter, and not an RF filter.

On capture `40164f34-e5ab-45dc-a7ce-9adccb25e605`, CRC `ed61da2c`, CH6, 16380 samples at 16 MS/s, VBW Off marked −5968750 Hz, bin 5136, the same peak as the capture. VBW Medium marked 1937500 Hz, bin 992. The capture id, the capture peak, the sample count, and the CRC stayed put. No second acquire was posted. Constellation and I/Q still showed that capture.

## TX, USB 54CE025095

READ reported firmware 0.4.0, match true. `TX CONFIG 6 40` returned `OK channel=6 rate_msps=40 fs_hz=40000000 freq_abs=UNKNOWN power_dbm=UNKNOWN`. Channel 37 was rejected before the board, HTTP 400 `channel`. The loaded block was 2560 IQ10 words, CRC `96d8d611`. `TX START` returned `STARTED n=2560 channel=6 rate_msps=40 nco_clear=forced freq_abs=UNKNOWN power_dbm=UNKNOWN`. `TX STOP` returned stopped. An idle `TX STATUS` then reported `channel=0` and `freq_abs=UNKNOWN`. The page shows that as no channel label. It does not invent a carrier.

Single burst stays NOT IMPLEMENTED. The tone box is the frequency inside the IQ words at 40 MS/s.

## Browser

Headless Chromium at 1280×900 and 390×844. READ showed `USB · FW 0.4.0`. Selecting CH6 updated the tune line to `Wi-Fi CH6 · 2437 MHz label. Absolute RF UNKNOWN`, cleared the trace, and posted no acquire. One ACQUIRE then showed `CH6 · 2437 MHz label`. VBW Medium changed the marked peak and posted no acquire. Constellation and I/Q kept capture `40164f34-e5ab-45dc-a7ce-9adccb25e605`. The generator page showed `RF carrier UNKNOWN` and `Single burst is NOT IMPLEMENTED`. No `/api/session/close` was posted. At 390 px the settings stayed under the plot.

## Loopback

Both directions passed on the first attempt after this change.

| Direction | Capture | CRC | Peak | Verdict |
|---|---|---|---|---|
| `54CE025095` TX → `54CE026242` RX | `ca779191-eb33-468d-97ba-8bdb5176fb93` | `b79f30ed` | 1003906.25 Hz, bin 514 | PASS |
| `54CE026242` TX → `54CE025095` RX | `e4bb8e59-0b45-43b2-b716-2da5717cd802` | `7d650603` | 998046.875 Hz, bin 511 | PASS |

Both are 16380 samples at 16 MS/s, FFT 8192 Hann. Absolute RF, dBm, and EIRP stay UNKNOWN. PHY stays NOT_PROVEN.

## Not claimed

A channel label is not a measured carrier. A baseband peak is not an absolute RF frequency. VBW does not improve RF quality. The I/Q filter remains NOT_IMPLEMENTED / FUTURE.
