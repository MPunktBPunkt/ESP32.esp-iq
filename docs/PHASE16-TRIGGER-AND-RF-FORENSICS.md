# Phase 16 — RF Trigger, Pretrigger/Posttrigger & Burst Forensics

Status: **PASS**  
Date: 2026-11-30  
Prior: Phase 15 `0de1dec` · A-2026-126 · A-2026-127 (RX trust SoT)  
Code: `host/analyzer/trigger/` · UI: `host/analyzer-web/`  
Evidence: `docs/evidence/phase16/`  
UI: http://192.168.178.187:8746/

## 1. Ausgangszustand

Phase 15 liefert das gemeinsame Capture-Modell (IQCAP + Live CAP16), UI-unabhängigen Analyzer Core, Quality/Trust (A-127 ±5 MHz BB; RMS≥170 → `spectrum_trust=false`), Freeze, Waterfall, Cross-View Selection und Offline 13/13 + Live CAP16 Roundtrip.

Phase 16 **ersetzt** das nicht. Es ergänzt eine Trigger-/Event-/Forensik-Schicht darüber.

## 2. Trigger Architecture

```text
RF → CAP16/IQCAP Capture
        ↓
   TriggerEngine (UI-unabhängig)
        ↓
   TriggerCondition → TriggerHit[]
        ↓
   PrePostConfig → Event[]
        ↓
   Burst Explorer / Timeline / Views / IQCAP export
```

Implementierung: `host/analyzer/trigger/`

| Modul | Rolle |
|-------|--------|
| `conditions.py` | POWER / BAND / PEAK / IQ |
| `engine.py` | State machine + Event-Assembly |
| `forensics.py` | Event → IQCAP Extract |

Trigger arbeitet auf **relativer Baseband-Frequenz** und relativen RMS/Magnitude-Schwellen. Keine absoluten dBm / RF-Hz (A-127 C-RX-010 bleibt UNKNOWN).

## 3. State Machine

```text
DISARMED → ARMED → WAITING → TRIGGERED → CAPTURING → POSTTRIGGER → COMPLETE
                                    ↘ ERROR | TIMEOUT | ABORTED
```

UI: ARM / DISARM / ABORT. Zustände sind Engine-Zustände, keine impliziten UI-Flags.

## 4. Pretrigger / Posttrigger

Konfigurierbare Fraktionen um `trigger_sample` (Default 25 % / 75 %) innerhalb eines CAP16/IQCAP-Fensters.

| Aussage | Klasse |
|---------|--------|
| Pre/Post als Sample-Indizes im Capture-Fenster | **FACT** |
| Reproduzierbare `trigger_sample` / boundaries in Offline-Tests | **FACT** |
| On-chip Pretrigger-Ring → Host | **UNKNOWN / NOT_PROVEN** (C-AN-005) |
| Kontinuierlicher 80 MS/s Hoststream für Trigger | **REJECTED** (A-121/A-127, C-AN-002) |

Strategie-Label in Metadaten: `software_mark_within_cap16_window`.

## 5. Event Model

`Event` (Phase-15 erweitert) trägt mindestens:

`id`, `capture_id`, `start_sample`, `trigger_sample`, `end_sample`,  
`pretrigger_samples`, `posttrigger_samples`, `timestamp`, `peak`, `rms`,  
`center_frequency_bb_hz`, `bandwidth_hz`, `trigger_type`, `trigger_parameters`,  
`event_type`, `quality`, `trust`, plus Decoder-Felder (vorbereitet, ungenutzt).

Klassifikation **ohne Protokollwissen**:

`RF_BURST` | `NOISE` | `SATURATED` | `UNKNOWN`

Ein Capture kann **mehrere** Events enthalten.

## 6. Burst Explorer

UI-Liste: Capture → Events mit Start/Trigger/Ende, Dauer, Peak, RMS, BB, Quality, Trust, Trigger-Typ. API: `/api/bursts`.

## 7. Event Timeline

