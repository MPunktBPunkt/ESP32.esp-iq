# Product spectrum from the CAP16 FFT

Host loopback on 2026-12-07. Firmware stayed 0.4.0 and was not flashed. esp-capability was not changed.

The filled curve is `iqviz.spectrum` of the received CAP16 I/Q: 8192 bins, Hann, 16 MS/s, resolution 1953.125 Hz. The series runs from -8000000 Hz to 7998046.875 Hz. The peak is the strongest bin with `|f| >= 200 kHz`. It is an entry in that series. The page axis is baseband MHz. The CAP16 label 2412 is the command, not the scale.

Absolute RF, dBm and EIRP stay UNKNOWN. PHY stays NOT_PROVEN.

Browser click: NOT_TESTED. No browser is installed on this host. The HTTP route returned the arrays the page draws. The PNG files in this directory are drawings of those arrays, not screenshots.

## Passes

| Direction | Time | Capture | Samples | Fs | CRC | Peak | FFT bin |
|---|---|---|---|---|---|---|---|
| `.89` TX → `.88` RX | 2026-12-07T06:08:49Z | `4fa54cb4-6231-4ac2-9a91-601a5882aa32` | 16380 | 16000000 | `b6fce15f` | 1000000 Hz | 512 |
| `.88` TX → `.89` RX | 2026-12-07T06:10:02Z | `c0daf147-79ba-498c-b9a6-aeb2f8e760c8` | 16380 | 16000000 | `04688c4a` | 1003906.25 Hz | 514 |

TX for both: IQ10 host tone, 2560 words, amplitude 400 counts, 40 MS/s, channel label 1, tone CRC `96d8d611`, NCO clear forced. Start line `freq_abs=UNKNOWN power_dbm=UNKNOWN`. Stop line `STOPPED running=0 radio_owner=tx state=stopped`.

`.89` is USB `54CE025095`. `.88` is USB `54CE026242`.

On `.89` → `.88` the plotted bin is 0 dB and the neighbors are about -1.56 dB and -10.85 dB. That peak lands on 1000000 Hz, which is one FFT bin, not a copy of the tone constant into the graph. On `.88` → `.89` the peak is 1003906.25 Hz, two bins above 1000000 Hz. Its neighbors are about -2.27 dB and -10.33 dB. Relative dB is the normalized FFT. It is not dBm.

The same function, on the A-2026-178 bytes for `.89` → `.88`, still returns 998046.875 Hz, bin 511, CRC `6ba1d8ba`. That file was not rewritten into this directory.

## Missed reply

`.88` TX → `.89` RX at 2026-12-07T06:09:12Z returned `no product reply`. TX had started and was stopped. There is no capture and no spectrum for that attempt. The repeat at 06:10:02Z is the pass above. The miss is not a spectrum.

## Where the arrays are

`docs/evidence/loopback-web/latest.json` keeps both full 8192-bin series. The iqcap copies in this directory are the samples. `report.json` is the short record.
