# ESP32-S3 RF-Kette (RX & TX)

```yaml
doc_type: technical-synthesis-facts
target_chip: ESP32-S3 (Silicon Rev. v0.1, N8R2, 40 MHz XTAL)
scope: RX and TX RF signal chain, registers, formulas, and open gaps
created: 2026-12-08
reviewed: 2026-12-08
tree: measurement esp-iq 0d18db8 (FW_VERSION 0.4.2); section 7 is the later documentation close
phase: frozen after A-2026-185
sources:
  - technology-audit A-2026-121 .. A-2026-185
  - esp-capability Gate 0 .. Gate 16, evidence 2026-12-04 .. 2026-12-06
  - esp-iq Phase 0 .. Phase 18, FW 0.3.2 .. 0.4.2
  - esp32s3_rev0_rom.elf (20240305) and libphy.a from Arduino-ESP32 3.3.11
  - cited Espressif datasheet v2.2, TRM v1.8, Hardware Design Guidelines v1.9
review_limit: >
  Sections 0-6 are the review that stopped at A-2026-184 and the
  four-argument plltrace.json. Section 7 is the close after A-2026-185
  and does not add a measurement. The four-argument log is method-limited
  and is not primary evidence for the detailed PLL reconstruction.
  The harmonic bin census and the Espressif PDF figures were not
  remeasured or re-read from the PDFs.
```

Jede Aussage trägt eines dieser Tags:

- `[OFFICIAL]` — in der genannten Espressif-Quelle zitiert. Diese Fassung hat die PDFs nicht neu aufgeschlagen.
- `[FACT]` — Code, Disassembly oder der nachgerechnete Log.
- `[MEASURED]` — Laborzahl aus einem archivierten Lauf, mit der dortigen Grenze.
- `[OBSERVED]` — Muster in archivierten Rohdaten, ohne abgeschlossenen Kausalbeweis.
- `[REVERSE ENGINEERED]` — aus `libphy.a`, ROM oder Upstream rekonstruiert.
- `[TEXTBOOK]` — allgemeines HF-Prinzip, kein S3-Beleg.
- `[INFERENCE]` — Schluss aus mehreren belegten Stücken.
- `[HYPOTHESIS]` — plausibles Modell, offen.
- `[UNKNOWN]` / `[NOT PUBLISHED]` / `[NOT_PROVEN]` / `[NOT_EXECUTED]` — Lücke.
- `[REJECTED]` — durch Messung, Arithmetik oder Code widerlegt.

## 0. Was diese Prüfung geändert hat

Der aktuelle Abschluss steht in Abschnitt 7. Dieser Abschnitt ist die Prüfung, die bei A-2026-184 und dem Vier-Argument-Log stehen geblieben ist.

Die Rohfassung der neuen Befunde stimmt im Kern. Drei Formulierungen waren schärfer als der Log.

1. Der `0x62:07`-Poll ist eine Instrumentierungsschleife, kein Silizium-Timeout. `wait_rfpll_cal_end` liest Bit 1. Das Vollbyte ist die ganze Zeit `0x03`, Bit 1 ist also 1. `hook194` reicht `lsb` nicht weiter, die Maskenlesung liefert 100-mal 0, und die Schleife läuft bis zum Zähler 100. `[FACT]` plus `[INFERENCE]` für den verlorenen `lsb` im generierten Aufruf.
2. Die 32–33 µs sind der Abstand zwischen dem Rückschreiben von `0x62:02` und dem Lesen von `0x62:12` (12/12 Schritte). Die Cap-Schreibungen selbst liegen 51–58 µs auseinander.
3. Die stillen AIR-HOLD-Peaks −7,921 MHz und −0,921 MHz unterscheiden sich auf der gedruckten 0,001-MHz-Stelle um 7,000 MHz. Die Bin-Mitten (Bin −8110 und Bin −943 bei 16 MS/s, N=16380) liegen 7,000733 MHz auseinander, innerhalb eines 977-Hz-Bins von 7 MHz. Die Bin-Mitten sind nicht mathematisch 7,000000 MHz.

