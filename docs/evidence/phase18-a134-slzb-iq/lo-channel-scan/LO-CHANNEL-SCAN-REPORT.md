# LO Channel Scan Report — A-2026-134

```yaml
schema: esp-iq.lo_channel_scan.report.v1
audit_id: A-2026-134
phase: lo-channel-scan
device: esp32s3-88
port: /dev/ttyACM0
git_base: 7327a1b1a2cdae1446138e7a78cdc871ef1f6935
cap16: N=16380 rate_code=6 fs=16e6 aperture=1023.75 us
raw_format: docs/CAP16-RAW-FORMAT.md (signed int8, I then Q_wire, Q_math=-Q_wire)
wifich: {"raw": "WIFICH ok=1 chan=11 mhz=2462 sec=0 mode=1", "ok": true, "chan": 11, "mhz": 2462}
format_ok: 79/79
EXTERNAL_RF_YES: 8
EXTERNAL_RF_NO: 19
EXTERNAL_RF_UNKNOWN: 52
```

## TEST 0 — Repo / Hardware sync

| Item | Value | Class |
|------|-------|-------|
| Branch | `main` @ `7327a1b` tracking `origin/main` | FACT |
| RX-DUT | esp32s3 **.88** (`device=esp32s3-88`) | FACT |
| ACM port | `/dev/ttyACM0` | FACT |
| Firmware changes for this scan | none | FACT |
| CAP16 path | existing LabRx CAP16 + `write_raw_pair` format gate | FACT |
| Sample rate | 16 MS/s (rate_code=6) | FACT |
| Sample count | 16380 → duration **1023.75 µs** | FACT |
| WIFICH before scan | `ok=1 chan=11 mhz=2462` | FACT |

## TEST 1 — RAW format contract

All 79 captures: `format_check.ok=true` (signed int8, interleaved I/Q_wire, Q_math=−Q_wire, N=16380).
Sidecars include `format`, `format_check`, `raw_sha256`. Manifest: `summaries/RAW_SHA256SUMS.txt`.

**No alternative RAW format introduced.**

## Method (FACT)

1. For each LO ∈ {2402…2480} MHz (1 MHz step): set LO, CAP16 once.
2. Unique RAW under `by_lo/loXXXX/`; WLAN/BT/BLE folders hold `pointer.json` (no duplicate bins).
3. Host decode via `iqviz.decode_cap16` (Q_math=−Q_wire); Hann + FFT; PSD.
4. Exclude known **−540 kHz / +540 kHz** artifact/mirror from peak selection (`tools/cap16_offdc.py` bands).
5. `EXTERNAL_RF_PRESENT` heuristic: elevated `E_near_dc` (±250 kHz) vs scan median/p90 **or** WIFICH LO match with near-DC energy.
6. Linear LO→RF fit **only** on YES rows: `RF_est = LO + near_dc_peak`.

## Classification legend

| Label | Meaning |
|-------|---------|
| FACT | Directly measured / logged |
| INFERENCE | Derived; may be wrong if premises fail |
| UNKNOWN | Insufficient evidence |
| NOT_OBSERVED | Looked for; not seen in this aperture |

---

## WLAN (13 channels)

