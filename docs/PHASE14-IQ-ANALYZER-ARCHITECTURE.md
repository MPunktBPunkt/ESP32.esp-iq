# Phase 14 — ESP32 IQ Analyzer Architecture

Status: **ARCHITECTURE LOCK (spec)** — not a full UI product ship  
Date: 2026-11-30  
Product working title: **ESP32 IQ Analyzer**  
Inspiration: professional VSA/SA *measurement philosophy* (Acquisition → Trigger → IQ → RF Analysis → Demod → Sync → Symbols → Bits → Protocol → Forensics) — **not** an R&S UI/IP copy  
Evidence: `docs/evidence/phase14/`  
Audit: A-2026-126 (new) + reuse A-121…125

## One-line answer

Build a **burst-native, offline-first, cross-view-linked** host analyzer on top of proven CAP16→IQCAP→(FFT/GFSK/BLE) stacks; treat continuous 80 MS/s host streaming as **out of scope**; ship Web UI V0 for lab access, keep Avalonia as the long-term desktop shell option.

## Design spine (non-negotiable)

```text
Trigger / ChannelProfile
        ↓
   Acquisition (CAP16 burst | IQCAP load)
        ↓
   IQSampleBlock  ←── single shared buffer (zero-copy views)
        ↓
   ┌────┼────┬─────────┐
   Spec Water IQ  Burst/Timeline
   └────┼────┴─────────┘
        ↓  SelectionRange (t0,t1) / sample indices
   Digital Demod (plugin)
        ↓
   Protocol Decoder (plugin)
        ↓
   Forensic Bundle (IQCAP + Measurement JSON + DecodeResult)
```

**Cross-View Linking RULE:** one `SelectionRange` on the active `Capture` drives Spectrum, Waterfall, I/Q, Demod, Protocol, and Raw simultaneously. Selecting a Burst/Event sets that range.

## What already exists (reuse — do not reinvent)

| Layer | Proven artefact | Classification |
|-------|-----------------|---------------|
| CAP16 wire + CRC | esp-iq `EspSdrCaptureAdapter`, SerialLab, A-121 | **FACT** |
| IQCAP v1 container | `tools/iqcap_tool.py`, A-124 draft | **FACT** (esp-iq implements) |
| FFT / spectrum / scatter / time / burst waterfall | `tools/iqviz.py` | **FACT** (relative dBFS) |
| IQTX TCP burst fetch | `:8745`, `IqRemoteTcp`, `iqtx_proto` | **FACT** |
| BLE 1M GFSK controlled E2E | Phase 12 + A-122 | **FACT** |
| Blind whitening/CRCInit (controlled) | Phase 13 `blind_decode` | **FACT** |
| Ambient unknown ADV CRC | Phase 6/13 | **not FACT** |
| Continuous 80 MS/s host IQ | — | **REJECTED** |
| Calibrated dBm / absolute RF Hz | — | **UNKNOWN** |
| HOLD/CAP empty rate ~74% single-shot | Phase 13C | **FACT** (ops constraint) |

Reuse matrix: §Reuse below. Full paths in `docs/evidence/phase14/REUSE-MATRIX.json`.

## Host architecture (decision)

```text
┌─────────────────────────────────────────────────────────┐
│  UI Shell                                                │
│  V0: Web (local server)  │  V1+: Avalonia desktop option │
└─────────────┬───────────────────────────────────────────┘
              │ REST / WebSocket (Measurement API)
┌─────────────▼───────────────────────────────────────────┐
│  Analyzer Host Service (Python first — reuse FACT stack) │
│  Acquisition │ Trigger │ Analysis Workers │ Plugins      │
└───────┬───────────────┬─────────────────────────────────┘
        │               │
   SerialLab CAP16   IQTX TCP :8745
        │               │
     .88 ESP32-S3 esp-iq firmware (unchanged for V1)
```

**Why Python host core first:** Phase 12/13 decode, iqviz FFT, IQCAP I/O are already FACT. Wrapping them behind a Measurement API avoids a rewrite before architecture is proven in UX.

