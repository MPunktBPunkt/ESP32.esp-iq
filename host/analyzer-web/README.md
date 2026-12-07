# ESP32 IQ Analyzer — Web

RX and TX product view for firmware 0.4.0. Absolute RF and TX power stay UNKNOWN. Choose a device by USB serial. The ACM index is not an identity.

```bash
cd /home/martin/projects/esp-iq
.venv-lab/bin/python host/analyzer-web/server.py --host 0.0.0.0 --port 8746
```

Open `http://<host-ip>:8746/`

- Spectrum is the main instrument. ACQUIRE takes one CAP16 and draws its FFT. Continuous repeats that window until STOP. Center and span only crop the drawing. Absolute RF stays UNKNOWN
- The signal generator TRANSMIT loads an IQ10 block and repeats it until STOP TRANSMISSION. A one-buffer burst is not a product command. The tone frequency is inside the IQ words at 40 MS/s
- Loopback runs one direction and draws the CAP16 FFT
- Diagnostics holds identity, the command label, and stored loopback spectra. Image SHA and MAC are not reported by the device
- BB trust is separate from Absolute RF: UNKNOWN
- 16-QAM and characterization stay under Research
