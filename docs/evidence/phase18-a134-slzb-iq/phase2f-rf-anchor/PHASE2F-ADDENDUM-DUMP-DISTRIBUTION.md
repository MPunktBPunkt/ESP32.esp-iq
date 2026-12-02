# Phase 2F Addendum — Per-dump TX vs IDLE distribution (offline)

```yaml
audit_id: A-2026-134
phase: 2f-rf-anchor-addendum-dump-distribution
title: Per-dump energy/tail forensics on existing SLZB IDLE/TX RAWs
date: 2026-12-02
status: COMPLETE (offline analysis only)
parent_report: PHASE2F-REPORT.md
head_before: 8c96ea2
product_repo: MPunktBPunkt/ESP32.esp-iq
note: No new WSDCGQ. No new RF campaign. Existing RAWs only.
```

## 1. Ausgangslage

| Item | Value | Class |
|------|-------|-------|
| Parent PHASE2F | PARTIAL @ HEAD `8c96ea2` | FACT |
| EXTERNAL_RF_2437 | PROVEN | FACT |
| EXTERNAL_RF_2462 | PROVEN | FACT |
| LOCAL_AFFINE_CAL | PARTIAL (`a≈1`, `b≈0`; local only) | FACT |
| WIDE_OFFSET_MAPPING | UNKNOWN | UNKNOWN |
| R500_ANOMALY | CHARACTERIZED; LO2405 ±500 kHz overlaps −540 kHz artifact | FACT |
| Prior nearfield caveat | `GEOMETRY_NOT_OPERATOR_CONFIRMED` in PHASE2F-REPORT | FACT (documentation) |
| Operator fact (this session) | `.88/.89` already directly adjacent to SLZB-06 and temperature sensor; physical distance very small | **FACT** |
| Geometry supersession | Prior caveat was a **documentation gap**, not a missing physical test to re-run | **FACT** |
| SLZB_CH11_RF (pre-addendum) | NOT_PROVEN | FACT |
| WSDCGQ_NEXT | NO (this phase) | FACT |

**GEOMETRY (corrected):**

```text
GEOMETRY:
  PHYSICALLY_NEARFIELD
  .88/.89 directly adjacent to SLZB-06
  operator-confirmed in current session
```

**NOT claimed from geometry alone (UNKNOWN):** absolute dBm input level, coupling dB, nearfield gain.

**INFERENCE:** Physical distance is small enough that “too far away” should no longer be treated as the primary explanation for missing SLZB RF in these apertures.

**Primary question of this addendum:** Do existing SLZB-TX IQ dumps show a tail above the IDLE distribution that median/mean averaging hid?

---

## 2. RAW inventory

Sources (existing only):

- `docs/evidence/phase18-a134-slzb-iq/phase2e-rx-characterization/`
- `docs/evidence/phase18-a134-slzb-iq/phase2f-rf-anchor/`

Unique RAW files inventoried (SHA256-deduped): **180**  
Machine index: `dump_distribution/summaries/raw_inventory_unique.json`

### SLZB CH11 LO-search dumps used for TX/IDLE distribution

| LO | Type | Source | Rate | N samples | Bytes/dump | Count |
|---:|------|--------|-----:|----------:|-----------:|------:|
| 2403 | IDLE | phase2e | 6 (16 MS/s) | 4096 | 8192 | 10 |
| 2403 | TX | phase2e | 6 | 4096 | 8192 | 10 |
| 2403 | IDLE | phase2f | 6 | 4096 | 8192 | 8 |
| 2403 | TX | phase2f | 6 | 4096 | 8192 | 8 |
| 2405 | IDLE | phase2e | 6 | 4096 | 8192 | 10 |
| 2405 | TX | phase2e | 6 | 4096 | 8192 | 10 |
| 2405 | IDLE | phase2f | 6 | 4096 | 8192 | 8 |
| 2405 | TX | phase2f | 6 | 4096 | 8192 | 8 |
| 2407 | IDLE | phase2e | 6 | 4096 | 8192 | 10 |
| 2407 | TX | phase2e | 6 | 4096 | 8192 | 10 |
| 2407 | IDLE | phase2f | 6 | 4096 | 8192 | 8 |
| 2407 | TX | phase2f | 6 | 4096 | 8192 | 8 |