**Why not require C# for V0:** A-124 planned C#; lab host is Linux; Web+Python validates linking/offline first. C#/Avalonia remains a **parallel shell** that consumes the same IQCAP + Measurement JSON (language-agnostic SoT).

### UI technology decision (summary — detail in PHASE14-UI-DESIGN)

| Option | Fit | Verdict |
|--------|-----|---------|
| WPF | Windows-only; lab is Linux | **Reject for primary** |
| WinUI 3 | Windows-only | **Reject for primary** |
| Avalonia | Cross-platform .NET desktop; good VSA chrome later | **Long-term desktop option** |
| Web + local backend | IP:Port lab access; reuses Python; MVVM-like via reactive state | **V0/V1 primary for this repo** |

**Decision:** **Web UI + Python Analyzer Host** for V0–V1; **IQCAP + Measurement JSON** as SoT so Avalonia/C# can attach later without forking formats.

## Measurement modes (capability map)

### Spectrum Analyzer
Offer: center/span (programmed LO + baseband axis), sample rate, length, FFT size, window, averaging/max-hold (**software** over burst loop), markers, relative noise/OBW/channel power in **dBFS**.  
**Do not** label axes as absolute RF Hz or dBm unless calibration FACT exists.

### Waterfall / Spectrogram
Burst-loop rows (each CAP16 = one row or sub-slice). Event/Burst overlays. Click → `SelectionRange`.

### I/Q Analyzer
I(t), Q(t), |IQ|, phase, constellation, freq trajectory — all views reference one `IQSampleBlock`.

### Digital Demodulation (plugin)
Pipeline contract: IQ → filter → CFO → timing → symbols → bits → metrics.  
V1 implements **GFSK** only (reuse Phase 12/13). FSK/PSK families are stubs in the plugin registry.

### Protocol Analyzer (plugin)
V1: **BLE ADV 1M** (AA→PDU→whiten search→CRC→payload). Wi-Fi / Zigbee: architecture stubs + feasibility notes only.

## Channel profiles

Named presets bind protocol + LO + rate + demod + decoder + default trigger (see Data Model). Examples: `BLE_ADV_37`, `WIFI_CH6`, `ZIGBEE_CH11`.

## Trigger / Pre-Post / Segmented

See `PHASE14-TRIGGER-ARCHITECTURE.md`. Honest CAP16 constraint: **true hardware pretrigger ring is not FACT**; V1 approximates with armed burst-loop + software gate, or post-hoc selection inside a long CAP window.

## Hardware limits (must appear in UI copy)

- CAP16 max **16380** samples; BLE prefers **16 MS/s** (~1.0 ms).
- No continuous lossless host stream.
- Empty HOLD/CAP class exists on TX loopback path.
- Ambient BLE CRC ≠ controlled Phase-12 FACT.
- Wi-Fi STA disrupted during dump; IQTX needs reconnect/LAST pattern.

## Plugin model

```text
IDemodulatorPlugin { id, phys, Analyze(IQ, SelectionRange) → DemodulationResult }
IProtocolDecoderPlugin { id, protocols, Decode(DemodulationResult|bits) → DecodeResult }
ITriggerPlugin { id, Evaluate(IQ|Spectrum|Decode) → TriggerHit? }
```

Plugins register in a manifest; GUI lists only plugins whose **declared requirements** match capture metadata (rate, length, channel profile).

## Forensic Capture Mode

ARM → WAIT (trigger) → CAPTURE → FREEZE → ANALYZE → SAVE bundle:

```text
bundle/
  capture.iqcap          # bit-exact SoT
  measurement.json       # setup + selection + markers
  decode.json            # DecodeResult(s)
  spectrum.json          # optional derived
  notes.md
```

Offline reload must reproduce Spectrum/Waterfall/Demod/Protocol without device.

## Success criterion (Phase 14)

Answered: reuse what is FACT → wrap in Measurement/Capture/Trigger/Plugin models → Web V0 for linked views → V1–V4 roadmap without claiming continuous SDR or calibrated power.

Companion docs:
- `PHASE14-UI-DESIGN.md`
- `PHASE14-TRIGGER-ARCHITECTURE.md`
- `PHASE14-DATA-MODEL.md`
- `PHASE14-ROADMAP.md`
