# ESP32 IQ Analyzer — Web

RX product view. Absolute RF stays UNKNOWN. Choose a device by USB serial. The ACM index is not an identity.

```bash
cd /home/martin/projects/esp-iq
.venv-lab/bin/python host/analyzer-web/server.py --host 0.0.0.0 --port 8746
```

Open `http://<host-ip>:8746/`

- Live CAP16 uses the selected device and the visible sample count, rate, and RF label
- BB trust is separate from Absolute RF: UNKNOWN
- 16-QAM and characterization stay under Research