**FACT:** SLZB analysis set = **108** unique dumps (18 IDLE + 18 TX per LO × 3 LOs). No file counted twice (`skipped_dup_sha=0`).

Each dump is one CAP16 frame (`N=4096` IQ pairs). Full per-file path / SHA256 / timestamp: `dump_distribution/summaries/dump_distribution_latest.json` → `slzb_index`.

### Control / comparison RAWs (not SLZB evidence)

| Role | LO | Notes | Count |
|------|---:|-------|------:|
| `.89` INTERNAL_NCO_TX | 2437 | Detector/capture control only | 20 TX |
| Phase2E CW IDLE @2437 | 2437 | Ambient/control context | present in inventory |
| EXTERNAL_RF WLAN | 2437 / 2462 | Phase2F anchors | 3+3 |

**REJECTED:** Treating `.89` INTERNAL_NCO_TX as external RF / SLZB proof.

---

## 3. Per-dump statistics

**Method (FACT):** For each dump separately (no cross-dump mean/median first):

- `E_total = mean(I² + Q²)`
- RMS, `max(|I+jQ|)`, peak-to-RMS
- PSD: `nfft = min(4096, N)`; rate=6 → `fs=16e6` → `df ≈ 3.906 kHz`
- **Band A — Artifact:** −540 kHz ± `max(250 kHz, 2·df)`
- **Band B — Off-DC:** LO-dependent expected Zigbee offset bands that avoid the −540 kHz floor:
  - LO2403: expected BB ≈ +2 MHz (RF2405−LO2403)
  - LO2407: expected BB ≈ −2 MHz
  - LO2405: sidebands at ±1.5 MHz ±0.5 MHz (excludes near-DC/−540 kHz)

Machine summary: `dump_distribution/summaries/dump_distribution_latest.json`  
Plots: `dump_distribution/plots/lo{2403,2405,2407}_*.png`

### Aggregate per group (E_total)

| LO | Side | N | min | median | mean | P90 | P95 | P99 | max | std | mad | IQR | max/med | P99/med |
|---:|------|--:|----:|-------:|-----:|----:|----:|----:|----:|----:|----:|----:|--------:|--------:|
| 2403 | IDLE | 18 | 11.58 | 9848 | 7320 | 9933 | 9949 | 9982 | 9991 | 4090 | 80.9 | 6065 | 1.014 | 1.014 |
| 2403 | TX | 18 | 2.58 | 9792 | 7124 | 9885 | 9895 | 9896 | 9896 | 4008 | 85.0 | 6244 | 1.011 | 1.011 |
| 2405 | IDLE | 18 | 10.88 | 9864 | 9925 | 9917 | 1.27e4 | 2.55e4 | 2.87e4 | 5310 | 37.6 | 150 | 2.910 | 2.586 |
| 2405 | TX | 18 | 2.43 | 9715 | 7100 | 9905 | 9918 | 9926 | 9928 | 3983 | 207 | 6820 | 1.022 | 1.022 |
| 2407 | IDLE | 18 | 11.19 | 9881 | 8314 | 9932 | 9952 | 9972 | 9977 | 3062 | 55.7 | 840 | 1.010 | 1.009 |
| 2407 | TX | 18 | 2.32 | 9832 | 9986 | 1.33e4 | 2.07e4 | 2.10e4 | 2.11e4 | 4918 | 101 | 174 | 2.147 | 2.137 |

### Aggregate per group (E_offdc)

| LO | Side | N | median | P99 | max | max/med |
|---:|------|--:|-------:|----:|----:|--------:|
| 2403 | IDLE | 18 | 0.01866 | 0.01942 | 0.01943 | 1.041 |
| 2403 | TX | 18 | 0.01787 | 0.03083 | 0.03327 | 1.862 |
| 2405 | IDLE | 18 | 0.3460 | 0.3621 | 0.3627 | 1.048 |
| 2405 | TX | 18 | 0.3365 | 0.3530 | 0.3531 | 1.049 |
| 2407 | IDLE | 18 | 0.02865 | 0.05153 | 0.05344 | 1.865 |
| 2407 | TX | 18 | 0.02733 | 0.03786 | 0.03982 | 1.457 |