| CH | LO/RF MHz | Capture | EXTERNAL_RF | nearDC peak | Δf (err) | OBW90 | RMS | E_near_dc | Status |
|---:|---:|:---:|:---:|---:|---:|---:|---:|---:|:---|
| 1 | 2412 | YES | UNKNOWN | 0.00 kHz | 0.0 Hz | 9084.0 kHz | 8.39 | 0.0430 | AMBIGUOUS/FLOOR |
| 2 | 2417 | YES | NO | -1498.05 kHz | -1498046.9 Hz | 9783.2 kHz | 35.91 | 0.0404 | FLOOR |
| 3 | 2422 | YES | UNKNOWN | 0.00 kHz | 0.0 Hz | 7617.2 kHz | 21.66 | 0.0464 | AMBIGUOUS/FLOOR |
| 4 | 2427 | YES | UNKNOWN | 0.00 kHz | 0.0 Hz | 9082.0 kHz | 11.97 | 0.0504 | AMBIGUOUS/FLOOR |
| 5 | 2432 | YES | UNKNOWN | 0.00 kHz | 0.0 Hz | 972.7 kHz | 9.51 | 0.1243 | AMBIGUOUS/FLOOR |
| 6 | 2437 | YES | UNKNOWN | 0.00 kHz | 0.0 Hz | 7798.8 kHz | 8.68 | 0.0848 | AMBIGUOUS/FLOOR |
| 7 | 2442 | YES | NO | 0.00 kHz | 0.0 Hz | 3.9 kHz | 8.58 | 0.0339 | FLOOR |
| 8 | 2447 | YES | UNKNOWN | 1000.00 kHz | 1000000.0 Hz | 1002.0 kHz | 8.54 | 0.0455 | AMBIGUOUS/FLOOR |
| 9 | 2452 | YES | UNKNOWN | 0.00 kHz | 0.0 Hz | 4003.9 kHz | 8.66 | 0.0879 | AMBIGUOUS/FLOOR |
| 10 | 2457 | YES | UNKNOWN | 0.00 kHz | 0.0 Hz | 3.9 kHz | 8.85 | 0.1643 | AMBIGUOUS/FLOOR |
| 11 | 2462 | YES | UNKNOWN | 0.00 kHz | 0.0 Hz | 4000.0 kHz | 8.23 | 0.0436 | AMBIGUOUS/FLOOR | WIFICH_STA=11 (energy NOT elevated in aperture) |
| 12 | 2467 | YES | UNKNOWN | 0.00 kHz | 0.0 Hz | 8580.1 kHz | 8.11 | 0.0434 | AMBIGUOUS/FLOOR |
| 13 | 2472 | YES | NO | 0.00 kHz | 0.0 Hz | 3027.3 kHz | 19.45 | 0.0126 | FLOOR |

### WLAN interpretation

- **FACT:** STA/WIFICH reports AP on **CH11 / 2462 MHz**.
- **FACT:** CAP16 at LO=2462 shows RMS≈8.2 and `E_near_dc≈0.044` — near scan floor (median `E_near_dc≈0.074`).
- **NOT_OBSERVED:** Continuous external WLAN energy at BB≈0 during the 1.024 ms aperture on CH11.
- **INFERENCE:** Short CAP16 often misses bursty WLAN; absence ≠ RX deaf at 2462 MHz.
- **FACT:** No WLAN channel in this scan meets the YES heuristic **and** WIFICH energy gate simultaneously.
- **Do not** treat WLAN floor captures as external RF frequency anchors.

Plots: `plots/wlan/psd_wlan_chXX_*.png`, WIFICH: `plots/anchors/psd_lo2462_UNKNOWN.png`.

---

## Bluetooth Classic (79 channels)

