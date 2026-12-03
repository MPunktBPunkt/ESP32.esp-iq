# RFPLL VCO-Kalibrierung, FW 0.3.5 auf .89

## STATUS

Gate A. Der Offset-Aufruf lässt einen anderen Kondensator-Code zurück als die 2412-Basis.

Cap-Code: `PROVEN_CHANGED`

Calibration: `CALIBRATION_OBSERVED` für das Byte `0x62:1`. Der 512er-Sweep und eine Flanke von `0x62:7[1]` wurden nicht abgetastet.

## QUESTION

Kalibriert `set_rf_freq_offset(0, 2405, 0)` den RFPLL/VCO-Arbeitspunkt neu, oder bleibt der Kondensatorcode der 2412-Basis stehen?

`302aaa` bleibt ein Modellwort für nominell 2405 MHz. Es ist keine extern gemessene HF-Frequenz. Zigbee-Empfang bleibt `NOT_PROVEN`.

## TEST ENVIRONMENT

- Gerät: ESP32-S3 `.89`, `/dev/ttyACM1`, USB-Serial `54CE025095`, MAC `68:b6:b3:2b:c5:68`
- Firmware `0.3.5`, geflasht am 2026-12-03 nach diesem Quellstand. Chip-Revision v0.1, Crystal 40 MHz
- `.88` / `/dev/ttyACM0` / Serial `54CE026242` wurde nicht geöffnet und nicht geflasht
- Acht Boots: je genau ein `PLLPROBE offset 2405` als erster Lab-Befehl. Neunter Boot: `PLLPROBE product 2412`
- Öffnen des Ports setzt das Gerät zurück (`rst:0x1 (POWERON)`)
- Erster Offset-Boot 2026-12-03T22:28:24Z, Produkt-Boot 2026-12-03T22:29:01Z
- Kein Watchdog, keine Exception
- Rohdaten: `probe.json`

`pre62e` und `post62e` sind die Bytes `0x62:0`, `:1`, `:2`, `:11`, gelesen unmittelbar nach `set_chanfreq(2412, 0)` und unmittelbar nach `set_rf_freq_offset(0, 2405, 0)`, vor Pbus. `s62e` ist dieselbe Vierergruppe nach Pbus. `0x67` ist der analoge RX-Filter und geht nicht in den Cap-Code ein.

A-priori-Schwelle, vor dem Lauf festgelegt: mindestens 5 von 8 Offset-Boots mit `pre_w=306666`, `post_w=302aaa`, `0x63:0=0x17` und ohne SDM-Leerbild. Dieselbe Byteänderung in jedem dieser Boots ist `PROVEN_CHANGED`. Weniger als 5 lesbare Boots wäre `NOT_READABLE`.

## SOURCE EVIDENCE

Gelesen, ohne neue Disassembly:

- eSpDR `f279bf8`, `esp32s3/src/radio.c` `tune_pll` und `docs/RADIO.md`
- esp-sdr `3ab3b65`, `main/targets/esp32s3/receiver.c` `s3_tune`, `main/common/rx_recalibration.c` `measurement_tune`, `main/common/rx_lo.h`
- ESP32.esp-iq `EspSdrCaptureAdapter.cpp` `tune_rx`
- A-2026-136, `technology-audit/audits/esp32-s3-rfpll-source-forensics-2026-12/`

eSpDR schreibt das Frequenzwort selbst und scannt danach 512 Kondensatorcodes. Der Code ist ein 9-bit-Index, nicht ein DAC-Wort für die Regelspannung. Die unteren 8 Bit gehen nach `0x62:1`, das neunte nach `0x62:2[4]`, `0x62:11[6]` hält den Manual-Modus. Bei jedem Code liest eSpDR `0x62:12[3:2]` und akzeptiert 0. Das ist das Spannungsfenster dieses Scanners. Die esp-sdr-Notiz zu denselben Bits meldet sie nicht als Lock. Der gewählte Code ist `first + (length-1)/2` und steht in keiner Tabelle für 2405 MHz.

