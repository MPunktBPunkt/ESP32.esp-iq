# Frequenzgrenzen — Verifikation gegen Auditquellen

Date: 2026-11-30  
Zweck: Abgleich der **verschiedenen** Frequenzbegriffe mit A-123/127/128/133 und Lab-Messungen.  
Keine neuen Abs-RF-Claims.

## 1. Begriffstrennung (SoT)

| Begriff | Was es ist | Was es **nicht** ist |
|---------|------------|----------------------|
| **TX RF carrier (programmierbar)** | Wi-Fi-Kanal / `set_chanfreq(2412+5·(ch−1))` | Absolutes kalibriertes Hz |
| **BB / DAC offset** | IQ-NCO-Ton relativ zum Träger | RF-Trägerreichweite |
| **RX digital Nyquist** | ±Fs/2 | Trusted Analysis |
| **Trusted analysis** | ±5 MHz relativ BB (A-127) | Sichtbarkeit außerhalb |
| **RTL Tune/PLL** | Empfänger-Limit dieses Sticks | TX-Limit |

---

## 2. Audit-SoT (Claims)

### A-2026-127 (RX capability)

| Claim | Status | Zahl |
|-------|--------|------|
| Digital Nyquist | FACT | ±40 / ±20 / ±8 MHz (rate 0/1/6) |
| Trusted analysis span | FACT | **±5 MHz** BB |
| Observed CW *location* | FACT location-only | **−30…+20 MHz** (Phase 7) |
| Full Nyquist = trusted | **REJECTED** | — |
| Absolute RF Hz / dBm | **UNKNOWN** | C-RX-010 |
| LO / `set_chanfreq` | FACT as **command label** | Wi-Fi channel MHz |

Quelle: `esp32-rx-capability-2026-11/claims.yaml`, `A127_VERDICT.json`

### A-2026-128 (TX capability)

| Claim | Status | Zahl |
|-------|--------|------|
| ±Δf NCO relative BB | FACT | **0.5–5 MHz** (Phase 10, ~50 kHz) |
| Absolute TX Hz / dBm | **UNKNOWN** | C-WFM-011 |
| Continuous 80 Msps TX | **REJECTED** | C-WFM-009 |

Quelle: `esp32-tx-capability-2026-11/claims.yaml`

### A-2026-123 (S3 TX PHY)

| Claim | Status | Scope |
|-------|--------|-------|
| Wi-Fi Tone TX | FACT | TXTONE / channel-grid |
| Raw-IQ RF effect | FACT | relative BB; **not** abs Hz/dBm |
| Absolute Hz/dBm | nicht claimed | RAW-IQ-TX-STATUS |

### A-2026-133 (+ Addenda)

| Claim / Addendum | Status | Zahl |
|------------------|--------|------|
| CW known-waveform @ LO label | FACT | abs RF **UNKNOWN** |
| rate6 Nyquist gap ±10/15/20 | FACT | nicht bei rate6 gemessen |
| RTL open (initial) | FACT (damals fail) | später Addendum: open OK |
| RTL PPM / PLL floor | Addendum FACT | ppm **27**; PLL fail **&lt;~2418 MHz** |
| TX Grenz BB @ rate0 | Addendum FACT | detectable **≈±15 MHz**; collapse **±20** (DAC Nyquist) |
| Amplitude vs carrier labels | Addendum FACT | **2412–2472** relative; OOB FREQ ≠ abs proof |
| ±15 MHz = RF carrier limit | **REJECTED** confusion | C-RFCHAR-AMP-005 |
| 1800–2500 abs coverage | **UNKNOWN** / not proven | C-RFCHAR-AMP-004 |

---

## 3. Lab-Abgleich (esp-iq Evidence)

| Grenze | Audit sagt | Lab bestätigt? | Urteil |
|--------|------------|----------------|--------|
| Trust ±5 MHz | A-127 FACT | unverändert in 17B | **konsistent** |
| BB detectable ≈±15, collapse ±20 @ 40 MS/s DAC | A-133 Addendum | `TX-GRENZFREQUENZEN.json` | **konsistent** — **BB/DAC**, nicht RF-Träger |
| Programmable carriers 2412–2472 CH1–13 | Code + AMP addendum | Amplitude-Sweep Grid | **konsistent** als *Label/API* |
| Abs RF 1800–2500 | nirgends FACT | Amplitude-OOB ohne Abs-Beweis | **konsistent UNKNOWN** |
| RTL PLL &lt;~2418 fail | Addendum | Re-map: 2412 fail; 2418–2445 OK; 1800/1900/2000/2300/2400/2472/2500 oft PLL_FAIL | **konsistent + verfeinert** |
| Settle heilt PLL-Löcher | — | 1 s vs 3 s: gleiche `No valid PLL` | **FACT**: hartes Stick-Limit, kein Einschwing-Artefakt |
| Abs Hz/dBm | REJECTED/UNKNOWN in A-127/128/133 | keine Kalibrierreferenz | **konsistent** |

### RTL-Inseln (dieses Stick, ppm 27, inkl. 1 s Settle)

- OK-Beispiele: ~1700–1760, 1850–1870, 1960–1980, 2080–2100, 2190–2210, 2310–2330, **2418–2445**, 2540–2550  
- Kontroll-Lücke: **2412 und 2472 selbst** oft nicht tunebar → unabhängige Peak-Bestätigung dort braucht Nachbar-Center / angepasste Beobachtungsgeometrie  
- **RTL FAIL ≠ TX FAIL** (A-133 Addendum + dieser Abgleich)

---

## 4. Was die Audits *nicht* belegen

1. **„ESP32-TX deckt 1800–2500 MHz ab“** — kein FACT in A-123/128/133.  
2. **`FREQ=1800` ⇒ Strahlung bei 1800 MHz** — explizit nicht ableitbar (AMP-004).  
3. **±15 MHz als komplette TX-RF-Reichweite** — REJECTED (Verwechslung BB↔RF).  
4. **ESP .88 Peak allein = absolute RF-Frequenz** — widerspricht C-RX-010 / C-WFM-011 / C-RFCHAR-008.

---

## 5. Konsequenz für den Coverage-Test

Unabhängige Bestätigung (RTL Peak) ist nur dort FACT-fähig, wo:

1. TX programmiert ist, **und**  
2. RTL einen PLL-OK-Center hat, der den erwarteten Ton (carrier±BB) im Nyquistfenster sieht, **und**  
3. Peak über Noise liegt.

Sonst: `RTL_UNAVAILABLE` oder `UNRESOLVED` — nicht `TX_NO_SIGNAL`.

Einschwingzeiten (TX nach `FREQ`, RTL nach Tune) sind **Messvorschrift**; sie ändern die dokumentierten harten PLL-Löcher nicht.

---

## 6. Kurzfazit

| Frage | Audit-Stand | Verifikation |
|-------|-------------|--------------|
| BB/DAC-Grenze | ±15 detect / ±20 Nyquist | bestätigt, getrennt von RF |
| Trust | ±5 MHz | unverändert |
| Programmierbare Träger-Labels | 2412–2472 | bestätigt (API + relative Amp) |
| Reale Abs-RF 1800–2500 | UNKNOWN | **weiterhin UNKNOWN** bis RTL/andere Unabhängige Peak beweist |
| Abs Hz/dBm | UNKNOWN/REJECTED | unverändert |
