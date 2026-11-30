# Lab patch note — TX `FREQ` / `CH` retune (2026-11-30)

The UART harness `nco_iq_tx_main.c` now calls:

- `iq_tx_set_channel(ch)` on `CH n`
- `iq_tx_set_rf_mhz(mhz)` on `FREQ <mhz>` (0 clears override)

These APIs were added in the local desk clone of `esp32-iq-tx` firmware
(`technology-audit/.../desk/esp32-iq-tx/firmware`, gitignored desk tree):

- `iq_backend_set_channel` / `iq_backend_set_rf_mhz`
- `iq_backend_start` uses `rf_mhz_override ?: (2412+5*(ch-1))` for `set_chanfreq`

Flashed to `.89` for the CW RF amplitude campaign. Rebuild:

```bash
. .deps/esp-idf/export.sh
cd lab/nco_iq_tx_idf && idf.py -p /dev/ttyACM2 flash
```