Die vier JSON-Läufe unter `docs/evidence/tx-radio-restore/` haben weiterhin `"pass": false`. `HEAD` `af7dfcc` sagt dasselbe für den `.88`-Vertrag: `TX START` liefert `init_wifi_init_101`, die Station bleibt unten.

## 1. Kette

```text
[B5] 40 MHz XTAL
     ├─ Digital-BBPLL 0x66, 320/480 MHz, nicht der 2,4-GHz-LO
     └─ RFPLL 0x62 + SDM 0x63, VCO-Cap 0x62:01/02/05/12, CKGEN 0x65
            │ LO                              │ LO
            ▼                                 ▼
RX: Antenne → T/R (PBUS) → LNA → Mischer → PGA/AGC → LPF 0x67
    → zwei RX-ADCs → Dump 0x60033d5c → SRAM 0x3fcd0000 → CAP16
TX: Host-IQ10 → dieselbe SRAM-Bank → PLAY 0x60033d64
    → NCO-Clear 0x60006040/44/4c Bit 18 → DAC → Aufwärtsmischer → PA → PBUS
```

`[B1]` bis `[B15]` bleiben die Arbeitsnamen der Rohfassung. Öffentliche IDF-Beobachtung und der undokumentierte Pfad sind in A-2026-145 und A-2026-150 getrennt: die GPIO-Matrix (`BB_DIAG0..18`) liefert digitale Statuspegel und keinen Sample-Mux. Der 12-Bit-SAR-ADC bei `0x60040000` ist nicht einer der beiden Wi-Fi-RX-ADCs. `IQTX` auf TCP 8745 ist das RX-Transportprotokoll.

## 2. Register, die der Datensatz wirklich unterscheidet

| Block | Feld | Beobachtung | Rolle |
|---|---|---|---|
| `0x62:01` | Low-Byte | kanalabhängig, `.88` höher als `.89` | `ram_write_pll_cap` schreibt es über Slot `0x190` `[FACT]`, Gate 14A |
| `0x62:02` bit 4 | `0x88`, Bit 4 = 0 | konstant im 2,4-GHz-Bild | 9. Cap-Bit in der eSpDR-Rekonstruktion `[REVERSE ENGINEERED]` |
| `0x62:05` | gleich `0x62:01` | kein Write im PLLTRACE | `read_pll_cap` liest es als Vollbyte über Slot `0x188` `[FACT]` |
| `0x62:07` | `0x03` | Vollbyte stabil | Bit 1 ist das Poll-Feld von `wait_rfpll_cal_end`. Als Lock-Bit `[REJECTED]`, A-2026-136 |
| `0x62:0b` | `0x48` | Bit 6 = 1 | eSpDR: Manual-Cap `[REVERSE ENGINEERED]` |
| `0x62:0c` | `0x00`, transient `0x04`/`0x08` | nur zwischen Cap-Schritten | Fensterkomparator im Trace `[FACT]`. Als stehenbleibendes Lock-Bit `[REJECTED]` |
| `0x63:03..05` | 24-Bit `W` | 11/11 mit der Trunkierung | Frequenzwort `[FACT]` der Bytes, nicht gemessene Hertz |
| `0x65:00` bit 4 | 0 bei 2,4 GHz | | 5/6-Selektor `[REVERSE ENGINEERED]`, unter 2210 MHz hier `[UNKNOWN]` |
| `0x66:02/03/04/08` | `50 08 6b c3` | `:08` wird `c2`, wenn die Station nicht assoziiert ist | Digital-BBPLL `[FACT]`, nicht die RFPLL |
| `0x67:04/05` | `.88` `0x20`; dieser `.89`-Trace `0x1f` | | `phy_rx_band_set` nutzt Host 0, Reg 4 und 5 `[FACT]`. Hertz `[UNKNOWN]` |

`0x62:03/04/06/08/09/0a` und `0x63:01/02` bleiben `[UNKNOWN]`.

## 3. Formeln

Trunkierung aus `libphy`, Selektor 0 `[FACT]` / `[REVERSE ENGINEERED]`:

