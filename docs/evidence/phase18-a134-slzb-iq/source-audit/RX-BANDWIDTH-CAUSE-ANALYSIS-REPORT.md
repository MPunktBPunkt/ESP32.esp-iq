# RX Bandwidth Cause Analysis — A-2026-134

```yaml
schema: esp-iq.rx_bandwidth_cause_analysis.v1
audit_id: A-2026-134
phase: source-audit / cause-analysis
esp_iq_base: 4de11fa
upstream: ESPARGOS/esp-sdr@3ab3b65
method: source trace + existing evidence + LO2469 repro (no firmware change)
question: Can PHY-AUTO / BANDWIDTH explain prior RX measurement patterns?
```

## Executive answer

**PHY-AUTO / missing BANDWIDTH port cannot be shown to be the primary cause of Phase2H Zigbee NOT_OBSERVED.**  
Zigbee CH11 offsets used in Phase2H (±2 MHz around 2405 MHz) sit **deep inside** the empirical WLAN passband (~−12…+10 MHz −6 dB). Source shows analog filter is **independent of sample-rate Nyquist** and is **not programmed** by esp-iq CAP16.

What **is** corrected:

- Prior LO-scan `EXTERNAL_RF=YES` (2402–2411) is **invalid as RF anchor** (energy locked to BB=0).
- LO2469 extreme RMS from the one-shot scan is **NOT_REPRODUCIBLE**.
- `ANALOG_BW ≠ NYQUIST_BW` is a **SOURCE FACT**.

---

## 1. Source Facts

### 1.1 BANDWIDTH (upstream esp-sdr@3ab3b65, S3)

| Item | Value | Class |
|------|-------|-------|
| Command | `BANDWIDTH <MHz>` | FACT |
| Implementation | `rx_bandwidth_dcap(mhz)` → capacitor code | FACT `rx_bandwidth.h` |
| Apply | `rx_filter_apply()` writes BBTOP `0x67` regs **4/5**, bits `[5:0]`, host **0** on S3 | FACT `esp32s3/receiver.c` |
| Restore | calibrated registers restored after dump | FACT |
| `BANDWIDTH 0` | widest characterized setting (code 0), **not** true bypass | FACT `rx-controls.md` |
| `LPF AUTO` | `rx_filter = -1` → **do not overwrite** BBTOP (leave PHY-calibrated) | FACT |
| Advertised S3 range | **[13, 69, 1, 0]** MHz in `LIMITS?` | FACT `burst_limits.h` |
| Curve semantics | “Approximate two-sided usable bandwidth… measured noise spectrum… approximate **−3 dB full width**” at 2300 MHz / gain75 / 80 MS/s | FACT comment in `rx_bandwidth.h` |
| Not | ADC bandwidth, digital Nyquist, FFT bandwidth, precision datasheet −3 dB | FACT |

**Meaning of ~13–69 MHz:** upstream **characterized approximate two-sided noise-width (−3 dB full width style)**, not a guaranteed RF passband specification and not “±13…±69”.

### 1.2 PHY-AUTO / esp-iq CAP16 path

```
CAP16 / IQ CFG
  → IqCaptureController::capture
  → EspSdrCaptureAdapter::capture
  → prepare_rx(freqMhz)
       set_chanfreq / PBUS RX / rom_rx_gain_force(0,0)   # AGC hardware
       # NO BANDWIDTH / NO BBTOP / NO LPF write
  → dump_once (DUMP_CTRL rate + N)
  → pack_iq8_to
```

| Question | Answer | Class |
|----------|--------|-------|
| Does esp-iq write BANDWIDTH/BBTOP? | **No** (`rg` in `esp-iq/src/iq`: 0 hits) | FACT |
| Default | Whatever PHY left after WiFi/STA + `set_chanfreq` prep (“PHY auto / calibrated”) | FACT that code does not override; **actual code value UNKNOWN** |
| Different defaults per 16/40/80? | Rate only sets DUMP_CTRL bits; **no** analog BW branch in esp-iq | FACT |
| Reprogrammed on FREQ? | Only `set_chanfreq` (+ PBUS/AGC); not BBTOP | FACT |
| Changed by WiFi connect/disconnect? | Capture usually **cycles WiFi** after dump (`restoreWifi`); could disturb PHY state | **HYPOTHESIS** (mechanism exists; not measured as BW delta) |

### 1.3 Sample rate ↔ analog bandwidth