| Classic CH | LO/RF MHz | EXTERNAL_RF | nearDC kHz | RMS | E_near_dc | note |
|---:|---:|:---:|---:|---:|---:|:---|
| 0 | 2402 | YES | 0.00 | 84.33 | 0.3092 | heuristic YES (DC-bin peak); HIGH_RMS |
| 1 | 2403 | UNKNOWN | 0.00 | 70.38 | 0.2103 | ambiguous; HIGH_RMS |
| 2 | 2404 | YES | 0.00 | 64.58 | 0.3066 | heuristic YES (DC-bin peak); HIGH_RMS |
| 3 | 2405 | YES | 0.00 | 64.72 | 0.3022 | heuristic YES (DC-bin peak); HIGH_RMS |
| 4 | 2406 | YES | 0.00 | 73.24 | 0.3683 | heuristic YES (DC-bin peak); HIGH_RMS |
| 5 | 2407 | UNKNOWN | 0.00 | 82.30 | 0.3018 | ambiguous; HIGH_RMS |
| 6 | 2408 | YES | 0.00 | 65.89 | 0.3228 | heuristic YES (DC-bin peak); HIGH_RMS |
| 7 | 2409 | YES | 0.00 | 70.82 | 0.3272 | heuristic YES (DC-bin peak); HIGH_RMS |
| 8 | 2410 | YES | 0.00 | 83.20 | 0.3056 | heuristic YES (DC-bin peak); HIGH_RMS |
| 9 | 2411 | YES | 0.00 | 58.96 | 0.4134 | heuristic YES (DC-bin peak); HIGH_RMS |
| 10 | 2412 | UNKNOWN | 0.00 | 8.39 | 0.0430 | ambiguous |
| 11 | 2413 | UNKNOWN | 0.00 | 13.25 | 0.0463 | ambiguous |
| 12 | 2414 | UNKNOWN | 0.00 | 11.91 | 0.0533 | ambiguous |
| 13 | 2415 | UNKNOWN | 0.00 | 11.81 | 0.0551 | ambiguous |
| 14 | 2416 | UNKNOWN | 0.00 | 8.95 | 0.0634 | ambiguous |
| 15 | 2417 | NO | -1498.05 | 35.91 | 0.0404 | floor |
| 16 | 2418 | UNKNOWN | 0.00 | 11.93 | 0.0710 | ambiguous |
| 17 | 2419 | UNKNOWN | 0.00 | 12.40 | 0.1243 | ambiguous |
| 18 | 2420 | UNKNOWN | 0.00 | 12.26 | 0.1245 | ambiguous |
| 19 | 2421 | UNKNOWN | 0.00 | 8.44 | 0.0498 | ambiguous |
| 20 | 2422 | UNKNOWN | 0.00 | 21.66 | 0.0464 | ambiguous |
| 21 | 2423 | NO | 0.00 | 22.28 | 0.0124 | floor |
| 22 | 2424 | NO | 0.00 | 31.03 | 0.0186 | floor |
| 23 | 2425 | NO | 0.00 | 11.95 | 0.0406 | floor |
| 24 | 2426 | UNKNOWN | 0.00 | 8.56 | 0.0630 | ambiguous |
| 25 | 2427 | UNKNOWN | 0.00 | 11.97 | 0.0504 | ambiguous |
| 26 | 2428 | UNKNOWN | 0.00 | 9.45 | 0.0826 | ambiguous |
| 27 | 2429 | NO | 0.00 | 9.15 | 0.0431 | floor |
| 28 | 2430 | NO | 0.00 | 22.62 | 0.0428 | floor |
| 29 | 2431 | UNKNOWN | 0.00 | 12.03 | 0.0579 | ambiguous |
| 30 | 2432 | UNKNOWN | 0.00 | 9.51 | 0.1243 | ambiguous |
| 31 | 2433 | UNKNOWN | 0.00 | 8.59 | 0.0698 | ambiguous |
| 32 | 2434 | UNKNOWN | -968.75 | 8.50 | 0.0543 | ambiguous |
| 33 | 2435 | UNKNOWN | 0.00 | 8.68 | 0.0736 | ambiguous |
| 34 | 2436 | NO | -968.75 | 23.21 | 0.0527 | floor |
| 35 | 2437 | UNKNOWN | 0.00 | 8.68 | 0.0848 | ambiguous |
| 36 | 2438 | UNKNOWN | 0.00 | 12.91 | 0.0514 | ambiguous |
| 37 | 2439 | NO | 0.00 | 9.11 | 0.0442 | floor |
| 38 | 2440 | UNKNOWN | 0.00 | 4.68 | 0.2276 | ambiguous |
| 39 | 2441 | NO | 0.00 | 8.58 | 0.0433 | floor |
| 40 | 2442 | NO | 0.00 | 8.58 | 0.0339 | floor |
| 41 | 2443 | NO | 0.00 | 9.17 | 0.0359 | floor |
| 42 | 2444 | UNKNOWN | 0.00 | 8.18 | 0.2307 | ambiguous |
| 43 | 2445 | NO | 0.00 | 10.75 | 0.0392 | floor |
| 44 | 2446 | UNKNOWN | 0.00 | 9.24 | 0.0522 | ambiguous |
| 45 | 2447 | UNKNOWN | 1000.00 | 8.54 | 0.0455 | ambiguous |
| 46 | 2448 | UNKNOWN | 1000.00 | 17.53 | 0.0427 | ambiguous |
| 47 | 2449 | UNKNOWN | 0.00 | 8.73 | 0.0821 | ambiguous |
| 48 | 2450 | UNKNOWN | 0.00 | 12.77 | 0.0660 | ambiguous |
| 49 | 2451 | UNKNOWN | 1000.00 | 8.71 | 0.0607 | ambiguous |
| 50 | 2452 | UNKNOWN | 0.00 | 8.66 | 0.0879 | ambiguous |
| 51 | 2453 | UNKNOWN | 0.00 | 8.95 | 0.0869 | ambiguous |
| 52 | 2454 | UNKNOWN | 0.00 | 8.87 | 0.1489 | ambiguous |
| 53 | 2455 | UNKNOWN | 0.00 | 9.09 | 0.1621 | ambiguous |
| 54 | 2456 | UNKNOWN | 0.00 | 9.05 | 0.1626 | ambiguous |
| 55 | 2457 | UNKNOWN | 0.00 | 8.85 | 0.1643 | ambiguous |
| 56 | 2458 | UNKNOWN | 0.00 | 8.88 | 0.1815 | ambiguous |
| 57 | 2459 | UNKNOWN | 0.00 | 9.41 | 0.1550 | ambiguous |
| 58 | 2460 | UNKNOWN | 0.00 | 8.81 | 0.1245 | ambiguous |
| 59 | 2461 | UNKNOWN | 0.00 | 8.88 | 0.1619 | ambiguous |
| 60 | 2462 | UNKNOWN | 0.00 | 8.23 | 0.0436 | ambiguous |
| 61 | 2463 | UNKNOWN | 0.00 | 8.54 | 0.0890 | ambiguous |
| 62 | 2464 | UNKNOWN | 0.00 | 8.19 | 0.0388 | ambiguous |
| 63 | 2465 | UNKNOWN | 0.00 | 8.75 | 0.1103 | ambiguous |
| 64 | 2466 | UNKNOWN | 0.00 | 8.53 | 0.0544 | ambiguous |
| 65 | 2467 | UNKNOWN | 0.00 | 8.11 | 0.0434 | ambiguous |
| 66 | 2468 | NO | -1406.25 | 28.12 | 0.0079 | floor |
| 67 | 2469 | UNKNOWN | 0.00 | 124.15 | 0.2107 | ambiguous; HIGH_RMS |
| 68 | 2470 | UNKNOWN | 0.00 | 8.71 | 0.0909 | ambiguous |
| 69 | 2471 | UNKNOWN | 0.00 | 8.45 | 0.1011 | ambiguous |
| 70 | 2472 | NO | 0.00 | 19.45 | 0.0126 | floor |
| 71 | 2473 | NO | 0.00 | 9.01 | 0.0511 | floor |
| 72 | 2474 | NO | 0.00 | 8.88 | 0.0784 | floor |
| 73 | 2475 | UNKNOWN | 0.00 | 9.04 | 0.1463 | ambiguous |
| 74 | 2476 | NO | 0.00 | 12.74 | 0.1017 | floor |
| 75 | 2477 | NO | 0.00 | 12.19 | 0.0799 | floor |
| 76 | 2478 | UNKNOWN | 0.00 | 9.35 | 0.1619 | ambiguous |
| 77 | 2479 | UNKNOWN | 0.00 | 8.96 | 0.1184 | ambiguous |
| 78 | 2480 | NO | 0.00 | 37.53 | 0.0533 | floor |