esp-sdr auf dem S3 ruft für 2405 `set_chanfreq(2412, 0)` und danach `set_rf_freq_offset(0, 2405, 0)`. Der offene S3-Quelltext scannt keine Kondensatoren. Der S2-Zweig ruft `s2_pll_calibrate` auf. Der S3-Zweig tut das nicht.

Der Produktpfad von esp-iq ruft nur `set_chanfreq` auf. Der Lab-Pfad `PLLPROBE offset` ruft dieselbe ROM-Funktion wie esp-sdr, ohne den eSpDR-Scan im Anwendungscode.

Ein früherer Bericht nennt im PHY-Blob einen Aufruf `rfpll_cap_init_cal`. Dieser Lauf hat das nicht erneut zerlegt und schließt aus dem Namen nichts.

## REGISTER EVIDENCE

Acht Offset-Boots, alle lesbar, alle gleich bei W und bei `0x62`:

| | 2412, vor Offset | nach Offset 2405 | nach Pbus |
| --- | --- | --- | --- |
| W | `306666` | `302aaa` | `302aaa` |
| `0x63:0` | `17` | `17` | `17` |
| `0x62:0` | `a8` | `a8` | `a8` |
| `0x62:1` | `dc` | `e0` | `e0` |
| `0x62:2` | `88` | `88` | `88` |
| `0x62:7` | `03` | `03` | `03` |
| `0x62:11` | `48` | `48` | `48` |
| `0x62:12` | `00` | `00` | `00` |
| `0x65:0` Bit 4 | 0 (`63`) | 0 (`63`) | 0 |

eSpDR-Kodierung des 9-bit-Codes, nur als Lesart dieser Bytes: `0x62:1` plus 256, wenn `0x62:2[4]` gesetzt ist. `0x88` hat Bit 4 gelöscht. Der Code geht von 220 auf 224. `0x48` hat Bit 6 gesetzt, vor und nach dem Aufruf. Der Manual-Halt stand also schon auf der 2412-Basis.

`0x62:12[3:2]` ist vor und nach dem Aufruf 0. Beide Endpunkte liegen in dem Fenster, das eSpDR akzeptiert. `0x62:7[1]` ist vor und nach dem Aufruf schon 1 (`0x03`). Eine Completion-Flanke ist nicht abgetastet. `0x62:0` bleibt `a8`. Ein Kalibrier-Puls innerhalb des Aufrufs kann vorbeigegangen sein. Er ist nicht gesehen.

Boot 8 liest `0x67` als `20` statt `1f`. Der Cap-Schritt `dc` → `e0` ist dort derselbe. `0x67` bleibt der RX-Filter.

Produkt-Boot, erster Befehl `PLLPROBE product 2412`: `edge=0`, die `post_*`-Felder sind ungelesen und ihre Nullen sind keine Messung. `base=1`, `pre_w=306666`, `pre62e=a8,dc,88,48`. Die Schlusslesung nach Pbus bleibt `W=306666` und `s62e=a8,dc,88,48`. Das ist dieselbe Basis wie `pre_*` der Offset-Boots.

Kein Boot lieferte das SDM-Leerbild `000000`.

## BOOT MATRIX

| Boot | Befehl | pre_W | post_W | `0x62:1` vor → nach | leer |
| --- | --- | --- | --- | --- | --- |
| 1–7 | offset 2405 | `306666` | `302aaa` | `dc` → `e0` | nein |
| 8 | offset 2405 | `306666` | `302aaa` | `dc` → `e0` | nein, `0x67=20` |
| 9 | product 2412 | `306666` | ungelesen | `dc`, nach Pbus weiter `dc` | nein |

## CAP-CODE RESULT

`PROVEN_CHANGED`

Acht von acht Boots ändern `0x62:1` von `dc` nach `e0`. `0x62:0`, `:2`, `:7`, `:11` und `:12` bleiben auf den abgetasteten Endpunkten gleich. Die Hypothese, der 2412-Code bleibe nach dem Offset-Aufruf stehen, trifft auf diesen Lauf nicht zu.

## CALIBRATION RESULT

`CALIBRATION_OBSERVED`