```text
W = trunc(f_Hz * 65536 / 30000000) - 32 * 65536
LSB = 30000000 / 65536 = 457,763671875 Hz
```

Nachgerechnet: 2402 → `301111`, 2405 → `302aaa`, 2412 → `306666`, 2437 → `313bbb`, 2452 → `31bbbb`, 2462 → `321111`, 2472 → `326666`. 2400 → `300000`, nicht `301111`. A-2026-162 liest am Label 2400 das Wort `301111`, also das 2402-Wort. `rom_chan_to_freq` bildet 2405 und 2410 auf 2412 ab; 2400 nimmt diesen Weg nicht.

eSpDR-Rundung liegt auf 2422, 2437, 2452 und 2405 um +1 Count neben dieser Trunkierung `[REVERSE ENGINEERED]`. Der 5/6-Zweig (`hz < 2210 MHz`, `0x65:0` Bit 4 = 1, LSB 381,4697265625 Hz) ist auf `.88`/`.89` nicht gemessen `[UNKNOWN]`.

CAP16, `EspSdrCaptureAdapter.cpp`: `I = int8(b0)`, `Q_math = -int8(b1)`. Ohne die Q-Negation kippt das Spektrum `[FACT]`.

## 4. TX, soweit der Baum sie trägt

Der Produktpfad ist ein IQ10-Burst, höchstens 16128 Wörter, 40 MS/s, Alignment 256, CRC32. Rate 80 ist im Produkt gesperrt. Der eine kausale Schritt für IQ-Seitenbänder ist das Löschen von Bit 18 an `0x60006040`, `0x60006044` und `0x6000604c` (C-TX-014). Ohne das Löschen bleibt der NCO-Träger.

`PLAY` an `0x60033d64`: Bit 19 ist im Labor der Hardware-Loop desselben SRAM-Puffers, Bit 31 der Lauf. Continuous 80-MS/s-Streaming ist `[REJECTED]`. Polar-PHY ist auf diesen Boards nicht gemessen.

Radio-Restore 0.4.0 → 0.4.2 hat drei Fehlerklassen im Code adressiert (STA-Credentials, Webserver-Sockets, `ESP_ERR_NO_MEM` / `0x101` durch die statischen TX-DMA-Puffer). Die vier archivierten JSON-Dateien enden mit `"pass": false`:

- `docs/evidence/tx-radio-restore/54CE025095.json`
- `docs/evidence/tx-radio-restore/54CE025095-0.4.1-fail.json`
- `docs/evidence/tx-radio-restore/54CE026242.json`
- `docs/evidence/tx-radio-restore/54CE026242-0.4.2-contract-fail.json`

Ein grüner Hardware-Lauf steht aus. Absolute HF-Hertz, dBm und EIRP bleiben `[UNKNOWN]`.

## 5. Neue Befunde, nach dem Log korrigiert

### 5.1 PLLTRACE-Hooks schneiden die Maskenfunktionen ab

Nachtrag 2026-12-08: der Labor-Quelltext loggt `rom_i2c_readReg_Mask` und `rom_i2c_writeReg_Mask` inzwischen mit der vollen Argumentliste. `plltrace.json` ist der Lauf davor und bleibt methodisch eingeschränkt. Neue Primärevidenz: `docs/evidence/pllstate-abi-2026-12/` und technology-audit A-2026-185. Die folgende Beschreibung gilt für den Quelltext und den Log, die diese Prüfung vorgefunden hat.

`esp-iq/src/iq/EspSdrCaptureAdapter.cpp` deklarierte `hook194` und `hook198` mit vier Argumenten. `hook198` loggte das vierte Argument vor dem Weiterruf. `hook194` loggte den Rückgabewert, nicht das vierte Argument.

Die PHY-Tabelle des Laufs zeigt auf die ROM-Symbole in `esp32s3_rev0_rom.elf`:

