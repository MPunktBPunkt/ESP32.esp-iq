# Phase 12 — BLE 1M GFSK TX → RF → CAP16 → Demod/CRC E2E

Status: **PASS** (Lab PHY E2E; not phone/stack/conformity)  
Date: 2026-11-29  
TX: `.89` `lab/nco_iq_tx_idf` (research/iq-tx + NCO-clear; Phase 11 path)  
RX: `.88` esp-iq CAP16 USB SerialLab  
Tools: `tools/phase12/` (reuses A-2026-122 synthetic BLE tools)  
Evidence: `docs/evidence/phase12/`  
Prior: Phase 11 PASS (`0d60594`); A-122 audit; A-123 TX audit

## Research question

> Can a known BLE 1M advertising bitstream be turned into GFSK IQ, sent over the characterized Raw-IQ TX path on `.89`, captured with CAP16 on `.88`, and reconstructed **only from the capture** through Access Address → PDU → valid CRC → payload?

## Verdict (one line)

**Yes — controlled lab BLE-1M-PHY E2E is FACT: known packet → GFSK IQ10 → `.89` Raw-IQ TX → RF → `.88` CAP16 → demod → `0x8E89BED6` → PDU → CRC valid → payload match, on multiple independent captures and ≥2 payloads. Not a BLE stack, not phone interoperability, not absolute Hz/dBm.**

## Pipeline proven

```text
known BLE ADV_IND
 → whitening + CRC (A-122 ble_packet)
 → GFSK 1M IQ @ 40 Msps (A-122 gfsk_mod)
 → IQ10 pack
 → .89 OWNER/PLAY + NCO-clear + HOLD/re-HOLD
 → RF
 → .88 CAP16 16380 @ 16 MS/s
 → (I,-Q) normalize + DC remove
 → FM discriminator + sample-phase/CFO search
 → AA 0x8E89BED6 → dewhiten → PDU → CRC → payload
```

## Gates

| Gate | Result | Evidence |
|------|--------|----------|
| **12A Offline** | **PASS** | `evidence/phase12/12a_offline/GATE12A.json` |
| **12B TX GFSK energy** | **PASS** | E2E `gates.12B` (2/3 GFSK-like, not CW) |
| **12C CAP timing** | **PASS** | 16380@16 MS/s ≈1.026 ms ≫ ~152 µs packet; AA/CRC at delays 80/200 ms |
| **12E AA** | **PASS** | 9/11 matrix hits + prior B/C hits; AA=`0x8E89BED6` |
| **12F PDU** | **PASS** | payload_match on CRC-valid runs |
| **12G CRC** | **PASS** | ≥3 CRC+match in matrix; payloads P0+P2 |
| **12 FINAL** | **PASS** | `e2e_20261129T230057Z/summary/PHASE12-E2E.json` |

### Offline matrix (12A)

Ideal, CFO ±5 kHz, AWGN SNR12, amplitude 0.3, conjugate, timing frac 0.4, alt payload — all recover AA+PDU+CRC. Wrong sample rate fails (negative control). IQ10@40 Msps → CAP16-like@16 Msps roundtrip PASS.

### RF robustness (12H excerpt)

Primary run: `docs/evidence/phase12/e2e_20261129T230057Z/`

| Test | AA | CRC+payload |
|------|----|-------------|
| Baseline P0 amp400 | often | yes (B1, C_d80, C_d200, G4, …) |
| Amp 300/500 | yes | G4 amp500 CRC OK |
| CFO +5 kHz (TX) | yes | G5 CRC OK |
| CFO −5 kHz | yes | AA; CRC not this trial |
| Payload P2 | yes | G9 CRC OK |
| TX conjugate | energy | AA miss this trial |
| Capture delay 80/200 ms | yes | CRC OK |
| Empty CAP / bring-up miss | — | mitigated by HOLD+CAP retries |

**FACT:** HOLD/re-HOLD TX remain intermittently empty without retries (Phase-11 class flaky bring-up). Retries until `rms≥0.05` made E2E reproducible.

## Levels (12I)

