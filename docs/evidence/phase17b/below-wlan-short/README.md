# Below-WLAN short probe (2026-12-01)

Safe programmable lower bound remains **2412 MHz (CH1)**.

Short `FREQ` sweep just below that edge with RX LO clamped to 2412 and BB CW +2 MHz.

## Reading

| Claim | Status |
|-------|--------|
| API accepts FREQ &lt; 2412 | FACT (`OK freq=…`) |
| Energy appears in ESP RX @2412 window for some below-WLAN labels | FACT (OK / strong proxy) |
| Absolute RF carrier equals FREQ label below 2412 | **NOT proven** (same caveat as Phase 17B OOB) |
| Wi-Fi tone-prep / LO may keep radiation near 2.4 GHz | HYPOTHESIS — consistent with these points |

Control `FREQ=2412` was unstable this run (attempts: FREQUENCY_ERROR → RX_SATURATION → OK). Do not over-read the control alone.

See `summary.json`.
