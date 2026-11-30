# Technischer Gesamtbericht

ESP32 IQ / RF Analyzer / VSA / RF Forensics

Stand: 30.11.2026  
Abgedeckte Entwicklung: Phase 0–17B  
Aktueller Entwicklungsstand: Phase 17B PASS  
Primäre Plattform: ESP32-S3  
RX: ESP32-S3 ".88"  
TX: ESP32-S3 ".89"  
Zweiter Empfänger: RTL2832U / RTL-SDR, aktuell BLOCKED  

Zentrale Repositories:

- `MPunktBPunkt/ESP32.esp-iq`
- `MPunktBPunkt/ESP32.esp-hub`
- `MPunktBPunkt/technology-audit`

Aktuelle Referenzen:

- `ESP32.esp-iq`: `c16e6cc` (Basis dieses Berichts; Folge-Commit enthält diese Datei)
- `technology-audit`: A-2026-133 RF/IQ Characterization + Index-Sync
- Phase-17B-Audit: **A-2026-133**
- A-2026-127: RX Capability / Effective Analysis Bandwidth
- A-2026-128: TX Capability
- A-2026-129: Zigbee IQ Feasibility
- A-2026-132: Zigbee Sensor Forensics
- Phase-17B-Bericht: `docs/PHASE17B-RF-IQ-CHARACTERIZATION.md`

> **ID-Hinweis:** A-2026-133 ist der Phase-17B-Characterization-Audit (`esp32-rf-iq-characterization-2026-11`). Der in A-2026-132 ursprünglich geplante Follow-on „Real Zigbee Sensor Capture Proof“ ist auf **A-2026-134** umnummeriert.

---

## 1. Executive Summary

Das Projekt begann mit der Frage, ob sich der interne RF-/Modempfad des ESP32-S3 für reproduzierbare Roh-IQ-Captures erschließen lässt.

Diese Frage ist inzwischen beantwortet.

Der aktuelle Stand bildet eine kontrollierte Kette:

```text
Known IQ Waveform
       │
       ▼
ESP32-S3 .89 TX
       │
       ▼
      RF
       │
       ▼
ESP32-S3 .88 RX / CAP16
       │
       ▼
   IQ Capture
       │
       ▼
Host Analyzer
       │
 ┌─────┼───────────────┐
 ▼     ▼               ▼
FFT   Raw IQ       Digital Analysis
 │                      │
 ▼                      ▼
Spectrum          Symbol / VSA
```

Darauf aufbauend sind heute drei wesentliche Fähigkeiten nachgewiesen:

1. Roh-IQ-Capture mit dem ESP32-S3.
2. Kontrollierter IQ-basierter RF-TX mit einem zweiten ESP32-S3.
3. Known-Waveform-Charakterisierung des TX→RF→RX-Pfades mit CW, Dual-Tone und 16-QAM.

Zusätzlich wurde bereits ein kontrollierter BLE-1M-End-to-End-Pfad bis zu PDU, CRC und Payload nachgewiesen.

Damit ist das Projekt nicht mehr nur ein BLE- oder IQ-Proof-of-Concept. Die aktuelle Architektur ist besser beschrieben als:

> experimenteller, burstbasierter 2,4-GHz-RF-/IQ-Analyzer mit kontrollierter TX/RX-Kette, Host-DSP, BLE-PHY-Nachweis und wachsender Known-Waveform-/VSA-Fähigkeit.

Wichtig ist gleichzeitig, was nicht behauptet wird:

- kein kontinuierlicher verlustfreier 80-MS/s-IQ-Streamer,
- keine kalibrierte dBm-Messung,
- keine absolute RF-Frequenzkalibrierung,
- keine normgerechte 16-QAM-/EVM-Messung,
- keine allgemeine Ambient-BLE-Dekodierung,
- keine vollständige Wi-Fi- oder Zigbee-Dekodierung.

---

## 2. Entwicklungsweg

### Phase 0–5 – Raw-IQ-Capture

Die frühe Entwicklung konzentrierte sich auf die Frage, ob der ESP32-S3 intern zugängliche Rohdaten aus dem RF-/Modempfad bereitstellt.

Nachgewiesen wurden:

- Capture Buffer,
- reproduzierbare IQ-Daten,
- definierte Sample-Anzahlen,
- Host-Transfer,
- CRC-/Hash-basierte Evidenz,
- On-Chip-Spectrum-Funktion.

Der Capture-Pfad wurde als burstbasiert charakterisiert.

Die Hypothese eines kontinuierlichen verlustfreien 80-MS/s-Hoststreams wurde ausdrücklich **REJECTED**.

---

## 3. CAP16 und RX-Grundlage

Der RX-Pfad basiert auf dem ESP32-S3-Capture-Mechanismus.