| Level | Claim | Status |
|-------|-------|--------|
| L1 | RF GFSK energy (not CW-like) | **FACT** |
| L2 | ADV AA `0x8E89BED6` from real CAP16 | **FACT** |
| L3 | PDU reconstructed from RF | **FACT** |
| L4 | CRC validated | **FACT** |
| L5 | Payload fully recovered vs ground truth | **FACT** |
| L6 | ≥2 distinct payloads reproducible | **FACT** (P0, P2) |

**Not claimed:** smartphone BLE, HCI/GATT/ADV stack, continuous TX, absolute RF Hz, dBm, commercial PHY conformity.

## Answers (required)

1. **BLE 1M GFSK-IQ correctly generated?** Yes — FACT (12A + IQ10 roundtrip).
2. **Raw-IQ TX path carries that IQ as RF?** Yes — FACT (12B; NCO-clear only, modulation in IQ).
3. **`.88` sees GFSK modulation from real RF?** Yes — FACT (freq std ≫ CW; discriminator).
4. **`0x8E89BED6` recognized?** Yes — FACT (many captures).
5. **PDU reconstructed?** Yes — FACT (from CAP16 only).
6. **CRC valid?** Yes — FACT (≥6 CRC+match in primary E2E folder).
7. **Payload fully recovered?** Yes — FACT (match vs TX vector; decoder never fed TX bits).
8. **Open error sources?** Intermittent empty CAP (TX HOLD timing/bring-up); residual CRC fails with AA (symbol/timing on some bursts); TX conjugate / some CFO trials not always CRC; absolute LO Hz unknown; PSU power-cycle still UNKNOWN (C-TX-016).
9. **Classification**
   - **FACT:** L1–L6 lab E2E as above; NCO-clear required role unchanged; CAP16 `(I,-Q)`; reuse A-122 offline tools.
   - **INFERENCE:** Whitening channel index 37 and CRCInit `0x555555` taken from ADV test vector (decoder uses same by design; not independently estimated from RF).
   - **HYPOTHESIS:** — (C-PHY-015 promoted on this controlled TX; ambient-phone path still separate).
   - **UNKNOWN:** absolute RF centre Hz; PSU cold power-cycle; continuous stream.
   - **REJECTED:** “Phase 12 proves phone BLE / full stack / continuous SDR TX.”
10. **Next step:** Prefer documenting claim provenance in A-122/A-123; optional longer robustness / channel-index sweep; do **not** jump to HCI/GATT. Optional: harden TX HOLD reliability; optional RX CFO joint estimation refinement.

## Method note

TX bitstream is ground truth for **comparison only**. Decoder input is CAP16 IQ exclusively.

## Reproducibility

```bash
# Offline Gate 12A
python tools/phase12/offline_12a.py

# RF E2E (TX ACM2=.89 nco_iq_tx, RX ACM0=.88 SerialLab)
python tools/phase12/e2e_12.py --tx-port /dev/ttyACM2 --rx-port /dev/ttyACM0 --rx-mhz 2412
```

Each successful run stores: TX vector id/hashes, NCO peek, amp, CFO, CAP rate/length/SHA256, decoded AA/PDU/CRC/payload, decoder note, result under `docs/evidence/phase12/e2e_<UTC>/`.

Primary PASS folder: `e2e_20261129T230057Z`  
Example CRC chain: TX IQ10 `38c77b28…` → capture `415fd1a0…` (B1) → AA/PDU/CRC/payload P0.

## Relation to A-122 (12J)

A-122 Phase 6 ambient LE advertising: AA FACT, PDU/CRC **not** proven — **unchanged historical FACT**.  
Phase 12 adds a **new** evidence class: controlled `.89` Raw-IQ GFSK TX → `.88` CAP16 → CRC-valid recovery. Do not rewrite Phase-6 ambient claims as if they had CRC.

## Explicit non-goals (honored)

No smartphone link, no BLE stack/HCI/GATT on `.89`, no continuous TX, no DMA-ring force, no absolute Hz/dBm, no PHY conformity, no unnecessary `.88` firmware rewrite, no esp-iq TX architecture expansion.