### BT Classic interpretation

- **FACT:** All 79 Classic centers captured; LO accepted 2402–2480 MHz.
- **FACT:** Heuristic YES cluster: LO ∈ {2402,2404,2405,2406,2408,2409,2410,2411} with high RMS (≈59–84) and elevated `E_near_dc` (≈0.30–0.41); **near-DC peak bin = 0 Hz** (FFT DC).
- **UNKNOWN:** Whether YES energy is external RF (e.g. BLE adv neighborhood / other ISM) vs LO/RX/DC regime with elevated ADC activity.
- **FACT:** LO=2469 has **highest RMS≈124** but failed strict YES threshold (`E_near_dc=0.211` just under `3×median`); marked UNKNOWN + HIGH_RMS anomaly.
- **FACT:** Many channels are NO/UNKNOWN — **not** interpreted as “Bluetooth not received”.

---

## BLE

| BLE CH | kind | LO/RF MHz | EXTERNAL_RF | nearDC kHz | RMS | E_near_dc |
|---:|:---|---:|:---:|---:|---:|---:|
| 37 | ADV | 2402 | YES | 0.00 | 84.33 | 0.3092 |
| 38 | ADV | 2426 | UNKNOWN | 0.00 | 8.56 | 0.0630 |
| 39 | ADV | 2480 | NO | 0.00 | 37.53 | 0.0533 |
| 0 | DATA | 2404 | YES | 0.00 | 64.58 | 0.3066 |
| 1 | DATA | 2406 | YES | 0.00 | 73.24 | 0.3683 |
| 2 | DATA | 2408 | YES | 0.00 | 65.89 | 0.3228 |
| 3 | DATA | 2410 | YES | 0.00 | 83.20 | 0.3056 |
| 4 | DATA | 2412 | UNKNOWN | 0.00 | 8.39 | 0.0430 |
| 5 | DATA | 2414 | UNKNOWN | 0.00 | 11.91 | 0.0533 |
| 6 | DATA | 2416 | UNKNOWN | 0.00 | 8.95 | 0.0634 |
| 7 | DATA | 2418 | UNKNOWN | 0.00 | 11.93 | 0.0710 |
| 8 | DATA | 2420 | UNKNOWN | 0.00 | 12.26 | 0.1245 |
| 9 | DATA | 2422 | UNKNOWN | 0.00 | 21.66 | 0.0464 |
| 10 | DATA | 2424 | NO | 0.00 | 31.03 | 0.0186 |
| 11 | DATA | 2426 | UNKNOWN | 0.00 | 8.56 | 0.0630 |
| 12 | DATA | 2428 | UNKNOWN | 0.00 | 9.45 | 0.0826 |
| 13 | DATA | 2430 | NO | 0.00 | 22.62 | 0.0428 |
| 14 | DATA | 2432 | UNKNOWN | 0.00 | 9.51 | 0.1243 |
| 15 | DATA | 2434 | UNKNOWN | -968.75 | 8.50 | 0.0543 |
| 16 | DATA | 2436 | NO | -968.75 | 23.21 | 0.0527 |
| 17 | DATA | 2438 | UNKNOWN | 0.00 | 12.91 | 0.0514 |
| 18 | DATA | 2440 | UNKNOWN | 0.00 | 4.68 | 0.2276 |
| 19 | DATA | 2442 | NO | 0.00 | 8.58 | 0.0339 |
| 20 | DATA | 2444 | UNKNOWN | 0.00 | 8.18 | 0.2307 |
| 21 | DATA | 2446 | UNKNOWN | 0.00 | 9.24 | 0.0522 |
| 22 | DATA | 2448 | UNKNOWN | 1000.00 | 17.53 | 0.0427 |
| 23 | DATA | 2450 | UNKNOWN | 0.00 | 12.77 | 0.0660 |
| 24 | DATA | 2452 | UNKNOWN | 0.00 | 8.66 | 0.0879 |
| 25 | DATA | 2454 | UNKNOWN | 0.00 | 8.87 | 0.1489 |
| 26 | DATA | 2456 | UNKNOWN | 0.00 | 9.05 | 0.1626 |
| 27 | DATA | 2458 | UNKNOWN | 0.00 | 8.88 | 0.1815 |
| 28 | DATA | 2460 | UNKNOWN | 0.00 | 8.81 | 0.1245 |
| 29 | DATA | 2462 | UNKNOWN | 0.00 | 8.23 | 0.0436 |
| 30 | DATA | 2464 | UNKNOWN | 0.00 | 8.19 | 0.0388 |
| 31 | DATA | 2466 | UNKNOWN | 0.00 | 8.53 | 0.0544 |
| 32 | DATA | 2468 | NO | -1406.25 | 28.12 | 0.0079 |
| 33 | DATA | 2470 | UNKNOWN | 0.00 | 8.71 | 0.0909 |
| 34 | DATA | 2472 | NO | 0.00 | 19.45 | 0.0126 |
| 35 | DATA | 2474 | NO | 0.00 | 8.88 | 0.0784 |
| 36 | DATA | 2476 | NO | 0.00 | 12.74 | 0.1017 |

