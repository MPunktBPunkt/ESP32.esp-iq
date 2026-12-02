# Phase 2k-D — LO2405 relative sensitivity vs LO2437 (.89 CW)

```yaml
audit_id: A-2026-134
phase: 2k-D
title: Artifact stability + controlled .89↔.88 relative Off-DC sensitivity @ LO2437 vs LO2405
date: 2026-12-02
status: PASS — Fall B (stimulus visible both LOs; DESENSE NOT_SUPPORTED)
product_repo: ESP32.esp-iq
head_before: 3120fbb
commit: 7f35ea1
rx: /dev/ttyACM0 (.88)
tx: /dev/ttyACM1 (.89 NCO-IQ-TX)
```

## 1. Motivation

Phase 2k-A: LO2405 Near-DC-/Artifact-Floor ≫ LO2437 (RMS ≈10×; ~⅓ Energie bei −540 kHz).  
Phase 2k-C: SLZB CH11 @ LO2403/05/07 → **NOT_PROVEN**.  
Offene Frage: Ist `.88` bei LO2405 für ein schwaches Off-DC-Signal im Passband **tatsächlich unempfindlicher** als bei LO2437?

Methode: kontrollierter **relativer** `.89`-NCO-CW bei **Δf = +3 MHz** (nicht EXTERNAL_RF-Anker; keine absolute RF-Kalibrierung).

---

## 2. 2k-D0 — Offline Artefakt-Stabilität (−540 kHz)

Quelle: Phase-2k-C Run2 RAWs (LO2403/05/07 × IDLE/TX, HIGH_M540-Subset).

| LO | E_tx/E_idle (±250 kHz @ −540) | \|rel diff\| | peak_hz Δ | within-cap E_cv (IDLE) |
|---:|------------------------------:|-------------:|----------:|-----------------------:|
| 2403 | 0.972 | 0.028 | 0 | 0.006 |
| **2405** | **1.013** | **0.013** | ≈−3.9 kHz | 0.022 |
| 2407 | 0.985 | 0.015 | 0 | 0.034 |

**FACT:** Der −540‑kHz-Floor ist zwischen IDLE und TX weitgehend stabil.  
**INFERENCE:** Ein TX−Idle-Vergleich kann ein schwaches Signal unterhalb dieses Floors nicht zuverlässig sichtbar machen.  
**REJECTED:** Aus D0 allein auf AGC/Desense schließen.

Artefakte: `d/artifact_stability/`.

---

## 3. `.89`-Stimulusdefinition

| Item | Value |
|------|-------|
| Gerät | ESP32-S3 `.89` `/dev/ttyACM1` |
| Modus | NCO CW `tone_iq10`, **START** continuous (HOLD max 2000 ms FW-Limit) |
| Relativer Offset | **+3 MHz** BB (PRIMARY) |
| Amp | 500 (IQ10) |
| RX rate (primär) | 6 (16 MS/s) |
| Anker-Klasse | **INTERNAL_NCO_TX / relative only** |

**REJECTED:** „`.89` sendet nachweislich bei exakt X MHz RF.“  
**Zulässig:** „`.88` sieht den kontrollierten `.89`-Stimulus bei definierter relativer NCO/LO-Einstellung.“

### TX-Tuning-Fakt (wichtig)

**FACT:** `FREQ 2405` nach `CH 6` erzeugt **keinen** brauchbaren relativen Ton (RMS-Collapse ~99→2, kein +3‑MHz-Lobe).  
**FACT:** `CH 1` → `FREQ 2405` erzeugt reproduzierbar einen +3‑MHz-Ton bei RX LO2405.  
Primärentscheidung = **VALID**-Protokoll mit CH1-Prelude. Frühere Läufe ohne Prelude sind diagnostisch, nicht entscheidungsleitend.

---

## 4. LO2437 A/B (VALID)

