# Phase 14 — Roadmap

## Guiding order

```text
Exists & FACT → wrap API → link views → GFSK/BLE plugins → triggers → multi-protocol forensics
```

Never block V1 on continuous streaming, dBm, or ambient-CRC miracles.

## V0 — Architecture validation (this phase)

- Spec docs (architecture, UI, trigger, data model, roadmap)  
- Reuse matrix  
- Minimal Web UI: IQCAP load, spectrum, I/Q, constellation, selection linking  
- Offline-only; no new firmware  

**Exit:** Linked views on one IQCAP; IP:Port lab check.

## V1 — Core Analyzer

| Item | Notes |
|------|-------|
| Capture via SerialLab + IQTX | Reuse tools; empty-class status |
| IQCAP save/load | Existing format |
| Spectrum + markers (BB-relative) | iqviz algorithms |
| Waterfall burst-loop | Row-per-CAP |
| I/Q multi-pane | Shared IQSampleBlock |
| Basic power/|IQ| trigger | Software gate |
| Burst detection | Energy islands |
| Offline replay | Mandatory |
| Channel profiles (BLE ADV + Wi-Fi LO presets) | Decode optional |

## V2 — Digital VSA

- GFSK plugin (Phase 12/13)  
- Constellation / symbol / timing / CFO metrics (only if estimable)  
- FSK stub registry  
- Advanced band/mask triggers  
- Segmented “next N bursts”  

## V3 — Protocol Analyzer

- BLE ADV table + detail + CRC/payload  
- Protocol trigger  
- Event Timeline  
- Blind whitening/CRCInit search UI (Phase 13)  
- Claim badges on decode  

## V4 — RF Forensics / Coexistence

- Forensic ARM/FREEZE/Save bundle  
- Multi-protocol detection hooks (Wi-Fi / Zigbee **feasibility first**)  
- Coexistence timeline overlays  
- Collision hypotheses as INFERENCE-labelled  

### Wi-Fi / Zigbee feasibility (architecture note)

| Protocol | With CAP16 ≤1 ms @16 MS/s | Likely V4 posture |
|----------|---------------------------|-------------------|
| BLE ADV 1M | Proven controlled | Implement |
| 802.11b/g/n full frames | Often longer / wider BW; snapshot may truncate | Energy/presence + partial — **HYPOTHESIS** |
| 802.15.4 O-QPSK | Shorter frames possible; needs O-QPSK plugin | Stub → evaluate |

## Non-goals until FACT

- Absolute RF Hz display as truth  
- dBm power meter  
- Continuous 80 MS/s IQ to PC  
- HCI/GATT stack inside Analyzer  
- R&S feature/UI cloning  

## Suggested implementation sequence after V0

1. Measurement API around `iqcap_tool` + `iqviz`  
2. BLE demod plugin wrapping `phase13/blind_decode` + `phase12/demod_rf`  
3. Burst Explorer + Timeline  
4. Trigger engine + segmented runs  
5. Avalonia shell (optional) against same API  
