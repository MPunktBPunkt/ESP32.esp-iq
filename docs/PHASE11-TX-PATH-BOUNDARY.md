# Phase 11 — Raw-IQ TX Path Boundary & Reproducible Bring-Up

Status: **PASS**  
Date: 2026-11-29  
TX: `.89` `lab/nco_iq_tx_idf` (= minimal lab harness around esp32-iq-tx)  
RX: `.88` CAP16 USB SerialLab (unchanged)  
Runner: `tools/nco_iq_bringup.py`  
Evidence: `docs/evidence/phase11/`  
Prior: Phase 9 PASS; Phase 10 PASS (`09b6ff3` / `554c2dc`)

## Research question

> Which initialization and register/hardware sequence is actually required for the ESP32-S3, after boot, to turn an IQ10 buffer into a reproducible RF burst — and where is the boundary between own firmware, ESP-IDF, FreeRTOS, MMIO, and Espressif PHY?

## Verdict (one line)

**Critical RF path = Espressif PHY/ROM bring-up + direct MMIO (OWNER/PLAY/NCO-clear) inside an IDF app; FreeRTOS only times HOLD; MCU RTS reset + multi-burst + NCO A/B reproduce; PSU power-cycle remains UNKNOWN; Continuous stream still not present.**

## 11.1 Sequence forensics

See `docs/evidence/phase11/forensics/tx_sequence.md`.

Minimal conceptual chain:

```text
BOOT (IDF)
 → wifi/phy bring-up (IDF API + phy lib + ROM)
 → LOAD IQ10 → 0x3fcd0000
 → START: chanfreq + pbus + force_txon + wifi_tx_tone
 → NCO bit18 CLR ×3 @ 0x60006040/44/4c
 → OWNER|4 ; PLAY count|BIT19|BIT31
 → HOLD (FreeRTOS delay while HW loops buffer)
 → STOP (PLAY=0 + tone/pbus teardown)
```

## 11.2 Boundary table

See `docs/evidence/phase11/forensics/idf_boundary.md`.

## 11.3 Minimal harness

**No new TX architecture.** `lab/nco_iq_tx_idf` is the minimal reproducible harness:

- UART @ 2 Mbaud: `INFO/LOAD/NCO/HOLD/STOP/PEEKNCO`
- Links `esp32-iq-tx` firmware component unchanged
- Not integrated into esp-iq (RX-only)

## 11.4 Cold-boot / restart lab

Evidence: `phase11_bringup_summary.json` (retry-hardened run).

| Test | Result | Class |
|------|--------|-------|
| A Hard reset (esptool RTS) → TX | **PASS** lock @ ~2.002 MHz | FACT — Lab (RESET, not PSU) |
| B Power cycle | **UNKNOWN** | no automated PSU cut |
| C Multi-burst same boot (×5) | **PASS** 5/5 lock | FACT — Lab |
| D Stop → TX again | **PASS** | FACT — Lab |
| E NCO on→off→on | **PASS** (OFF no digital lock) | FACT — Lab |
| F IQ f=2→3 MHz | **PASS** peaks track | FACT — Lab |
| G Same IQ, NCO A/B | **PASS** | FACT — Lab (confirms P9) |

## 11.5 Register dependency matrix

| Register/item | Required? | Function | Evidence |
|---------------|-----------|----------|----------|
| IQ SRAM `0x3fcd0000` | YES | Samples | FACT Source+Lab |
| OWNER `\|4` | YES | Grant playback | FACT Source |
| PLAY + BIT31 | YES | Start DAC replay | FACT Source+Lab |
| PLAY BIT19 | YES (this path) | HW loop buffer | FACT Source; omit untested |
| NCO bit18 clear ×3 | YES for IQ→RF | Disable CW NCOs | FACT Lab P9/P11 |
| `esp_phy_wifi_tx_tone` | YES (this path) | PA/CW prep | FACT Source; omit=UNKNOWN |
| rom_pbus / force_txon / dac_rate | YES (this path) | RF clocks/keying | FACT Source; omit=UNKNOWN |
| Wi‑Fi init cycle | YES (this init) | PHY bring-up precursor | FACT Source; thinner alt=UNKNOWN |
| GDMA | NO | — | FACT Source (unused) |
| Continuous refill | NO / absent | — | FACT Source+P10 |

