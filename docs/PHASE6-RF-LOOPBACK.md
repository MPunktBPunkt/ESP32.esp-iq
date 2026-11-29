# Phase 6 — Kontrollierter RF-Loopback und RX/TX-Korrelation

Status: **PASS with documented limits**  
Date: 2026-11-29  
RX firmware: esp-iq **0.3.0** (CAP16/IQTX unchanged)  
Audits: **A-2026-125** (esp-iq) · **A-2026-123** (TX claims; C-TX-002 elevated)

## Verdict

| Goal | Result |
|------|--------|
| Controlled RF → CAP16 energy correlation | **PASS** (SoftAP + S3 `TXTONE`) |
| Independent RX via proven IQTX remote path | **PASS** (SoftAP); TXTONE needs USB SerialLab |
| S3 Wi-Fi Tone TX → independent S3 RX | **PASS** (`.89` ESP32SDR `TXTONE` → `.88` CAP16) |
| S3 Polar / Raw-IQ TX | still **HYPOTHESIS** |
| Absolute RF LO mapping / dBm | **UNKNOWN** |
| Single-bin CW tone TX→RX peak lock | **partial** (energy↑ FACT; peak Hz not DC-stable) |

## Lab inventory (FACT)

| Asset | Role |
|-------|------|
| ESP32-S3 `.88` (`68:b6:b3:29:33:9c`) | **RX** — esp-iq 0.3.0 CAP16 + IQTX :8745 + IqSerialLab USB |
| ESP32-S3 `.89` (`68:b6:b3:2b:c5:68`) | **TX** — ESP32SDR `TXTONE` on `/dev/ttyACM2` @ 2 Mbaud |
| Classic ESP32 on `/dev/ttyUSB0` | **External SoftAP TX DUT** (earlier gate) |
| Fritzbox | Ambient Wi-Fi **ch6 / 2437 MHz** |
| Proxmox host `.108` | `pct set 100 --dev3` bind of `/dev/ttyACM2` into DebianCursor |

**Boundary:** TX is **not** integrated into ESP32.esp-iq. SoftAP under `lab/softap-rf-source/`; S3 tone is stock ESP32SDR on `.89`.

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

SoftAP captures via **IQTX TCP :8745** → IQCAP.  
S3 `TXTONE` captures via **IqSerialLab USB** (`CAP16` on `/dev/ttyACM0`) — continuous CW jams STA WiFi, so IQTX drops while tone is keyed.

## S3 TXTONE loopback (FACT)

Evidence: `docs/evidence/phase6/s3-txtone-loopback/txtone_loopback_summary.json`

| TX MHz | ΔRMS (ON−OFF) | Energy↑ |
|--------|---------------|---------|
| 2412 | +76 | **yes** |
| 2437 | contaminated by Fritzbox ch6 on first pass; clean settle 5/6 reps Δ>0.5 (mean Δ≈91) | **yes** (with ambient caveat) |
| 2442 | +60 | **yes** |
| 2462 | +160 | **yes** |

Serial: `FREQ` / `TXTONE 1|0` acknowledged on `.89`. Peak baseband Hz is often ~±0.5 MHz, not a stable DC bin — energy correlation is the primary FACT, not single-bin lock.

## Classification

| Statement | Class |
|-----------|-------|
| SoftAP TX channel frequency configured (e.g. 2412 MHz) | FACT |
| RX complex RMS rises when SoftAP ON (ch1, ch6) | FACT |
| Captures delivered over IQTX with CRC | FACT |
| CAP16 observes real 2.4 GHz Wi-Fi energy | **INFERENCE** (strong, multi-point ON/OFF) |
| Exact LO: `f_RF = f_tune + f_bb` | **UNKNOWN** |
| dBm / absolute level | **UNKNOWN** |
| S3 Polar TX (C-TX-001) | still **HYPOTHESIS** |
| S3 Wi-Fi Tone TX radiates (C-TX-002) on `.89` | **FACT** (ON/OFF RMS vs independent `.88` CAP16) |
| S3 TX verified by independent S3 RX (C-TX-003) | **FACT** for `TXTONE` energy path (not polar/raw-IQ) |
| Raw-I/Q playback radiates RF (C-TX-005) | still **HYPOTHESIS** |
| Register/DAC done-bit ⇒ RF | **REJECTED** as proof |

## A-2026-123 impact

`C-TX-002` / `C-TX-003` elevated for **ESP32SDR TXTONE** only (`.89`→`.88`). Polar and raw-IQ remain HYPOTHESIS. SoftAP evidence retained.

## Reproduce

```bash
# TX DUT (classic ESP32)
arduino-cli compile --fqbn esp32:esp32:esp32 lab/softap-rf-source/softap_rf_source
arduino-cli upload -p /dev/ttyUSB0 --fqbn esp32:esp32:esp32 --input-dir <build>

# Loopback gate (RX .88 must run esp-iq 0.3.0+)
python3 tools/iq_loopback_gate.py --tx-port /dev/ttyUSB0 --out docs/evidence/phase6/loopback
```

## Next

1. Polar / raw-IQ TX on `.89` (still HYPOTHESIS)  
2. Conducted path with attenuator; absolute dBm  
3. BLE IQ TX → CAP16 → GFSK  
4. Optional: restore hu-probe on `.89` when TXTONE lab is done  

## Acceptance mapping

- [x] Controlled RF source exercised (SoftAP + S3 CW `TXTONE`)  
- [x] Independent RX sees correlated energy (not register bits)  
- [x] N≥10 RX captures via IQTX (SoftAP gate)  
- [x] Peak Hz stability documented as **not** met for OFDM; CW peak not DC-locked  
- [x] Coupling documented (OTA near-field)  
- [x] Multi-channel ON/OFF + RX tune sweep  
- [x] DC / I/Q / image recorded  
- [x] A-2026-123 + A-2026-125 updated without over-claim  
- [x] Second S3 `.89` bound (`ttyACM2`) + ESP32SDR flashed + TXTONE gate  

