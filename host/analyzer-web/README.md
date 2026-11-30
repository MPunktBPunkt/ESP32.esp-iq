# ESP32 IQ Analyzer — Web (Phase 15)

Live + offline Analyzer UI on Capture Model + A-127 trust gate.

```bash
cd /home/martin/projects/esp-iq
.venv-lab/bin/python host/analyzer-web/server.py --host 0.0.0.0 --port 8746 --rx-port /dev/ttyACM0
```

Open `http://<host-ip>:8746/`

- Load IQCAP / Live CAP16 / Freeze / Export IQCAP
- Trust badge: TRUSTED | VISIBLE_NOT_TRUSTED | INVALID_SATURATED
- Trusted BB guides ±5 MHz (A-2026-127)
