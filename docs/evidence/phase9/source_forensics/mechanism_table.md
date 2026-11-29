# Phase 9 — Source forensics: ESP32SDR vs research/iq-tx

Classification legend: **FACT – Source Code** | **FACT – Lab** | **INFERENCE** | **HYPOTHESIS** | **UNKNOWN** | **CONFLICT**

Phase-8 Lab baseline (ESP32SDR/TXDMA on `.89`→`.88`) is preserved and not re-litigated here.

| Mechanismus | ESP32SDR (`TXLOAD`/`TXDMA`) | research/iq-tx (`esp32-iq-tx`) | Class |
|-------------|----------------------------|--------------------------------|-------|
| IQ buffer | Host int8 → expand into `IQ_BUFFER` / bank @ `0x3FCD0000` | Host IQ10 words copied to SRAM `@0x3fcd0000` (`SRAM_BASE`) | FACT – Source Code |
| Packing | layout=1: `I10=(I8*4)&0x3FF`, `Q10=(Q8*4)&0x3FF`, word=`I10\|(Q10<<10)` | `iq_tx_pack`: `I10[9:0] \| Q10[19:10]<<10`; upper12=0 | FACT – Source Code |
| grant / OWNER | Used in SDR path (owner reg family `0x600C101C`) | `OWNER 0x600c101c`: idle then `owner_idle\|4` before PLAY | FACT – Source Code |
| dactrig / PLAY | GDMA DAC replay after `prepare_tx` (TXDMA) | Direct `PLAY @0x60033d64` (+ `ADC @0x60033d5c`); vendor dactrig family | FACT – Source Code |
| NCO clear | **Not** in ESP32SDR TXDMA bring-up examined in Phase 8 | Clears bit18 at `0x60006040/044/04c` after `esp_phy_wifi_tx_tone` prep (lab A/B skippable) | FACT – Source Code |
| NCO registers | Unknown/unused on Phase-8 path | Same three regs; author: leave enabled → CW may dominate | FACT – Source Code (regs); INFERENCE (CW dominate) |
| sequence | `TXLOAD` → `TXDMA`: `prepare_tx` keys tone + GDMA play | `iq_tx_init` Wi‑Fi/PHY rftest → `load` → `start`: chanfreq, pbus, tone prep, **NCO clear**, grant, PLAY run bit | FACT – Source Code |
| hold/loop | `TXDMA <ms>` software hold then stop | `iq_tx_start_loop` + host `HOLD <ms>` then `iq_tx_stop`; HW periodic = S31 only | FACT – Source Code |
| RF keying | `esp_phy_wifi_tx_tone` inside `prepare_tx` (PA) | Same factory tone prep then NCO disable (intended) | FACT – Source Code |
| timing / rate | Phase-8 assumed 80 MS/s (clock_arg path) | `rom_dac_rate_set` + PLAY bit15; default 40 Msps (40/80 selectable) | FACT – Source Code (API); INFERENCE (RF Fs) |
| IQ accepted | YES on `.89` | Expected (same load API family) | FACT – Lab (ESP32SDR); HYPOTHESIS until Phase-9 load |
| TXDMA/PLAY runs | YES | Expected via PLAY done/run bits | FACT – Lab (ESP32SDR); HYPOTHESIS until Phase-9 |
| RF energy | YES (PA / TXTONE-like) | Author claim after NCO clear | FACT – Lab (ESP32SDR); HYPOTHESIS (iq-tx own lab) |
| IQ-dependent RF peak | **NOT OBSERVED** (Phase 8) | Author Phase-A sidebands after NCO clear | FACT – Lab (neg. ESP32SDR); HYPOTHESIS (iq-tx) |

## Minimal research/iq-tx sequence (code)

```text
iq_backend_init
  wifi init/start/stop/deinit → power domain → phy enable → rftest
iq_backend_load
  OWNER idle; copy words → 0x3fcd0000
iq_backend_start
  set_chanfreq
  pbus debug / txclk / dac_rate / xpd_tx
  loopback gain dance
  force_txon_mode
  esp_phy_wifi_tx_tone(1, ch, backoff)     # CW prep
  NCO bit18 CLR ×3 @ 0x60006040/44/4c     # research essential step
  ADC=0; PLAY=0
  OWNER |= 4
  PLAY = count | (count&255)<<20 | BIT(19) [| BIT(15) if 80M]
  PLAY |= BIT(31)                         # run
```

Sources: `desk/esp32-iq-tx/firmware/src/targets/esp32s3.c`, `iq_tx.h`, `docs/REGISTERS.md`.

## Phase-8 preservation

| Item | Status |
|------|--------|
| IQ accepted | FACT – Lab |
| TXDMA playback | FACT – Lab |
| RF energy | FACT – Lab |
| IQ-dependent RF | NOT OBSERVED |

Phase 9 tests a **different** bring-up (`dactrig`/NCO-clear), not a reinterpretation of Phase 8.
