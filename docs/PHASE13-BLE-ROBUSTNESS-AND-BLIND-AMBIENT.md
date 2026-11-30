# Phase 13 — BLE 1M PHY Robustness & Blind Ambient Decode

Status: **PARTIAL — Track A PASS / Track B OPEN**  
Date: 2026-11-30  
TX: `.89` `lab/nco_iq_tx_idf` (Phase 11/12 path)  
RX: `.88` esp-iq CAP16 USB SerialLab  
Tools: `tools/phase13/` (reuses Phase-12 + A-122 core; adds **blind** whitening/CRCInit search)  
Evidence: `docs/evidence/phase13/`  
Prior: Phase 12 FINAL PASS (`e935eec`; primary `e2e_20261129T230057Z`)

## Research question

> Separately: (A) how robust is the already-proven controlled BLE-1M lab PHY under amplitude/CFO/timing/IQ stress and HOLD/CAP flakiness?  
> (B) Can an **unknown** real BLE advertising packet be reconstructed from CAP16 IQ alone — including **independent** whitening and CRCInit determination — without feeding payload/CRC ground truth into the decoder?

## Verdict (one line)

**Track A PASS:** controlled PHY robustness + HOLD/CAP error classes quantified; whitening channel and CRCInit are **independently uniquely recoverable** from CAP16 on the controlled path without payload GT. **Track B OPEN / FINAL not met:** this session collected 480 ambient snapshots (0 AA); Phase-6 stored AA-hits still yield **0 CRC** under Phase-13 blind search.

## What was separated

| Track | Goal | Result |
|-------|------|--------|
| **A Controlled robustness** | Stress known-vector PHY; measure failure boundary & HOLD/CAP classes | **PASS** |
| **B Blind ambient** | Unknown ADV → CAP16 → AA → PDU → whitening search → CRCInit search → CRC | **OPEN** (no ambient AA this session; historical Phase-6 still CRC-fail) |

Explicit non-goals honored: no HCI/GATT/L2CAP/stack, no phone pairing, no continuous SDR TX, no dBm, no absolute RF-Hz claims, no sniffer-as-decoder-input, no payload-forced CRC.

## Pipeline (blind decoder)

```text
CAP16 IQ
 → (I,-Q) normalize + DC remove
 → FM discriminator + sample-phase / CFO / polarity search
 → AA search 0x8E89BED6   ← protocol constant only
 → whitened PDU bytes
 → whitening search {37,38,39}   ← not forced from TX meta
 → CRCInit search {0x555555 + negatives}
 → UNIQUE | AMBIGUOUS | NONE
 → payload only if UNIQUE CRC
```

Post-hoc payload compare (controlled TX) is **comparison only**, never decoder input.

---

## Gate results

| Gate | Result | Evidence |
|------|--------|----------|
| **13A Baseline freeze** | **PASS** | `evidence/phase13/baseline/BASELINE.json` |
| **13B Robustness matrix** | **PASS** | `robustness/matrix_20261130T061817Z/` |
| **13C HOLD/CAP stats (n=50)** | **PASS** | `holdcap/series_20261130T062853Z/` |
| **13D Controlled disturbances** | **PASS** | same robustness + `offline/OFFLINE.json` D4/D5 |
| **13E Ambient collection** | **PASS** (collected) | `ambient/collect_*` + `dense_2402_*` |
| **13F Ambient AA** | **FAIL** this session | 0 AA in 180+300 captures |
| **13 controlled-blind RF** | **PASS** | holdcap CRC with `w=UNIQUE c=UNIQUE` |
| **13 FINAL unknown ambient CRC** | **FAIL** | 0 ambient CRC; Phase-6 revisit 0 CRC |

Aggregate: `docs/evidence/phase13/summary/PHASE13.json` → verdict `PARTIAL_TRACK_A_PASS`.

---

## 13A — Known-vector baseline freeze

Frozen **without decoder changes** from Phase-12 primary B1:

| Field | Value |
|-------|-------|
| TX vector | `P0_amp400_cfo0_conj0` |
| IQ10 SHA256 | `38c77b287b4d434f…066d340d` |
| Payload | `ffeeddccbbaa020106` |
| CRC | `38fb8b` |
| Whitening | ch **37**, seed `0x65` |
| CRCInit | `0x555555` |
| Amp / CFO | 400 / 0 Hz |
| CAP16 | 16380 @ 16 MS/s |
| Capture SHA256 | `415fd1a0…be41ea1a` |
| Re-decode (Phase-12) | AA `0x8E89BED6`, CRC OK, payload match |

---

## 13B — Amplitude / CFO / timing matrix

No calibrated attenuator/distance meter → **no dBm**, no claimed physical −X dB path loss. Axis = **TX IQ10 digital amplitude** and programmed CFO/delay only.

Primary RF matrix (`matrix_20261130T061817Z`, 3 reps/cell, energy retries):