| Run | IDLE RMS | TX RMS | SNR_rel ±250 kHz dB | TX peak MHz | visible |
|----:|---------:|-------:|-------------------:|------------:|:-------:|
| 1 | 9.1 | 38.1 | 26.6 | 2.996 | YES |
| 2 | 36.1 | 26.9 | 12.3 | 3.000 | YES |
| 3 | 12.7 | 26.8 | 21.1 | 3.000 | YES |
| 4 | 9.0 | 24.7 | 22.6 | 3.000 | YES |
| 5 | 12.6 | 38.3 | 22.9 | 2.996 | YES |

**Median SNR_rel ≈ 22.6 dB; median TX peak-to-floor ≈ 64.2 dB; 5/5 visible.**

---

## 5. LO2405 A/B (VALID, CH1→FREQ2405)

| Run | IDLE RMS | TX RMS | SNR_rel ±250 kHz dB | TX peak MHz | visible |
|----:|---------:|-------:|-------------------:|------------:|:-------:|
| 1 | 99.9 | 36.6 | 15.8 | 3.000 | YES |
| 2 | 99.7 | 36.8 | 16.6 | 3.000 | YES |
| 3 | 99.2 | 38.3 | 16.6 | 2.996 | YES |
| 4 | 99.6 | 36.8 | 16.5 | 3.000 | YES |
| 5 | 99.3 | 36.6 | 16.7 | 3.000 | YES |

**Median SNR_rel ≈ 16.6 dB; median TX peak-to-floor ≈ 68.3 dB; 5/5 visible.**

---

## 6. RAW Inventory

Pfad: `docs/evidence/phase18-a134-slzb-iq/phase2k/d/`  
Index: `d/summaries/raw_inventory.json`

| | |
|--|--|
| `.bin` count | **268** |
| RAW bytes | **2 195 456** (~2.2 MiB) |
| Tree size | ~12 MiB (inkl. Plots/JSON, inkl. diagnostische Vorläufe) |

Primär: `lo2437/valid_p3/`, `lo2405/valid_p3/`.  
D0: `artifact_stability/`.

---

## 7. PSD / FFT

Plots: `lo{2437,2405}/valid_p3/plots/valid_run{1..5}.png`  
Erwartete Lage: **BB ≈ +3 MHz** (nicht 0).  
−540 kHz separat markiert; bei LO2405 IDLE dominant, TX-Ton klar daneben bei +3 MHz.

---

## 8. Wiederholbarkeit

VALID: **5/5** sichtbare TX−Idle-Differenzen an +3 MHz für **beide** LOs.  
Sanity: LO2412 +2 MHz START → SNR ≈ +28 dB (Kopplung OK).

---

## 9. Vergleich LO2437 vs LO2405

| Metrik | LO2437 | LO2405 | Kommentar |
|--------|-------:|-------:|-----------|
| Stimulus visible | YES 5/5 | YES 5/5 | |
| Median SNR_rel dB | 22.6 | 16.6 | Δ ≈ **6.0 dB** |
| Median TX E @ +3 MHz | 0.184 | 0.345 | 2405/2437 ≈ **1.87** |
| Median TX p2f dB | 64.2 | 68.3 | LO2405 nicht schlechter |

**FACT:** SNR_rel ist bei LO2405 ~6 dB niedriger — primär durch **höheren IDLE-Floor** im Fenster, nicht durch fehlenden TX-Ton.  
**FACT:** Absolute TX-Bandpower und Peak-to-Floor am Off-DC-Ton sind bei LO2405 **vergleichbar / nicht reduziert**.

---

## 10. Klassifikation