Wesentliche Befunde:

- Capture Buffer: `0x3fcd0000`
- maximales Capture: bis zu `16380` Words/Samples
- Format: `int8 (I,-Q)`
- Host-Übertragung reproduzierbar
- CAP16 als zentraler Capture-Pfad

Verifizierte RX-Raten:

| Rate Code | Rate |
|-----------|------|
| 0 | 80 MS/s |
| 1 | 40 MS/s |
| 6 | 16 MS/s |

Die digitale Nyquist-Spanne beträgt damit nominal:

| Sample Rate | nominale digitale Spanne |
|-------------|--------------------------|
| 16 MS/s | ±8 MHz |
| 40 MS/s | ±20 MHz |
| 80 MS/s | ±40 MHz |

Diese Werte beschreiben die digitale Capture-Spanne, nicht automatisch eine vertrauenswürdige analoge Messbandbreite.

---

## 4. RX Capability und Measurement Trust

Das RX-Capability-Audit A-2026-127 hat die nutzbare Analysebandbreite und die Trust-Grenzen untersucht.

Wesentliche Ergebnisse:

- nominale Sample-Raten: 80 / 40 / 16 MS/s,
- digitale Nyquist-Grenzen entsprechend ±40 / ±20 / ±8 MHz,
- relative Spektralbefunde über einen größeren Bereich sind beobachtbar,
- der bewusst gesetzte Trusted Analysis Span liegt bei **±5 MHz** Baseband.

Nicht freigegeben wurden insbesondere:

- vollständige ±40-MHz-Trust-Aussage,
- eine allgemeine ±18-MHz-Trust-Aussage,
- absolute RF-Frequenz,
- absolute Leistung in dBm.

Damit gilt weiterhin:

> Signal sichtbar ≠ Messung quantitativ vertrauenswürdig.

Phase 17B hat diesen Trust-Bereich nicht erweitert.

---

## 5. ESP32-S3 TX ".89"

Der TX-Pfad wurde unabhängig vom normalen High-Level-Anwendungsmodell als experimenteller IQ-/RF-Sender aufgebaut.

Verwendete Komponenten umfassen:

- ESP-IDF,
- PHY-/ROM-Funktionen,
- direkte MMIO-Steuerung,
- NCO,
- TX-Buffer,
- PLAY/HOLD/STOP-Steuerung.

Der IQ-TX-Pfad verwendet:

```text
IQ10 word
bits 0..9    = I10
bits 10..19  = Q10
```

Der verwendete TX-Pfad liegt in:

`lab/nco_iq_tx_idf`

Für die Characterization wurden insbesondere 40 MS/s verwendet; der Pfad unterstützt die untersuchten Rate-Auswahlen 40/80 MS/s.

Die Sample-Längen liegen im dokumentierten Bereich:

`256 ... 16128`

mit Vielfachen von 256.

Ein zentraler Befund der TX-Forensik war:

> NCO-clear ist kausal für den beobachteten IQ-basierten RF-Frequenzeffekt.

Der TX-Pfad ist damit nicht lediglich ein digitaler IQ-Datengenerator. Die erzeugten IQ-Daten können kontrolliert in den RF-Pfad eingebracht werden.

---

## 6. TX→RF→RX-Loopback

Mit ".89" als TX und ".88" als RX wurde ein kontrollierter Funkpfad aufgebaut:

```text
ESP32 .89
   │
   ▼
 RF
   │
   ▼
ESP32 .88
```

Dieser Pfad wurde zunächst mit kontrollierten RF-/Tone-Signalen untersucht und später für Known-Waveform-Charakterisierung verwendet.

Damit ist ein reproduzierbarer experimenteller TX→RF→RX-Pfad vorhanden.

Er ist jedoch keine kalibrierte Labor-Messstrecke.

Insbesondere dürfen daraus keine absoluten Aussagen zu:

- dBm,
- Feldstärke,
- Antennengewinn,
- freier Raumdämpfung

abgeleitet werden.

---

## 7. BLE-1M-PHY

Die BLE-1M-Entwicklung bestand aus mehreren klar getrennten Stufen.

### 7.1 Offline-PHY

Die GFSK-/BLE-1M-Kette wurde zunächst offline gegen bekannte Vektoren geprüft.

Dabei wurden unter anderem Variationen von:

- SNR,
- CFO,
- Amplitude,
- I/Q-Reihenfolge,
- Sample Rate

untersucht.

Damit konnte die digitale PHY-Verarbeitung unabhängig vom realen RF-Pfad validiert werden.

---

## 8. Reale BLE-RF-Captures

Im realen RF-Capture wurde die BLE Advertising Access Address

`0x8E89BED6`

nachgewiesen.

Das war zunächst ein RF-/Synchronisationsnachweis.