| Slot | Adresse | Symbol | Argumente |
|---|---|---|---|
| `0x188` | `0x400357f8` | `rom_i2c_readReg` | Block, Host, Reg. Weiter an Slot `0x16c` |
| `0x190` | `0x40035880` | `rom_i2c_writeReg` | Block, Host, Reg, Byte. Weiter an Slot `0x18c` |
| `0x194` | `0x4003589c` | `rom_i2c_readReg_Mask` | Block, Host, Reg, msb, lsb. Liest über Slot `0x188`, schneidet das Feld danach lokal aus |
| `0x198` | `0x400358d8` | `rom_i2c_writeReg_Mask` | Block, Host, Reg, msb, lsb, Data. Liest über `0x188`, schreibt über `0x190` |

`plltrace.json` hat 290 Einträge, alle gespeichert. Die geloggten vierten Werte der `0x198`-Zeilen sind 6 an `0x62:11`, 6/5/5/6 an `0x62:00` und 4 an `0x62:02` (13-mal, je Cap-Schritt). Das ist `msb`. `lsb` und `data` stehen nicht im Log und werden vom Vier-Argument-Aufruf nicht übergeben.

`wait_rfpll_cal_end` in `libphy.a` (`phy_rfpll.o`):

- `ets_delay_us(20)`
- Aufruf von Slot `0x194` als `readReg_Mask(98, 1, 7, msb=1, lsb=1)`
- Abbruch, sobald das Ergebnis ungleich 0 ist
- sonst Zähler bis 100, bei Zählerstand 99 ein `phy_printf`

Bit 1 von `0x03` ist 1. Eine intakte Maskenlesung müsste beim ersten Mal 1 liefern und zurückkehren. Im Log stehen davor genau 100 Maskenlesungen, alle mit Rückgabe 0, bei Vollbyte `0x03`. Abstand der `0x194`-Zeitstempel: 88×30 µs, 8×31 µs, 3×35 µs, Summe 2993 µs (718 µs bis 3711 µs). Die 20 µs Wartezeit plus der regi2c-Umlauf ergeben den beobachteten ~30-µs-Takt. Die 101. Maskenlesung liegt nach dem Lesen von `0x62:05` und gehört zu `read_pll_cap` (Bit 2, siehe 5.5). Bit 2 von `0x03` ist 0, diese letzte 0 ist also auch bei intaktem Hook der richtige Feldwert.

`[INFERENCE]`: Der Timeout ist ein Artefakt von `hook194`. Der Lauf sagt nicht, dass die Kalibrierung 3 ms gebraucht hat oder dass Bit 1 klar war.

Jede `0x198`-Zeile ist von einer Vollesung und einem Vollschreiben desselben Bytes gefolgt (`0x48`, `0xa8`, `0x88`). Die Read-Modify-Write-Rechnung hat das Byte nicht verändert. Für `0x62:11` ist Bit 6 in `0x48` schon gesetzt; ein intaktes „Setze Bit 6“ wäre ebenfalls ein No-Op. Für `0x62:00` bleiben die vier Maskenaufrufe mit `msb` 6/5/5/6 auf `0xa8`. Das passt dazu, dass `lsb`/`data` nicht ankommen. Es beweist nicht, welches Bit die Funktion setzen wollte, weil diese beiden Argumente nie geloggt wurden.

Die Vollbyte-Schreibungen über `0x190` (das `W`-Wort und die dreizehn Cap-Bytes) haben vier Argumente und dieselbe Signatur wie `hook190`. Die stehen nicht unter diesem Vorbehalt.

### 5.2 Harmonische von 40 MHz und 480 MHz

`[HYPOTHESIS]`, gestützt durch A-2026-164: Unter dem Label 2405 bleibt eine schmale Linie bei 16, 40 und 80 MS/s innerhalb eines FFT-Bins von −5 MHz, unter 2402 innerhalb eines Bins von −2 MHz, auch bei gestopptem SLZB. Das ist mit `(N × 40 MHz) − f_LO` verträglich und mit einem Festbruchteil der Abtastrate nicht.

