# Phase 2i Follow-up — CAP16 Floor / Rail / TX−Idle Forensics

```yaml
audit_id: A-2026-134
phase: 2i-floor-forensics
title: Existing Phase2i IQ forensics (no new RF sweep)
date: 2026-12-02
status: PARTIAL — rail not Phase2e; TX−idle discriminating lobe NOT FOUND on available proxy raws; nearfield IQ dumps missing
product_repo: ESP32.esp-iq
parent: PHASE2I-REPORT.md (HEAD evidence 065808a / 876d2e7)
```

## 1. Scope

Host-only analysis of **already captured** Phase 2i evidence. No new LO sweep, no WSDCGQ hunt, no decoder, no 25/30 MHz offset assumption, no firmware change.

Questions:

1. Is the high LO‑2405 floor valid RF, ambient WLAN, DC/LO leakage, or CAP16/rail artifact?
2. Are TX and idle captures actually different?
3. Is the ≈−540 kHz peak shared by TX and idle?
4. Is there a reproducible TX−idle difference component compatible with an 802.15.4 burst?
5. Are dumps Phase‑2e rail / byte-identical?
6. Which metric should the next controlled RF test use?

## 2. Input Evidence

| Path | Role |
|------|------|
| `PHASE2I-REPORT.md` | parent verdict |
| `summaries/nearfield_reposition_short.json` | nearfield TX/idle **metrics only** |
| `logs/nearfield_reposition_short.log` | nearfield transcript |
| `summaries/slzb_latest.json` | confirmed ZNP flood + LO search metrics |
| `summaries/slzb_ambient_without_znp_TX.json` | aborted non-TX run (negative control) |
| `raw/slzb_tx_lo2405_*.bin` (8×8192 B) | only LO2405 IQ dumps |
| `raw/bw_rate{0,6}_*.bin` | rate/BW WLAN-LO2437 bins |
| `phase2e/PHASE2E-REPORT.md` + `phase2e/raw/A_cont_*_19d396bc…` | sticky rail reference `0x81×N` |
| `host/analyzer/tests/live_a134_phase2i_slzb_stimulus.py` | capture/analyze definitions |

Artifacts from this follow-up: `forensics/summaries/*`, `forensics/plots/*`.

## 3. Raw Inventory

### RAW_DATA_AVAILABLE

| Dataset | Available? |
|---------|------------|
| Nearfield per-capture IQ (TX & IDLE, rate 0/6) | **NO** — script stored median metrics JSON only |
| Confirmed-run idle IQ after flood stop | **NO** — metrics in JSON only (`idle_after_tx_stop`) |
| LO2405 IQ during confirmed SLZB flood | **YES** — 4 bins |
| LO2405 IQ during ambient / no-ZNP attempt | **YES** — 4 bins (filenames say `slzb_tx_` but `tx_ok` was null) |
| Pairwise nearfield TX−IDLE PSD | **NOT COMPUTABLE** from nearfield raws |
| Proxy same-LO TX vs ambient PSD | **YES** (documented proxy; different session/geometry) |

**FACT:** Nearfield FAIL numbers (TX/idle ≈0.89 / 0.99, peak ≈−540 kHz) exist only as **aggregated metrics**, not as recoverable IQ dumps.

### Inventory table (LO2405 IQ dumps)