| Condition | AA | PDU | CRC | Payload | RMS (mean) |
|-----------|----|-----|-----|---------|------------|
| nominal amp400 | ✓ | ✓ | ✓ | ✓ | ~0.28 |
| amp300 | ✓ | ✓ | — | — | ~0.13 |
| amp200 | ✓ | ✓ | ✓ | ✓ | ~0.31 |
| amp100 | ✓ | ✓ | — | — | ~0.15 |
| amp500 | ✓ | ✓ | — | — | ~0.41 |
| CFO +5 kHz | ✓ | ✓ | — | — | ~0.21 |
| CFO −5 kHz | ✓ | ✓ | — | — | ~0.13 |
| CFO +20 kHz | ✓ | ✓ | ✓ | ✓ | ~0.21 |
| CFO −20 kHz | ✓ | ✓ | — | — | ~0.28 |
| delay 50/80 ms | ✓ | ✓ | — | — | ~0.26 |
| delay 200 ms | ✓ | ✓ | ✓ | ✓ | ~0.27 |
| TX conjugate | — | — | — | — | **0.0 empty** |

**CRC-Ausfallgrenze (FACT, scoped):** Not a clean monotonic SNR cliff. Failures are dominated by **HOLD/CAP intermittency + residual symbol errors** (AA-hit/CRC-fail class). Digital amp100 still yields AA but not CRC in this matrix; amp500 energetic AA without CRC in this trial set. Treat CRC as **probabilistic** under single/few captures — retries raise success (Phase 12 class).

---

## 13C — HOLD/CAP reliability (n=50, **no** energy retries)

| Class | Count | Rate |
|-------|------:|-----:|
| `empty_capture` (rms&lt;0.05) | 37 | **74%** |
| `aa_miss` (energy, no AA) | 4 | 8% |
| `aa_hit_crc_fail` | 2 | 4% |
| `crc_pass` | 7 | **14%** |

**FACT:** Empty CAP ≠ TX failure claim by itself (HOLD reply still `HOLD 600 nco=1 play=…`). Energetic AA-miss and AA/CRC-fail are **separate** classes. Reloads every 10 trials correlate with CRC clusters — inference: buffer/ownership or bring-up state after re-HOLD, not pure RF SNR.

---

## 13D — Controlled disturbances

| Test | Result |
|------|--------|
| D1 CFO | ±5/±20 kHz exercised; CRC intermittent (same class as nominal) |
| D2 Amplitude | 100–500 IQ10; see matrix |
| D3 Timing | CAP delay 50/80/200 ms; 200 ms CRC OK in matrix |
| D4 Noise (offline) | Synthetic AWGN SNR20→0 still CRC on ideal resampled path |
| D5 I/Q | **normal** CRC with normal search; conjugated/swapped/inverted **fail** normal search, pass only if matching variant search enabled |

---

## 13E–J — Blind ambient

### Collection

- 60 caps × ADV LO 2402/2426/2480 → **180** (`collect_20261130T063937Z`)
- Dense 300 @ 2402 → (`dense_2402_20261130T065053Z`)
- TX STOP’d; decoder had **no** payload/CRC/whitening/CRCInit GT

### Results this session

| Metric | Value |
|--------|------:|
| Total ambient snapshots | 480 |
| AA hits | **0** |
| Unique whitening+CRC | **0** |
| Energetic non-AA (dense) | 42 |

### Independent whitening / CRCInit (controlled path — FACT)

On Phase-12 CRC captures + live holdcap CRC passes:

- Whitening search over {37,38,39} + CRCInit {`0x555555`, `0x000000`, `0xFFFFFF`, `0xAAAAAA`}
- Result: **UNIQUE** channel **37**, **UNIQUE** CRCInit **`0x555555`**
- Offline: 6/6 Phase-12 CRC captures blind-unique; param demo unique
- Live: 7/7 holdcap CRC passes reported `w=UNIQUE c=UNIQUE` with post-hoc payload match

→ Answers Q5/Q6 for **controlled RF**: yes, independently. For **unknown ambient**: not exercised (no AA).

### Phase-6 revisit (13L)

Stored A-122 AA-hit raws re-run with Phase-13 blind search (ADV channels + all 0–39):

| Tag | AA | CRC |
|-----|----|-----|
| R1b_f2402_i159/241, R1_*, R1c_* | yes | **no** |

Historical claim unchanged: AA FACT, full PDU/CRC **not** proven (`C-PHY-017` reinforced, not rewritten).

---

## 13K — Controlled vs ambient

