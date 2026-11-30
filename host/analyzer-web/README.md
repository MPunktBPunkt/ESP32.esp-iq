# ESP32 IQ Analyzer — Web V0

Architecture-validation UI for Phase 14 (not a full VSA).

```bash
cd /home/martin/projects/esp-iq
.venv-lab/bin/python host/analyzer-web/server.py --host 0.0.0.0 --port 8746
```

Open `http://<host-ip>:8746/`

Default IQCAP: `docs/evidence/phase3/iqcap/capture_A_4096_80Msps.iqcap`

Demonstrates: offline IQCAP load, shared SelectionRange, Burst Explorer → Spectrum / I/Q / Constellation linking.
