# ESP32 IQ Analyzer — Web

RX and TX product view for firmware 0.4.0. Absolute RF and TX power stay UNKNOWN. A device in the list is a connected USB serial. The list does not open the port. READ opens that port, waits for the boot banner, and shows the reported firmware next to the version in ProjectConfig.h. The ACM index is not an identity. Opening the port restarts that board.

```bash
cd /home/martin/projects/esp-iq
.venv-lab/bin/python host/analyzer-web/server.py --host 0.0.0.0 --port 8746
```

Open `http://<host-ip>:8746/`

- Spectrum is the main instrument and the default view. ACQUIRE takes one CAP16 and builds one analysis of those samples. Spectrum, Constellation, and I/Q then read that analysis. Changing the view does not capture again. The spectrum curve can be Normal, an average of linear FFT power, max hold, or min hold. Single Average clears the trace and takes the selected number of captures. Constellation and I/Q stay the last capture. No I/Q filter is implemented. The Y axis is relative dB of that FFT, not dBm. Continuous repeats the capture until STOP. View center 0 is baseband and center/span only crop the drawing. The mix-down command is the CAP16 label, Wi-Fi channel 1 at 2412 MHz. Absolute RF stays UNKNOWN. Constellation is the I/Q scatter of the same samples and does not name a modulation. Symbols and the VSA result figures are not measured
- The signal generator TRANSMIT loads an IQ10 block and repeats it until STOP TRANSMISSION. A one-buffer burst is not a product command. The tone frequency is inside the IQ words at 40 MS/s
- Loopback runs one direction and draws the CAP16 FFT
- Diagnostics holds identity, the command label, and stored loopback spectra. Image SHA and MAC are not reported by the device
- BB trust is separate from Absolute RF: UNKNOWN
- 16-QAM and characterization stay under Research
