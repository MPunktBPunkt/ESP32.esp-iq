# Phase 17A — Measurement & Spectrum Foundation

Status: **PASS**  
Date: 2026-11-30  
Prior: Phase 16 `bd8c2e3` · A-2026-126 C-AN-009…012 · A-2026-127  
Code: `host/analyzer/{characterization,overlays,status_model,analyzer}.py` · UI `host/analyzer-web/`  
Evidence: `docs/evidence/phase17a/`  
UI: http://192.168.178.187:8746/

## 1. Ausgangslage

Phase 15/16 liefern Capture-Modell, Trust-Gate, TriggerEngine, Events, Burst Explorer. Spectrum/I/Q existierten, aber ohne klare Achsen-/Bandbreiten-Trennung und ohne generische Signalcharakterisierung. „Constellation“ war Raw-IQ-Scatter ohne Kennzeichnung.

## 2. Phase-16-Reuse

Unverändert genutzt: CAP16/IQCAP Capture, A-127 SoT, TriggerEngine, Event-Modell, Freeze/Export. Kein Continuous-Stream-Claim. Trigger success ≠ measurement trust bleibt.

## 3. Spectrum-Achse

`frequency_axis` im Spectrum-Result:

| Feld | Bedeutung |
|------|-----------|
| BB ±Fs/2 | relative Baseband-Achse |
| `lo_programmed_mhz` | SerialLab CFG-**Befehlsetikett** |
| `absolute_rf_hz` | immer **UNKNOWN** ohne Kalibrierung |
| Fs, FFT size, Δf, window | Messparameter |
| peak_bb_hz / peak_dbfs | Peak relativ BB / relativ dBFS |

UI zeigt MHz-Ticks, Meta-Zeile und Overlays.

## 4. Frequency Reference Model

```text
IQ CFG lo_mhz  →  command label (z.B. 2437)
UI Center/LO   →  zeigt dieses Label
BB-Achse       →  relativ zu digitalem DC des Captures
Abs RF         →  UNKNOWN (A-127 C-RX-010)
```

Keine RF-Frequenz aus BB-Peak „errechnet“ und als kalibriert dargestellt.

## 5. IQ Bandwidth Model

Drei getrennte Größen (`bandwidths`):

1. **Digital Capture Bandwidth** = ±Fs/2  
2. **Trusted Measurement Bandwidth** = ±5 MHz (A-127)  
3. **Signal Occupied Bandwidth** = relative OBW-Schätzung (ESTIMATED)

## 6. Trust Model

Unverändert A-127: RMS≥170 → `spectrum_trust=false`; Near-DC problematisch; Trust ≠ PHY-ID ≠ „WLAN erkannt“.

## 7. Raw IQ Darstellung

Tab **Raw IQ Scatter** (ehemals Constellation). Untertitel: *Raw complex samples — time-domain scatter*. Metriken: I/Q RMS, total RMS, peak, crest, DC, clipping, N, Fs, Dauer.

## 8. Signal Characterization

`characterize_capture()` → `SignalCharacterization` mit Metric-Status `VALID|ESTIMATED|UNKNOWN|NOT_APPLICABLE`. Keine Protokollfelder.

## 9. Occupied Bandwidth

Methode: kontigue Leistungsintegration vom spektralen Centroid (Hann-FFT, peak-normalisierte dBFS→linear). 90/95/99 % in `method_notes`. Multi-Signal/Rauschen kann OBW aufblähen. **Kein** „20 MHz = WLAN“.

## 10. WLAN CH6 Live Test

FritzBox / Ambient auf Kanal 6 als **RF-Testsignal** (nicht als erkannte PHY).

| Parameter | Wert |
|-----------|------|
| Nominal CH | 6 / 2437 MHz |
| LO label | 2437 (und Offset 2435/2439) |
| Fs | 16 MS/s (`rate_code=6`) |
| N | 16380 |
| Claim | **keine** WLAN-Identifikation |

Evidence: `docs/evidence/phase17a/live/WLAN-CH6-MEASUREMENT.json` + IQCAPs.

## 11. Frequency Offset Test

Erwartung unter Annahme LO-Label≈RF-Mitte: 2437→~0, 2435→~+2 MHz, 2439→~−2 MHz BB.

**Ergebnis:** Abweichungen beobachtet (Peaks oft Near-DC oder außerhalb Trust; ambient bursty). **Nicht wegkorrigiert.** Abs RF bleibt UNKNOWN — Offset-Test dokumentiert Messgeometrie, kalibriert sie nicht.

## 12. 16/18-MS/s Bewertung

CAP16-SoT-Raten: **80 / 40 / 16 MS/s** — **kein** 18-MS/s-`rate_code`.

Bei **16 MS/s**: BB = ±8 MHz. Nominal 802.11 20 MHz = ±10 MHz → Guard/Kanalränder abgeschnitten; aktive OFDM ≈±8.125 MHz knapp am Rand; Offset reduziert Reserve. Direkte 64-Punkt-802.11-FFT auf Roh-16-MS/s ist **nicht** die Standardverarbeitung. Resampling gehört in eine spätere Demod-Phase.

## 13. Testmatrix

| Test | Result |
|------|--------|
| A Spectrum axis / trust / sat | PASS |
| B Raw IQ metrics | PASS |
| C OBW CW vs broadband | PASS |
| D WLAN CH6 live measurement | PASS (dokumentiert) |
| E LO offset live | PASS (Abweichungen dokumentiert) |
| F Trust vs signal presence | PASS |
| Offline | **36/36 PASS** |

## 14. Evidence

Siehe `docs/evidence/phase17a/README.md`.

## 15. Claims

A-2026-126 erweitert: C-AN-013…016 (technology-audit). Klassifikation FACT/INFERENCE/UNKNOWN/REJECTED — keine WLAN-ID-FACT aus Spektrumform.

## 16. Limitations

- Abs RF / dBm UNKNOWN  
- Trust span ±5 MHz  
- 16 MS/s < nominal 20 MHz WLAN  
- OBW relativ / ESTIMATED  
- Offset-Test ohne Kalibrierreferenz  
- Keine OFDM/WLAN-Demodulation  

## 17. Entscheidung für Phase 17B

**PASS Foundation.** Nächste Phase: PHY-Candidate-Layer (z.B. GFSK→BLE, OFDM-Sync→802.11) **nachgelagert** an Measurement/Characterization — nicht vermischt mit Trust.

```text
IQ → Measurement → Signal Characterization → PHY Candidate → Protocol
```