### BLE interpretation

- **FACT:** Adv CH37 @ 2402 overlaps YES cluster (same RAW as Classic CH0).
- **FACT:** Adv CH38 @ 2426 → UNKNOWN / floor-like RMS≈8.6.
- **FACT:** Adv CH39 @ 2480 → NO (energy not near DC; peak elsewhere).
- **NOT_OBSERVED:** Dedicated BLE advertiser confirmation during apertures (except energy heuristic at 2402).
- Known prior external BLE references may exist in older evidence; **this scan** does not re-prove them.

Plots: `plots/ble/psd_ble_ch{37,38,39}_*.png`.

---

## LO → RF mapping

| Quantity | Value | Class |
|----------|-------|-------|
| YES anchors n | 8 | FACT (heuristic) |
| Fit model | RF_est = a·LO + b, RF_est=LO+BB | FACT |
| a, b, RMSE | a=1.0, b=0.0, rmse=0.0 Hz | FACT of fit |
| RF_MIN_VERIFIED (heuristic) | 2402.0 MHz | INFERENCE |
| RF_MAX_VERIFIED (heuristic) | 2411.0 MHz | INFERENCE |

**Caveat (FACT):** All YES near-DC peaks sit on the **0 Hz FFT bin**, so the fit collapses to RF≈LO with rmse=0. That is **not** independent absolute RF calibration; it is consistent with DC-centered energy (external RF at LO **or** LO leakage/DC offset).