Zu diesem Zeitpunkt war jedoch noch nicht bewiesen:

- vollständige PDU-Dekodierung,
- CRC,
- Payload.

Diese Trennung ist wichtig, weil ein gefundener Access Address allein noch keine vollständige BLE-Dekodierung darstellt.

---

## 9. Phase 12 – kontrolliertes BLE-1M-End-to-End

Phase 12 schloss den kontrollierten BLE-Pfad:

```text
IQ
 ↓
GFSK
 ↓
ESP32 TX
 ↓
RF
 ↓
ESP32 RX / CAP16
 ↓
Access Address
 ↓
PDU
 ↓
CRC
 ↓
Payload
```

Nachgewiesen wurden:

- kontrollierte BLE-1M-Referenzvektoren,
- realer TX-Pfad,
- RF-Loopback,
- CAP16-Capture,
- Access Address,
- PDU,
- CRC,
- Payload,
- mehrere unabhängige CRC-/Payload-Matches.

Damit ist der kontrollierte BLE-1M-PHY-End-to-End-Pfad ein **FACT**.

---

## 10. Phase 13 – Robustheit und Ambient-Grenze

Phase 13 trennte bewusst zwei Problemklassen:

- **Track A** — Kontrollierte Signale.
- **Track B** — Unbekannte Ambient-RF-Signale.

Diese Trennung ist für die Bewertung des Projekts entscheidend.

### 10.1 50 Single-Shot-Captures

| Ergebnis | Anteil |
|----------|--------|
| Empty | 74 % |
| AA-Miss | 8 % |
| AA/CRC-Fail | 4 % |
| CRC | 14 % |

Dabei wurde insbesondere vermieden, einen Empty Capture automatisch als TX-Fehler zu interpretieren.

---

## 11. Kontrollierte BLE-Robustheit

Die kontrollierte Robustheitsmatrix umfasste unter anderem:

- nominal,
- Amplitudenvariation,
- CFO,
- Delay,
- IQ-Variationen,
- Timing,
- Noise,
- Konjugation.

Mehrere dieser kontrollierten Fälle konnten weiterhin bis CRC ausgewertet werden.

Der Befund ist:

> Der kontrollierte BLE-1M-Pfad ist funktional reproduzierbar, aber nicht mit „beliebiges BLE-RF kann zuverlässig dekodiert werden“ gleichzusetzen.

---

## 12. Blind Whitening / CRCInit

Ein besonders sauberer kontrollierter Test war die Blind-Suche von:

- Whitening Channel,
- CRCInit.

Für das kontrollierte Testsignal wurden eindeutig gefunden:

`Channel = 37`  
`CRCInit = 0x555555`

Dies ist als kontrollierter Befund abgesichert.

---

## 13. Ambient BLE

Die Ambient-Untersuchungen zeigen eine klare Grenze.

In der Phase-13-Kampagne mit 480 Snapshots wurden:

`AA = 0`  
`CRC = 0`

beobachtet.

Frühere Ambient-Daten aus Phase 6 enthielten dagegen bereits Access-Address-Treffer.

Diese beiden Befunde dürfen nicht vermischt werden:

- Phase 6: einzelne Ambient-AA-Treffer,
- Phase 13: große Snapshot-Kampagne ohne AA-/CRC-Erfolg.

Damit bleibt:

> Allgemeine Ambient-BLE-Dekodierung bis CRC/Payload ist weiterhin OPEN.

---

## 14. Host- und Analyzer-Architektur

Mit zunehmender Reife wurde der ESP32 bewusst auf seine Stärken reduziert:

```text
ESP32
 ├── RF
 ├── Capture
 ├── Timing
 ├── Burst TX
 └── Transport

Host
 ├── FFT
 ├── Spectrum
 ├── Waterfall
 ├── IQ
 ├── DSP
 ├── Demodulation
 ├── Decoder
 ├── Statistik
 ├── Storage
 └── UI
```

Diese Trennung ist inzwischen ein zentraler Architekturgrundsatz.

Sie verhindert, dass die begrenzten Ressourcen des ESP32 unnötig mit komplexem DSP oder UI belastet werden.

---

## 15. IQCAP / Remote Capture

Der Capture-Pfad wurde zusätzlich über einen Host-/Remote-Transport nutzbar gemacht.

```text
ESP32
  ↓
CAP16
  ↓
IQ Transport
  ↓
Host
  ↓
IQCAP
  ↓
Analyzer
```

Dabei wurden reproduzierbare Capture-IDs, CRC-Prüfungen, Reconnect-Verhalten und wiederholbare Captures untersucht.

Damit entstand die Grundlage für:

- Live-Analyse,
- Offline-Replay,
- Evidenzspeicherung,
- reproduzierbare DSP-Tests.

