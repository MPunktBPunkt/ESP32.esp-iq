# Gepaarte Luftreihe, FW 0.3.6 auf .89

## STATUS

Gate B1 nicht erfüllt. Gate B2 nicht erfüllt. Gate B3 für die lesbaren Aufnahmen erfüllt: der Offset-Pfad steht bei `W=302aaa` und `0x62:1=e0`, auch in den Aufnahmen, die Energie am oberen Rand tragen.

`302aaa` bleibt das Modellwort. Zigbee-Empfang bleibt `NOT_PROVEN`. Ein eSpDR-Sweep wurde nicht eingebaut.

## QUESTION

Ist die Verschiebung des Kanal-1-SoftAP auf dem Offset-Pfad über 20 gepaarte AN/AUS-Aufnahmen reproduzierbar, und trägt jede starke Aufnahme den Cap-Code 224?

## SETUP

- Empfänger `.89`, `/dev/ttyACM1`, Serial `54CE025095`, MAC `68:b6:b3:2b:c5:68`, Firmware 0.3.6
- `PLLCAP` schreibt vor `DATA` eine Zeile `PLLCAPREG` mit `W` und `0x62:1/2/7/11/12`, dazu die Kante um `set_rf_freq_offset`. Der Produkt-`CAP16` ruft den Offset weiter nicht auf
- Sender: Classic ESP32, `/dev/ttyUSB0`, Serial `0258691B`, SoftAP Kanal 1, Flood an. Der Port blieb offen
- 20 Paare Produktpfad, danach 20 Paare Offset-Pfad. Ein Paar ist eine Aufnahme bei eingeschaltetem SoftAP und eine direkt danach bei `on=0`
- N=16380, Rate 6, 16 MS/s, Binbreite 977 Hz
- `.88` wurde nicht geöffnet und nicht geflasht
- Rohdaten: `air-pairs.json`. Laufende 2026-12-03T23:22:43Z

Auf dem Produktpfad ist `edge=0`. Die `post_*`-Felder sind ungelesen. Der Cap-Code der Aufnahme ist `r62_1` nach Pbus, nicht `post_r62_1`.

## GATES, VOR DEM LAUF

B1. Ein Treffer ist eine AN-Aufnahme, deren RMS die gepaarte AUS-Aufnahme übersteigt. Beide müssen gültig sein.

- Produkt: mindestens 8 von 20 Treffern, und der Median dieser AN-Aufnahmen in −2…+2 MHz liegt bei mindestens 0,80
- Offset: mindestens 8 von 20 Treffern, und der Median in +4…+8 MHz liegt über dem Median in −2…+2 MHz

B2. Schwerpunkt der positiven Differenz aus den Mittelwertspektren der Treffer-AN-Aufnahmen und ihrer AUS-Paare, über −8…+8 MHz.

- Produkt innerhalb von 1,5 MHz um 0
- Offset innerhalb von 1,5 MHz um +7,0 MHz

B3. Jede gültige Aufnahme hat `PLLCAPREG`. Produkt-Treffer haben `w=306666` und `r62_1=dc`. Offset-Treffer haben `w=302aaa` und `r62_1=e0`.

## MEASUREMENTS

| Pfad | Paare | gültig AN | gültig AUS | Treffer | Treffer-Median −2…+2 | +4…+8 | Differenz-Schwerpunkt |
| --- | --- | --- | --- | --- | --- | --- | --- |
| product | 20 | 19 | 14 | 5 | 0,241 | 0,285 | −153 kHz |
| offset | 20 | 19 | 6 | 3 | 0,237 | 0,245 | −239 kHz |

Register der gültigen AN-Aufnahmen:

- Produkt, 19 von 19: `w=306666`, `r62_1=dc`. Eine Aufnahme `ERR incomplete` mit `w=000000`
- Offset, 19 von 19: `edge=1`, `pre_w=306666`, `pre_r62_1=dc`, `post_w=302aaa`, `post_r62_1=e0`, nach Pbus dasselbe `e0`. Eine Aufnahme ohne Antwort

Die drei Offset-Treffer liegen bei RMS 13,0 bis 13,2 gegen AUS 12,8 bis 13,0. Ihre Spektren sind flach. Der Schwerpunkt −239 kHz kommt aus diesen drei Paaren, nicht aus den lauteren Aufnahmen. Viele lautere AN-Aufnahmen haben keine gültige AUS-Paarung, weil die AUS-Aufnahme `ERR incomplete` und `w=000000` lieferte. Sie zählen nach der festgelegten Regel nicht als Treffer.

