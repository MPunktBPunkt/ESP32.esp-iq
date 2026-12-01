# Phase 0 — Repository / audit context

## A-2026-134 prior mentions

| Location | Status |
|----------|--------|
| `docs/STATUS-OVERALL-2026-11-30.md` | Planned follow-on “Real Zigbee Sensor Capture Proof” (renumbered from A-133) |
| `technology-audit/.../esp32-zigbee-sensor-forensics-2026-11` (A-132) | Architecture OPTION C; prerequisites listed under old “A-133” heading → now A-134 |
| No dedicated `audits/*134*` folder before this phase | Created companion under technology-audit |

## Reused capture stack (no parallel infra)

| Piece | Path / API |
|-------|------------|
| SerialLab CAP16 | `tools/nco_iq_loopback.py` → `SerialLabRx` |
| Host capture helper | `host/analyzer/sources/cap16_source.py` → `capture_cap16` |
| Spectrum | `tools/iqviz.py` → `spectrum` |
| Optional CW control TX | `NcoIqTx` + `waveforms.cw.make_cw` (`.89` `/dev/ttyACM2`) |
| Evidence style | `docs/evidence/phase17b/` conventions |
| Lab venv | `.venv-lab` |

## Existing Zigbee / 802.15.4 forensics path

- A-129 / A-132: ESP-IQ is **not** primary Zigbee decoder; S3 has no 802.15.4 radio (FACT).
- Preferred decode path remains C6/H2 sniffer → PCAP → Wireshark (A-132).
- This phase only tests **RF/IQ visibility** of SLZB as a source.

## Relevant claims carried in

| ID | Claim | Relevance |
|----|-------|-----------|
| A-127 | Trust ±5 MHz BB; RMS≥170 → `spectrum_trust=false` | Applied as saturation reject |
| A-121/127 | CAP16 is burst capture, not continuous SDR | Limits coincidence probability |
| A-132 | Real Zigbee proof hardware-gated on C6/H2 | Next attribution tool |