---

## 16. Analyzer- und UI-Entwicklung

Auf dem Host wurde schrittweise ein gemeinsames Analysemodell aufgebaut.

Aktuelle bzw. bereits vorbereitete Analyseebenen umfassen:

- Spectrum,
- Waterfall,
- Raw IQ,
- Trigger,
- Event Timeline,
- Burst Explorer,
- Known Waveforms,
- Symbol Analysis,
- Equalized Constellation.

Wichtig ist die gemeinsame Capture-/Event-Semantik.

Ein Ereignis soll zukünftig aus verschiedenen Sichten untersucht werden können:

```text
Event
 ├── Spectrum
 ├── Waterfall
 ├── Raw IQ
 ├── Symbol Analysis
 └── Decoder
```

Damit entsteht kein Satz voneinander isolierter Visualisierungen, sondern ein zusammenhängendes Messinstrument.

---

## 17. Phase 16 – Trigger und RF Forensics

Vor Phase 17B wurde der Analyzer um einen softwarebasierten Triggerpfad erweitert.

```text
DISARMED
   ↓
ARMED
   ↓
TRIGGERED
   ↓
CAPTURING
   ↓
POSTTRIGGER
   ↓
COMPLETE
   ↓
ANALYZE
```

Triggerarten umfassen unter anderem:

- Power,
- Band,
- Peak,
- IQ.

Dabei gilt weiterhin:

> Trigger-Erfolg ist nicht gleich Measurement Trust.

Ein Signal kann erfolgreich eingefangen worden sein und trotzdem aufgrund von Clipping oder anderer Qualitätsprobleme als nicht vertrauenswürdig markiert werden.

Pre-/Posttrigger sind softwareseitige Markierungen innerhalb der verfügbaren CAP16-Bursts und stellen keinen kontinuierlichen Pretrigger-Ringbuffer mit 80 MS/s dar.

---

## 18. Phase 17A – Measurement und Spectrum

Phase 17A etablierte die Characterization-Grundlagen.

Wichtige Trennungen wurden eingeführt:

```text
Capture Bandwidth
       ≠
Trust Bandwidth
       ≠
Occupied Bandwidth
```

Ebenso wurde zwischen Baseband Frequency und absolute RF Frequency unterschieden.

Die Fritzbox wurde als reales RF-Testsignal, insbesondere WLAN Channel 6, verwendet.

Dabei wurde bewusst keine WLAN-Dekodierung behauptet.

---

## 19. Phase 17B – Known-Waveform Characterization

Phase 17B stellt den aktuellsten abgeschlossenen Entwicklungsschritt dar.

Status: **PASS**

Repository: `ESP32.esp-iq` commit `c16e6cc`

Audit: **A-2026-133**

Der entscheidende Architekturwechsel besteht darin, dass der Analyzer nicht mehr nur unbekannte oder reale RF-Signale untersucht.

Stattdessen werden bekannte Testwellenformen erzeugt:

```text
Known Waveform
      ↓
ESP32 .89 TX
      ↓
RF
      ↓
ESP32 .88 RX
      ↓
Analyzer
```

Die ersten drei Wellenformklassen sind:

- CW,
- Dual-Tone,
- 16-QAM.

---

## 20. Phase-17B-Testabdeckung

Offline: **40/40 PASS**  
Live: CW / Dual-Tone / 16-QAM Gates **PASS**

Das bedeutet:

> Die Software- und Live-Testpfade für die drei Known-Waveform-Klassen funktionieren.

Es bedeutet nicht, dass jede Frequenz, jede Amplitude und jede Messgröße bereits vollständig charakterisiert oder kalibriert ist.

---

## 21. CW-Charakterisierung

CW war der wichtigste quantitative Characterization-Test.

Die Anregung entspricht:

`x[n] = A · exp(j 2π fBB n / Fs)`

Für die Live-Untersuchung wurde bei `Fs = 16 MS/s` ein Sweep von ungefähr `-7 MHz ... +7 MHz` verwendet.

Die ±10/±15/±20-MHz-Punkte wurden bei dieser Rate nicht erzwungen, weil die digitale Nyquist-Grenze bei ±8 MHz liegt.

---

## 22. CW-Frequenzlinearität

Der beobachtete Fit ist als **ESTIMATED** zu betrachten.

| Größe | Wert |
|-------|------|
| slope | ≈ 1.007 |
| intercept | ≈ +57 kHz |
| max \|err\| | ≈ 199 kHz |
| R² | ≈ 0.9998 |

Der genaue Fit ist ein Messbefund, kein Kalibrierparameter.

Es wurde ausdrücklich keine stille Korrektur vorgenommen.