Horizontale Timeline mit Trigger-Markern. API: `/api/timeline`. Klick → Event-Select → Spectrum / I/Q / Constellation.

## 8. Cross-View Linking

Globales Objekt: `capture_id` + Sample-Range (+ `trigger_sample`). Keine Pixel-Koordinaten als SoT. `/api/event/select` setzt `SelectionRange`.

## 9. Trust / Quality Interaction

**FACT:** Trigger-Erfolg ≠ Measurement-Trust.

Beispiel Live: Power/Peak-Trigger PASS bei saturiertem Capture → Event gespeichert, `spectrum_trust=false`, `event_type=SATURATED`.

A-127 SoT unverändert referenziert (`host/analyzer/a127_sot.py`).

## 10. Controlled RF tests

Pfad: `.89` NCO-IQ-TX (ch=1, 2 MHz BB-Tone) → `.88` SerialLab CAP16 → `TriggerEngine`.

Gemessene Geometrie (FACT, dieses Lab):

- SerialLabRx muss **pro Session reused** werden (neuer Open verfehlt HOLD).
- Tone sichtbar bei RX LO **2404 MHz**, `rate_code=6` (16 MS/s).
- Einzelne HOLD/CAP-Versuche intermittent → Retries bis Spektral-Peak ≈ 2 MHz.

Skript: `host/analyzer/tests/live_trigger_rf.py`  
Evidence: `docs/evidence/phase16/live/CONTROLLED-RF-TRIGGER.json`

| Gate | Result |
|------|--------|
| TX OFF → Band quiet | PASS |
| TX ON tone seen | PASS |
| Power oder Peak fire | PASS |
| Band ok [1,3] MHz | PASS |
| Band wrong [10,15] MHz | PASS |
| Saturated preserved, untrusted | PASS |

## 11. Live ".88" tests

Health: `phase=16`, `mode=trigger_forensics`. ARM-Loop: burst CAP16 bis Hit → Freeze-fähig → Event-IQCAP-Export.

## 12. Evidence

| Artefakt | Inhalt |
|----------|--------|
| `offline/TRIG-TESTS.json` | TRIG-01…12 + State/Trust 18/18 PASS |
| `offline/event_export.iqcap` | Event→IQCAP Roundtrip |
| `live/CONTROLLED-RF-TRIGGER.json` | Controlled matrix + timings |
| `live/controlled_event.iqcap` | Forensic Event-Export |

Hashes siehe `docs/evidence/phase16/README.md`.

## 13. Limitations

- Kein kontinuierlicher Pretrigger-Ring vom Chip zum Host (**UNKNOWN**).
- Absolute RF/dBm weiterhin **UNKNOWN**.
- CAP16-HOLD Alignment ist lab- und Timing-sensitiv; Retries sind Teil der Teststrategie, kein „real-time“-Claim.
- Keine BLE/Wi-Fi/Zigbee-Protokollklassifikation in dieser Phase.
- Performance gemessen, nicht optimiert (siehe Live-JSON: `capture_latency_s`, `process_s`, `export_s`).

## 14. Vorbereitung Phase 17

Nach Phase 16 ist der Stack bereit für Digital VSA auf **gespeicherten Events**:

```text
Event → GFSK / Freq trajectory / Symbol timing → BLE AA → PDU → CRC → Payload
```

Decoder dürfen nur **nachgelagert** an Events andocken — nicht in den Trigger.

## Definition of Done

| Item | Status |
|------|--------|
| TriggerEngine UI-unabhängig | PASS |
| Power / Band / Peak (+ IQ) | PASS |
| State machine ARM/DISARM/ABORT | PASS |
| Pre/Post + trigger_sample | PASS |
| Multi-Event / Burst Explorer / Timeline | PASS |
| Cross-view linking | PASS |
| Trigger evidence + Trust-Trennung | PASS |
| Saturated forensic preserve | PASS |
| Event→IQCAP | PASS |
| Offline TRIG 18/18 | PASS |
| Controlled RF .89→.88 | PASS |
| Docs + Audit claims + Commit/Push | PASS |