Lautere AN-Aufnahmen, RMS über 30, nachträglich angesehen und nicht Teil des Gates:

| Pfad | Index | RMS | −2…+2 | +4…+8 | +5…+7,5 | −7,5…−5 | Register |
| --- | --- | --- | --- | --- | --- | --- | --- |
| product | 3 | 87,5 | 0,982 | 0,006 | 0,004 | 0,004 | `306666` / `dc` |
| product | 7 | 51,9 | 0,207 | 0,292 | 0,198 | 0,174 | `306666` / `dc` |
| product | 15 | 43,9 | 0,505 | 0,087 | 0,049 | 0,043 | `306666` / `dc` |
| offset | 10 | 39,1 | 0,034 | 0,523 | 0,312 | 0,206 | `302aaa` / `e0` |
| offset | 12 | 32,8 | 0,052 | 0,492 | 0,294 | 0,201 | `302aaa` / `e0` |
| offset | 18 | 30,7 | 0,071 | 0,469 | 0,285 | 0,202 | `302aaa` / `e0` |

Eine AUS-Aufnahme des Produktpfads, Index 12, trägt bei gemeldetem `on=0` trotzdem RMS 84 und 0,975 in ±2 MHz, bei `w=306666` und `r62_1=dc`. Die AN/AUS-Trennung ist damit nicht sauber.

## INTERPRETATION

### FACT

- B1 ist nicht erfüllt. 5 und 3 Treffer, die Mediane der Treffer liegen bei 0,24 und trennen ±2 MHz nicht von +4…+8 MHz.
- B2 ist für den Offset nicht erfüllt. Der festgelegte Schwerpunkt liegt bei −239 kHz, nicht bei +7 MHz. Der Produkt-Schwerpunkt −153 kHz liegt im Fenster um 0, gerechnet aus den fünf flachen Treffern.
- B3 ist für die lesbaren Aufnahmen erfüllt. 19 Offset-AN-Aufnahmen stehen auf `302aaa` und `e0`. 19 Produkt-AN-Aufnahmen stehen auf `306666` und `dc`.
- Drei Offset-AN-Aufnahmen mit RMS 31 bis 39 tragen etwa die Hälfte der Leistung in +4…+8 MHz und unter 0,08 in ±2 MHz. Alle drei haben die Kante `dc` → `e0` und `W` `306666` → `302aaa`.
- Eine Produkt-AN-Aufnahme mit RMS 88 trägt 0,982 in ±2 MHz, bei Cap-Byte `dc`.

### INFERENCE

- Wenn der Offset-Pfad in diesem Lauf laut wird, ist das nicht der 2412-Parkzustand. Das Register der Aufnahme ist der Nach-Offset-Zustand, und die Leistung liegt am oberen Rand statt bei DC.
- Die leisen Offset-Aufnahmen sind nicht durch einen stehengebliebenen Cap-Code 220 erklärt. Sie tragen bereits `e0`.

### UNKNOWN

- Absolute LO-Frequenz.
- Ob +4…+8 MHz eine stabile Verschiebung um 7 MHz ist. Drei Aufnahmen und ein nicht leeres Spiegelintervall reichen dafür nicht, und das festgelegte Gate hat sie nicht als Treffer gezählt.
- Warum die AUS-Seite oft `000000` liest und warum eine AUS-Aufnahme trotzdem das DC-Bild des Senders zeigt.

### REJECTED

- Gate B1 oder B2 ist bestanden.
- `302aaa` oder Cap 224 ist eine gemessene Frequenz von 2405 MHz.
- Die leisen Offset-Aufnahmen hatten den Cap-Code der 2412-Basis.
- `post_r62_1=00` auf dem Produktpfad ist ein Cap-Code. `edge=0`.

## CONCLUSION

Die Register kopeln jetzt an die Luftaufnahme. Der Offset-Pfad steht dabei reproduzierbar auf `302aaa` und Cap-Byte `e0`. Eine reproduzierbare, quantitative Verschiebung um etwa 7 MHz ist in den vorab festgelegten Treffern nicht nachgewiesen. Drei einzelne Offset-Aufnahmen zeigen die Randlage zusammen mit genau diesem Registerbild. Der nächste sinnvolle Schritt bleibt eine dichtere Reihe, die diese Aufnahmen nicht dadurch verliert, dass die gepaarte AUS-Aufnahme fehlschlägt. Ein eSpDR-Sweep und eine Zigbee-Suche folgen daraus nicht.