Die feinere Zählung der Rohfassung (4/4, 8/8, 12/12, Alias von +28 MHz und +23 MHz auf 2452 und 2457) ist hier nicht neu aus den CAP16-Dateien gerechnet. Sie bleibt `[OBSERVED]` der Auswertung, kein neuer `[FACT]`.

### 5.3 Sieben Megahertz zwischen den stillen Peaks

AIR-HOLD, FW 0.3.6, `.89`, N=16380, Rate 6: leise Produktaufnahmen peaken bei −7,921 MHz (`W=306666`), leise Offsetaufnahmen bei −0,921 MHz (`W=302aaa`). Auf der gedruckten Millihertz-Stelle der Tabelle, in Megahertz auf drei Nachkommastellen, ist die Differenz 7,000 MHz. `[OBSERVED]`

−7,921856 MHz ist Bin −8110 bei `16000000/16380` Hz. Genau 7,000000 MHz daneben läge die Frequenz auf Bin-Bruchteil 943,75. Bin −943 ist −0,921123 MHz, Abstand der Mitten 7,000733 MHz, weniger als ein Bin. Das ist ein unabhängiges Indiz für den 7-MHz-Wortsprung und kein Beweis, dass die beiden Bin-Mitten exakt 7 MHz auseinanderliegen.

### 5.4 Label 2400 und dasselbe Wort `306666`

`[FACT]` der Formel und `[OBSERVED]` in A-2026-162: Label 2400 liest `301111` (das 2402-Wort). Labels 2405 und 2410 lesen `306666`, dasselbe Wort wie 2412. Der laute, I-lastige Floor bei 2405/2410 gegenüber dem ruhigen 2412 bei identischem `W` ist die Beobachtung von A-2026-162. `set_chanfreq` schreibt dabei mehr als nur `0x63`. Welcher Analogzustand das ist, bleibt `[UNKNOWN]`; `set_chan_freq_sw_start` ist der benannte, noch nicht disassemblierte Kandidat.

### 5.5 Cap-Suche und `0x62:05`

`read_pll_cap` liest Slot `0x188` mit Register 5 und danach Slot `0x194` mit Register 7, `msb=2`, `lsb=2`. Der Rückgabewert ist `(Bit2 << 8) + Vollbyte`. `[FACT]`, `libphy.a`.

Im Trace, Gerätezeit ab S0:

- 3777 µs: Vollesung `0x62:05` = `0xdc` = 220
- danach die Folge auf `0x62:01`: 220, 219, 221 … 230, dann 224
- `0x62:12` nach 219 = `0x04`, nach 230 = `0x08`, sonst `0x00` in diesem Fenster
- kein Schreibzugriff auf Register 5; die Snapshots danach lesen `0x62:05` gleich `0x62:01` (`0xe0`)

Zwischen dem Vollschreiben von `0x62:02` (`0x88`) und der nächsten Lesung von `0x62:12` liegen 32 oder 33 µs, in allen 12 Schritten. Die Cap-Schreibungen selbst haben Abstände 51–58 µs. 224 ist `trunc((219+230)/2)`; die reelle Mitte ist 224,5. Ein 512-Schritte-Lauf ist in diesen vier Zeigern nicht enthalten `[REJECTED]` für diesen Aufruf.

`0x62:05` als Hardware-Readback von `0x62:01` bleibt `[INFERENCE]`: die Funktion liest es, niemand in diesem Log schreibt es, und es läuft mit. Ein Schreibweg außerhalb der vier gehakten Zeiger ist nicht ausgeschlossen.

### 5.6 Weitere Rohdaten

- A-2026-163: die gedruckte Differenz der wiederholt genannten Bins bei 2462 und 2467 ist 5,000244 MHz. Das ist Arithmetik der genannten Zahlen, keine neue FFT.
- `0x66:08` kippt zwischen `0xc3` (assoziiert) und `0xc2` (nicht assoziiert). `[FACT]` der Gate-CSI-Lesung auf `.88`.
- Dieser PLLTRACE auf `.89` liest `0x67:04/05` als `0x1f` auf beiden Hosts. Die `.88`-Sweeps lesen `0x20`. Ein Boot-zu-Boot-Wechsel auf `.89` allein ist in diesem Durchgang nicht neu ausgezählt.