| capture_id | mode | rate | LO | N | size | energy (JSON) | RMS | min | max | SHA256 (12) | rail_status | source |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---|---|
| `…_00022b9374a8` | AMBIENT_NO_ZNP | 0 | 2405 | 4096 | 8192 | 9616.7 | 98.06 | −127 | 127 | `00022b9374a8` | NON_CONSTANT | phase2i/raw |
| `…_8124d7f60155` | AMBIENT_NO_ZNP | 0 | 2405 | 4096 | 8192 | 9715.1 | 98.57 | −127 | 127 | `8124d7f60155` | NON_CONSTANT | phase2i/raw |
| `…_1d7469efca40` | AMBIENT_NO_ZNP | 0 | 2405 | 4096 | 8192 | 9731.5 | 98.65 | −127 | 127 | `1d7469efca40` | NON_CONSTANT | phase2i/raw |
| `…_38f375464dfb` | AMBIENT_NO_ZNP | 0 | 2405 | 4096 | 8192 | 9719.9 | 98.59 | −127 | 127 | `38f375464dfb` | NON_CONSTANT | phase2i/raw |
| `…_3a63a58d6497` | TX_CONFIRMED_FLOOD | 0 | 2405 | 4096 | 8192 | 10015.6 | 100.08 | −127 | 127 | `3a63a58d6497` | NON_CONSTANT | phase2i/raw |
| `…_74af61325915` | TX_CONFIRMED_FLOOD | 0 | 2405 | 4096 | 8192 | 10022.5 | 100.11 | −127 | 127 | `74af61325915` | NON_CONSTANT | phase2i/raw |
| `…_8e291a8ca68d` | TX_CONFIRMED_FLOOD | 0 | 2405 | 4096 | 8192 | 9889.7 | 99.45 | −127 | 127 | `8e291a8ca68d` | NON_CONSTANT | phase2i/raw |
| `…_8772e9d99267` | TX_CONFIRMED_FLOOD | 0 | 2405 | 4096 | 8192 | 9792.8 | 98.96 | −127 | 127 | `8772e9d99267` | NON_CONSTANT | phase2i/raw |

Timestamps: ambient set ≈14:45 local; confirmed flood ≈14:52 local (from file mtimes / JSON `utc`).

**FACT:** 8/8 LO2405 SHAs unique — no byte-identical reuse across or within modes.  
**FACT:** Confirmed vs ambient SHA sets are disjoint.

Nearfield metrics (no IQ) remain in `summaries/nearfield_reposition_short.json` (6 idle + 6 TX per rate 0/6).

## 4. Rail Forensics (TEST 1)

### Phase‑2e reference

| Item | Value |
|------|------:|
| SHA prefix | `19d396bc…` |
| packed bytes | `0x81` repeated |
| decoded | `I=−127`, `Q_bb=+127` |
| uniq IQ pairs | **1** |
| RMS | **≈179.605** |

### LO2405 Phase‑2i dumps vs reference

| Check | Result |
|-------|--------|
| `phase2e_packed_rail_sig` (`0x81×N` / constant I=−127,Q=+127) | **false** on all 8 |
| constant IQ | **false** (≈960–1022 unique IQ pairs) |
| frac `I==−127` | ≈0.28–0.30 |
| frac `Q_bb==+127` | ≈0.0002–0.0005 |
| RMS | ≈98–100 (**≠** 179.6) |
| first bytes (TX example) | `816b817e817e817e` (not `81818181…`) |

**Classification: `RAIL_NOT_INDICATED`** for the Phase‑2e sticky constant-rail failure mode.

**FACT:** These dumps are **not** the known Phase‑2e byte-identical rail.  
**FACT:** I is frequently at −127 (~29%) while Q is multi-valued → **asymmetric clipping / rail-proximity**, not constant-rail publish.  
**INFERENCE:** High total energy / RMS≈100 is consistent with a busy, often clipped IQ process — not with sticky dump replay.  
**REJECTED:** Explaining nearfield TX/idle≈1 solely as “Phase‑2e rail reuse”.

## 5. TX vs Idle PSD (TEST 2)

### Method (documented)

- Decode CAP16 → complex IQ (`iqviz.decode_cap16`)
- Remove complex mean (DC treated separately)
- Hann window, NFFT=4096, same scaling: \(P = |X|^2 / (f_s \sum w^2)\)
- Median PSD across 4 TX_CONFIRMED vs 4 AMBIENT_NO_ZNP
- Report \(\Delta(f)=P_{TX}-P_{AMB}\) and \(P_{TX}/P_{AMB}\)

### Proxy caveat (IMPORTANT)

True nearfield idle IQ **does not exist on disk**.  
PSD comparison uses **confirmed flood TX** vs **ambient-without-ZNP** at the **same LO label 2405 / rate0 / N=4096**.

This is a **PROXY**, not the nearfield geometry and not the confirmed-run post-stop idle.

### Result

