# Phase 17B — CW Amplituden-Frequenzgang (TX RF Carrier)

Status: **PASS** (scoped)  
Date: 2026-11-30  
Parent: Phase 17B / A-2026-133  
Evidence: `docs/evidence/phase17b/cw-rf-response/`  
Script: `host/analyzer/tests/live_cw_rf_amplitude_response.py`

## 0. Vorbedingung (Repo-Fakten)

| Frage | FACT |
|-------|------|
| TX-Träger bisher | Wi-Fi **CH 1…13** → `set_chanfreq(2412+5·(ch−1))` |
| `CH` vor diesem Lauf | speicherte nur Variable — **kein** Retune (jetzt gefixt) |
| 1800–2500 MHz gemessen? | **Nein** — nur erwartet/vermutet, nicht belegt |
| ±15 MHz Grenze | **BB/DAC-Nyquist**, nicht RF-Trägerlimit |
| RX LO | nur Wi-Fi-Grid; sonst Clamp → 2412 |
| BB-Offset gewählt | **+2 MHz** (innerhalb Trust ±5 / Nyquist ±8 @ rate 6) |

Firmware-Fix: `FREQ <MHz>` / `CH n` schreiben Backend-`settings` und retunen beim nächsten HOLD.

---

## 1. Messdefinition

```text
BB CW = +2 MHz (konstant)
amp_scale = 200 (konstant)
A_proxy(f) = 20·log10(rms)
A_rel(f) = A_proxy(f) − A_proxy(2412)
```

Kein Per-Punkt-Normalisieren auf 0 dB. Keine dBm-Aussage.

---

## 2. Läufe

### A) 250-MHz-Raster (Auftrag)

| f_RF label | Status | A_rel [dB] | Bemerkung |
|------------|--------|------------|-----------|
| 1800 | FREQUENCY_ERROR | — | Peak ≈0; kein brauchbarer +2-MHz-CW |
| 2050 | OK* | −1.8 | *siehe Warnung Abs-RF |
| 2300 | OK* | −13.1 | *siehe Warnung Abs-RF |
| 2500 | OK* | +1.8 | *siehe Warnung Abs-RF |

\*RX LO bleibt auf Wi-Fi-Grid (meist 2412). Ein Peak bei +2 MHz BB beweist **nicht**, dass der absolute Träger 2050/2300/2500 MHz war — eher, dass im 2,4-GHz-RX-Fenster weiterhin Energie mit +2 MHz Offset sichtbar ist (Tone-Prep / set_chanfreq-Verhalten **UNKNOWN**).

### B) Wi-Fi-Grid 2412…2472 (5 MHz) — belastbare Kurve

Programmierbare Träger. 11/13 Punkte **OK**; 2422 & 2437: FREQUENCY_ERROR (kein `relative_amplitude_db`).

Auszug `A_rel` vs 2412 MHz:

| MHz | A_rel [dB] | ferr [kHz] |
|-----|------------|------------|
| 2412 | 0.0 | −842 |
| 2417 | −2.2 | 0 |
| 2427 | −12.2 | +857 |
| 2432 | −2.0 | 0 |
| 2442 | −3.2 | 0 |
| 2447 | −13.7 | −1000 |
| 2452 | −2.6 | 0 |
| 2457 | −2.7 | 0 |
| 2462 | −12.1 | −451 |
| 2467 | +2.2 | −2 |
| 2472 | −3.0 | −783 |

Auffällig: tiefe Dips (~−12 dB) bei 2427 / 2447 / 2462 bei gleichzeitig akzeptiertem Peak-Fenster.

### Timing

| Größe | Wert |
|-------|------|
| Mittel / Punkt | **≈ 12,1 s** |
| Gesamt ESP-Sweep | **≈ 218 s** (17 Punkte + RTL) |

---

## 3. Optional RTL (ppm=27)

| Center | Ergebnis |
|--------|----------|
| 2422 | Capture OK, rms≈4.4 (qualitativ) |
| 2437 | Capture OK, rms≈0.9 |
| 2452 / 2472 | PLL fail (bekannte Stick-Lücken) |

Keine dBm-/Kalibrieraussage.

---

## 4. Interpretation

### FACT
- Erste relative CW-Amplitudenkurve über **Wi-Fi-TX-Trägerlabels 2412–2472 MHz**.
- BB-Offset und Pegel konstant gehalten; Referenz 2412 MHz = 0 dB.
- `FREQ`/`CH`-Retune funktioniert nach Firmware-Fix.
- 250-MHz-Punkte außerhalb des Grids sind **kein** Abs-RF-Beweis.

### INFERENCE
- Der Messpfad zeigt im 2,4-GHz-Grid Amplitudenschwankungen von grob **0…−14 dB** relativ zu 2412.
- Periodische Dips (~20 MHz) deuten auf Pfad-/Kopplungs-/LO-Effekte, nicht auf BB-Nyquist.

### HYPOTHESIS
- Out-of-band `FREQ` lässt ggf. weiterhin 2,4-GHz-Energie (Tone-Prep / ROM) — daher Peak bei RX@2412.

### UNKNOWN
- Absolute RF-Hz von `set_chanfreq`
- Ob 1800/2050/2300 MHz physisch abgestrahlt werden
- Absolute Leistung / kalibrierter Frequenzgang

### REJECTED
- ±15 MHz BB = RF-Trägergrenze
- `A_rel` = dBm-Frequenzgang
- 1800–2500 = kalibrierter RX-Bereich

---

## 5. Plots

- `plot-amplitude.png` — A_rel vs RF label  
- `plot-frequency-error.png` — BB-Fehler  
- `plot-quality.png` — SNR / RMS  

## 6. DoD

Belastbare Kurve für den **programmierbaren** TX-Trägerbereich (Wi-Fi-Grid) liegt vor. Die Frage „1800–2500 Abs-RF-Coverage“ bleibt für Out-of-Band **unbeantwortet** (kein Abs-RF-Nachweis).
