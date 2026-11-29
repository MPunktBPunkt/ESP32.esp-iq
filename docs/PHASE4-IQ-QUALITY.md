# Phase 4 — RF/IQ Signalqualität und messtechnische Charakterisierung

Status: **PASS** (with documented UNKNOWNs)  
Date: 2026-11-29  
Firmware baseline: **0.2.0 unchanged** (no CAP16 behaviour change)  
Audit: A-2026-125 · priors A-2026-121 / A-2026-124  
Tools: `tools/iq_quality.py`, `tools/iqviz.py`, `tools/iqcap_tool.py`

## Goal

Characterize what CAP16 IQ actually contains and how stably we can measure it.
**Not** a BLE demodulator. **Not** absolute dBm / absolute RF-frequency calibration.

## Verdict (short)

| Question | Result |
|----------|--------|
| Synthetic frequency/amplitude matrix | **PASS** (11/11) |
| Real A/B/C statistics | **PASS** |
| DC / I/Q imbalance characterized | **PASS** (measured values) |
| ±f behaviour | **PASS** (synthetic + real) |
| Capture-to-capture stability | **PASS as measurement** — content is **not** stationary |
| Controlled RF reference tone | **UNKNOWN** (no lab generator/SA run in this session) |
| Burst waterfall multi-capture | **PASS** |
| Remote-capture architecture | Documented (design only) |
| ESP analysis-display feedback | Documented (design only) |
| Unjustified dBm / abs-RF claims | **None** |

---

## 4A — Forensics (no new assumptions)

### Sample representation (FACT)

| Property | Value | Evidence |
|----------|-------|----------|
| Wire format | `cap16_i_negq_int8` | Adapter + IQCAP header |
| Packing | per word: `I = (w>>2)&0xFF`, `Q_wire = (w>>12)&0xFF` | `EspSdrCaptureAdapter::pack_iq8_to` = esp-sdr@`3ab3b65` |
| Host decode | `I = int8(wire[0])`, `Q = -int8(wire[1])` | `iqviz.decode_cap16` |
| Signedness | signed int8 after decode (−128…127; pack uses 8 MSBs of 10-bit fields) | code |
| Polarity | wire Q is **negated** relative to mathematical Q | FACT (naming + host decode) |
| Sample rate codes | 0→80 MS/s, 1→40 MS/s, 6→16 MS/s | `cap16_host.RATE_HZ` / SerialLab |
| Max samples | 16380 | `IQ_CAP16_MAX_SAMPLES` |
| Default | 4096 | `IQ_CAP16_DEFAULT_SAMPLES` |
| Buffer | `IQ_BUFFER @ 0x3fcd0000` | adapter |
| Dump regs | `DUMP_CTRL 0x60033d5c`, `DUMP_LANE 0x60033d90`, `SRAM_OWNER 0x600c101c` | adapter |
| Capture timing | measured `cap_us` ≈ samples/Fs (e.g. 4096≈56 µs, 16380≈209 µs) | Phase 2 |
| CRC | zlib/esp_rom_crc32_le over packed payload | FACT |

### RF center frequency (FACT vs UNKNOWN)

| Statement | Class |
|-----------|-------|
| Firmware calls `set_chanfreq(freqMhz, 0)` for WiFi channel MHz (2412…2472 step 5, or 2484) | FACT (code path) |
| Non-channel MHz fall back to 2412 with log | FACT |
| `center_frequency_hz` in IQCAP is **host/config metadata**, not a measured LO | FACT |
| Absolute RF mapping of baseband bin *f* → RF = f_c + f is **assumed**, not lab-proven here | **UNKNOWN / INFERENCE** |
| Current FFT axis is **relative baseband** ±Fs/2 | FACT (Phase 3/4) |
| Gain path uses `rom_rx_gain_force(0,0)` (HW AGC) — no absolute gain table | FACT → **no dBm** |
| Physical meaning of a given int8 count in volts/dBm | **UNKNOWN** |

### What CAP16 IQ *is* (evidence-based)

- **FACT:** Discrete IQ **bursts** from the S3 modem dump path, packed as int8 I/−Q, CRC-protected.
- **FACT:** Host can recover relative baseband spectrum peaks from synthetic IQ with bin accuracy.
- **INFERENCE:** Real captures contain a mixture of DC, ambient 2.4 GHz energy folded to baseband, and dump artefacts; content varies burst-to-burst.
- **HYPOTHESIS:** Dominant ~6 MHz peaks in some ambient captures are real in-band energy relative to the tuned LO — **not** proven against a calibrated generator in Phase 4.
- **REJECTED:** Continuous spectrum analyzer; absolute RF frequency claim from FFT alone; dBm calibration.