| Feature | Controlled TX | Ambient (this session / Phase-6) |
|---------|---------------|----------------------------------|
| AA | FACT, intermittent | none now / FACT historically |
| PDU | FACT with CRC | not CRC-valid |
| CRC | FACT (probabilistic) | not achieved |
| Payload | post-hoc match FACT | unknown |
| Whitening | UNIQUE ch37 FACT | n/a / search NONE |
| CRCInit | UNIQUE 0x555555 FACT | n/a / NONE |
| RMS | CRC ~0.35–0.42; empty 0 | energetic noise without AA |
| Timing | HOLD/CAP dominate empties | snapshot miss / corruption |
| Distinguisher | Known looped HOLD GFSK burst | Missing clean ADV lock; Phase-6 AA without CRC ⇒ bit/sync/corruption class |

**What differs successful controlled decode from ambient:** controlled path provides a **repeating full ADV_IND** in the HOLD buffer with known GFSK quality when energy is present; ambient snapshots either miss the packet entirely or (Phase-6) lock AA without a CRC-valid PDU — consistent with residual sync/bit errors, not with “wrong fixed whitening alone” (13L broad search still NONE).

---

## Answers (required)

1. **How robust is controlled BLE-1M-PHY?** Reproducible CRC under nominal IQ10~400 when energy is captured; success is **probabilistic** (~14% single-shot CRC; much higher with retries). Wrong TX conjugate → empty/no AA.
2. **CRC failure boundary?** Not a sharp calibrated SNR edge. AA-without-CRC and empty-CAP dominate; amp100 shows AA without CRC in matrix; no dBm claim.
3. **Empty HOLD/CAP frequency?** **74%** single-shot (n=50).
4. **AA without CRC frequency?** **4%** overall; among energetic non-empty ≈ 2/13 (~15%).
5. **Whitening independently determinable?** **Yes (FACT)** on controlled CAP16 → UNIQUE ch37. Ambient: not applicable this session.
6. **CRCInit independently determinable?** **Yes (FACT)** → UNIQUE `0x555555` among protocol+negative candidates. Ambient: n/a.
7. **Unknown ambient fully decoded?** **No** this session (FINAL OPEN).
8. **Cause of Phase-6 ambient fails?** Still **INFERENCE**: residual bit/timing/CFO/corruption after AA — broad whitening/CRCInit search does not rescue CRC (`C-PHY-017`). Not explained by “forgot channel 37” alone.
9. **FACT vs INFERENCE/UNKNOWN**
   - **FACT:** 13A freeze; Track A matrix; HOLD/CAP class rates; controlled blind UNIQUE whitening/CRCInit; D5 polarity; Phase-6 revisit still 0 CRC; ambient 0 AA this session.
   - **INFERENCE:** empty CAP linked to re-HOLD bring-up/buffer state; Phase-6 CRC fail = symbol errors.
   - **UNKNOWN:** absolute RF Hz; dBm; PSU cold power-cycle; whether denser/longer ambient or external advertiser would pass FINAL here.
   - **REJECTED:** “Phase 13 proves unknown ambient ADV CRC” (counter-evidenced by 0/480 + revisit 0).
10. **Next step:** Bring a **known-unknown** advertiser (independent BLE ADV source whose payload the decoder never sees) or wait for natural ambient; keep documenting blind CRC. Harden HOLD reliability on `.89` (Track A ops). Do **not** jump to HCI/GATT.

---

## Claim / audit touchpoints

- A-2026-122: add Phase-13 claims for independent whitening/CRCInit (controlled) + HOLD/CAP rates note; reinforce `C-PHY-017`; do **not** promote ambient CRC.
- A-2026-123: TX-relevant HOLD empty-rate quantification on BLE GFSK PLAY path.
- Prior Phase-12 FACT claims (`C-PHY-015/016/018/019`, `C-TX-017`) unchanged in scope.

## Reproducibility

```bash
# 13A freeze (no RF)
.venv-lab/bin/python tools/phase13/baseline_13a.py

# Offline blind + D4/D5
.venv-lab/bin/python tools/phase13/offline_validate.py

# RF Track A
.venv-lab/bin/python tools/phase13/run_robustness_13bd.py --tx-port /dev/ttyACM2 --rx-port /dev/ttyACM0
.venv-lab/bin/python tools/phase13/run_holdcap_13c.py --n 50

# Track B ambient
.venv-lab/bin/python tools/phase13/run_ambient_13e.py --per-channel 60
.venv-lab/bin/python tools/phase13/run_ambient_dense.py --mhz 2402 --n 300

# Phase-6 revisit
.venv-lab/bin/python tools/phase13/phase6_revisit.py

.venv-lab/bin/python tools/phase13/build_summary.py
```

## Method note

The Phase-12 proof was: *we can send and recover our own vector*.  
Phase-13’s new controlled FACT is: *whitening and CRCInit need not be assumed from the TX notebook — they are uniquely recoverable from CAP16 IQ alone on that path*.  
The ambient FINAL bar — unknown real ADV → unique CRC+payload — remains the open gate to a true blind BLE-RF analysis tool.
