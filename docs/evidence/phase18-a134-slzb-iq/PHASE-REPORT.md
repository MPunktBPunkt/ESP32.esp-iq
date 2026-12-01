# A-2026-134 Phase 1 Report — SLZB-06 → esp-iq

**Verdict: FAIL** on SLZB-attributed RF-burst criterion.  
Controlled ZNP TX + CAP16 evidence pipeline: established.

## 1. Ausgangslage

- SLZB-06 online (`192.168.178.133:6638`), Zigbee channel 11, empty network (coordinator only).
- esp-iq RX `.88` via `/dev/ttyACM0` SerialLab CAP16.
- Goal: first reproducible IQ capture of real SLZB 802.15.4 RF — **no decode**.

## 2. SLZB configuration

| Field | Value |
|-------|-------|
| IEEE | `00:12:4b:00:2f:8e:55:d1` |
| Model | CC2652 / Z-Stack 20240710 |
| Channel | 11 |
| Nominal Fc (IEEE def.) | 2405 MHz |
| PAN ID | 5706 |
| Ext PAN | `1e:93:2b:53:f6:d2:ce:46` |
| Devices | coordinator only |

## 3. Available TX mechanisms

See `SLZB-FORENSICS.md`. Proven controllable TX: **ZNP `AF.DataRequest`**.

## 4. Chosen TX action

Per-capture continuous `AF.DataRequest` broadcast flood via `zigpy-znp` while CAP16 runs (`tx_ok≈2.8e4` in summary run).

```text
TX trigger (host)
  ↓
zigpy-znp AF.DataRequest (SUCCESS)
  ↓
expected 802.15.4 traffic on ch11
  ↓
RF burst (hypothesis)
```

## 5. ESP-IQ configuration

| Parameter | Value |
|-----------|-------|
| LO configured | **2405 MHz** (nominal only) |
| rate_code | 6 → 16 MS/s |
| N | 16380 (~1.02 ms aperture) |
| Trust rule | RMS≥170 rejected (A-127) |
| Trigger | software post-gate vs unsaturated baseline (RMS / peak_env / ±2 MHz band power) |

## 6. Capture procedure

1. Disable ioBroker `zigbee.0` to free TCP 6638.
2. Baseline CAP16 series (TX off), keep unsaturated windows.
3. For each TX trial: start ZNP TX worker → CAP16 (retry until unsaturated or attempts exhausted).
4. Optional `.89` CW HOLD control near configured 2405.
5. Store `.f32iq` + spectrum PNG + `summary.json`.
6. Re-enable `zigbee.0` afterward.

## 7. Observed results

- CAP16 at LO cfg 2405 frequently saturates (`RMS≈179.61`) even with TX off → ambient/LO issue.
- Unsaturated baseline already highly variable (peak_env ~16…151; band power ~0…55).
- Automated gates flagged 5/24 windows during TX, but:
  - hit metrics sit inside baseline ambient ranges;
  - spectra peak near ±6–8 MHz with ~15 MHz 6 dB width — **not** a compact ~2 MHz lobe at DC.
- Therefore **SLZB causality for IQ bursts is not established**.
- `.89` CW control produced at least one unsaturated capture with ~0.85 MHz BB peak (instrument path alive).

## 8. Evidence

`docs/evidence/phase18-a134-slzb-iq/` (`summary.json`, `captures/`, `spectrum/`).  
Script: `host/analyzer/tests/live_a134_slzb_802154_iq.py`.

## 9. FACT

- SLZB state/channel/IEEE/Z-Stack as tabulated.
- `AF.DataRequest` returns SUCCESS (controlled TX path exists).
- CAP16@LO cfg 2405 executed; raw IQ + spectra preserved.
- Ambient/saturation dominates many windows at this LO.

## 10. INFERENCE

- Amplitude-only gates cannot attribute energy to SLZB under this ambient.
- Short CAP16 aperture (~1 ms) vs sparse/short 802.15.4 frames yields low coincidence odds without continuous high-duty TX or longer observation.

## 11. HYPOTHESIS

- SUCCESS DataRequests are on-air 802.15.4 frames on ch11, but not uniquely visible above ambient in this run.

## 12. UNKNOWN

- Absolute RF Hz / dBm; PDU contents; which (if any) IQ file contains an SLZB frame.

## 13. REJECTED

- “LO=2405 ⇒ measured 2405 MHz”.
- “Gate hit ⇒ proven SLZB Zigbee burst in IQ”.
- Decode / PHY compliance claims.

## 14. PASS/FAIL checklist

| Gate | Result |
|------|--------|
| SLZB state documented | PASS |
| Controlled TX identified | PASS |
| ESP-IQ capture configured | PASS |
| Real RF burst detected (SLZB-attributed) | **FAIL** |
| Burst captured repeatedly (SLZB-attributed) | **FAIL** |
| Raw IQ preserved | PASS |
| Spectrum derived | PASS |
| Evidence stored | PASS |
| Classification documented | PASS |
| Optional CW `.89` | PASS (path exercised) |

**Phase: FAIL** (attribution). Infrastructure ready for a cleaner RF geometry / sniffer-correlated retry.

## 15. Next step

1. Improve SNR / reduce Wi-Fi ambient near 2405 (spacing, orientation, temporary Wi-Fi quiet).
2. Correlate with ESP32-C6/H2 promiscuous sniffer timestamps (A-132 OPTION C).
3. Retry same `AF.DataRequest` TX + CAP16 once unsaturated baseline is stable and quiet.
4. Only then start O-QPSK/DSSS investigation.
