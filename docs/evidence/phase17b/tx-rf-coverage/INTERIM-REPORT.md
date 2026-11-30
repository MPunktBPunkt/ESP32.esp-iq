# Zwischenbericht — TX RF Coverage (abgebrochen)

Status: **INTERIM / ABORTED** (WLAN-/TV-Störung durch 2,4‑GHz‑TX)  
Date: 2026-11-30  
TX danach: `STOP` (kein aktiver Sender)

## Was fertig ist

### Part A — RTL als Messgerät (`rtl-usability.json`)

| Ergebnis | MHz |
|----------|-----|
| RTL_TUNE_OK | 1700, 1750, 1850, 2100, 2200, 2418, 2437, 2445 |
| RTL_PLL_FAIL | 1800, 1900, 1950, 2000, 2050, 2150, 2250, 2300, 2350, 2400, 2412, 2472, 2500 |

Captures oft `SHORT` (Pipe/`head` unter Last) — Tune-Status trotzdem verwertbar.  
**RTL FAIL ≠ TX FAIL.**

### Part B — TX FREQ (partiell, `measurements-interim.json`)

| Requested | Verdict | ESP RX |
|-----------|---------|--------|
| 1800 | TX_RF_NOT_FOUND | WEAK_OR_NONE |
| 1900 | ESP_ONLY_OBSERVATION | SIGNAL_OBSERVED |
| 2000 | ESP_ONLY_OBSERVATION | SIGNAL_OBSERVED |
| 2100 | ESP_ONLY_OBSERVATION | SIGNAL_OBSERVED |
| 2200 | ESP_ONLY_OBSERVATION | SIGNAL_OBSERVED |
| 2300 | ESP_ONLY_OBSERVATION | SIGNAL_OBSERVED |
| 2400 | **ABORTED** | — |
| 2412 / 2437 / 2472 / 2500 | **nicht erreicht** | — |

Kein Punkt `TX_RF_CONFIRMED`. Kein Spectrum Analyzer. Abs-RF 1800–2500 weiter **UNKNOWN**.

## FACT / UNKNOWN / REJECTED

- **FACT:** Part-A RTL-Karte; Part-B bis 2300 nur ESP-Beobachtung bzw. NOT_FOUND @1800; Abbruch @2400.
- **UNKNOWN:** Unabhängige TX-RF außerhalb unvollständiger Part B; dBm.
- **REJECTED:** RTL_FAIL=TX_FAIL; ESP_RX=Abs-RF-Beweis; 1800–2500 als bewiesene Coverage.