### Aggregate per group (E_artifact @ −540 kHz)

| LO | Side | N | median | P99 | max |
|---:|------|--:|-------:|----:|----:|
| 2403 | IDLE | 18 | 0.6174 | 0.6268 | 0.6279 |
| 2403 | TX | 18 | 0.6099 | 0.6189 | 0.6192 |
| 2405 | IDLE | 18 | 0.6157 | 0.6212 | 0.6213 |
| 2405 | TX | 18 | 0.6033 | 0.6187 | 0.6200 |
| 2407 | IDLE | 18 | 0.6158 | 0.6216 | 0.6217 |
| 2407 | TX | 18 | 0.6073 | 0.6180 | 0.6184 |

**FACT:** Artifact-band medians are essentially TX≈IDLE at all three LOs (median TX/IDLE ≈ 0.98–0.99).

---

## 4. TX vs IDLE histograms

Plots (FACT — generated from the 108 SLZB dumps):

| LO | Plot A (dump index → E_total) + hist | Band hist |
|---:|--------------------------------------|-----------|
| 2403 | `dump_distribution/plots/lo2403_E_total_dist.png` | `lo2403_bands_hist.png` |
| 2405 | `dump_distribution/plots/lo2405_E_total_dist.png` | `lo2405_bands_hist.png` |
| 2407 | `dump_distribution/plots/lo2407_E_total_dist.png` | `lo2407_bands_hist.png` |

**INFERENCE:** Visual tails match the numeric compare tables in §5–8; no additional hidden TX cluster appears beyond the tabulated outliers.

---

## 5. Tail / P99 / P99.9 analysis

`P99.9` for N=18 is not statistically meaningful (reported as null in machine summary). Use P99 / max / counts above IDLE thresholds.

| LO | Metric | max(TX)>max(IDLE) | P99(TX)>P99(IDLE) | P95(TX)>P95(IDLE) | count TX>IDLE_P99 | count TX>IDLE_MAX | median TX/IDLE | max TX/max IDLE |
|---:|--------|:-----------------:|:-----------------:|:-----------------:|------------------:|------------------:|---------------:|----------------:|
| 2403 | E_total | no | no | no | 0 | 0 | 0.994 | 0.991 |
| 2403 | E_offdc | **yes** | **yes** | **yes** | **1** | **1** | 0.958 | **1.713** |
| 2403 | E_artifact | no | no | no | 0 | 0 | 0.988 | 0.986 |
| 2405 | E_total | no | no | no | 0 | 0 | 0.985 | 0.346 |
| 2405 | E_offdc | no | no | no | 0 | 0 | 0.973 | 0.973 |
| 2405 | E_artifact | no | no | no | 0 | 0 | 0.980 | 0.998 |
| 2407 | E_total | **yes** | **yes** | **yes** | **3** | **3** | 0.995 | **2.116** |
| 2407 | E_offdc | no | no | no | 0 | 0 | 0.954 | 0.745 |
| 2407 | E_artifact | no | no | no | 0 | 0 | 0.986 | 0.995 |

**FACT:** LO2405 shows no TX-over-IDLE tail on total, off-DC, or artifact metrics.  
**FACT:** LO2403 Off-DC has a **single** TX dump above IDLE max (~1.7×).  
**FACT:** LO2407 E_total has **3/18** TX dumps above IDLE max, but **E_offdc does not** (TX max < IDLE max).

**INFERENCE:** LO2407 total-energy outliers are consistent with broadband / high-floor mode dumps, not with energy concentrated in the expected Zigbee Off-DC band.

---

## 6. LO2403

| Statement | Class |
|-----------|-------|
| E_total TX tail ≤ IDLE tail (max/P99/P95) | FACT |
| One TX dump with E_offdc > IDLE_MAX (1/18 ≈ 5.6%) | FACT |
| Median Off-DC TX/IDLE ≈ 0.96 (no median lift) | FACT |
| Artifact band shows no TX elevation | FACT |
| Reproducible multi-dump Off-DC burst train | **NOT_OBSERVED** |
| `SLZB_BURST_IN_APERTURE` @ LO2403 | **WEAK_PARTIAL** |

