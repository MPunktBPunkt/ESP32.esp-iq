# Phase 9 — NCO-clear / research-iq-tx RF Discrimination

Status: **PASS**  
Date: 2026-11-29  
TX: `.89` `lab/nco_iq_tx_idf` (esp32-iq-tx / research/iq-tx path)  
RX: `.88` esp-iq 0.3.0 CAP16 via USB SerialLab  
Runner: `tools/nco_iq_loopback.py`  
Evidence: `docs/evidence/phase9/`  
Prior: Phase 8 ESP32SDR/TXDMA PARTIAL (`IQ→RF` not observed)

## Research question

> Is the missing IQ→RF effect from Phase 8 a bring-up failure of ESP32SDR/TXDMA that the separate research/iq-tx NCO-clear path can overcome?

## Verdict (one line)

**Yes for the NCO-clear path: defined IQ10 tones move the `.88` CAP16 peak to the commanded BB offset; without NCO-clear the same IQ yields TXTONE-like carrier only. C-TX-005 → FACT (scoped). Phase 8 ESP32SDR result preserved.**

```text
Hyp A (ESP32SDR bring-up incomplete)  — supported: alternate path works
Hyp B (IQ never reaches RF)            — rejected for research/iq-tx NCO path
```

Break vs Phase 8:

```text
Phase 8 ESP32SDR/TXDMA:  IQ accept + PA RF  FACT;  IQ-dependent peak  NOT OBSERVED
Phase 9 research/iq-tx:  NCO-clear ON → A/B/C peaks track f0, f0+Δf, f0−Δf  FACT
                         NCO-clear OFF → carrier-like only (lock=0)         FACT
```

## 9A — Forensics (before flash)

See `docs/evidence/phase9/source_forensics/mechanism_table.md`.

Minimal research sequence (code FACT): bank2 `@0x3fcd0000` → grant `OWNER|4` → tone prep → **NCO bit18 CLR ×3** → PLAY `@0x60033d64`.

## 9B — TXTONE control (pre-flash)

ESP32SDR still on `.89` before NCO firmware flash:

| Cond | RMS | abs peak |
|------|-----|----------|
| OFF | ~24.6 | 0 |
| TXTONE | ~103.6 | 0 (TX=RX=2412) |

→ `.89`→RF→`.88` path alive for this antenna setup.  
Artifact: `docs/evidence/phase9/txtone_control/txtone_control.json`

## 9C — Test setup

| Item | Value |
|------|-------|
| Packing | IQ10 LE `I[9:0]\|(Q<<10)`; amp=350; N=4096; Fs=40 Msps |
| Vectors | A=`f0=2 MHz`, B=`3 MHz`, C=`1 MHz` (Δf=1 MHz) |
| A/B | NCO-OFF then NCO-ON; same IQ/buffer/hold |
| RX | CAP16 8192 @ rate 0 (80 MHz BB); USB SerialLab |
| Hold | 350 ms; CAP delay ~120 ms into HOLD |

## 9D — Gates

### NCO-IQ-01 accept — **PASS / FACT**

`READY 16384` / `LOADED 4096`; PLAY `0x80081000` during HOLD.

### NCO-IQ-02 discrimination — **PASS / FACT**

Final run (`summary/run3_pass.log`, `nco_iq_loopback_summary.json`):

| Mode | A lock (clean) | B | C | Carrier-like |
|------|----------------|---|---|--------------|
| NCO-OFF | 0 (0/6) | 0 (0/5) | 0 (0/8) | yes |
| NCO-ON | 6 (6/7) | 6 (6/6) | 8 (8/8) | no |

Observed ON peaks (typical): A≈2.002 MHz, B≈3.000 MHz, C≈1.006 MHz.  
OFF peaks: DC / ~−225 kHz spur — **not** the commanded tones.

Some frames still show full-scale DC (CW-prep bleed, rms≥150); lock scoring uses clean frames (≥60% of non-contaminated, ≥3 clean). Residual contamination is a **LIMIT**, not a disproof.

### NCO causal A/B — **FACT**

Same IQ, same HOLD, only `NCO 0` vs `NCO 1` differs → spectral class changes (carrier vs commanded offset).

## Claims

| Claim | Status | Scope |
|-------|--------|-------|
| C-TX-005 Raw-IQ→RF | **FACT** | research/iq-tx + NCO-clear; single complex tones; `.89`→`.88` CAP16 |
| NCO-clear causal | **FACT** | bit18 clear required for observed IQ sidebands |
| C-TX-013 | **INFERENCE** | Phase-8 TXDMA RF sits at TXTONE-like PA/carrier level; IQ content did not move peak |
| Phase 8 ESP32SDR | unchanged | IQ accept / TXDMA / RF energy FACT; IQ-dependent RF NOT OBSERVED |
| Continuous stream / BLE / Polar / absolute Hz / dBm | **not claimed** | — |

## Not demonstrated

- Continuous arbitrary IQ streams / refill while playing  
- 80 Msps RF fidelity calibration  
- BLE / GFSK / Polar  
- Absolute RF frequency or dBm  
- ESP32SDR/TXDMA IQ→RF (still negative)

## Next (not this phase)

Quantitative TX↔RX characterization on the working NCO path — **not** BLE yet.
