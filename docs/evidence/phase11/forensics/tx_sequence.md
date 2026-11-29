# Phase 11.1 — Successful TX path sequence (research/iq-tx / esp32-iq-tx S3)

Source of truth: `desk/esp32-iq-tx/firmware/src/targets/esp32s3.c` + Phase 9/10 lab.

## Buffer / format

| Item | Value | Class |
|------|-------|-------|
| SRAM base | `0x3fcd0000` … `0x3fce0000` (64 KiB region reserved) | FACT — Source |
| Max samples | 16128 complex words; loop align 256 | FACT — Source |
| Word format | I10[9:0] \| Q10[19:10]<<10; upper12 must be 0 | FACT — Source (`iq_tx_pack` / load validate) |
| Host staging | UART → DRAM `calloc` → CPU copy to SRAM | FACT — Lab harness |

## Registers

| Addr | Role | Class |
|------|------|-------|
| `0x600c101c` OWNER | idle = upper\|0; play = idle\|4 | FACT — Source |
| `0x60033d5c` ADC | written 0 during TX | FACT — Source |
| `0x60033d64` PLAY | count[13:0]; bits27:20=count&255; BIT19 loop; BIT15=80M; BIT31 run | FACT — Source |
| `0x60006040/044/04c` | BIT18 clear = NCO tone generators off | FACT — Source + Lab (P9/P11) |

## Init sequence (`iq_backend_init`)

1. `esp_wifi_init` → STA → start → PS_NONE → stop → deinit  
2. `esp_wifi_power_domain_on`  
3. `periph_module_enable(PERIPH_WIFI_MODULE)`  
4. `esp_phy_enable(PHY_MODEM_WIFI)`  
5. `esp_phy_rftest_config(1)` / `esp_phy_rftest_init()`  
6. `esp_phy_tx_contin_en(false)` / `esp_phy_cbw40m_en(false)`  
7. Capture `owner_idle`, call `iq_backend_stop`

Class: **FACT — Source**. Necessity of full Wi‑Fi start/stop vs thinner PHY-only bring-up: **UNKNOWN** (not A/B-omitted).

## Start sequence (`iq_backend_start`)

```text
set_chanfreq(2412+5*(ch-1), 0)          # ROM
stop_tx_tone(0)
rom_pbus_debugmode()
rom_set_txclk_en(1)
rom_dac_rate_set(1=40M / 0=80M)
rom_pbus_xpd_tx_on(0, 128)
rom_set_rxclk_en(1)
rom_set_loopback_gain(...); loopback_mode_en(1)
force_txon_mode(1, 0, 10); delay 20us
loopback_mode_en(0)
esp_phy_wifi_tx_tone(1, ch, backoff)    # CW/PA prep  — Espressif PHY
rom_set_txclk_en(1); rom_set_rxclk_en(0); rom_dac_rate_set(...)
[OPTIONAL] REG_CLR_BIT NCO ×3 @ 40/44/4c bit18
ADC=0; PLAY=0
OWNER = idle|4
PLAY = count | (count&255)<<20 | BIT(19) [| BIT(15)]
fence
PLAY |= BIT(31)                         # run
```

| Step | Class |
|------|-------|
| Order as coded | FACT — Source |
| NCO clear required for IQ→RF | FACT — Lab P9/P11 |
| Tone prep required | FACT — Source always calls; omit = UNKNOWN |
| BIT19 = HW loop of preloaded buffer | FACT — Source; matches P10 long HOLD |
| Timing between steps | FACT — Source (`delay_us(20)`); finer timing UNKNOWN |

## Stop sequence

PLAY=0; ADC=0; stop_tx_tone; force_txon off; loopback off; xpd tx/rx off; clocks off; pbus workmode; OWNER idle.

## Continuous / DMA

| Claim | Class |
|-------|-------|
| No GDMA on this S3 path | FACT — Source (CPU copy + PLAY MMIO) |
| BIT19 loops same SRAM contents | FACT — Source |
| MCU re-HOLD for multi-burst | FACT — Lab P10/P11 |
| Continuous new-sample stream | NOT present / REJECTED for this path (code + P10) |