| Rate | DUMP | Fs | Analog filter in esp-iq | Digital decimation |
|-----:|------|----:|-------------------------|--------------------|
| 0 | no rate bits | 80 MS/s | untouched (PHY auto) | none in CAP path |
| 1 | bit15 | 40 MS/s | untouched | none (HW dump clock) |
| 6 | bit16 | 16 MS/s | untouched | none |

Upstream (S2 narrative, related): lower rates keep subsampled 80 MS/s stream **without digital filter**; analog independent — recommend narrowing `BANDWIDTH` if strong out-of-band. S3 CAP path: “No software resampling” (`receiver.c`).

**FACT: `ANALOG_BW ≠ NYQUIST_BW`.**  
±40/±20/±8 MHz are **digital complex Nyquist**, not the BBTOP setting.

### 1.4 CAP16 / CAP20 (reminder)

| | CAP16 | CAP20 |
|--|-------|-------|
| Wire | 8+8 int8 | packed IQ10 |
| N max | 16380 | 16380 |
| Duration | N/Fs | N/Fs |
| In esp-iq | yes | no |

---

## 2. Existing Measurement Evidence

### 2.1 Phase2K WLAN passband (CH6 @ 2437)

- Empirical −6 dB LO offsets ≈ **(−12, +10) MHz** — **INFERENCE** (`PHASE2K-REPORT.md`).
- Exact analog edge — **UNKNOWN**.
- Half-window order **~10…12 MHz** — **INFERENCE**.

### 2.2 LO channel scan regimes (existing RAWs)

| Group | RMS med | Peak @ 0 | Characterization |
|-------|--------:|---------:|------------------|
| 2402–2411 | ~71 | **10/10** | elevated RMS/clip; **DC-locked** |
| 2412–2468 | ~9 | mostly | quieter midband |
| 2469 (one-shot) | 124 | yes | extreme clip 0.45 |
| 2470–2480 | ~9 | mixed | mostly floor-like |

### 2.3 LO2469 repro (this audit)

5 reps × LO ∈ {2467…2471}, N=16380, rate6, same .88 path:

| LO | rms_med | high_rms≥50 |
|---:|--------:|------------:|
| 2467 | 8.35 | 0 |
| 2468 | 8.89 | 0 |
| **2469** | **8.31** | **0** |
| 2470 | 8.25 | 0 |
| 2471 | 8.24 | 0 |

**LO2469 anomaly: NOT_REPRODUCIBLE** (evidence under `source-audit/lo2469-repro/`).

### 2.4 EXTERNAL_RF heuristic correction

All 8 prior `YES` had `near_dc_peak_hz == peak_frequency_hz == 0`.  
Corrected: **0 RF anchors**; reclass **INTERNAL_OR_UNKNOWN_DC_REGIME**  
(`EXTERNAL_RF_HEURISTIC_CORRECTION.json`).

### 2.5 Phase2H Zigbee offsets (FACT from prior reports)

Standard Zigbee CH11 RF = **2405 MHz** (not 2410). Phase2H used LO **2403 / 2407** → BB ≈ **+2 / −2 MHz**. Overlap with MAC TX **PROVEN**; Zigbee-band effect **NOT_OBSERVED**.

### 2.6 TEST 8 (.89 Off-DC stimulus)

ACM1 currently boots **NCO-IQ-TX**, not the classic ESP32SDR `TXTONE` path used by `cw_loopback.py`.  
**NOT_RUN** in this audit (path not in ready TXTONE configuration). No causal claim from new stimulus.

---

## 3. Causal Assessment

| Hypothesis | Verdict | Why |
|------------|---------|-----|
| **PHY-AUTO / BANDWIDTH explains ±10 MHz WLAN passband** | **PARTIALLY_SUPPORTED** | Analog filter *can* be ~13–69 MHz two-sided open; empirical ~±10–12 MHz is *compatible* with a mid/narrow PHY setting — but **actual BBTOP code during CAP is unread/UNKNOWN**, so not proven causal |
| **PHY-AUTO explains Phase2H Zigbee miss** | **NOT_SUPPORTED** | Needed BB offsets ±2 MHz are well inside empirical passband; filter alone does not explain absence |
| **LO/PLL regime (2402–2411)** | **PARTIALLY_SUPPORTED** | Persistent DC-locked high RMS/clip across 10 LOs in one scan; no source special-case found; mechanism UNKNOWN |
| **ADC/gain / AGC** | **PARTIALLY_SUPPORTED** | High clip in low-end cluster; AGC on continuous energy known to clip (upstream docs); not uniquely proven |
| **DC / LO leakage** | **SUPPORTED** (as characterization of YES cluster) | Peaks exactly at BB=0; invalid as external RF anchors |
| **External RF for prior YES** | **NOT_SUPPORTED** | DC-only peaks; no Off-DC identity |
| **Capture aperture (~1 ms)** | **SUPPORTED** (timing miss class) | Still best explanation class for bursty WLAN/Zigbee NOT_OBSERVED when passband OK |
| **RX blanking / WiFi cycle** | **UNKNOWN** | WiFi teardown/restore exists; not isolated in these tests |
| **LO2469 sticky one-shot** | **SUPPORTED as artifact class** | NOT_REPRODUCIBLE on targeted repeats |

