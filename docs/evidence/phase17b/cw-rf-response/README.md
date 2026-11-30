# CW RF amplitude response (Phase 17B follow-on)

Absolute TX RF carrier labels vs relative CW receive amplitude.  
**Not** dBm. **Not** calibrated VSA. **Not** a BB-Nyquist re-test.

## Setup

| Item | Value |
|------|-------|
| TX | `.89` NCO-IQ-TX (+ `FREQ`/`CH` retune fix) |
| RX | `.88` CAP16 rate_code=6, N=16380 |
| BB CW | **+2 MHz** constant, amp_scale=200 |
| Amplitude | `20·log10(rms)` then `A_rel = A(f) − A(f_ref)` |
| f_ref | **2412 MHz** |
| Mean time / point | **~12 s** (HOLD 1.8 s × retries) |
| Total | **~218 s** for 17 ESP points + RTL spots |

## Series

1. **coarse_250mhz** — 1800, 2050, 2300, 2500 via experimental `FREQ`
2. **wifi_grid_5mhz** — 2412…2472 step 5 MHz (programmable Wi-Fi carriers)

## Files

| File | Role |
|------|------|
| `measurements.json` | All points + timing + RTL |
| `summary.json` | FACT / INFERENCE / UNKNOWN / REJECTED |
| `plot-amplitude.png` | Relative CW amplitude vs RF label |
| `plot-frequency-error.png` | BB peak error |
| `plot-quality.png` | SNR / RMS |
| `rtl_*.bin` | Optional RTL IQ (ppm=27) |

Report: `docs/PHASE17B-CW-RF-AMPLITUDE-RESPONSE.md`