| Metric | Value |
|--------|------:|
| time-domain mean\|z\|² TX / AMB | **≈1.024** |
| integrated \(\sum\Delta / \sum P_{AMB}\) | ≈0.058 |
| max \(\Delta\)dB (excl DC) | +14.4 dB @ ≈−38.5 MHz (sparse bin; not a stable lobe) |
| min \(\Delta\)dB | −21.0 dB @ ≈−0.80 MHz |

Plots: `forensics/plots/psd_tx_vs_ambient_lo2405.png`, `psd_zoom_pm3mhz.png`.

**FACT (proxy):** No large, stable broadband TX>ambient PSD lift across the main energy region.  
**FACT (nearfield JSON):** Total-energy TX/idle ratios 0.89 (rate6) and 0.99 (rate0).  
**INFERENCE:** Available evidence does **not** show a discriminatory TX−idle spectral difference at LO2405.  
**REJECTED:** Using missing contrast to claim “SLZB RF absent from IQ”. Absence of contrast ≠ proof of absence.

## 6. −540 kHz Analysis (TEST 3)

| Source | peak (excl DC / ±2 MHz method) |
|--------|-------------------------------:|
| Nearfield idle rate6 | −539062.5 Hz |
| Nearfield TX rate6 | −539062.5 Hz |
| Nearfield idle rate0 | −546875.0 Hz |
| Nearfield TX rate0 | −546875.0 Hz |
| Proxy TX median (PSD) | −546875 Hz |
| Proxy AMB median (PSD) | −527344 Hz |

Local ±250 kHz around −540 kHz (proxy median PSD):

| | TX | AMB | ratio |
|--|---:|---:|------:|
| band energy | 0.119 | 0.119 | **≈1.005** |

Energy decomposition (proxy TX[0]): ~34% of PSD in ±200 kHz of the non-DC peak; ~82% within ±2 MHz excl DC; DC bin negligible (~3e−5).

**Classification:** `FIXED_ARTIFACT_CANDIDATE`  
**Subclass (not asserted as proven):** `CAPTURE_ARTIFACT` **or** `DC/LO_LEAKAGE_CANDIDATE` **or** `AMBIENT_RF` → overall **UNKNOWN** mechanism.

**FACT:** Nearfield TX and idle report **identical** peak frequencies per rate.  
**FACT:** Proxy TX and ambient share the same ~−0.53 MHz neighborhood with ≈equal local energy.  
**INFERENCE:** The −540 kHz feature is **not SLZB-TX-gated**.  
**REJECTED:** Calling it proven “LO leakage” without a controlled LO/hardware A/B.

## 7. Difference Spectrum / 802.15.4-like component (TEST 4)

Sliding-band search on \(\Delta(f)\) for half-widths 0.5 / 1 / 2 / 3 / 5 MHz (best center per width):

| half (MHz) | best center | TX/AMB band energy |
|-----------:|------------:|-------------------:|
| 0.5 | +1.0 MHz | 1.10 |
| 1.0 | +1.5 MHz | 1.10 |
| 2.0 | −3.0 MHz | 1.19 |
| 3.0 | −1.0 MHz | 1.05 |
| 5.0 | −2.5 MHz | 1.05 |

No band reached TX/AMB ≥1.3 with a reproducible, isolated positive \(\Delta\) shape.

**802154_LIKE_COMPONENT: `NOT_FOUND`** (on proxy raws).  
**UNKNOWN** for true nearfield idle (no IQ).

## 8. Time-domain / STFT (TEST 5)

Short-time energy (win=256 @80 MS/s ≈3.2 µs, hop=64):

| mode | median burstiness (max/median) |
|------|-------------------------------:|
| TX_CONFIRMED | ≈1.11–1.13 |
| AMBIENT_NO_ZNP | ≈1.13–1.17 |

Plot: `forensics/plots/ste_tx_vs_ambient.png`.

**FACT:** No TX-only short bursts standing out vs ambient proxy under this aperture.  
**INFERENCE:** Either no strong on-air SLZB energy in these 51 µs captures, or duty/aperture miss, or common floor dominates STE.  
**REJECTED:** Claiming tight correlation to ZNP accept timestamps (not available in dumps).

## 9. Rate6 vs Rate0 (TEST 7)

Nearfield JSON (same LO2405 geometry):