**INFERENCE:** The single Off-DC outlier is insufficient for Fall A (SUPPORTED). It remains a candidate for inspection, not attribution.

---

## 7. LO2405

| Statement | Class |
|-----------|-------|
| All compare flags false for E_total / E_offdc / E_artifact | FACT |
| IDLE E_total has high-floor dumps (max ≈ 2.87e4) that dominate the IDLE envelope | FACT |
| ±500 kHz @ BB=0 overlaps −540 kHz artifact (parent Phase2F) | FACT |
| Using LO2405 near-DC r500 as Zigbee presence metric | **REJECTED** |
| `SLZB_BURST_IN_APERTURE` @ LO2405 | **NOT_OBSERVED** |

---

## 8. LO2407

| Statement | Class |
|-----------|-------|
| E_total: 3 TX dumps > IDLE_MAX; max TX/max IDLE ≈ 2.12 | FACT |
| E_offdc: max TX ≤ max IDLE; 0 counts above IDLE_P99 | FACT |
| E_artifact: no TX elevation | FACT |
| Excess total energy localized in expected −2 MHz Zigbee band | **REJECTED** (not supported by E_offdc) |
| `SLZB_BURST_IN_APERTURE` @ LO2407 (total-energy only) | WEAK_PARTIAL (floor-mode) |
| Off-DC Zigbee-like burst | **NOT_OBSERVED** |

---

## 9. −540 kHz artifact vs Off-DC

| Statement | Class |
|-----------|-------|
| FFT resolution documented: `df≈fs/nfft≈3.9 kHz` @ rate6/N=4096 | FACT |
| Artifact half-band = `max(250 kHz, 2·df)` around −540 kHz | FACT |
| Artifact energy TX≈IDLE at LO2403/05/07 (medians) | FACT |
| Any SLZB TX effect in these RAWs is **not** explained as exclusive −540 kHz floor lift | INFERENCE |
| Clear Off-DC Zigbee-band TX tail across LOs | **NOT_OBSERVED** |
| LO2405 near-DC anomaly remains characterized separately (parent report) | FACT |

**540KHZ_ARTIFACT:** CHARACTERIZED (unchanged).  
**OFF_DC_SIGNAL (SLZB):** NOT_OBSERVED as a reproducible TX-vs-IDLE separation in these apertures.

---

## 10. `.89` control comparison

| Item | Value | Class |
|------|-------|-------|
| Role | INTERNAL_NCO_TX detector/capture control | FACT |
| LO | 2437 | FACT |
| N TX dumps | 20 | FACT |
| E_total TX median / max | ≈2201 / ≈5956 | FACT |
| Paired SLZB-style IDLE @ same LO/session for direct TX/IDLE ratio | not co-captured in the SLZB flood index | UNKNOWN / N/A |
| Purpose | Show that CAP16 dumps **can** carry large per-dump energy swings when a known on-chip stimulus is present | INFERENCE |

**REJECTED:** Interpreting `.89` energy as evidence of external SLZB radiation.

**INFERENCE:** Relative to the SLZB flood set (where TX and IDLE medians track each other near ~9.8e3 for E_total), the NCO control occupies a different operating regime and does **not** rescue a missing SLZB Off-DC tail.

---

## 11. SLZB burst-in-aperture verdict

### Fall A criteria (SUPPORTED)

Requires individual SLZB-TX dumps clearly above the entire IDLE distribution in a Zigbee-relevant metric, with enough structure to justify gated stacking next.

**Result:** **Not met.**

- No LO shows a reproducible Off-DC TX tail (only 1/18 at LO2403).
- LO2407 total-energy outliers fail Off-DC confirmation.
- LO2405 is fully NOT_OBSERVED.

### Fall B criteria (NOT_OBSERVED)

TX and IDLE essentially identical even in the outer tail for the decision metric.

**Result:** **Met for Off-DC / Zigbee-band decision metric.** Overall machine label kept as **WEAK_PARTIAL** only because of:

1. LO2403 single Off-DC dump above IDLE_MAX, and  
2. LO2407 total-energy high-floor TX dumps without Off-DC support.

