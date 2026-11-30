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

RTL: USB seen; userspace open failed this host — see summary `rtl.probe`.