Safe A/B performed: **NCO clear on/off** only. Omitting tone/pbus not attempted (recovery risk).

## 11.6 NCO model

**Important:** IQ baseband frequency is encoded in the **IQ samples**, not written as an NCO frequency word in this path.

| Topic | Result | Class |
|-------|--------|-------|
| What we clear | BIT18 enable on three tone-generator regs | FACT — Source |
| Effect | Without clear: CW/carrier-like RF; with clear: IQ sidebands | FACT — Lab |
| Digital tone model | \(f_\mathrm{bb}=f_\mathrm{IQ}\), \(F_s=40\,\mathrm{Msps}\) | FACT — generation + P10 fit |
| Measured mapping | \(f_\mathrm{meas}\approx f_\mathrm{IQ}\), R²≈0.999995, σ≈5 kHz | FACT — Phase 10 |
| NCO phase-accumulator width / programmed Δf | **UNKNOWN** (not programmed here) | UNKNOWN |
| Absolute RF Hz | **UNKNOWN** (no external RF ref) | UNKNOWN |

## 11.7 Continuous TX

| Observation | Class |
|-------------|-------|
| BIT19 loops preloaded SRAM | FACT — Source |
| MCU re-HOLD for new RF windows | FACT — P10/P11 |
| DMA ring / double-buffer / host stream | **Not present** in S3 backend | FACT — Source |
| Continuous 80 Msps new samples | **UNKNOWN as capability elsewhere; REJECTED for this path** | scoped |

## 11.8 ESP32SDR/TXDMA vs research/iq-tx

| | ESP32SDR TXDMA (P8) | research/iq-tx NCO (P9–11) |
|--|---------------------|----------------------------|
| IQ accept | FACT | FACT |
| Playback engine | GDMA + prepare_tx | PLAY MMIO dactrig family |
| NCO bit18 clear | **absent** in examined bring-up | **present** + Lab-causal |
| RF energy | FACT (PA/CW-like) | FACT |
| IQ-dependent BB peak | **NOT OBSERVED** | **FACT** |
| C-TX-013 | INFERENCE (carrier-like) | — |

**What TXDMA lacked (best current statement):** the verified **NCO-clear after tone prep + bank grant + PLAY** bring-up used by research/iq-tx — **INFERENCE** from code diff + P8 negative / P9 positive; not a full re-instrumentation of ESP32SDR.

## Answers Q1–Q12

| Q | Answer |
|---|--------|
| Q1 | Path runs **as an IDF app**, but RF-critical work is PHY/ROM + MMIO. |
| Q2 | Boot, Wi‑Fi/PHY C APIs, UART, heap, timers. |
| Q3 | HOLD delay / UART task only. |
| Q4 | OWNER, PLAY, ADC, NCO enable clears. |
| Q5 | Yes: `esp_phy_*`, `wifi_tx_tone`, ROM pbus/force_txon/chanfreq/dac_rate. |
| Q6 | Init PHY→LOAD IQ10→tone prep→NCO clear→PLAY→HOLD→STOP (harness above). |
| Q7 | **RTS hard reset: YES (FACT).** PSU power-cycle: **UNKNOWN**. |
| Q8 | See dependency matrix; NCO-clear + PLAY + buffer + tone prep (path-as-coded). |
| Q9 | Clears NCO **enables**; frequency is in IQ at Fs=40 Msps; abs RF UNKNOWN. |
| Q10 | TXDMA path lacked proven NCO-clear IQ bring-up → PA/CW only (P8). |
| Q11 | HW loop of buffer YES; continuous new-sample stream **not in this path**. |
| Q12 | Next: optional thinner PHY bring-up experiments **or** controlled GFSK/BLE research — only after accepting burst/re-HOLD limits. **No BLE in Phase 11.** |

## Claims

| Claim | Status |
|-------|--------|
| C-TX-005 | FACT scoped (unchanged) |
| C-TX-009 | FACT scoped re-HOLD (unchanged) |
| C-TX-014 | FACT NCO causal (unchanged) |
| C-TX-015 | **FACT** — TX critical path = PHY/ROM + MMIO inside IDF app; FreeRTOS not in RF datapath |
| C-TX-016 | **FACT** — reproducible after MCU hard reset + stop/restart; power-cycle UNKNOWN |
| Continuous stream | NOT CLAIMED |
| Absolute RF / dBm / BLE | UNKNOWN / OPEN |
