# A-2026-134 Phase 2

## Objective

With only SLZB-06 + esp-iq `.88` (+ optional `.89` CW control), prove a **SLZB-attributed** RF burst in CAP16 via controlled minimal TX and A/B/A contrast — no C6/H2 sniffer, no Zigbee decode.

## Hardware

| Role | Device |
|------|--------|
| TX | SLZB-06 `192.168.178.133:6638`, CC2652, Z-Stack 20240710, IEEE `00:12:4b:00:2f:8e:55:d1`, Ch11 / nominal 2405 MHz, PAN 5706 |
| RX | ESP32-S3 `.88` SerialLab CAP16 `/dev/ttyACM0` |
| Control TX | ESP32-S3 `.89` NCO-IQ `/dev/ttyACM2` (pipeline check only) |

## Test geometry

Documented in `summary.json` → `geometry` (same-desk near-field; numeric distance UNKNOWN). Mitigations: reject RMS≥170; A/B/A; ≤3 `AF.DataRequest` per TX CAP16; `TransmitOptions.NONE`.

## SLZB TX method

- **Command:** zigpy-znp `AF.DataRequest`
- **Dst:** `0xFFFF` broadcast, EP `0xFF`, Src EP `1`, Cluster `0x0006`
- **Payload:** 5 bytes `[0x01,0x00,TSN,0xA1,0x34]`
- **Options:** `NONE` (no APS ACK / no retry storm)
- **Per TX CAP16:** exactly **3** requests overlapped in a short thread (not a flood; Phase-1 ~28k rejected)
- **Status:** `Status.SUCCESS` observed on requests in the short run log

## ESP-IQ configuration

| Param | Value |
|-------|-------|
| LO configured | 2405 MHz (nominal only) |
| rate_code | 6 → 16 MS/s |
| N | 16380 (~1.02 ms RF aperture) |
| Trust | RMS≥170 → untrusted (A-127) |

## A/B/A procedure

Short run after aborting a saturation-bound long run:

- 6 cycles × (idle A → TX B → idle A2)
- 2 CAP16 slots/phase, ≤3 unsat tries
- Plots only for unsaturated windows: power-over-time, full FFT, burst FFT, STFT, IQ

Script: `host/analyzer/tests/live_a134_phase2_aba.py`

## Measurements / Burst detection

Unsaturated distributional summaries (`summary.json`):

| Phase | n_unsat | rms_p95 | peak_p95 | band_p95 (±2 MHz proxy) |
|-------|---------|---------|----------|-------------------------|
| Idle A | 10 | 91.1 | 179.6 | 51.8 |
| TX | 8 | 45.2 | 179.6 | 50.5 |
| Idle A2 | 13 | 70.6 | 179.6 | 114.0 |

TX/Idle ratios: rms≈0.50, peak≈1.0, band≈0.44 → **no TX elevation**.

## Spectrum / Waterfall / IQ

Stored under `phase2/plots/` for unsaturated captures. No reproducible compact ~2 MHz, TX-only lobe established.

## Reproducibility

A/B/A repeated across 6 cycles; ambient saturation at LO 2405 remains dominant. Single-frame host sync to the ~1 ms CAP16 aperture remains physically hard (USB latency).

## Attribution verdict

**VERDICT: FAIL**  
**SLZB-attributed RF burst: NOT PROVEN**  
**802.15.4-like RF structure: NOT OBSERVED**  
**PHY decode: NOT ATTEMPTED**

## FACT / INFERENCE / HYPOTHESIS / UNKNOWN / REJECTED

See `summary.json` keys of the same names. Core FACT: controlled few-shot ZNP TX works; CAP16 evidence saved; TX-vs-idle energy shift absent under this geometry/LO.

## Evidence paths

- `docs/evidence/phase18-a134-slzb-iq/phase2/summary.json`
- `docs/evidence/phase18-a134-slzb-iq/phase2/{baseline,tx,baseline_after,cw89,plots}/`
- `docs/evidence/phase18-a134-slzb-iq/phase2/PHASE2-REPORT.md`