Beobachtet ist die reproduzierbare Änderung des Kondensator-Low-Bytes. Nicht beobachtet sind der 512er-Durchlauf, ein Wechsel von `0x62:7[1]` und ein Puls auf `0x62:0`. Daraus folgt kein Satz der Form „die PLL ist gelockt“. Es gibt einen reproduzierbaren anderen Code im Register, das eSpDR als Kondensator-Low-Byte beschreibt. Ob der ROM-Pfad dafür denselben Sweep benutzt, ist `UNKNOWN`.

## Q1

Ruft `set_rf_freq_offset()` selbst eine RFPLL-/VCO-Kalibrierung auf?

`STRONGLY_SUPPORTED` für die engere Aussage: der Aufruf `set_rf_freq_offset(0, 2405, 0)` ändert auf diesem Chip das Byte `0x62:1` von `dc` nach `e0`, zusammen mit `W` von `306666` nach `302aaa`, in 8 von 8 Boots. Der Anwendungscode schreibt dieses Byte nicht.

`UNKNOWN`, ob das die eSpDR-Sequenz ist (Restart, Poll auf `0x62:7[1]`, 512 Codes, Mitte des Fensters). Die Endpunkte allein zeigen den Sweep nicht. Aus dem Funktionsnamen im älteren PHY-Bericht wird nichts geschlossen.

## Q2

Welchen VCO-Capacitor-Arbeitspunkt verwendet der ROM-Pfad gegenüber eSpDR?

2412-Basis, unmittelbar nach `set_chanfreq(2412, 0)`: Low-Byte `dc`, `0x62:2=88`, eSpDR-Lesart 220, Manual-Bit in `0x62:11` gesetzt.

Nach `set_rf_freq_offset(0, 2405, 0)`: Low-Byte `e0`, `0x62:2` unverändert, eSpDR-Lesart 224, Manual-Bit weiter gesetzt.

eSpDR-Off-Grid 2405, erwarteter Code: `UNKNOWN`. Der Algorithmus wählt die Mitte des längsten gültigen Intervalls auf dem jeweiligen Chip. eSpDR lief hier nicht. Eine Tabellenzahl für 2405 gibt es nicht.

Die Bytes waren in 8 von 8 Boots lesbar. `UNKNOWN — readback insufficient` trifft auf diesen Lauf nicht zu.

## Q3

Welcher Schritt der eSpDR-Kette fehlt im Produktpfad nachweislich?

| Schritt | Offener Produkt- und esp-sdr-S3-Quelltext | Auf diesem Silizium |
| --- | --- | --- |
| W schreiben | im Quelltext nicht vorhanden, der ROM-Aufruf hinterlässt `306666` bzw. `302aaa` | Bytes vorhanden |
| Kalibrier-Restart `0x62:0` | im Quelltext nicht vorhanden | `UNKNOWN`, Endpunkt bleibt `a8` |
| Completion `0x62:7[1]` | im Quelltext nicht gepollt | Flanke `UNKNOWN`, Bit schon 1 |
| Spannungsfenster `0x62:12[3:2]` | im Quelltext nicht gelesen | beide Endpunkte schon 0, Sweep nicht gesehen |
| Kondensatorauswahl | im Quelltext nicht vorhanden | Low-Byte wechselt 220 → 224 |
| eSpDR-`tune_pll` nach dem Offset | fehlt | der ROM-Aufruf selbst ändert das Byte |

Nachweislich fehlt der offene 512er-Scan im Quelltext von esp-iq und von esp-sdr S3. Nachweislich fehlt er nicht als Behauptung über das Silizium: das Low-Byte ändert sich. Zu sagen, der ROM-Pfad kalibriere nicht, wäre mehr, als die Endpunkte hergeben.

## STATIC FLOW

esp-sdr `3ab3b65` / eSpDR `f279bf8`:

