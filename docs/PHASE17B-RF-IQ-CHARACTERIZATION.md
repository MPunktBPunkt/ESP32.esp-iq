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
| LXC passthrough | **FIXED** (`/dev/bus/usb/…` → CT100) |
| userspace open | **OK** (`rtl_test` / `rtl_sdr`) |
| PPM (`rtl_test -p`) | **27** (9 Messungen, cumulative) |
| calibrated | **NO** |
| antenna | **LIMITED** |
| PLL floor (dieser Stick, −p 27) | Tune fail **&lt; ~2418 MHz** |
| Fritz CH6 ESP | CAP16 @ LO label 2437 documented |
| ESP↔RTL CW compare | **PASS** qualitativ — siehe unten |

### 16a. PPM + qualitativer Compare (Follow-on)

Evidence: `docs/evidence/phase17b/rtl/` · Auswertung `EVAL-PPM-GRENZ.md` · Script `host/analyzer/tests/live_rtl_ppm_grenz.py`

- PPM **27** vor dem Compare angewendet.
- +2 MHz@CH1 liegt unter der Stick-PLL-Grenze → Compare mit **TX BB +12 MHz**, RTL-Center **2424 MHz**.
- ESP (rate0, LO 2404): Peak **11.992 MHz**, RMS≈23, ungesättigt.
- RTL: Capture OK, qualitative Präsenz; **kein** abs. RF/dBm.

### 16b. TX-Grenzfrequenzen (rate0 CAP16)

CW-Sweep −35…+35 MHz BB @ TX CH1 / RX LO 2404 / rate_code=0:

| Bereich | Ergebnis |
|---------|----------|
| **−15…+15 MHz** | detectable (Peak ≤2 MHz vom Soll) |
| **±20 MHz+** | nicht detectable → **DAC-Nyquist ±20 MHz @ 40 MS/s** |

Interior-Fit ±7 MHz (ESTIMATED): slope≈0.95, R²≈0.97. Trust-Span bleibt A-127 **±5 MHz**.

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
| RTL open (post-passthrough) | **PASS** |
| RTL PPM + CW compare | **PASS** (qualitativ, ppm=27) |
| TX Grenzfrequenzen rate0 | **±15 MHz** detectable; ±20+ collapse |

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
12. RTL: USB yes; nach LXC-Passthrough open yes; PPM 27; qualitativer Compare PASS.  
13. Fritz ESP documented; RTL-Compare für CW mit +12 MHz-Geometrie möglich.  
14. Absolute RF UNKNOWN.  
15. Neue Trust-Region: **keine Erweiterung** — A-127 ±5 MHz bleibt; außerhalb kennzeichnen.  
16. TX-Grenz: nutzbar etwa **±15 MHz BB** relativ; harte Kante an DAC-Nyquist **±20 MHz**.

## 28. DoD

PASS inkl. RTL-Passthrough/PPM/qualitativem Compare und TX-Grenzfrequenz-Sweep (±15 MHz). Dual-Tone-Intermittency unverändert ehrlich. Report + A-2026-133 + Follow-on Evidence.

## Follow-on: CW RF amplitude response

Siehe `docs/PHASE17B-CW-RF-AMPLITUDE-RESPONSE.md` und `docs/evidence/phase17b/cw-rf-response/`.  
Relative Amplitude vs Wi-Fi-TX-Träger **2412–2472 MHz** (f_ref=2412); 250-MHz-Out-of-Band ohne Abs-RF-Beweis. Mittel ≈12 s/Punkt.

## Entscheidung Phase 17C+

Grundlage für Digital-VSA-PHY (GFSK/OFDM) ist belastbarer. Nächster Schritt: PHY-Candidate auf **bekannten** Waveforms / Events — nicht Trust erweitern, nicht abs RF erfinden.