> Der untersuchte TX→RF→RX-Pfad zeigt im getesteten CW-Bereich ein annähernd lineares Frequenzverhalten, dessen Abweichung jedoch nicht als absolute Frequenzkalibrierung interpretiert werden darf.

Mögliche Fehlerquellen sind unter anderem: TX-NCO, TX-Takt, RX-Takt, Tuning-/LO-Verhalten, Capture-Mapping, FFT-/Peak-Estimator. Die Ursache ist nicht abschließend isoliert.

---

## 23. Near-DC

Der Bereich nahe 0 Hz wurde nicht blind in den normalen Linearitätsfit einbezogen.

Das ist erforderlich, weil DC-/LO-nahe Effekte die Peak-Messung und das Spektrum beeinflussen können.

Damit wird verhindert, dass ein systematisches DC-Artefakt fälschlich als normale Frequenzlinearität interpretiert wird.

---

## 24. Dual-Tone

Für Dual-Tone wurde verwendet:

```text
x[n] =
 A1·exp(j2πf1n/Fs)
+
 A2·exp(j2πf2n/Fs)
```

Zielgrößen sind: Frequenztrennung, relative Amplituden, Spurs, Nichtlinearität, mögliche Intermodulationsprodukte.

Der Live-Pfad funktioniert grundsätzlich. Ein dokumentierter reproduzierbarer Fall ist beispielsweise `f1 = -5 MHz`, `f2 = +2 MHz`. Andere Tonpaare waren teilweise intermittierend.

> Dual-Tone-Grundfunktion: PASS. Vollständig stabile breitbandige Mehrtoncharakterisierung: noch offen.

Insbesondere werden keine Intermodulationsprodukte behauptet, wenn sie nicht eindeutig oberhalb des Noise Floors nachweisbar sind.

---

## 25. IQ-Sense und Image

Der IQ-Pfad wurde auch hinsichtlich des Vorzeichens untersucht.

Ein kontrollierter Offline-Test mit invertiertem Q-Sinn zeigte die erwartete Änderung der beobachteten Peak-Richtung.

Damit ist der grundlegende IQ-Sense als **FACT** abgesichert.

Eine robuste quantitative Live-Image-Rejection-Messung ist dagegen nicht ausreichend abgesichert.

| Aussage | Klasse |
|---------|--------|
| IQ-Sense offline | FACT |
| quantitative Live Image RR | LIMITED / UNKNOWN |

Es wird keine künstlich präzise Image-Rejection-dB-Zahl behauptet.

---

## 26. 16-QAM Known Waveform

Phase 17B erweitert den Analyzer erstmals deutlich in Richtung Digital-VSA.

Die bekannte Wellenform enthält: definierte 16-QAM-Symbole, RRC Pulse Shaping, 8 Samples/Symbol, Roll-off β = 0,25, bekannte Sequenz.

Die drei Analyseebenen werden explizit getrennt:

```text
Raw IQ Scatter
      ↓
Symbol Scatter
      ↓
Equalized 16-QAM Constellation
```

> Raw IQ ≠ Symbol Scatter ≠ Equalized Constellation

---

## 27. 16-QAM-Messgrößen

EVM und weitere 16-QAM-Metriken sind Bestandteil der Characterization-Pipeline.

Sie sind aktuell als **ESTIMATED** einzustufen.

Damit existiert eine belastbare Grundlage für einen Digital-VSA-Kern.

Nicht behauptet wird: normgerechte Kommunikationsmessung, kalibrierte EVM, normgerechte WLAN-EVM, professionelle Vektorsignalanalyse nach einem bestimmten Standard.

---

## 28. RTL-SDR

Der RTL2832U-basierte Stick wurde als unabhängiger zweiter Empfänger vorgesehen.

```text
                  RF Event
                 /        \
                /          \
        ESP32 .88          RTL-SDR
             |                 |
             +-------+---------+
                     |
               Cross Analysis
```

| Check | Status |
|-------|--------|
| USB-Gerät sichtbar | FACT |
| LXC-Passthrough CT100 | FIXED |
| Userspace Open | OK |
| PPM (`rtl_test -p`) | **27** |
| PLL-Boden (dieser Stick) | Tune fail &lt; ~2418 MHz |
| Qualitativer CW-Compare | PASS (+12 MHz BB @ RTL 2424 MHz) |
| Antenne | LIMITED |
| Kalibrierreferenz | NEIN |

Der RTL-SDR ist **keine** kalibrierte Messreferenz und kein Abs-RF-/dBm-Beweis. Er dient nur zur qualitativen Präsenz-/Formkontrolle nach PPM-Abgleich.

Evidence: `docs/evidence/phase17b/rtl/EVAL-PPM-GRENZ.md`

### 28a. TX-Grenzfrequenzen (Follow-on)

Bei rate_code=0 (80 MS/s RX) und TX-DAC 40 MS/s:

- detectable relative BB etwa **−15…+15 MHz**,
- Kollaps ab **±20 MHz** (TX-DAC-Nyquist),
- A-127 Trust-Span weiterhin **±5 MHz**.

### 28b. CW-Amplituden-Frequenzgang (Follow-on)

Erster relativer CW-Amplitudenlauf über TX-Trägerlabels:

- BB CW fest **+2 MHz**, Pegel fest,
- Wi-Fi-Grid **2412–2472 MHz** (f_ref=2412 → 0 dB),
- Mittel **≈12 s/Punkt**,
- 250-MHz-Out-of-Band **ohne** Abs-RF-Beweis,
- Report: `docs/PHASE17B-CW-RF-AMPLITUDE-RESPONSE.md`.

---

## 29. Fritzbox / reales WLAN-RF

Die Fritzbox liefert ein reales 2,4-GHz-RF-Signal. WLAN Channel 6 wurde mit dem ESP32-RX untersucht.

Aktueller Status:

- RF-Aktivität beobachtbar,
- Spektrum/IQ analysierbar,
- RTL-SDR für CW-Compare nutzbar (qualitativ; PLL-Geometrie beachten),
- WLAN-Erkennung/Dekodierung nicht abgeschlossen.

Nicht zulässig: „WLAN wird bereits dekodiert.“  
Zulässig: „Ein reales breitbandiges 2,4-GHz-RF-Signal kann mit dem ESP32-Capture untersucht werden.“

---

## 30. Zigbee / IEEE 802.15.4

Zigbee ist kein vollständig unbearbeitetes zukünftiges Thema.

Bereits vorhandene Audits:

- A-2026-129 – Zigbee IQ Feasibility
- A-2026-132 – Zigbee Sensor Forensics

Die Architektur muss weiterhin drei Ebenen trennen:

```text
RF Detection
     ↓
PHY Demodulation
     ↓
802.15.4 / Zigbee Decode
```

Follow-on Capture Proof: **A-2026-134** (nicht A-2026-133).

---

## 31. Aktueller FACT-Status

### RX / IQ

| Fähigkeit | Status |
|-----------|--------|
| ESP32-S3 Raw IQ Capture | FACT |
| CAP16 Burst Capture | FACT |
| Host IQ Transfer | FACT |
| CRC/Hash Evidence | FACT |
| Spectrum aus IQ | FACT |
| Waterfall | FACT |
| Raw IQ Darstellung | FACT |

### TX

| Fähigkeit | Status |
|-----------|--------|
| ESP32-S3 RF TX | FACT |
| IQ-basierte RF-Frequenzwirkung | FACT |
| NCO-clear kausal | FACT |
| TX→RF→RX Loopback | FACT |
| kontrollierte Burst-Steuerung | FACT |

### BLE

| Fähigkeit | Status |
|-----------|--------|
| BLE-1M Offline PHY | FACT |
| reale AA-Erkennung | FACT |
| kontrollierte E2E bis PDU | FACT |
| CRC | FACT |
| Payload | FACT |
| blindes Whitening/CRCInit kontrolliert | FACT |
| allgemeines Ambient-BLE | OPEN |

### Known Waveform / VSA

| Fähigkeit | Status |
|-----------|--------|
| CW | PASS |
| CW-Sweep | PASS im getesteten Bereich |
| Dual-Tone | PASS, teilweise intermittierend |
| 16-QAM | PASS / sichtbar |
| Raw/Symbol/Equalized Trennung | FACT |
| 16-QAM-Metriken | ESTIMATED |
| Characterization UI | PASS |
| Offline Test Suite | 40/40 PASS |

---

## 32. Was weiterhin ausdrücklich NICHT behauptet werden darf

### RF-Messtechnik

- kalibrierte dBm-Messung → UNKNOWN
- absolute RF-Frequenzkalibrierung → UNKNOWN
- absolute Feldstärke → UNKNOWN
- professionelle Labor-Messgenauigkeit → nicht nachgewiesen
- vollständige Trust-Erweiterung über ±5 MHz → nicht nachgewiesen

### Streaming

- kontinuierlicher verlustfreier 80-MS/s-IQ-Hoststream → REJECTED

### Protokolle

- allgemeine Ambient-BLE-Dekodierung → OPEN
- vollständige Wi-Fi-Dekodierung → OPEN
- vollständige Zigbee-Dekodierung → OPEN

### VSA

- normgerechter 16-QAM-VSA → nicht nachgewiesen
- kalibrierte EVM → nicht nachgewiesen
- normgerechter OFDM-/WLAN-VSA → nicht nachgewiesen

### RTL-SDR

- funktionsfähiger zweiter RF-Empfänger im aktuellen Setup → BLOCKED
- kalibrierte Referenz → NEIN