## Addendum — paired Aqara WXKG11LM traffic (Phase 2b)

FACT: End-device `WXKG11LM` (`0x00158d000af29d9b`) joined and produced confirmed `action`/`msg_from_zigbee` events (single/double/hold) with LQI while CAP16 ran at LO cfg 2405.

Evidence: `phase2/switch_wxkg11lm/` (`press_summary.json`, `active_press/`, plots).

RF attribution of a specific IQ burst to those presses remains **NOT PROVEN** (ambient saturation still dominates many CAP16 windows; unsaturated RMS not uniquely elevated vs idle).

## Addendum — paired Aqara WSDCGQ11LM (temp/humidity)

FACT: End-device `WSDCGQ11LM` (`0x00158d0005447a81`) joined zigbee.0 after interview; live states observed via Simple-API (`available=true`, LQI 142, temp 26.07 °C, humidity 56.84 %, pressure 956.2 hPa, `attributeReport` on `msPressureMeasurement`).

Evidence: `phase2/sensor_wsdcgq11lm/join_snapshot.json`.

No CAP16 IQ capture was run for this join; RF attribution not attempted.

## Addendum — Phase 2c (no AF.DataRequest)

FACT: Phase 2c guided WXKG presses: **5/5** live trials with coordinator `action=single` while zigbee.0 retains SLZB ZNP. Best trusted CAP16 proximity +0.93 s (`S_20261201T193606`). Strict event-in-RF-window coincidence **0/5**. Verdict **PARTIAL** — coordinator observation proven; Aqara-attributed RF burst **NOT PROVEN**.

Report: `phase2c/PHASE2C-REPORT.md` · summary `phase2c/summaries/wxkg_guided_summary.json`.



## Addendum — Phase 2d (CH11 vs CH25)

FACT: Idle CAP16 sat_frac=0.75 at both LO labels 2405 and 2475. zigbee.0 channel moved 11→25 (PAN kept) then restored to 11. Armed CH25 press: no coordinator event (WXKG not live). Verdict **FAIL** — CH25 RF environment **NOT IMPROVED**; RF burst **NOT PROVEN**.

Report: `phase2d/PHASE2D-REPORT.md`.

## Addendum — Phase 2e (CAP16 forensics)

FACT: Pre-fix consecutive CAP16 frames were byte-identical sticky constant-rail (`sha256=19d396bc…`, `I=−127/Q_bb=127`, `RMS≈179.6`). Host/USB replay rejected (CRC match). Minimal firmware fix (`wait_sta_assoc` + constant-IQ retry/reject) restored trustworthy CAP16: post-fix Matrix A **5/5** trusted, **0** exact-replay pairs. Verdict **PASS** for acquisition trust only — **no** 802.15.4 attribution.

Report: `phase2e/PHASE2E-REPORT.md` · `summaries/forensics_latest.json`.

## Addendum — Phase 2f (Sentinel → CAP16)

FACT: CAP16 burst-loop Sentinel (no true continuous dump) + band-energy trigger. Controlled `.89` CW: detection_rate=1.0, capture_success_rate=1.0, false_trigger_rate=0.0 (8/8). Aqara **NOT_REACHED** (WXKG LQI=10). Verdict **PASS — measurement chain** only.

Report: `phase2f/PHASE2F-REPORT.md` · `summaries/synthetic_latest.json`.

## Addendum — Phase 2g (on-device)

FACT: On-device `IQ CADENCE`/`IQ SENTINEL` without per-dump WiFi teardown. ≤2 ms `.89` HOLD detection_rate=1.0 with latched trusted CAP16. Cadence soak rails at high N → PARTIAL. WSDCGQ LQI≈200 primary; overnight sensor arm running. Verdict **PASS — measurement chain**.

Report: `phase2g/PHASE2G-REPORT.md`.

## Git commit

- Phase 2 A/B/A: `bf321b1` (ESP32.esp-iq) · audit stub `9c2b09a` (technology-audit)
- Switch addendum: see follow-up commit after this report update