## 6. Offene Lücken

Was die zitierten Espressif-Dokumente nach der Rohfassung nicht hergeben. Die PDF-Zahlen (Empfindlichkeit, Pegel, CLC-π `35 + j0 Ω`, PA-dBm) sind hier nicht gegen die PDFs gehalten. Die Zeile zu den Masken-Hooks ist durch A-2026-185 geschlossen. Die übrigen Zeilen sind die Lückenliste dieser Prüfung und kein neuer Arbeitsauftrag. Der Abschluss und die stehenbleibenden Fragen stehen in Abschnitt 7.

| Lücke | Nächster Lauf |
|---|---|
| Absolute LO-Hertz, Quarz-ppm | Kalibrierter CW-Generator oder Spektrumanalysator bei 2412 und 2437 |
| Echte PFD-Frequenz, VCO-Tank, Tuning-Spannung, Fraktional-Spurs, Lock-Bit | Nicht aus `0x62:07` oder `0x62:12` lesbar. Die 30 MHz bleiben die Rechenkonstante |
| Masken-Schreibungen während eines Tunes | `hook194` mit 5 Argumenten, `hook198` mit 6, `lsb` und `data` loggen, dann `set_chanfreq(2400/2405/2412)` und `set_chan_freq_sw_start` |
| 5/6-Teiler unter 2210 MHz | `0x65:0` Bit 4 setzen und gegen einen externen CW prüfen |
| AIR-HOLD-Bimodalität bei gleichem `W=302aaa` und Cap 224 | Volles regi2c-Bild plus die digitalen MMIO-Wörter zwischen DC-Bild und +4…+8-MHz-Bild |
| dB/Step von `0x6001c02c` | Gate 15C unter `WIFI_PS_NONE`, fester CW, `phy_force_rx_gain` |
| −3 dB von `0x67 = 0x20` | CW-Sweep ±1…±20 MHz bei 80 MS/s und festem Gain |
| `rf_backoff_qdb` in dBm, DAC-ENOB | Leitungsgebundene Leistungsmessung. Danach ein grüner `tx-radio-restore`-Lauf |

LNA-Register (`rfrx_*`), Mischer-Topologie, Injection-Side, Quadratur-Teiler (÷2 oder Polyphase) und die Aufteilung LNA gegen PGA bleiben `[NOT PUBLISHED]` und `[UNKNOWN]`.

## 7. Stand nach A-2026-185

Diese Forschungsphase endet hier. Primärevidenz des korrigierten Laufs ist `docs/evidence/pllstate-abi-2026-12/` und technology-audit A-2026-185, auf `.89` (`54CE025095`), ohne SoftAP und ohne externen CW. `docs/evidence/phase18-a134-slzb-iq/rfpll-vco-calibration/plltrace.json` (FW 0.3.8, vier Argumente) bleibt methodisch eingeschränkt und ist nicht die Primärevidenz der detaillierten PLL-Rekonstruktion. Wo Abschnitt 5 eine Cap-Folge ab 220, einen 3-ms-Poll oder eine belegte 40-MHz-/480-MHz- oder 5/6-Deutung beschreibt, gilt dieser Abschnitt.

`FW_VERSION` bleibt `0.4.2`. Das Produktimage lässt `ESPHUB_IQ_LAB` auf 0. esp-capability bleibt unverändert. Weitere RF-Codeänderungen gehören nicht zu diesem Abschluss.

### 7.1 Gesichert

