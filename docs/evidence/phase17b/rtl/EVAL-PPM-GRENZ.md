# Auswertung — RTL PPM + TX-Grenzfrequenzen (2026-11-30)

## PPM

| Größe | Wert |
|-------|------|
| Methode | `rtl_test -p` ~90 s |
| cumulative PPM | **27** |
| Messungen | 9 (≥6 → stabil) |
| Evidence | `ppm_result.json`, `ppm_calibrate.log` |

Anwendung: `rtl_sdr … -p 27` (Pipe+`head -c`, weil `-n` mit Zerocopy auf diesem Stick nicht zuverlässig stoppt).

## RTL-PLL-Grenze (FACT dieses Sticks)

Mit PPM 27: Tune **unter ~2418 MHz** → `No valid PLL` (Offset-Tune ≈ +1.815 MHz).  
Ab ~2418/2420 MHz: Tune OK. Deshalb ist **+2 MHz BB @ TX CH1** für RTL nicht sichtbar.

## ESP↔RTL Compare (qualitativ)

| Item | Wert |
|------|------|
| Ergebnis | **PASS** (`COMPARE-ESP-RTL-ppm.json`) |
| TX | NCO CW **+12 MHz BB**, CH1, Fs=40e6 |
| ESP RX | LO-Label **2404**, rate_code **0**, Peak **11.992 MHz**, RMS≈23 |
| RTL | Center **2424 MHz**, ppm **27**, Capture OK, Präsenz qualitativ |
| Limits | Antenne LIMITED; **kein** abs. RF / dBm / Kalibrierreferenz |

Interpretation: Beide Empfänger sehen dasselbe HOLD-Fenster; ESP liefert relative BB, RTL nur qualitative Presence gegen seinen programmierten Center.

## TX-Grenzfrequenzen (ESP CAP16, rate0)

Geometrie: TX CH1, RX LO 2404, rate_code=0 (±40 MHz digital Nyquist), amp_scale 80…200.

| BB-Bereich | Status |
|------------|--------|
| **−15…+15 MHz** | **detectable** (Peak innerhalb 2 MHz vom Soll, ungesättigt) |
| ±10 / ±15 MHz | oft exakter Peak-Treffer |
| **±20 MHz und darüber** | **nicht detectable** → Abbruch an **TX-DAC-Nyquist ±20 MHz @ 40 MS/s** |

Interior-Fit (±7 MHz, ESTIMATED): slope≈0.95, R²≈0.97, max |err|≈1.7 MHz — **kein** Korrekturfaktor, kein Abs-RF.

Trusted analysis bleibt **±5 MHz** (A-127); außerhalb: sichtbar/nicht trusted.

## Artefakte

- `COMPARE-ESP-RTL-ppm.json`, `cw_{off,on}_rtl_ppm.bin`
- `TX-GRENZFREQUENZEN.json`
- Script: `host/analyzer/tests/live_rtl_ppm_grenz.py`
