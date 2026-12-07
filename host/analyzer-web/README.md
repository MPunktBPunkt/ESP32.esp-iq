# ESP32 IQ Analyzer — Web

RX and TX product view for firmware 0.4.0. Absolute RF and TX power stay UNKNOWN. Choose a device by USB serial. The ACM index is not an identity.

```bash
cd /home/martin/projects/esp-iq
.venv-lab/bin/python host/analyzer-web/server.py --host 0.0.0.0 --port 8746
```

Open `http://<host-ip>:8746/`

- Live CAP16 uses the selected device and the visible sample count, rate, and RF label
- TX uses the same device session: Status, Config, Load, Release radio, Start, Stop
- Reconnect closes the session. The next command boots the device. After Release, RX on the open session can return `not_ready` until that boot
- The only built-in waveform is a host-generated 1 MHz IQ10 tone at 40 MS/s. Amplitude is an IQ count, not dBm
- Rate 80 is sent only so the firmware can answer `ERR bad_rate`
- Loopback runs one direction: the TX port stays open while the RX port captures CAP16. The filled spectrum is the FFT of that capture, on a baseband MHz axis. Absolute RF, dBm and EIRP stay UNKNOWN
- Evidence shows the boot line, the last command, and the stored loopback spectra. Image SHA and MAC are not reported by the device
- BB trust is separate from Absolute RF: UNKNOWN
- 16-QAM and characterization stay under Research