---

## 4B — Synthetic test matrix

Runner: `python3 tools/iq_quality.py synthetic-matrix --out docs/evidence/phase4/synthetic`

| Case | Expected | Result | Notes |
|------|----------|--------|-------|
| dc | DC dominates | PASS | dc_dbfs = max |
| tone_p1M / m1M | ±1 MHz | PASS | nearest bin; image_rej ≫ 100 dB |
| tone_p10M / m10M | ±10 MHz | PASS | exact 10 MHz bin; image_rej ≫ 100 dB |
| two_tones | 5 MHz + −12 MHz | PASS | both in top peaks |
| amp_0p3 / amp_0p9 | peak @ 8 MHz; RMS ratio ≈ 1/3 | PASS | ratio_obs 0.3329 vs 0.3333 |
| phase_pi2 | 7 MHz peak | PASS | |
| noise | no tone gate | PASS | |
| tone_plus_noise | 6 MHz | PASS | |

FFT: Hann, N=4096, Fs=80e6 → **bin ≈ 19.53125 kHz**.  
Artefacts: `docs/evidence/phase4/synthetic/` (+ burst waterfall PNG).

**Leakage:** Hann window used; single-bin tones land on/near FFT bins by construction — residual leakage not separately scored beyond peak location PASS.

---

## 4C — Real captures A / B / C

Inputs: Phase-3 IQCAP references (bit-exact Phase-2 payloads).

| Metric | A (4096) | B (4096) | C (16380) |
|--------|----------|----------|-----------|
| mean I / Q | −6 / +20 | −0.21 / −0.33 | −2.47 / −0.76 |
| RMS I / Q | 6 / 20 | 4.25 / 4.04 | 11.58 / 11.26 |
| AC RMS I / Q | **0 / 0** (pure DC) | 4.24 / 4.03 | 11.31 / 11.23 |
| I/Q AC ratio | n/a | **1.052** | **1.007** |
| complex RMS | 20.88 | 5.86 | 16.15 |
| DC mag | 20.88 | 0.39 | 2.58 |
| top non-DC peak | noise floor (−90 dBFS) | **+5.996 MHz @ 0 dBFS** | **+6.006 MHz @ −1.1 dBFS** |
| +f / −f energy frac | ~0.50 / 0.50 | 0.49 / 0.51 | 0.48 / 0.52 |
| payload SHA-256 | `d1bf4eb9…` | `4ed19a60…` | `f1261389…` |

Interpretation discipline:

- A is a **DC-only** burst (constant I/Q). Treat as dump/AGC/LO condition, **not** as “no RF universe”.
- B/C show similar ~6 MHz dominant baseband energy with near-unity I/Q AC ratio.
- Spectral symmetry is approximately balanced (± few % energy); **not** claimed as image-free RF proof.

Artefacts: `docs/evidence/phase4/real/`.

---

## 4D — Controlled RF reference

| Item | Status |
|------|--------|
| HF/RF signal generator run | **UNKNOWN** — not executed in this session |
| Controlled BLE beacon as RF source | **UNKNOWN** |
| Spectrum analyzer comparison | **UNKNOWN** |
| Expected vs measured relative frequency | **UNKNOWN** |

Acceptance: documented as UNKNOWN rather than assumed.  
When lab gear is available, repeat: known RF → `.88` CAP16 → IQCAP → FFT peak vs SA, still **without** inventing dBm.

---

## 4E — IQ quality metrics

### DC offset

- Synthetic DC case: recovered as DC bin.
- Real: A/wifi_recovery-class captures can be **100% DC** (AC RMS = 0).
- Signal-bearing B/C: DC mag ≪ peak magnitude; DC still visible in spectrum (C: DC is absolute max bin).

### I/Q imbalance (amplitude)

| Capture class | AC RMS(I)/RMS(Q) |
|---------------|------------------|
| B | 1.052 |
| C | 1.007 |
| Phase-2 iqcap08_0 / _1 | ≈ 1.088 / 1.091 |

→ Amplitude imbalance on the order of **~1–9%** when AC energy exists. Cause (ADC/modem/pack/ambient) **not** attributed.

### Image rejection

- Synthetic one-sided tones: image_rejection_db **> 100 dB** (numerical floor of FFT).
- Real ambient: image metric vs mirrored bin is **not** a calibrated IRR number (unknown whether energy at −f is independent signal). Reported raw in quality JSON only.

### Frequency accuracy / sampling stability

- Synthetic: peak within **1 bin** of expected.
- Real ambient peaks near **+6.0 MHz** recur across B, C, iqcap08_* — **INFERENCE:** environment or LO-relative feature; **not** absolute RF ID.
- Capture-to-capture **payload content is not stable** (different SHA-256, RMS, DC vs AC). Stability claim limited to: **same Fs/N pipeline**; **same peak class when energy present**.

