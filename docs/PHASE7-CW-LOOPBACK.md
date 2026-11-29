# Phase 7 — S3-TXTONE CW RF-Loopback charakterisieren

Status: **PASS with documented limits**  
Date: 2026-11-29  
RX: `.88` esp-iq **0.3.0** CAP16 (USB IqSerialLab)  
TX: `.89` ESP32SDR `TXTONE`  
Runner: `tools/cw_loopback.py` (uses `iq_quality` / `iqviz`)  
Evidence: `docs/evidence/phase7/cw-loopback/`

## Verdict

| Gate | Result |
|------|--------|
| CW-01 Energy / spectral lock N≥10 | **PASS** |
| CW-02 Stable CW peak | **PASS** (−30.000000 MHz BB, σ=0 on clean captures) |
| CW-03 Frequency sweep mapping | **PASS** — relative BB mapping **FACT** |
| CW-04 IQ quality plots + length | **PASS** |
| CW-05 Ambient (Fritzbox ch6) separation | **PASS** |
| CW-06 Existing analyzer stack | **PASS** |
| IQTX during TXTONE | **FAIL expected** (CW jams STA; use USB) |

## 7A — Facts checked (not assumed)

| Question | Finding |
|----------|---------|
| What does `.89` `FREQ` configure? | `frequency_mhz`; `TXTONE` keys `esp_phy_wifi_tx_tone(chan)` with `chan=(mhz−2412)/5+1` → CW snaps to **5 MHz Wi-Fi grid** |
| Absolute RF of tone? | **UNKNOWN** without external RF meter; only TX setting + relative BB peak |
| What does `.88` CAP16 tune? | Wi-Fi channel MHz only (`prepare_rx`; non-channel forced to 2412) |
| Sample rate | rateCode **0 → 80 MS/s** |
| Capture length | 256…**16380**; FFT uses `next_pow2_le` → 4096/8192 (16380→8192) |
| Δf | 80e6/4096 = **19531.25 Hz**; 80e6/8192 = **9765.625 Hz** |
| Why USB not IQTX? | Continuous CW jams STA; CAP16 also retunes radio — TCP drops |
| Stable CW path | **USB SerialLab** |

## Setup

```text
.89 ESP32SDR TXTONE  (/dev/ttyACM2 @ 2 Mbaud)
        │ RF near-field OTA
        ▼
.88 esp-iq CAP16     (/dev/ttyACM0 IqSerialLab)
        │
        ▼
Host: characterize + FFT plots
```

Primary peak-lock point: **TX 2412 MHz / RX 2442 MHz** → expected baseband **−30 MHz**.

## CW-02 Peak lock (N=10, 8192 @ 80 MS/s)

Clean (non-saturated) ON captures: **8/10** locked to exactly **−30 000 000 Hz** (σ=0, mapping error 0).  
Two captures hit RMS≈178 clip/AGC latch (excluded from peak stats).

Note: with large TX−RX offset, **total complex RMS can fall on ON** while the tone is clearly present as a spectral line — Gate CW-01 accepts spectral lock in offset mode.

## CW-03 Sweep (RX fixed 2442 MHz)

| TX MHz | Expected BB | Measured peak | Δ |
|--------|-------------|---------------|---|
| 2412 | −30 MHz | −30.000000 MHz | 0 |
| 2422 | −20 MHz | −20.000000 MHz | 0 |
| 2432 | −10 MHz | −10.000000 MHz | 0 |
| 2442 | 0 | ~0 (matched; near-DC) | — |
| 2462 | +20 MHz | +20.000000 MHz | 0 |

**Relative mapping FACT:** `f_bb ≈ (TX_MHz − RX_MHz) × 1e6`  
**Absolute RF frequency:** still **UNKNOWN**.

## CW-05 Ambient

Fritzbox observed on **ch6 / 2437 MHz**. OFF on 2437 often saturates (~177 RMS).  
Spectral separation: TX 2412 + RX 2437 → peak at **−25 MHz** (not AP energy at DC). Phase-6 2437 caveat confirmed; prefer 2412/2462 for matched RMS gates.

## CW-04 IQ signature (primary ON)

Plots: `primary_on_{time,scatter,spectrum}.png` + `primary_on.raw`

| Metric | Value |
|--------|-------|
| Image rejection (rel.) | ≈ **30.1 dB** (−30 MHz vs +30 MHz) |
| Length 4096 / 8192 / 16380 | peak stays −30 MHz, σ=0; 16380 does not refine beyond 8192 FFT |
| dBm | **UNKNOWN** |

## Distance (7J)

Not exercised (boards fixed). Relative amplitude vs range: **not measured**.

## Claims table

| Claim | Status | Evidence |
|-------|--------|----------|
| TXTONE erzeugt RF | **FACT** | Phase 6+7 ON/OFF + spectral lock |
| CAP16 erkennt TX-Energie | **FACT** | CW-01 / peak lock |
| CW-Peak im RX-Spectrum | **FACT** | CW-02 (−30 MHz, σ=0) |
| TX→RX Frequenzmapping (relativ) | **FACT** | CW-03 zero-error offset sweep |
| absolute RF-Frequenz | **UNKNOWN** | no SA / conducted reference |
| dBm | **UNKNOWN** | — |
| IQ Image Rejection (relativ) | **FACT** | ≈30 dB @ primary |
| Raw-IQ TX | **HYPOTHESIS** | A-2026-123 C-TX-005 |
| Polar TX | **HYPOTHESIS** | C-TX-001 |
| BLE PHY | **HYPOTHESIS / OPEN** | — |

### A-2026-123 scope (unchanged beyond TXTONE)

- **C-TX-002** FACT — Wi-Fi Tone on `.89`  
- **C-TX-003** FACT — independent `.88` CAP16 observes TXTONE RF (energy + spectral)  
- **C-TX-001 / C-TX-005 / C-TX-010 / C-TX-011** remain HYPOTHESIS  

## Reproduce

```bash
# .89 = ESP32SDR, .88 = esp-iq; ACM2/ACM0 bound into CT
python3 tools/cw_loopback.py \
  --tx-port /dev/ttyACM2 --rx-port /dev/ttyACM0 \
  --primary-tx-mhz 2412 --primary-rx-mhz 2442 \
  --samples 8192 --n 10 \
  --out docs/evidence/phase7/cw-loopback
```

## Architecture boundary

`ESP32.esp-iq` stays **RX-only**. `.89` remains the ESP32SDR TX DUT. No TX stack added to esp-iq.

## Next (Phase 8 decision input)

CW spectral loopback is strong enough to choose next:

1. **Raw-IQ TX** on `.89` → CAP16 (still HYPOTHESIS), or  
2. **BLE 1M IQ** → CAP16 → GFSK path  

Recommend deciding after a short polar/raw-IQ smoke *or* BLE IQ capture spike — not both in parallel.