---

## 33. Audit-Landschaft

| Audit | Schwerpunkt |
|-------|-------------|
| A-2026-121 | ESP32 Raw IQ / Capture |
| A-2026-122 | BLE PHY / IQ |
| A-2026-123 | ESP32-S3 TX PHY |
| A-2026-127 | RX Capability / Effective Analysis Bandwidth |
| A-2026-128 | TX Capability |
| A-2026-129 | Zigbee IQ Feasibility |
| A-2026-132 | Zigbee Sensor Forensics |
| A-2026-133 | RF/IQ Characterization / Phase 17B |
| A-2026-134 | (geplant) Real Zigbee Sensor Capture Proof |

Der generierte Audit-Index muss mit dem Audit-Baum synchron gehalten werden. A-2026-133 ist im Index enthalten (ta-assist index).

---

## 34. Gesamtarchitektur heute

```text
                         2.4-GHz RF LAB
                              │
               ┌──────────────┴──────────────┐
               │                             │
          ESP32 .89 TX                  RF Environment
               │                             │
          IQ / NCO / TX                  Fritzbox etc.
               │                             │
               └──────────────┬──────────────┘
                              │
                              ▼
                         RF Channel
                              │
               ┌──────────────┴──────────────┐
               │                             │
          ESP32 .88 RX                    RTL-SDR
               │                         BLOCKED
            CAP16
               │
               ▼
          IQ Capture
               │
               ▼
        Analyzer Core
               │
     ┌─────────┼─────────┐
     │         │         │
 Spectrum   Raw IQ     Digital VSA
     │         │         │
 Waterfall   Events   Symbols/QAM
                         │
              ┌──────────┼──────────┐
              │          │          │
             BLE       Zigbee      Wi-Fi
             GFSK      802.15.4     OFDM
              │          │          │
              └──────────┴──────────┘
                         │
                    Forensics
```

Die Decoder sind dabei separate Fähigkeiten, nicht automatisch durch das Vorhandensein des IQ-Analyzers gegeben.

---

## 35. Strategische Bedeutung von Phase 17B

Phase 17B ist besonders wichtig, weil erstmals ein kontrollierter Messkreis entstanden ist:

```text
Known Digital Signal
       ↓
known IQ
       ↓
TX
       ↓
RF
       ↓
RX
       ↓
measured IQ
       ↓
DSP
       ↓
known expected result
```

Damit kann das System nicht nur unbekannte RF-Signale beobachten.

Es kann seinen eigenen Messpfad anhand bekannter Anregungen untersuchen.

Das ist der entscheidende Schritt von „IQ-Daten können wir capturen.“ zu „Wir können den tatsächlichen TX→RF→RX→IQ-Messpfad experimentell charakterisieren.“

---

## 36. Was daraus noch nicht folgt

Die Characterization-Ergebnisse dürfen nicht mit einer vollständigen Übertragungsfunktionsmessung verwechselt werden.

Gemessen wird derzeit primär:

`H_total(f) = H_TX(f) · H_RF(f) · H_RX(f) · H_measurement(f)`

Eine separate Identifikation von H_TX, H_RF, H_RX ist damit noch nicht automatisch möglich.

Insbesondere die CW-Linearität beschreibt den beobachteten Gesamtpfad.

Eine spätere Kalibrierung müsste die einzelnen Komponenten beziehungsweise einen bekannten Referenzpfad getrennt behandeln.

---

## 37. Aktuelle offene Kernfragen

### 37.1 RX

- Wie groß ist die praktisch nutzbare Analysebandbreite?
- Welche Artefaktzonen sind reproduzierbar?
- Wie verhält sich die Messqualität über den bisher untersuchten Bereich?
- Kann der ±5-MHz-Trust-Bereich später evidenzbasiert erweitert werden?

A-2026-127 liefert hierfür bereits die Ausgangsbasis.

### 37.2 TX

- Welche komplexen IQ-Wellenformen lassen sich tatsächlich RF-wirksam erzeugen?
- Welche Modulationsklassen funktionieren reproduzierbar?
- Wie weit reicht der programmierbare Waveform-Scope?

A-2026-128 ist hierfür die bestehende Capability-Basis.

### 37.3 Digital VSA

- GFSK systematisch als VSA-Mode?
- CFO, symbol timing, deviation, modulation quality?
- anschließend komplexere Modulationsverfahren?
- später OFDM?

GFSK ist aufgrund des bereits geschlossenen BLE-1M-Pfades der logischste nächste Kandidat.

### 37.4 Ambient RF

- Warum ist kontrollierte BLE-Dekodierung erfolgreich, Ambient-Dekodierung aber weiterhin schwierig?
- Welche Rolle spielen Capture-Timing, SNR, CFO, AGC und Interferenz?
- Welche Rolle spielt die begrenzte Capture-Dauer?