| | Idle E | TX E | TX/idle |
|--|-------:|-----:|--------:|
| rate6 (±8 MHz Nyquist) | 9872 | 8798 | 0.89 |
| rate0 (±40 MHz Nyquist) | 9849 | 9721 | 0.99 |

Proxy LO2405 rate0 PSD: **≈91%** of spectral power within ±8 MHz (beyond-8 fraction ≈0.09).

BW bins at LO2437 (separate WLAN check): rate0 shows energy beyond ±8 MHz; rate6 does not — consistent with Phase2i BW FACT.

**FACT:** Nearfield total energy barely depends on rate 0 vs 6.  
**INFERENCE:** Compatible with a floor whose **dominant power already lies inside ±8 MHz** (the −540 kHz / ±2 MHz region), so widening Nyquist does not inflate total energy much.  
**REJECTED:** “Equal E at rate0/6 ⇒ invalid capture” without further structure checks (structure here is non-rail and peaked).

## 10. WLAN Assessment (TEST 6)

Known setup: Fritz STA Ch6 = 2437 MHz; LO label 2405 ⇒ WLAN baseband offset **+32 MHz** (inside rate0 ±40 MHz; outside rate6 ±8 MHz).

Proxy PSD energy in ±5…10 MHz around **+32 MHz**:

| window | frac of total TX PSD |
|--------|---------------------:|
| ±5 MHz | ≈0.00025 |
| ±10 MHz | ≈0.00061 |

**WLAN_FLOOR status: `WLAN_COMPATIBLE`** (geometry allows WLAN into rate0 span)  
**not `WLAN_SUPPORTED`** as the **dominant LO2405 floor** — the measured power is concentrated near **−0.54 MHz**, not +32 MHz.

**FACT:** +32 MHz WLAN-offset binning holds ≪1% of PSD in these LO2405 dumps.  
**INFERENCE:** Turning WLAN off may change beyond-8 MHz crumbs but is **unlikely alone** to remove the −540 kHz-dominated floor.  
**REJECTED:** “Floor **is** WLAN” as FACT from frequency-coincidence only.

## 11. Total-Energy Assessment (TEST 8)

Conceptual split observed:

| Component | Observation |
|-----------|-------------|
| DC | negligible in PSD |
| Fixed ~−540 kHz feature | large, **shared** TX↔idle/ambient |
| Ambient / other BB | present; TX not clearly larger |
| Possible SLZB | **not resolved** above common floor |
| Noise | residual |

Nearfield total-energy TX/idle ≤1; proxy time-energy TX/AMB ≈1.02.

**FACT:** Total Energy at LO2405 is dominated by a **common** component.  
**INFERENCE / operational rule:** **Total Energy is not discriminatory for RF attribution in this configuration.**  
Next metrics should be: mean-removed PSD Δ(f), band-limited energy excluding the fixed −540 kHz notch/peak region, STE burstiness, and/or SENTINEL with thresholds referenced to that artifact.

## 12. Decision on WLAN-OFF (TEST 9)

**WLAN-OFF A/B: OPTIONAL / SECONDARY**, not the primary next step.

Rationale: spectral mass is not at the WLAN offset. A short ON/OFF A/B at LO2405 rate0 could still falsify residual WLAN contribution to the ~9% beyond-8 MHz power, but should not be expected to create SLZB contrast by itself.

If run: equal N, save **raw IQ** for idle+TX under WLAN ON and OFF.

## 13. Decision on further LO Sweep (TEST 10)

**`LO_SWEEP_DEFERRED`**

Gates:

1. CAP16 raws valid non-Phase2e-rail — **PASS** (for available bins)
2. Discriminating TX−idle signal measurable — **FAIL / NOT SHOWN** on proxy + nearfield metrics
3. Metric not floor-dominated — **FAIL** for Total Energy; PSD Δ also flat in main band

Do **not** expand LO search until a capture stores paired TX/idle IQ and a metric beats the common −540 kHz floor.

## 14. Classification Matrix

