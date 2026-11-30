# Phase 17B — RF/IQ Characterization & Known-Waveform VSA Foundation

Status: **PASS**  
Date: 2026-11-30  
Prior: Phase 17A `aa02446` · A-2026-126/127  
Code: `host/analyzer/waveforms/`, `vsa_known.py`, `rtl_compare.py`  
Evidence: `docs/evidence/phase17b/`  
Audit: **A-2026-133** (new; A-128 already = TX capability)  
UI: http://192.168.178.187:8746/

## 1. Ausgangslage / Inventory (FACT)

| Item | Value | Source |
|------|-------|--------|
| TX FW | `lab/nco_iq_tx_idf` · IQ10 · Fs **40 MS/s** (RATE 40/80) | nco_iq_tx_main.c |
| TX N | 256…16128, %256==0 | FW MAX_SAMPLES |
| TX pack | I10\|Q10<<10 | iq_tx / nco_iq_loopback |
| RX CAP16 rates | 0→80, 1→40, **6→16** MS/s | A-127 SoT |
| RX N max | 16380 | A-127 / SerialLab |
| Trust BB | ±5 MHz | A-127 |
| Abs RF / dBm | UNKNOWN | A-127 C-RX-010 |
| Continuous 80 MS/s | REJECTED | A-121/127 |

## 2. Messaufbau

`.89` TX ↔ Nahfeld ↔ `.88` CAP16; parallel RTL2832U; Fritzbox CH6 same shelf.  
Keine kalibrierte Freifeld-/dBm-Messung. RTL-Antenne **LIMITED**.

## 3–7. CW Foundation & Linearity

Generator: `make_cw` → IQ10 → HOLD/CAP16.  
Sweep (16 MS/s Nyquist ±8 MHz): −7…+7 MHz inkl. Near-DC Sonderpunkte.  
±10/15/20 MHz: **Gap** bei rate_code=6 (nicht erzwungen).

Live fit (non-DC, unsaturated) — **ESTIMATED, not a correction**:

| Metric | Value |
|--------|-------|
| slope | ≈ 1.007 |
| intercept | ≈ +57 kHz |
| R² | ≈ 0.9998 |
| mean error | ≈ +57 kHz |
| max \|error\| | ≈ 199 kHz (@ +7 MHz) |

Near-DC: eigener Status `near_dc_special`; nicht für Linearitäts-Fit.

## 8–10. Dual Tone & Image / IQ sense

Dual-tone generator + detector. Live: mindestens ein Abstand **detected=true** (−5/+2 MHz); ±5 und ±2 intermittierend (bursty CAP / alignment) — **nicht schöngerechnet**.  
IQ `q_sign=±1` offline: Peak-Vorzeichen kehrt um (**FACT** offline). Image rejection als Feld; live oft UNKNOWN wenn Image nicht klar über Noise.

## 11–15. 16-QAM Known Waveform

RRC sps=8 β=0.25, deterministische 16-QAM-Sequenz.  
Views getrennt: Raw IQ Scatter / Symbol Scatter / Equalized 16-QAM.  
Live EVM etc. **ESTIMATED**. Kein WLAN/OFDM.

## 16–18. RTL-SDR & Fritzbox

| Check | Result |
|-------|--------|
| USB `0bda:2838` | seen |
| userspace open | **FAILED** (`usb_open -4` / device node mismatch in this host) |
| calibrated | **NO** |
| antenna | **LIMITED** |
| Fritz CH6 ESP | CAP16 @ LO label 2437 documented |
| Fritz CH6 RTL | blocked by open failure |

Code path `rtl_compare.py` vorhanden für qualitative Vergleiche wenn Device öffnet.

## 19. Vergleichsmatrix

Siehe `docs/evidence/phase17b/live/RF-IQ-CHARACTERIZATION.json` → `matrix`.

## 20–21. Waveform + Evidence

`KnownWaveform` (CW / DUAL_TONE / QAM16) + IQCAP exports per point. Hashes in evidence dir.

## 22. UI

Tabs: Characterization (sweep summary + relative response), Symbol/16-QAM (two canvases). Phase badge P17B.

## 23. Rules honored

No abs dBm; abs RF UNKNOWN; Trust ≠ PHY ID; CAP16 burst; RMS≥170 gate.

## 24. Tests

| Suite | Result |
|-------|--------|
| Offline | **40/40 PASS** |
| Live CW/Dual/QAM gates | **PASS** |
| RTL live compare | documented FAIL open |

## 25–27. Answers (kurz)

1. `.89` erzeugt CW IQ10 bei Fs=40e6 für getestete BB-Offsets.  
2. `.88` misst reproduzierbar innerhalb ±7 MHz @16 MS/s (mit CAP-Retries).  
3. Frequenzfehler: mean ~+57 kHz, max ~199 kHz (ESTIMATED fit).  
4. Relative Response: SNR-proxy in UI; peak_dbfs relativ 0.  
5. Qualität sinkt Richtung Nyquist/Near-DC/Saturation.  
6. Clipping/Sat: RMS≥170 Punkte verworfen für Fit.  
7. Image rejection: oft UNKNOWN live; offline Q-sign FACT.  
8. Dual-tone: teilweise reproduzierbar.  
9. IMD: nur gemeldet bei klarer Schwelle — live nicht behauptet.  
10. 16-QAM Equalized sichtbar (ESTIMATED).  
11. FACT vs ESTIMATED klar getrennt.  
12. RTL: USB yes, open no this session.  
13. Fritz ESP documented; RTL compare blocked.  
14. Absolute RF UNKNOWN.  
15. Neue Trust-Region: **keine Erweiterung** — A-127 ±5 MHz bleibt; außerhalb kennzeichnen.

## 28. DoD

PASS mit ehrlichem RTL-Open-Limit und Dual-Tone-Intermittency. Report + A-2026-133 + commits.

## Entscheidung Phase 17C+

Grundlage für Digital-VSA-PHY (GFSK/OFDM) ist belastbarer. Nächster Schritt: PHY-Candidate auf **bekannten** Waveforms / Events — nicht Trust erweitern, nicht abs RF erfinden.