```
requested RF
   ↓  eSpDR: lo_plan, FACT dieses Planers
   ↓  esp-sdr S3: rx_lo_plan, für 2405 mhz=2405 offset_khz=0, FACT
set_chanfreq(2412) auf dem Off-Grid-Pfad, FACT von s3_tune
   ↓
eSpDR schreibt W nach 0x63, FACT von tune_pll
esp-sdr überlässt W dem ROM-Aufruf set_rf_freq_offset, FACT des Quelltexts
   ↓
eSpDR: Restart, Poll 0x62:7[1], 512 Codes, Fenster 0x62:12[3:2]==0, Mitte, FACT von tune_pll
esp-sdr S3: kein solcher Scan im Quelltext, FACT
   ↓
RX, CKGEN, Pbus
```

ESP32.esp-iq, Lab-Pfad:

```
PLLPROBE offset 2405
   ↓  FACT
set_chanfreq(2412, 0)
   ↓  OBSERVED: W=306666, Cap-Lesart 220, Manual-Bit gesetzt
set_rf_freq_offset(0, 2405, 0)
   ↓  OBSERVED: W=302aaa, Cap-Lesart 224
   ↓  UNKNOWN: ob dazwischen der 512er-Scan lief
Pbus, 3 ms, AGC
   ↓  OBSERVED: W und 0x62:1 bleiben auf dem Nach-Wert
CAP16 auf dem Produktpfad ruft den Offset nicht auf, FACT
```

Der Produkt-`CAP16` für ein Label 2405 bleibt bei `set_chanfreq(2405)` und damit, nach dem älteren Befund, auf dem 2412-Wort. Dieser Lauf hat `set_chanfreq(2405)` nicht erneut gemessen.

## CLASSIFICATION

- FACT: acht Boots, `W` `306666` → `302aaa`, `0x62:1` `dc` → `e0`, übrige genannten `0x62`-Endpunkte gleich. Produkt-Boot `W=306666`, Cap-Lesart 220.
- FACT: eSpDR scannt 512 Kondensatorcodes und schreibt sie nach `0x62:1` und `0x62:2[4]`. Das ist kein Spannungs-DAC.
- FACT: esp-iq und esp-sdr S3 enthalten diesen Scan nicht. Sie rufen die ROM-Funktion auf.
- STRONGLY_SUPPORTED: der ROM-Aufruf aktualisiert das Kondensator-Low-Byte und nicht nur `W`.
- INFERENCE: 224 ist der von einer Kalibrierung gewählte Arbeitspunkt. Dafür fehlt der Sweep.
- HYPOTHESIS, zurückgestuft: der VCO-Code der 2412-Basis bleibe nach dem Offset stehen und erkläre einen tauben 2405-Pfad. Auf diesen acht Boots bleibt er nicht stehen.
- UNKNOWN: absolute HF in Hertz, ob 224 der Mittelpunkt eines gültigen Intervalls ist, der eSpDR-Code auf diesem Chip, ein Lock-Bit.
- REJECTED: `302aaa` ist eine gemessene LO-Frequenz von 2405 MHz.
- REJECTED: `0x62:7[1]` oder `0x62:12[3:2]` wurde hier als Lock gelesen.
- REJECTED: die `post_*`-Nullen des Produkt-Boots sind eine Messung. `edge=0`.
- REJECTED: die 2H-Nullen beweisen einen tauben RX. Diese Captures haben keinen Cap-Code, und der hier gemessene Code wechselt.

## DECISION GATE

A. Die Cap-Lage ändert sich reproduzierbar, und `W` wechselt `306666` → `302aaa`. Die Hypothese „keine sichtbare Neukalibrierung“ ist für `0x62:1` zurückgestuft.

Nächster Schritt ist eine Luftmessung bei diesem reproduzierbaren Registerbild, gegen eine Quelle, die nicht dieselbe ESP-PHY ist. Ein Generator oder ein anderes Referenz-SDR ist hier nicht angeschlossen. Der Haus-Access-Point ist der einzige fremde Sender, der ohne neue Suche und ohne `.88` erreichbar ist. Sein Kanal ist ein Nennwert. Ein Treffer läge auf Megahertz-Skala, nicht auf der Bin-Breite von 3906 Hz.

B und C treten nicht ein. Es wird keine eSpDR-Kalibriersequenz in die Firmware übernommen. `RFPLL_STATE_READBACK` ist für diesen Lauf nicht `UNKNOWN`.