Plot: `plots/lo_rf_mapping_scatter.png`.

---

## RX passband / plausibility (TEST 8)

| Question | Finding | Class |
|----------|---------|-------|
| Systematic BB offset from 0 when LO=RF? | YES peaks at DC bin; many UNKNOWN also at DC; some NO peaks at ±1.5…4 MHz | FACT |
| Signal vanish band? | No LO rejected by firmware; energy varies | FACT |
| PLL lock failures? | No CAP16/format failures; all LO settings accepted | FACT |
| Distinct regimes? | **Elevated RMS** ~2402–2411 (and anomaly 2469); quieter mid-band ~2412–2467 RMS≈8–12 | FACT |
| OBW vs LO? | Highly variable; many floor OBW estimates meaningless | FACT |
| Asymmetric passband edge? | **No new exact filter edge claimed** | — |
| empirically observed RX response | Heatmap shows energy structure vs LO; not a calibrated filter mask | INFERENCE / empirical |

Plots: `plots/heatmap_lo_vs_bb.png`, `plots/forensic_rms_edc_vs_lo.png`.

### Artefacts

Known **−540 kHz / +540 kHz** bands excluded from peak selection and marked on PSD plots. Not treated as external RF.

---

## TEST 11 — Claims explicitly NOT made

- Complete chip RF coverage proven — **NO**
- LO outside 2402–2480 works/fails — **NOT_OBSERVED**
- Missing signal ⇒ RX deaf — **REJECTED interpretation**
- Floor capture = external RF anchor — **REJECTED**
- LO=nominal RF ⇒ absolute RF calibration — **NOT claimed** (DC-bin trivial fit)

No Zigbee conclusions drawn from this test.

---

## TEST 13 — Decision statements

### A — LO tuning

```
LO_MIN_TESTED = 2402 MHz
LO_MAX_TESTED = 2480 MHz
```

**FACT:** All 79 LO settings produced format-valid CAP16 on .88 / ACM0.

### B — External RF Abbildung

```
RF_MIN_VERIFIED = 2402 MHz   # heuristic YES only; identity UNKNOWN
RF_MAX_VERIFIED = 2411 MHz   # heuristic YES only; identity UNKNOWN
```

**INFERENCE / weak:** Energy-based YES only in that window.  
**NOT_OBSERVED:** Independent confirmation that YES energy is a known external WLAN/BT transmitter.  
**FACT:** WIFICH CH11/2462 did **not** produce elevated CAP16 energy in-aperture → **not** counted as verified RF anchor here.

### C — RX bandwidth

From this scan alone: **no new exact RX passband edge**.  
Empirically, usable captures exist across LO 2402–2480 with varying RMS/floor; BB analysis window used ±8 MHz display; artifact ±540 kHz present as before.  
**Do not mix** LO tuning range with RX IF bandwidth.

---

## Evidence layout

```
docs/evidence/phase18-a134-slzb-iq/lo-channel-scan/
  by_lo/lo2402 … lo2480/   # RAW .bin + .json
  wlan/ch01…ch13/pointer.json
  bluetooth/classic/ch00… / ble/...
  plots/ (heatmap, mapping, wlan PSDs, ble PSDs, anchors, forensic)
  summaries/scan_live_latest.json
  summaries/scan_analysis_latest.json
  summaries/RAW_SHA256SUMS.txt
  scripts/analyze_lo_scan.py
  host/analyzer/tests/live_a134_lo_channel_scan.py
```

| Metric | Value |
|--------|-------|
| RAW_COUNT | 79 |
| RAW bytes each | 32760 |
| RAW_SIZE (bins) | ~2.5 MiB |
| GitHub suitability | OK (~few MiB evidence tree) |
| format_ok | 79/79 |

## Harness

- Capture: `host/analyzer/tests/live_a134_lo_channel_scan.py`
- Analyze: `docs/evidence/phase18-a134-slzb-iq/lo-channel-scan/scripts/analyze_lo_scan.py`
