# TX RF coverage (independent verification)

## Status

- **Audit cross-check:** `AUDIT-FREQ-LIMITS-VERIFY.md` (complete)
- **RTL peak campaign:** script `host/analyzer/tests/live_tx_rf_coverage.py` (TX/RTL settle delays built in)

## Settling (Messvorschrift)

| Step | Delay |
|------|-------|
| After TX `FREQ` / before START | **1.0 s** |
| After RTL tune / before keep IQ | **1.5 s** |

Hard `No valid PLL` holes are **not** cured by longer settle (1 s vs 3 s identical fails @ 1800/2412/2472/…).
