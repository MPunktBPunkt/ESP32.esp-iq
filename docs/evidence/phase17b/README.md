# Phase 17B evidence

Audit: A-2026-133  
Trust SoT: A-2026-127 (unchanged)

## Offline

`offline/TEST-RESULTS.json` — **40/40 PASS**

## Live

| File | Role |
|------|------|
| `live/RF-IQ-CHARACTERIZATION.json` | CW sweep, fit, dual, QAM, RTL, matrix |
| `live/cw_*.iqcap` | Per-frequency CW captures |
| `live/dual_*.iqcap` | Dual-tone captures |
| `live/qam16_known.iqcap` | 16-QAM known frame |
| `live/qam16_constellation.json` | Symbol + equalized points |
| `live/fritz_ch6_esp.iqcap` | Fritz CH6 ESP listen |

## RTL Follow-on (PPM + Grenzfrequenzen)

| File | Role |
|------|------|
| `rtl/EVAL-PPM-GRENZ.md` | Auswertung |
| `rtl/ppm_result.json` | suggested PPM **27** |
| `rtl/COMPARE-ESP-RTL-ppm.json` | qualitativer Compare PASS |
| `rtl/TX-GRENZFREQUENZEN.json` | CW sweep ±35 MHz @ rate0 |
| `rtl/cw_*_rtl_ppm.bin` | RTL IQ (u8), ppm=27 |

Script: `host/analyzer/tests/live_rtl_ppm_grenz.py`

## CW RF amplitude response

| Path | Role |
|------|------|
| `cw-rf-response/` | Relative CW amplitude vs TX RF carrier label |
| Report | `docs/PHASE17B-CW-RF-AMPLITUDE-RESPONSE.md` |

Script: `host/analyzer/tests/live_cw_rf_amplitude_response.py`
