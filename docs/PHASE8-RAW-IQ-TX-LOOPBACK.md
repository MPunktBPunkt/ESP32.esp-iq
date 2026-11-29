# Phase 8 — Raw-IQ TX → RF → CAP16 RX Loopback

Status: **PARTIAL**  
Date: 2026-11-29  
TX: `.89` ESP32SDR `S3SDR-TX 7` (`TXLOAD`/`TXDMA`/`TXIQ8`)  
RX: `.88` esp-iq 0.3.0 CAP16 via USB IqSerialLab  
Runner: `tools/raw_iq_loopback.py`  
Evidence: `docs/evidence/phase8/raw-iq-loopback/`  
Prior: Phase 7 CW TXTONE PASS (`d48411e`)

## Research question

> Can the investigated ESP32-S3 Raw-IQ TX path accept a known IQ pattern, radiate RF, and be proven by independent `.88` CAP16?

## Verdict (one line)

**IQ vector accept + playback = FACT. RF energy during `TXDMA` = FACT (PA). Arbitrary-IQ spectral control on RF = not demonstrated → C-TX-005 stays non-FACT (PARTIAL chain).**

Break point:

```text
IQ8 upload ──FACT──► bank expand/play ──FACT──► prepare_tx PA key
                                              │
                                              ▼
                                         RF CW-like energy ──FACT──► .88 CAP16
                                              │
                              DAC IQ → RF sideband shaping ── NOT SEEN
```

## 8A — Context (checked, not assumed)

| Item | Status |
|------|--------|
| Phase 7 relative BB mapping | FACT (`f_bb≈(TX−RX)×1e6`) |
| ESP32SDR TXTONE RF | FACT (Phase 6/7) |
| ESP32SDR README on DAC replay | states DAC path **does not radiate** commanded IQ; retained for RE |
| A-2026-123 C-TX-004 | FACT (code): separate `dactrig`/playback family |
| A-2026-123 C-TX-005 | was HYPOTHESIS; Phase 8 does **not** elevate to FACT |
| research/iq-tx NCO-clear path | **not** the firmware on `.89` this run (ESP32SDR GDMA/`TXDMA`) |

### Packing used (code FACT)

| Field | Value |
|-------|-------|
| Host format | interleaved signed **int8** I,Q |
| Command | `TXLOAD <n> 1 <crc32>` → `READY` → bytes → `LOADED` |
| Expand | `I10=(I8*4)&0x3FF`, `Q10=(Q8*4)&0x3FF`, **layout=1** → `I10\|(Q10<<10)` |
| Play | `TXDMA <hold_ms>` → `prepare_tx()` keys `esp_phy_wifi_tx_tone` + GDMA DAC replay |
| Assumed DAC Fs | 80 MS/s (clock_arg path; rate INFERENCE from code) |

## Gates

### RAW-IQ-01 — vector accepted — **PASS / FACT**

- Tone A: N=4096, f=1 MHz, amp=80, phase=0  
- `READY 8192` / `LOADED 4096`  
- CRC `6a7d29ba`, sha256 in `tx_A_tone_1M.json`  
- `TXIQ8` oneshot also `TXDONE 4096 53` (accept-only; too short for CAP sync)

### RAW-IQ-02 — RF via `.88` — **PARTIAL**

Matched TX/RX 2412, N=10, hold 280 ms during `TXDMA`:

| Condition | typical RMS | spectral note |
|-----------|-------------|----------------|
| OFF | ~17 | ambient |
| TXTONE | ~98 | CW / DC-dominant |
| TXDMA + zero IQ | ~115 | RF up without IQ content |
| TXDMA + 1 MHz IQ | ~98–180 | energy up; **no stable ±1 MHz peak** |

Digital-tone lock (±1 MHz within ~3 bins): **not met**.

### Offset control (uses Phase-7 mapping)

TX 2412 / RX 2442 → expect CW at **−30 MHz**.

| Source | Observed peak |
|--------|----------------|
| TXTONE | **−30.000000 MHz** |
| TXDMA + 1 MHz IQ (nonsat) | **−30.000000 MHz** (same as CW) |
| Expected if IQ modulated | **−29 / −31 MHz** sidebands — **not seen** |

→ RF during `TXDMA` is explained by **PA keying** (`prepare_tx`/`TXTONE` engine), not by DAC IQ content.

### Variants / amplitude

- B (2 MHz), C (+90°): no expected digital peak lock  
- Amp 32/64/96: RMS changes do **not** show digital-tone tracking  

Negative controls: OFF; zero-IQ `TXDMA` (still RF).

## Claims table

| Claim | Status | Evidence |
|-------|--------|----------|
| Known IQ vector accepted by `.89` | **FACT** | RAW-IQ-01 |
| Playback/TXDMA executes | **FACT** | `TXDMA …` replies |
| RF energy while TXDMA active | **FACT** | CAP16 RMS vs OFF |
| RF = PA CW keying during TXDMA | **INFERENCE** (strong) | zero-IQ DMA + offset −30 MHz = TXTONE |
| Raw-IQ shapes RF spectrum (C-TX-005 full) | **HYPOTHESIS** (not FACT) | no ±f digital peak |
| Absolute RF Hz / dBm | **UNKNOWN** | — |
| Polar / BLE | **HYPOTHESIS** | out of scope |

### A-2026-123 impact

| Claim | Action |
|-------|--------|
| C-TX-004 | unchanged FACT (code) |
| C-TX-005 | **remains HYPOTHESIS** for arbitrary-IQ RF; add Lab note: ESP32SDR `TXDMA` shows PA RF only (**PARTIAL** chain) on `.89`→`.88` |
| C-TX-009 | unchanged |
| Do not treat TXTONE PASS as Raw-IQ PASS | reinforced |

## Reproduce

```bash
python3 tools/raw_iq_loopback.py \
  --tx-port /dev/ttyACM2 --rx-port /dev/ttyACM0 \
  --tx-mhz 2412 --rx-mhz 2412 \
  --n-rep 10 --hold-ms 280 \
  --out docs/evidence/phase8/raw-iq-loopback
```

## Architecture

`ESP32.esp-iq` stays **RX-only**. No TX code added. `.89` remains ESP32SDR research DUT.

## Next options (not done here)

1. Flash **research/iq-tx** / `esp32-iq-tx` (NCO clear / bank grant path) on `.89` and repeat RAW-IQ-02  
2. Or accept ESP32SDR Raw-IQ DAC path as **non-radiating for commanded IQ** (matches upstream README) and keep TXTONE as the working RF primitive  

Phase 8 success definition (digital IQ → expected FFT peak) is **not met**. The valuable result is a **localized failure**: accept/play/PA work; **IQ→RF spectral control does not** on this firmware path.