### 37.5 Zweitempfänger

Der RTL-SDR sollte repariert beziehungsweise zugänglich gemacht werden.

Er ist insbesondere interessant für: unabhängige RF-Präsenz, Frequenzvergleich, Spektralvergleich, Ambient-Forensics, Cross-Receiver-Analyse.

Er sollte aber erst nach funktionierendem Userspace-Zugriff als Messkanal betrachtet werden.

---

## 38. Sinnvolle nächste Entwicklung

Die sinnvollste Fortsetzung ist nicht, erneut das bereits abgeschlossene RX-Capability-Audit zu wiederholen.

Stattdessen sollte auf dem bestehenden SoT aufgebaut werden.

### Priorität 1 – Digital VSA mit GFSK

```text
Known GFSK
   ↓
TX .89
   ↓
RF
   ↓
RX .88
   ↓
IQ
   ↓
GFSK VSA
```

Messgrößen könnten sein: Carrier Frequency Offset, Symbol Timing, Frequency Deviation, SNR estimate, burst quality, modulation quality, demodulated bits, CRC, Ground-Truth-Vergleich.

### Priorität 2 – Characterization vertiefen

CW-/Dual-Tone-Infrastruktur für Wiederholungsmessungen, Amplitudensweeps, Frequenzsweeps, Image, Spurs, Residuen, Temperatur-/Zeitverhalten — weiterhin observed / estimated / trusted / calibrated trennen.

### Priorität 3 – RTL-SDR

Userspace-Zugriff reparieren und anschließend zunächst nur einen qualitativen Cross-Receiver-Test durchführen. Nicht sofort als kalibrierte Referenz behandeln.

### Priorität 4 – Zigbee

A-2026-129 und A-2026-132 auswerten; Follow-on **A-2026-134**:

```text
Detection → O-QPSK/DSSS PHY → 802.15.4 Frame → FCS → Zigbee
```

---

## 39. Gesamtbewertung

Der aktuelle Stand ist deutlich weiter fortgeschritten als ein einfacher ESP32-IQ-Hack.

Nachgewiesen sind inzwischen: Raw-IQ-Capture, reproduzierbarer Burst-Transport, eigener RF-TX, IQ-basierte TX-Frequenzsteuerung, TX→RF→RX-Loopback, Host-DSP, Spectrum, Waterfall, Trigger/Event-Infrastruktur, kontrollierte BLE-1M-PHY bis Payload/CRC, Known-Waveform-Generatoren, CW-Charakterisierung, Dual-Tone-Grundfunktion, 16-QAM-Symbol-/Constellation-Pipeline, Measurement-Trust-Modell, auditgestützte Evidenzführung.

Der wichtigste Fortschritt von Phase 17B ist dabei nicht die 16-QAM-Darstellung allein.

Es ist die Einführung eines bekannten Anregungssignals als messtechnischem Ground Truth.

Damit kann die Plattform erstmals systematisch fragen:

> Was macht meine reale TX→RF→RX→IQ-Messkette mit einem Signal, dessen Sollzustand ich exakt kenne?

Das ist die richtige Grundlage für den nächsten Schritt Richtung Digital VSA.

---

## 40. Endgültige Projektbeschreibung

Die präziseste Beschreibung des aktuellen Stands lautet:

> Das Projekt ist ein experimenteller, burstbasierter 2,4-GHz-RF-/IQ-Analyzer auf ESP32-S3-Basis mit kontrollierter IQ-TX/RX-Kette, Host-DSP, auditierter Measurement-Trust-Schicht, kontrolliertem BLE-1M-PHY-End-to-End-Nachweis und einer wachsenden Known-Waveform-/Digital-VSA-Infrastruktur für CW, Dual-Tone und 16-QAM.

Dabei sind die Grenzen ausdrücklich Bestandteil des Systems:

> CAP16 ist Burst-Capture und kein kontinuierlicher High-Speed-SDR-Stream. ±5 MHz bleiben der derzeitige RX-Trust-Bereich. Absolute RF-Frequenz und dBm sind nicht kalibriert. RTL-SDR-Cross-Receiver-Messungen sind aktuell durch den Userspace-Zugriff blockiert. Ambient-BLE, Wi-Fi und vollständiges Zigbee-Decoding sind weiterhin offene beziehungsweise teilweise untersuchte Problemfelder.

Der aktuelle Entwicklungsstand ist damit kein „fertiger SDR“.

Er ist etwas technisch Interessanteres:

> Ein kontrollierbares, reproduzierbares RF-Labor, in dem TX, RF-Pfad, IQ-Capture und Host-DSP zunehmend gemeinsam als Messkette charakterisiert werden können.