### Explicit TEST 4 answer

«Kann PHY-AUTO/BANDWIDTH-Default das beobachtete WLAN-Passband (~−12…+10 MHz) erklären?»  
→ **PARTIALLY_SUPPORTED** (plausible scale; actual setting not measured).

### Explicit TEST 10 answer

«Kann fehlender Zigbee-Band-Effekt in Phase2H durch PHY-AUTO/BANDWIDTH erklärt werden?»  
→ **NOT_SUPPORTED** as primary cause (offsets inside empirical passband).

---

## 4. CAP20 Assessment

| Aspect | Assessment |
|--------|------------|
| resolution benefit | Possible for floor/SNR/quantization forensics | **INFERENCE** |
| capture-duration benefit | **None** (same N) | FACT |
| timing benefit | **None** | FACT |
| expected relevance now | **Low** for Zigbee timing / LO regime questions | INFERENCE |
| **Decision** | **Do not port CAP20 now** | |

`CAP20 ≠ Lösung für das Timing-Problem` — **FACT**.

---

## 5. Next-step decision (TEST 11)

| Option | Decision |
|--------|----------|
| **A — BANDWIDTH port** | **Deferred lab-only candidate** — controllable parameter exists upstream; useful to *falsify* passband causality, not justified as product port yet |
| **B — CAP20 port** | **No** for current questions |
| **C — Stage-2 multi-dump/ring** | **Primary** if goal remains catching short Zigbee/WLAN bursts beyond ~1 ms |
| **D — Combination** | Only after A lab falsification *or* independent RX-path proof |

**Priority:** **C** for aperture; optional **minimal A lab probe** (not product) if we need to falsify analog-BW causality with Off-DC tone + `LPF?` readout.

### Minimal BANDWIDTH lab (TEST 12 — prepared, not implemented)

If/when probing:

1. Temporary lab build or esp-sdr desk FW with `BANDWIDTH` + `LPF?` readout.
2. Fixed Fs=16 MS/s, N=16380, fixed Off-DC stimulus.
3. Compare BW_low / BW_mid / BW_high: OBW, floor, detectability.
4. **Falsifier:** if passband shape unchanged across BW settings → BANDWIDTH does **not** explain empirical ±10 MHz.

---

## 6. Claims hygiene

| Claim | Status |
|-------|--------|
| ±40 MHz analog | **REJECTED** (Nyquist only @ 80 MS/s) |
| ±10 MHz as source FACT | **REJECTED** — measurement INFERENCE |
| CAP20 = 20 MS/s | **REJECTED** |
| CAP16 = 16-bit wire | **FACT** |
| FREQ = absolute RF | **REJECTED** |
| Prior LO-scan EXTERNAL_RF YES anchors | **REJECTED** as RF anchors |

---

## NEXT STEP (max 3)

1. Treat Stage-2 multi-dump/longer aperture as the main path for bursty SLZB/WLAN detection timing.
2. Keep CAP16 format contract; do **not** port CAP20 for this cause.
3. Optional: minimal BANDWIDTH/`LPF?` lab falsification with controlled Off-DC tone (desk esp-sdr or tiny lab fork) — only if analog-filter causality must be closed.

---

## Evidence paths

- This report: `source-audit/RX-BANDWIDTH-CAUSE-ANALYSIS-REPORT.md`
- Prior source audit: `source-audit/RF-LO-CAPTURE-SOURCE-AUDIT-REPORT.md`
- LO2469 repro: `source-audit/lo2469-repro/`
- EXTERNAL_RF correction: `source-audit/EXTERNAL_RF_HEURISTIC_CORRECTION.json`
- Phase2K: `phase2k/PHASE2K-REPORT.md`
- Phase2H: `phase2h-rx-decision/PHASE2H-RX-DECISION-REPORT.md`
