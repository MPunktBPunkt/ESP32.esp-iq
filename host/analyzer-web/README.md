# ESP32-S3 analyzer

A bench page for firmware 0.4.2. One board captures CAP16. Another can play a loaded IQ10 block. The drawing is baseband. Absolute RF, dBm, and EIRP stay unknown. The device checkbox chooses whether a measurement may suspend station Wi-Fi. Stopping a transmission sends `TX STOP` and then `TX RADIO restore`. The serial session stays open.

```bash
cd /home/martin/projects/esp-iq
.venv-lab/bin/python host/analyzer-web/server.py --host 0.0.0.0 --port 8746
```

Open `http://<host-ip>:8746/`. A device in the list is a USB serial number. READ opens that port and shows the firmware from the boot banner. Opening the port restarts the board. The ACM index is not an identity.

## Spectrum

Pick a Wi-Fi channel, then press ACQUIRE.

Channels are CH1 through CH13, the labels 2412 MHz through 2472 MHz. The page sends that label with `IQ CFG` and then CAP16. It does not accept an arbitrary center frequency, and it does not start a capture when the channel changes. Changing the channel clears the trace, so averages and holds from the previous label are not mixed in.

The curve can be Normal, an average of linear FFT power, max hold, or min hold. Single Average clears the trace and takes the selected number of captures. Continuous repeats until STOP.

VBW smooths only the drawn spectrum. Off leaves the trace as it is. Low, medium, and high average 3, 7, and 15 displayed bins. The capture, the I/Q samples, the constellation, and the CRC stay the same. The peak marker sits on the curve you see.

View center and span crop that drawing. They do not tune the radio.

Constellation is the I/Q scatter of the last capture. It names no modulation. I/Q is those samples against time. Symbols and the VSA figures are not measured.

There is no I/Q filter. BLE and Zigbee channel presets are not on this page: the product tune path does not expose that control.

## Signal generator

TRANSMIT loads an IQ10 block and the firmware repeats it until STOP TRANSMISSION. The channel control is a label, CH1 through CH13. The RF carrier stays unknown. The tone box is the frequency inside the IQ words at 40 MS/s, not a carrier entry. Amplitude is a count, not dBm. A single burst is not implemented.

## Loopback

One direction per run. The page draws the CAP16 FFT of that capture. Absolute RF stays unknown.
