# A-2026-134 Phase 1 — SLZB-06 → esp-iq first 802.15.4 IQ attempt

```yaml
audit_id: A-2026-134
phase: 1
title: SLZB-06 Coordinator Source Characterization & First Real 802.15.4 IQ Capture
date: 2026-12-01
status: FAIL (ambient-limited; TX path + capture path established)
product_repo: ESP32.esp-iq
```

## Claim boundary

Target claim (not yet achieved as SLZB-attributed FACT):

> A real RF burst from the running SLZB-06 was reproducibly captured on the esp-iq CAP16 path.

Achieved FACT subset: SLZB/ZNP state documented; controlled `AF.DataRequest` TX works; CAP16@LO cfg 2405 runs; raw IQ/spectra stored; ambient prevents unique attribution.

## Layout

| Path | Content |
|------|---------|
| `summary.json` | Full run metadata, gates, FACT/INFERENCE/… |
| `captures/*.f32iq` + `*.json` | float32 IQ interleaved + sidecar |
| `spectrum/*_spectrum.png` | relative BB spectra vs configured LO |
| `PHASE-REPORT.md` | compact phase report |
| `PHASE0-INVENTORY.md` | reuse map |
| `SLZB-FORENSICS.md` | interface forensics |

## Script

`host/analyzer/tests/live_a134_slzb_802154_iq.py`

## Related

- A-2026-132 architecture (C6/H2 sniffer primary decode)
- A-2026-133 / Phase 17B CAP16 characterization
- A-2026-127 trust ±5 MHz; RMS≥170 untrusted