```text
SLZB_BURST_IN_APERTURE: WEAK_PARTIAL
  decision_metric_Off-DC: NOT_OBSERVED (Fall B)
  Fall_A_SUPPORTED: NO
```

**FACT:** This does **not** prove “SLZB emits no RF”.  
**FACT:** It only supports: **no distinguishable SLZB burst in the captured IQ apertures** under the Off-DC metrics used here.

**SLZB_CH11_RF:** remains **NOT_PROVEN** (not upgraded to PROVEN; WEAK_PARTIAL ≠ PROVEN).

---

## 12. Hypotheses

Open after Fall-B-leaning Off-DC result:

| # | Hypothesis | Class |
|---|------------|-------|
| 1 | Low actual radiated airtime / duty cycle despite `tx_ok` | HYPOTHESIS |
| 2 | Capture aperture misses short TX windows | HYPOTHESIS |
| 3 | PHY/frontend filtering or blanking | HYPOTHESIS |
| 4 | SLZB TX predominantly outside capture windows | HYPOTHESIS |
| 5 | “Too far” geometry as primary miss reason | **REJECTED** as primary (operator nearfield FACT) |
| 6 | `tx_ok` ⇒ on-air Zigbee frames visible in CAP16 | **REJECTED** |

### Airtime prep only (TEST 8 — no new campaign)

From `live_a134_phase2i_slzb_stimulus.py` flood loop:

| Quantity | Value | Class |
|----------|-------|-------|
| Inter-request sleep | `asyncio.sleep(0.002)` → theoretical ≤ ~500 requests/s | FACT (code) |
| Payload in DataRequest | 7 bytes app data (+ MAC/PHY overhead not expanded here) | FACT |
| PHY bitrate | 250 kbps | FACT (802.15.4) |
| Example formula | `airtime ≈ frame_bits / 250000` | FACT (formula) |
| Example 100 B frame | ≈ 3.2 ms airtime if fully on-air | INFERENCE (illustrative) |
| Phase2E flood | `tx_ok_final=8609` over ≈142 s (`210610`→`210832`) ≈ **61 accepts/s** | FACT |
| Phase2F T3 | `tx_ok_final=7217` | FACT |
| `tx_ok` == on-air frames | **UNKNOWN / NOT equated** | UNKNOWN |
| MAC ACK / retries / queueing / CSMA backoff effect on duty | UNKNOWN | UNKNOWN |

**INFERENCE:** Even at ~60 accepts/s, aperture miss remains plausible if on-air bursts are short relative to CAP16 scheduling.  
**NEXT (gated):** Do **not** auto-start a large new RF series. Only if a follow-up is needed, prefer Config A/B from the parent brief (max available TX power, larger payload, moderate vs lower request rate derived from this implementation — not invented rates).

**WSDCGQ_GATE:** remains **B** / NOT_STARTED.

---

## Capability status (post-addendum)

| Capability | Status |
|------------|--------|
| EXTERNAL_RF_2437 | **PROVEN** |
| EXTERNAL_RF_2462 | **PROVEN** |
| LOCAL_AFFINE_CAL | **PARTIAL** |
| WIDE_OFFSET_MAPPING | **UNKNOWN** |
| RX_PASSBAND | **PARTIAL** |
| 540kHz_ARTIFACT | **CHARACTERIZED** |
| SLZB_NEARFIELD_GEOMETRY | **PHYSICALLY_CONFIRMED** |
| SLZB_CH11_RF | **NOT_PROVEN** (burst-in-aperture WEAK_PARTIAL / Off-DC Fall B) |
| WSDCGQ_RF_ATTRIBUTION | **NOT_STARTED** |

---

## Artefacts

| Path | Role |
|------|------|
| `dump_distribution/summaries/raw_inventory_unique.json` | Deduped RAW inventory |
| `dump_distribution/summaries/dump_distribution_latest.json` | Full per-dump stats + verdicts |
| `dump_distribution/plots/lo2403_*.png` | LO2403 plots |
| `dump_distribution/plots/lo2405_*.png` | LO2405 plots |
| `dump_distribution/plots/lo2407_*.png` | LO2407 plots |
| `PHASE2F-ADDENDUM-DUMP-DISTRIBUTION.md` | This report |

No RAW binaries were duplicated.