- `hook194` hat 5 Argumente, `hook198` hat 6. `abi_match=1` auf `.89` bestätigt die ROM-ABI. Ein Mask-Write auf `0x62:00` Bit 6 läuft als `0xa8` → `0xe8` → `0xa8` durch. `[FACT]`
- Der 100-Poll über etwa 3 ms ist ein Artefakt der Vier-Argument-Instrumentierung. Im korrigierten Offset-Lauf liest `0x62:07` Bit 1 zweimal, 31 µs auseinander, und die zweite Lesung liefert 1. Der Cap-Walk dauert etwa 968 µs. `[MEASURED]`
- Die Cap-Suche in `set_rf_freq_offset(0, 2405, 0)` läuft 224 abwärts bis 219 (`0x62:12 = 0x04`), dann 225 aufwärts bis 230 (`0x62:12 = 0x08`), und endet bei 224 / `0xe0`. Die ältere Startbeschreibung 220 gehört zum eingeschränkten Log. Grenzen 219/230 und Ende 224 sind in diesem Lauf reproduziert. Ein Lauf ist keine VCO-Kurve. `[OBSERVED]`
- `set_chanfreq` auf einem bereits assoziierten Radio schreibt sieben regi2c-Zugriffe und keinen Cap-Walk. Der neue Cap-Wert steht beim ersten Read von `0x62:05`. Kanal-Tuning und Cap-Suche sind zwei Vorgänge. `[MEASURED]`
- `0x63:03..05` trägt das Kanalwort. 2405, 2410 und 2412 lesen `306666`. 2400 ist der Sonderfall `301111`. Die beobachteten MMIO-Wörter an `0x6000e0c4`, `0x6000e150` und `0x6000e170` ändern sich mit `f − 2400`; Label 2400 programmiert Delta 2. `0x6b` wird beim Channel-Tuning beschrieben. Auf den drei gleichen Wörtern ist der beobachtete Cap `0xdc`. `[MEASURED]`
- 2405, 2410 und 2412 sind in diesem Lauf auf `0x62`, `0x63`, `0x65`, `0x66`, `0x67`, `0x6b` und den vier gelesenen MMIO-Wörtern bytegleich. CAP16 unterscheidet sie: 2405/2410 etwa RMS 72–97 mit breiter Energie um 520–540 kHz, 2412 etwa RMS 9–12. `[MEASURED]`

### 7.2 In diesem Lauf nicht belegt

- `0x65:00` Bit 4 bleibt 0 und wird nicht geschrieben. Ein 5/6-Teiler ist damit nicht belegt. `[UNKNOWN]`
- `0x66` bewegt sich nicht. Die früher erwarteten schmalen Linien bei −5 MHz und −7,922 MHz treten unter diesem Stimulus nicht auf. 40-MHz- und 480-MHz-Harmonische sind damit keine nachgewiesenen internen PLL-Produkte. Die ältere Korrelation bleibt eine historische Beobachtung. `[OBSERVED]` für das Ausbleiben, `[HYPOTHESIS]` für die ältere Deutung.
- Die Ursache des lauteren CAP16 bei 2405/2410 liegt außerhalb der gelesenen Register- und MMIO-Menge: ungelesenes Register, interner Zustand, Sequenz oder ein Signalpfad, den diese Instrumentierung nicht sieht. `[UNKNOWN]`

### 7.3 Open Questions / Future Research

Diese sieben Punkte bleiben offen. Sie sind keine Blocker und kein Auftrag für eine weitere Experimentreihe. Den 2405/2410-Effekt weiter nur mit denselben Registerlesungen zu verfolgen, erzeugt weitere Daten und wenig zusätzliche Gewissheit. Ein späterer Lauf braucht externe HF-Messtechnik oder eine neue interne Beobachtung.

1. Absolute LO-Frequenz. `[UNKNOWN]`
2. Genaue PLL-Teilerstruktur, einschließlich VCO-Frequenz, PFD-Frequenz, Referenzteiler und Divider-Konfiguration. `[UNKNOWN]`
3. Mixer-Injection-Seite. `[UNKNOWN]`
4. Hertz-Bedeutung eines einzelnen VCO-Cap-Schritts. `[UNKNOWN]`
5. Der nicht beobachtete Zustand hinter dem 2405/2410-Effekt. `[UNKNOWN]`
6. Vollständige Bedeutung von `0x6b`. `[UNKNOWN]`
7. Weitere interne Analog- und PHY-Zustände. `[UNKNOWN]`

Absolute HF-Hertz, dBm und EIRP bleiben `[UNKNOWN]`.
