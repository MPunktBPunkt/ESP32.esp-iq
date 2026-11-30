# Phase 14 — UI Design

## Decision

**Primary V0/V1 shell: local Web UI + Python Analyzer Host**  
**Long-term desktop option: Avalonia (.NET)** consuming the same IQCAP + Measurement JSON  
**Rejected as primary:** WPF / WinUI 3 (lab hosts are Linux; no Windows-only lock-in)

## Evaluation

| Criterion | WPF | WinUI 3 | Avalonia | Web + local backend |
|-----------|-----|---------|----------|---------------------|
| Lab OS (Linux) | ✗ | ✗ | ✓ | ✓ |
| FFT/waterfall perf | High (Skia/ScottPlot) | High | High | Good enough for ≤16k samples / burst-loop |
| Large IQ | Native | Native | Native | Transfer derived arrays, not raw UI-thread IQ |
| MVVM | ✓ | ✓ | ✓ | Reactive store / signals |
| Cross-platform | ✗ | ✗ | ✓ | ✓ (+ phone/tablet view of lab box) |
| Reuse Phase12/13 Python | Via IPC | Via IPC | Via IPC | **In-process** |
| IP:Port lab access | Needs RDP | Needs RDP | Local window | **Native** |
| A-124 C# plan | Aligns | Aligns | Aligns | Diverges on language; **aligns on formats** |

**Rationale:** Architecture validation and daily lab use need Linux + remote browser. Existing FACT analysis is Python. Web V0 proves Cross-View Linking without blocking Avalonia later.

## Information architecture

```text
┌─ Top bar: Source | ChannelProfile | Rate | Length | Arm/Capture | Load IQCAP | Freeze ─┐
├─ Left: Burst Explorer / Event Timeline / Segment list                                  │
├─ Center tabs: Spectrum | Waterfall | I/Q | Demod | Protocol | Raw                      │
├─ Right: Markers | Trigger | Decode detail | Claim badges (FACT/… )                     │
└─ Bottom: SelectionRange readout | status (empty/AA/CRC classes) | connection           ┘
```

### Modes (UI, not separate apps)
- **Spectrum** — SA tools; relative axes by default  
- **Waterfall** — burst spectrogram + overlays  
- **I/Q** — multi-pane linked to same buffer  
- **VSA / Demod** — GFSK first  
- **Protocol** — BLE table + detail  
- **Forensic** — ARM→WAIT→FREEZE→Save bundle  

## Cross-View Linking (UX rule)

1. User selects Burst #k or drags a time region.  
2. Host sets `measurement.selection = {i0,i1,t0_s,t1_s}`.  
3. All open views re-query **derived** data for that range only.  
4. Protocol pane shows DecodeResult attached to that Burst/Event id.  

No view owns a private copy of IQ; views hold references + selection.

## Claim-aware chrome

UI must surface classification badges next to risky readouts:

| Readout | Allowed label |
|---------|---------------|
| Baseband peak Hz | “BB-relative” |
| Programmed LO MHz | “LO programmed (absolute RF Hz UNKNOWN)” |
| Amplitude | “dBFS / RMS relative — not dBm” |
| BLE CRC | FACT only if decode path says so; else status string |
| Continuous | Button means **burst-loop**, never “80 MS/s stream” |

## V0 prototype (architecture validation)

`host/analyzer-web/` — load IQCAP, spectrum + IQ + constellation, burst list stub, selection linking.  
**Not** a full VSA; proves shared buffer + linking + offline path.

## Avalonia later

When desktop chrome is needed: Avalonia app talks to the same Analyzer Host API (or embeds IronPython/CLI). Do **not** fork IQCAP.