### FACT
- Nearfield IQ dumps were never saved; only JSON metrics.
- Eight LO2405 IQ dumps exist (4 ambient-no-ZNP, 4 confirmed TX); all unique SHAs; none match Phase2e `0x81` rail.
- RMS≈98–100, ~1000 IQ pairs; ~29% I at −127 (asymmetric clip), not flat RMS179.6 rail.
- Nearfield peak ≈−540 kHz identical in TX and idle (per rate).
- Proxy PSD: TX/AMB time-energy ≈1.02; local −540 kHz energy ratio ≈1.00.
- No ≥1.3 localized TX/AMB band found in Δ(f) search.
- WLAN +32 MHz region ≪1% of LO2405 PSD.
- Parent statuses unchanged: Phase2g chain PASS; Phase2h LO mapping open; Phase2i SLZB RF attribution NOT PROVEN.

### INFERENCE
- Dominant LO2405 floor is a **shared non-TX-gated** baseband feature near −0.54 MHz plus in-band power, not Phase2e sticky rail and not primarily WLAN@+32 MHz.
- Total Energy cannot decide SLZB presence/absence here.

### HYPOTHESIS
- −540 kHz could be capture/LO/DC-side artifact or a persistent ambient tone; needs controlled A/B.
- SLZB air energy may still be under the floor or outside these 51 µs apertures.

### UNKNOWN
- Absolute LO↔RF mapping (still UNKNOWN).
- Whether true nearfield idle IQ would show a hidden Δ(f) (cannot test without raws).
- Fraction of ZNP accepts that radiated.

### REJECTED
- LO2405 is wrong (**not shown**).
- ±25/30 MHz offset confirmed (**not shown**).
- “SLZB not received” as FACT from TX/idle≈1.
- “Floor is WLAN” as FACT.
- Phase2e rail as explanation of these LO2405 dumps.

## 15. Final Verdict

| Gate | Status |
|------|--------|
| RAW nearfield TX/IDLE IQ | **NO** |
| Proxy LO2405 IQ forensics | **DONE** |
| Rail vs Phase2e | **`RAIL_NOT_INDICATED`** |
| TX−IDLE difference (discriminating) | **`NOT_FOUND`** (proxy) / **UNKNOWN** (nearfield raw) |
| −540 kHz | **`FIXED_ARTIFACT_CANDIDATE`** |
| 802.15.4-like Δ component | **`NOT_FOUND`** |
| WLAN as dominant floor | **`WLAN_COMPATIBLE` only** |
| LO mapping | **`UNKNOWN`** (unchanged) |
| SLZB RF @ LO2405 | **`NOT_PROVEN`** (unchanged) |
| Overall follow-up | **`PARTIAL`** |

Defaults retained:

```
LO_MAPPING = UNKNOWN
SLZB_RF_AT_LO2405 = NOT_PROVEN
CAPTURE_VALIDITY = NON_PHASE2E_RAIL (available bins); NEARFIELD_IQ_MISSING
TOTAL_ENERGY_AS_RF_METRIC = QUESTIONABLE / NOT_DISCRIMINATORY
```

## 16. Recommended next experiment

**Primary (required before another LO sweep):**

1. Short LO2405 capture with **raw IQ saved for every idle and TX capture** (rate6 and rate0), same N, confirmed ZNP flood, wait for `smlight_socket_clients=0`.
2. Analyze with **mean-removed PSD Δ(f)**, band energy **excluding ±200 kHz around the persistent −540 kHz peak**, plus STE — do **not** gate on Total Energy alone.

**Secondary (optional):**

3. Brief WLAN ON/OFF A/B only after raw-paired TX/idle exists, to bound the small beyond-8 MHz contribution.

**Deferred:**

4. `LO_SWEEP_DEFERRED` until a discriminating metric exists.

## Analysis artifacts

| Path | Role |
|------|------|
| `forensics/summaries/floor_forensics_latest.json` | full machine summary |
| `forensics/summaries/inventory.json` | capture inventory |
| `forensics/plots/psd_tx_vs_ambient_lo2405.png` | median PSD / Δ / ratio |
| `forensics/plots/psd_zoom_pm3mhz.png` | ±3 MHz zoom |
| `forensics/plots/ste_tx_vs_ambient.png` | short-time energy |
| `forensics/plots/iq_scatter_vs_phase2e.png` | IQ scatter vs rail ref |

## Git

COMMIT: (pending)
