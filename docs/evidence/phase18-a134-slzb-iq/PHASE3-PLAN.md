# Phase 3 Plan — Long-Buffer (3B) + AGC/Gain (3A)

```yaml
audit_id: A-2026-134
phase: 3-plan
date: 2026-12-03
status: ACTIVE
product_repo: ESP32.esp-iq
head_at_plan: 6e2acb5
prerequisite_format: docs/CAP16-RAW-FORMAT.md
```

## Format gate (before any new RAW)

All Phase‑2G / 3A-live / 3B dumps **must** ship with sidecar `format` + `format_check` (`tools/cap16_raw_format.py`). Legacy 2k-D energy fields are UNSPECIFIED — Phase 3A recomputes metrics from `.bin`.

## Order

1. **2G** — dimensioned SLZB duty test (payload 100 B, ≥200 TX dumps) on **current** firmware aperture (256 µs @ rate6/N=4096). Decides Low-Duty vs PHY-blanking before firmware work.
2. **3A** — offline AGC/Gain characterization on existing Char-D/A + 2k-D + WLAN anchors (parallel to 2G).
3. **3B Stage 0–1** — soak at **PHY max N=16380** (~1.02 ms @ rate6).  
   **Hardware FACT:** `DUMP_CTRL` packs `n` with rate bits (`1<<15` / `1<<16`); esp-sdr aperture ceiling remains **16380**. Single-shot N∈{65536,262144} is **not** available on this dump path — 4–50 ms requires **Stage 2 multi-dump / PSRAM ring**, not a bigger CAP16 word count.
4. **3B Stage 2–3** — pre-trigger ring (compose long aperture from many ≤16380 dumps) + SLZB endgame.
5. **Only then** WSDCGQ Gate B.

## 3A deliverable

`phase3a-agc/PHASE3A-AGC-CHARACTERIZATION-REPORT.md` — amp-response, clipping, floor-mode / AGC coupling, rules for future level compares. Metrics: `E_total` / band energies / `clip_frac` per `CAP16-RAW-FORMAT.md`.

## 3B stages

| Stage | Goal | Gate |
|------:|------|------|
| 0 | Soak at N=4096 / 16380 @ rate6 (`CAP16` / future `CAPLONG` alias) | 5/5 OK, no byte-identical rail; WiFi survival; `.89` 2 ms regression |
| 1 | Dense max-N cadence (compose ≥4 ms by count×N) | ≥10 OK dumps/s at N=4096 **or** ≥3 OK/s at N=16380 |
| 2 | PSRAM ring + pre/post trigger spanning many dumps | `.89` burst recovered across pre-trigger segments |
| 3 | SLZB flood @ composed long aperture | lobe in composed window ⇒ `SLZB_CH11_RF` PROVEN else blanking top hypothesis |

Reports: `PHASE3B-STAGE{0..3}-REPORT.md`.

## Explicitly out of scope here

Absolute dBm; second S3 loopback; Zigbee demod; C6/H2 sniffer.