| Aussage | Klasse |
|---------|--------|
| −540 kHz IDLE↔TX stabil (D0) | FACT |
| `.89` +3 MHz @ LO2437 reproduzierbar sichtbar | FACT |
| `.89` +3 MHz @ LO2405 reproduzierbar sichtbar (VALID) | FACT |
| FREQ2405 nach CH6 unbrauchbar; CH1→FREQ2405 nötig | FACT |
| Keine massive LO2405-Off-DC-Taubheit für diesen Stimulus | INFERENCE |
| Erhöhter LO2405-Floor verschlechtert TX−Idle-Kontrast | INFERENCE |
| Floor verursacht AGC-Desense, die Off-DC-Töne auslöscht | **REJECTED** (Ton bleibt sichtbar) |
| „LO2405 grundsätzlich blind für schwache Off-DC-Signale“ | **REJECTED** |
| Absolute RF-Frequenz aus `.89` | **REJECTED** |
| Exakte analoge Filterkante | UNKNOWN |

**Fall B** (Entscheidung):

> **FACT:** Der `.88`-RX kann den kontrollierten Off-DC-Stimulus bei LO2405 mit vergleichbarer Beobachtbarkeit (Sichtbarkeit, TX-Energie, p2f) beobachten.  
> **INFERENCE:** Eine massive LO2405-spezifische Sensitivitätsreduktion ist durch diesen Test **nicht** bestätigt.  
> **REJECTED:** „LO2405 ist grundsätzlich blind für schwache Off-DC-Signale.“

---

## 11. RX-Sensitivitätsunterschied

**RELATIVE_SENSITIVITY: COMPARABLE**

(Off-DC-Ton sichtbar und energetisch vergleichbar; SNR_rel-Δ ≈6 dB = Floor-Effekt auf IDLE-Referenz, nicht fehlende TX-Antwort.)

---

## 12. DESENSE

**DESENSE: NOT_SUPPORTED**

Begründung: reproduzierbarer Off-DC-CW bei LO2405 mit hohem Peak-to-Floor; kein Auslöschen des kontrollierten Stimulus durch den Near-DC-Floor.

---

## 13. Konsequenz für SLZB CH11

**SLZB_INTERPRETATION:**  
Der Phase-2k-C-Fail (kein TX−Idle-Zigbee-Lobe) passt besser zu:

1. **stabilem −540 kHz-Floor**, der TX−Idle-Kontrast limitiert (D0),  
2. Zigbee-Bandbreite / Burst-Timing vs. kurze CAP16-Fenster,  
3. realer SLZB-Feldstärke/Kopplung am `.88`,

als zu einer LO2405-„Taubheit“ für Off-DC-RF.

`.89`-CW ≠ Zigbee-Paket — relative Empfindlichkeit für einen Schmalband-Ton ersetzt keinen SLZB-Nachweis.

---

## 14. Nächster sinnvoller Schritt

Nicht WSDCGQ.

Empfohlen: **SLZB-RF-Forensik mit Off-DC-LO (2403/2407) + längeren/gestapelten Captures**, ggf. Nearfield-Kopplung — jetzt mit Wissen, dass Off-DC am RX bei LO≈2405 grundsätzlich beobachtbar ist, aber TX−Idle gegen den stabilen Floor schwer ist.

Optional: CAP16 bei LO2403/2407 mit Rate0 und kohärenter Mittelung; physische Annäherung SLZB↔`.88`.

---

## Status block

```
PHASE2K-D:
STATUS: PASS

2k-D0_ARTIFACT_STABILITY:
STABLE — −540 kHz floor IDLE↔TX largely stable (LO2405 E_tx/E_idle≈1.01); TX−Idle contrast limited below floor

LO2437_STIMULUS:
VISIBLE

LO2405_STIMULUS:
VISIBLE

RELATIVE_SENSITIVITY:
COMPARABLE

DESENSE:
NOT_SUPPORTED

SLZB_INTERPRETATION:
2k-C miss more consistent with stable −540 kHz floor / Zigbee timing-coupling than LO2405 off-DC deafness; .89 CW visible at LO2405 under VALID tuning

RAW:
COUNT: 268
TOTAL_SIZE: 2195456 bytes
COMMITTED: YES

COMMIT:
HEAD: 7f35ea1

NEXT_STEP:
SLZB RF forensics with off-DC LO + longer/stacked captures (not WSDCGQ)
```
