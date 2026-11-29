# Phase 11.2 — ESP-IDF / FreeRTOS / MMIO / PHY boundary

Do not label a step “ESP-IDF” merely because the app is an IDF project.

| Function | ESP-IDF | FreeRTOS | Direct MMIO | Proprietary PHY/ROM | Own firmware |
|----------|---------|----------|-------------|---------------------|--------------|
| Boot / ROM | IDF startup | — | — | ROM | — |
| CPU/clock | IDF | — | — | — | sdkconfig |
| Heap | newlib/IDF | — | — | — | host `calloc` |
| PSRAM | IDF (optional) | — | — | — | **not used** on TX path |
| UART lab I/O | `driver/uart` | tasks/delay | — | — | command parser |
| Wi‑Fi init/start/stop/deinit | `esp_wifi_*` | — | — | wifi lib | `iq_backend_init` |
| Power domain / periph enable | `esp_wifi_power_domain_on`, `periph_module_enable` | — | — | — | init |
| PHY enable / rftest | `esp_phy_*` | — | — | **phy lib** | init |
| `esp_phy_wifi_tx_tone` | API | — | — | **phy lib** | start |
| `set_chanfreq`, `rom_pbus_*`, `rom_dac_rate_set`, `force_txon_mode`, `stop_tx_tone` | — | — | — | **ROM symbols** | start/stop |
| NCO bit18 clear | — | — | **REG_CLR_BIT** | — | start (optional flag) |
| OWNER / ADC / PLAY | — | — | **REG_READ/WRITE** | — | load/start/stop |
| IQ SRAM fill | — | — | CPU store to `0x3fcd0000` | — | load |
| HOLD timing | — | **`vTaskDelay`** | — | — | lab `HOLD` |
| Retrigger | — | delay between HOLDs | re-enter start | — | host / lab |

## Answers (boundary)

- **Q1:** The successful path is an **ESP-IDF application**, but the RF critical path is **PHY/ROM + direct MMIO**, not “IDF drivers” in the usual peripheral sense.
- **Q2 (IDF):** boot, Wi‑Fi/PHY C API wrappers, UART driver, heap, timers (`esp_timer` CRC wait).
- **Q3 (FreeRTOS):** UART task loop, `vTaskDelay` for HOLD duration only.
- **Q4 (MMIO):** OWNER, PLAY, ADC, NCO enable bits.
- **Q5 (PHY/RF):** `esp_phy_*`, `esp_phy_wifi_tx_tone`, and ROM `rom_pbus_*` / `force_txon_mode` / `set_chanfreq` / `rom_dac_rate_set`.

Class: table = **FACT — Source**; necessity of each PHY/ROM call individually = mostly **UNKNOWN** (not omitted in A/B).