Artefacts: `docs/evidence/phase4/stability/`.

---

## 4F — Burst waterfall as measurement tool

- Synthetic matrix → `synthetic_burst_waterfall.png`
- Real A/B/C → `real_burst_waterfall.png` (rows resampled to common width)
- Stability set → analysis waterfall under `stability/analysis_4096/`

Still **discrete IQ bursts**, not continuous SA.

---

## 4G — BLE demodulator

**Not implemented** (by design). No CRC recovery, advertising decode, libbtbb, or gr-bluetooth.

---

## 4H — Remote capture architecture (design)

Preferred future stack:

```text
ESP32-S3  --TCP-->  PC  --> IQCAP --> Analyzer
```

| Topic | Assessment |
|-------|------------|
| Payload size | 16380 samples × 2 B ≈ **32 KiB** + small header |
| Transport | **TCP** sequenced frames preferred over HTTP/SSE bulk |
| Frame fields | Capture-ID, sample_count, sample_rate, CRC, timestamp, optional tuning meta |
| Not for v1 | Continuous 80 MS/s stream; firmware FFT; Debian hard dep |
| Layering | Capture → CAP16 → Transport → IQCAP → Analysis |

WiFi coexistence: dump still requires WiFi stop/start recovery (C-IQMOD-014) — remote TCP must tolerate radio downtime around each burst.

---

## 4I — Analysis image feedback to ESP (design only)

```text
ESP IQ → PC FFT/plots → PNG/raster → ESP display
```

| Option | Bandwidth | Fit |
|--------|-----------|-----|
| PNG spectrum (~few–tens KiB) | Low | OK if display stack exists |
| Raw RGB565 e.g. 320×240 | ~150 KiB | Heavier |
| Compact bar/spectrum bins (e.g. 128×uint8) | ~0.1 KiB | Best for tiny UI |

**Not implemented** this phase — no new GUI/display infrastructure invented. Hub display abstraction presence is a prerequisite for later work.

---

## Properties for later PHY / BLE software

Must account for:

1. Burst length ≤ 16380 @ 80 MS/s (~205 µs) — not continuous IQ.
2. int8 dynamic range + possible pure-DC bursts.
3. ~few-percent I/Q amplitude imbalance.
4. Relative baseband axis only until RF reference is MEASURED.
5. WiFi recovery gap after each dump.
6. Ambient energy can dominate; DC can dominate.

---

## Claims classification (Phase 4 additions)

See audit `claims.yaml` C-IQMOD-019… and evidence table. Summary:

| Class | Examples |
|-------|----------|
| FACT | Matrix PASS; A/B/C stats; DC-only bursts exist; ~6 MHz peak class; AC I/Q ratio ≈1.00–1.09; no firmware change |
| INFERENCE | ~6 MHz related to ambient relative to LO |
| HYPOTHESIS | CAP16 usable for future BLE PHY after RF tone validation |
| UNKNOWN | Absolute RF Hz mapping; dBm; controlled generator IRR; lab SA comparison |
| REJECTED | Continuous SA claim; dBm from int8; BLE decode in Phase 4 |

## Acceptance checklist

- [x] Synthetic frequency/amplitude test matrix PASS
- [x] reale Capture-Statistik PASS
- [x] DC/IQ imbalance charakterisiert
- [x] positive/negative frequency behavior untersucht
- [x] Capture-to-capture stability untersucht
- [x] bekannter RF-Testton … **UNKNOWN** (lab not run)
- [x] erwartete vs. gemessene Frequenzlage dokumentiert (synthetic PASS; RF UNKNOWN)
- [x] Burst-Waterfall für mehrere Captures validiert
- [x] Grenzen der Messung dokumentiert
- [x] keine unberechtigten dBm-/RF-Frequenz-Claims
- [x] Remote-Capture-Architektur bewertet
- [x] Rückübertragung Analyse-Darstellung architektonisch bewertet
- [x] Technology-Audit aktualisiert
- [x] Tests/Evidence reproduzierbar
- [ ] Commit und Push *(follow-up step)*

## Reproduce

```bash
python3 tools/iq_quality.py synthetic-matrix --out docs/evidence/phase4/synthetic
python3 tools/iq_quality.py real-captures \
  --inputs docs/evidence/phase3/iqcap/capture_A_4096_80Msps.iqcap \
           docs/evidence/phase3/iqcap/capture_B_4096_80Msps.iqcap \
           docs/evidence/phase3/iqcap/capture_C_16380_80Msps.iqcap \
  --out docs/evidence/phase4/real
```
