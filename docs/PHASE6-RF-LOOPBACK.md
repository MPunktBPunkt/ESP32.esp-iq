# Phase 6 — Kontrollierter RF-Loopback und RX/TX-Korrelation

Status: **PASS with documented limits**  
Date: 2026-11-29  
RX firmware: esp-iq **0.3.0** (CAP16/IQTX unchanged)  
Audits: **A-2026-125** (esp-iq) · **A-2026-123** (TX claims updated, not over-claimed)

## Verdict

| Goal | Result |
|------|--------|
| Controlled RF → CAP16 energy correlation | **PASS** (classic-ESP32 SoftAP ON/OFF) |
| Independent RX via proven IQTX remote path | **PASS** |
| S3 Polar / Wi-Fi Tone / Raw-IQ TX on lab DUT | **UNKNOWN / still HYPOTHESIS** (no 2nd S3) |
| Absolute RF LO mapping / dBm | **UNKNOWN** |
| Single-bin CW tone TX→RX peak lock | **not achieved** (SoftAP = OFDM, not CW) |

## Lab inventory (FACT)

| Asset | Role |
|-------|------|
| ESP32-S3 `.88` (`68:b6:b3:29:33:9c`) | **RX only** — esp-iq 0.3.0 CAP16 + IQTX :8745 |
| Classic ESP32 on `/dev/ttyUSB0` (`c8:c9:a3:cb:7b:08`) | **External SoftAP TX DUT** |
| ESP32 `.87` bt-analyzer | Not used as TX (production workload) |
| Fritzbox nearby | Ambient Wi-Fi; RSSI on `.88` ≈ −21 dBm |
| Prebuilt S3 Wi-Fi Tone / Polar bins in A-2026-123 desk | Available in tree; **no second S3** to flash |

**Boundary:** TX is **not** integrated into ESP32.esp-iq. SoftAP sketch lives under `lab/softap-rf-source/` as an external lab DUT.

## Why not S3 tone TX first

A-2026-123 preferred path: 2nd S3 + `ESP32SDR` `TXTONE` / polar / raw-IQ.  
Only one S3 (`.88`) is present; flashing TX onto `.88` would destroy the proven RX/IQTX instrument.  
Per Phase-6 rules: do not invent RF success from register done-bits; do not treat self-TX/RX on one board as proof.

Fallback used: **controllable SoftAP RF** (known Wi-Fi channel MHz) → near-field OTA → `.88` CAP16 → IQTX → IQCAP/FFT.

## Coupling

| Item | Value |
|------|-------|
| Type | Near-field OTA (boards adjacent) |
| Conducted / attenuator | **not used** (UNKNOWN attenuation) |
| TX | SoftAP `espiq-lab-tx`, channels 1/6/11 |
| RX | `.88` IQTX CAP 4096 @ 80 MS/s, `set_chanfreq` metadata = channel MHz |

## Measured results (FACT)

Evidence: `docs/evidence/phase6/loopback/loopback_summary.json`

### ON/OFF energy (matched RX tune)

| SoftAP ch | TX MHz | RMS OFF | RMS ON | ΔRMS | Energy↑ |
|-----------|--------|---------|--------|------|---------|
| 1 | 2412 | 6.88 | **55.12** | +48.2 | **yes** |
| 6 | 2437 | 17.73 | **30.83** | +13.1 | **yes** |
| 11 | 2462 | 13.66 | 4.19 | −9.5 | no (this run) |

⇒ At least two controlled channel points show **clear RX energy increase when SoftAP is ON**.

### RX tune sweep (SoftAP fixed ch1 / 2412)

RMS by RX tune metadata: 2412≈21.9 · 2437≈17.4 · 2442≈17.4 · 2462≈5.9 · 2472≈12.9  
Matched tune is among the strongest — **INFERENCE:** RX energy correlates with Wi-Fi channel RF presence; **not** a calibrated LO formula.

### Repeatability N=10 (SoftAP ON, tune 2412)

| Metric | Value |
|--------|-------|
| RMS mean / stdev | 24.5 / 12.3 (high variance — OFDM + ambient + AGC) |
| I/Q AC ratio mean | ≈ 1.04 |
| DC mag mean | ≈ 3.0 |
| Dominant peak Hz | **not stable** (spread across bins) |

Peak-frequency stability **fails** for OFDM SoftAP (expected). RMS ON/OFF remains the primary FACT.

### Remote path

All captures via **IQTX TCP :8745** → IQCAP → existing `iq_quality` / waterfall. CAP16 payload path unchanged.

## Classification

| Statement | Class |
|-----------|-------|
| SoftAP TX channel frequency configured (e.g. 2412 MHz) | FACT |
| RX complex RMS rises when SoftAP ON (ch1, ch6) | FACT |
| Captures delivered over IQTX with CRC | FACT |
| CAP16 observes real 2.4 GHz Wi-Fi energy | **INFERENCE** (strong, multi-point ON/OFF) |
| Exact LO: `f_RF = f_tune + f_bb` | **UNKNOWN** |
| dBm / absolute level | **UNKNOWN** |
| S3 Polar TX on `.88` (C-TX-001) | still **HYPOTHESIS** |
| S3 Wi-Fi Tone TX on `.88` (C-TX-002) | still **HYPOTHESIS** |
| S3 TX verified by independent S3 RX (C-TX-003) | still **HYPOTHESIS** |
| Raw-I/Q playback radiates RF (C-TX-005) | still **HYPOTHESIS** |
| Register/DAC done-bit ⇒ RF | **REJECTED** as proof |

## A-2026-123 impact

No S3 TX contract elevated to FACT. Evidence of **independent CAP16 RX observing external RF** is recorded as supporting context for future C-TX-003 once an S3 TX DUT exists. Conflict C-TX-012 / A121 not silently rewritten.

## Reproduce

```bash
# TX DUT (classic ESP32)
arduino-cli compile --fqbn esp32:esp32:esp32 lab/softap-rf-source/softap_rf_source
arduino-cli upload -p /dev/ttyUSB0 --fqbn esp32:esp32:esp32 --input-dir <build>

# Loopback gate (RX .88 must run esp-iq 0.3.0+)
python3 tools/iq_loopback_gate.py --tx-port /dev/ttyUSB0 --out docs/evidence/phase6/loopback
```

## Next (explicitly out of scope here)

1. Second ESP32-S3 + ESP32SDR `TXTONE` / polar for true CW tone loopback  
2. Conducted path with attenuator  
3. Only then BLE IQ TX → CAP16 → GFSK

## Acceptance mapping

- [x] Controlled RF source exercised (SoftAP; not S3 CW)  
- [x] Independent RX sees correlated energy (not register bits)  
- [x] N≥10 RX captures via IQTX  
- [x] Peak Hz stability documented as **not** met for OFDM  
- [x] Coupling documented (OTA near-field)  
- [x] Multi-channel ON/OFF + RX tune sweep  
- [x] DC / I/Q / image recorded  
- [x] A-2026-123 + A-2026-125 updated without over-claim  
- [x] Commit / push  
