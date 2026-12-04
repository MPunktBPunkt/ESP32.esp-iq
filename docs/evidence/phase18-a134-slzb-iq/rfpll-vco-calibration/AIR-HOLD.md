# Gehaltene Luftreihe, FW 0.3.6 auf .89

## STATUS

Die Entscheidungsfrage ist nicht erfüllt. H1, H2, H3 und H4 sind nicht erfüllt.

Der Offset-Pfad ist gegenüber dem Produktpfad nicht reproduzierbar als verschobenes Luftsignal erkennbar. `302aaa` bleibt das Modellwort. Zigbee-Empfang bleibt `NOT_PROVEN`. Ein eSpDR-Sweep wurde nicht eingebaut.

## QUESTION

Ist der Offset-Pfad gegenüber dem Produktpfad reproduzierbar als verschobenes Luftsignal erkennbar?

## SETUP

- Empfänger `.89`, `/dev/ttyACM1`, Serial `54CE025095`, MAC `68:b6:b3:2b:c5:68`, Firmware 0.3.6
- `PLLCAP` schreibt vor `DATA` eine Zeile `PLLCAPREG`. Der Produkt-`CAP16` ruft den Offset weiter nicht auf
- Sender: Classic ESP32, `/dev/ttyUSB0`, Serial `0258691B`, SoftAP `espiq-lab-tx`, Kanal 1, Flood an. Der Port blieb die ganze Reihe offen. Zwischen den Aufnahmen wurde nicht ausgeschaltet
- Zuerst 30 Versuche Produktpfad, dann 30 Versuche Offset-Pfad. Keine AN/AUS-Paarung. Eine ungültige Aufnahme bleibt im Log und fällt nur aus der Verteilung
- N=16380, Rate 6, 16 MS/s, Hann, `I=int8`, `Q=-int8`, Binbreite 977 Hz. Schwerpunkt über −8…+8 MHz
- Der Befehl geht erst nach `state=ready` hinaus. Ein früherer Versuch in derselben Stunde hat `PLLCAP` noch während des WLAN-Starts gesendet und keine Antwort bekommen. Der ist verworfen
- `.88` wurde nicht geöffnet und nicht geflasht
- Rohdaten: `air-hold.json`. Lauf 2026-12-04T06:06:18Z bis 2026-12-04T06:12:59Z
- Abschlusszeile des Senders: `STATUS on=1 ch=1 freq_mhz=2412 ssid=espiq-lab-tx mac=C8:C9:A3:CB:7B:09 flood=1`

Auf dem Produktpfad ist `edge=0`. Die `post_*`-Felder sind ungelesen. Der Cap-Code der Aufnahme ist `r62_1` nach Pbus. `0x62:2=88` hat Bit 4 gelöscht, der Code ist das Low-Byte.

## GATES, VOR DEM LAUF

Schwelle signalhaltig, fest aus AIR-PAIRS vor diesem Lauf: Median-RMS der 11 Offset-AN-Aufnahmen mit RMS unter 15 ist 12,971. Signalhaltig heißt gültig und RMS mindestens das Doppelte, 25,943. Die Schwelle wurde an diesem Lauf nicht neu gesetzt.

H1. Mindestens 8 signalhaltige Aufnahmen je Pfad.

H2. Produkt, nur signalhaltig: Median des Peaks innerhalb von 1,5 MHz um 0, P10…P90 dieser Peaks in −2…+2 MHz, und Median der Leistung in −2…+2 MHz mindestens 0,50.

H3. Offset, nur signalhaltig: Median in −2…+2 MHz unter 0,20, Median in +4…+8 MHz mindestens 0,40, und der obere Median über dem ±2-Median.

H4. Offset, nur signalhaltig: Median des Peaks innerhalb von 1,5 MHz um +7,0 MHz, und P10…P90 dieser Peaks in +4…+8 MHz.

Der Schwerpunkt innerhalb von 1,5 MHz um +7,0 MHz ist kein Teil von H4. AIR-PAIRS hatte im Spiegelintervall −7,5…−5 MHz schon etwa 0,20 der Leistung. Ein einseitiger +7-MHz-Satz braucht zusätzlich, dass der Spiegel-Median mindestens 0,10 unter dem oberen Median liegt.

PASS braucht H1, H2, H3 und H4.

## MEASUREMENTS

| Pfad | Versuche | gültig | ungültig | signalhaltig |
| --- | --- | --- | --- | --- |
| product | 30 | 28 | 2 | 6 |
| offset | 30 | 26 | 4 | 12 |

Ungültig:

- Produkt 3 und 5: `ERR incomplete`, `w=000000`, alle gelesenen Bytes null. `edge=0`
- Offset 22: Timeout, keine `PLLCAPREG`-Zeile
- Offset 24, 27 und 29: `ERR incomplete`, `w=000000`, Kante gelesen und beide Seiten null

Register der gültigen Aufnahmen, jede Aufnahme gleich:

| Pfad | n | W nach Pbus | `0x62:1` | Cap | `0x62:7` | `0x62:11` | `0x62:12` | Kante |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| product | 28 | `306666` | `dc` | 220 | `03` | `48` | `00` | `edge=0`, `post_*` ungelesen |
| offset | 26 | `302aaa` | `e0` | 224 | `03` | `48` | `00` | `pre` `306666`/`dc` → `post` `302aaa`/`e0` |

Verteilung, alle gültigen Aufnahmen. Frequenzen in MHz.

| Pfad | Größe | Median | Min | Max | P10 | P90 |
| --- | --- | --- | --- | --- | --- | --- |
| product | Peak | −7,921 | −7,922 | +0,002 | −7,921 | −0,761 |
| product | Schwerpunkt | −0,077 | −1,191 | +0,526 | −0,500 | +0,004 |
| product | RMS | 13,2 | 5,8 | 86,9 | 10,0 | 51,2 |
| product | −2…+2 | 0,229 | 0,164 | 0,995 | 0,211 | 0,481 |
| offset | Peak | −0,921 | −7,839 | +6,370 | −0,921 | +0,002 |
| offset | Schwerpunkt | −0,573 | −1,545 | +1,828 | −0,968 | +1,502 |
| offset | RMS | 19,6 | 11,1 | 89,9 | 12,9 | 66,5 |
| offset | −2…+2 | 0,244 | 0,033 | 0,999 | 0,064 | 0,895 |
| offset | +4…+8 | 0,226 | 0,000 | 0,527 | 0,056 | 0,502 |

Verteilung, nur signalhaltig.

| Pfad | Größe | n | Median | Min | Max | P10 | P90 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| product | Peak | 6 | −4,346 | −7,921 | +0,002 | −7,921 | +0,001 |
| product | Schwerpunkt | 6 | +0,001 | −0,235 | +0,526 | −0,196 | +0,268 |
| product | RMS | 6 | 52,6 | 27,4 | 86,9 | 29,8 | 82,3 |
| product | −2…+2 | 6 | 0,482 | 0,196 | 0,995 | 0,207 | 0,991 |
| offset | Peak | 12 | −0,460 | −7,839 | +6,370 | −0,921 | +5,649 |
| offset | Schwerpunkt | 12 | +0,001 | −1,545 | +1,828 | −0,934 | +1,794 |
| offset | RMS | 12 | 48,5 | 30,8 | 89,9 | 34,2 | 75,1 |
| offset | −2…+2 | 12 | 0,225 | 0,033 | 0,999 | 0,035 | 0,998 |
| offset | +4…+8 | 12 | 0,214 | 0,000 | 0,527 | 0,001 | 0,525 |
| offset | −7,5…−5 | 12 | 0,195 | 0,000 | 0,216 | 0,000 | 0,211 |

Signalhaltige Einzelaufnahmen:

| Pfad | Index | RMS | Peak MHz | Schwerpunkt MHz | −2…+2 | +4…+8 | +5…+7,5 | −7,5…−5 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| product | 2 | 27,4 | −7,921 | +0,010 | 0,219 | 0,294 | 0,178 | 0,159 |
| product | 9 | 86,9 | +0,001 | −0,000 | 0,995 | 0,002 | 0,001 | 0,001 |
| product | 12 | 32,2 | −0,772 | −0,158 | 0,480 | 0,072 | 0,024 | 0,025 |
| product | 24 | 56,1 | −7,921 | −0,235 | 0,484 | 0,106 | 0,062 | 0,055 |
| product | 26 | 77,6 | +0,002 | +0,001 | 0,988 | 0,005 | 0,003 | 0,002 |
| product | 29 | 49,2 | −7,921 | +0,526 | 0,196 | 0,366 | 0,233 | 0,146 |
| offset | 2 | 50,5 | −0,921 | +1,274 | 0,085 | 0,487 | 0,314 | 0,201 |
| offset | 4 | 51,2 | −0,921 | −0,721 | 0,245 | 0,227 | 0,159 | 0,216 |
| offset | 7 | 41,5 | +6,276 | +1,828 | 0,034 | 0,527 | 0,316 | 0,199 |
| offset | 12 | 89,9 | +0,001 | +0,375 | 0,793 | 0,112 | 0,067 | 0,044 |
| offset | 13 | 30,8 | −0,921 | −0,958 | 0,226 | 0,201 | 0,144 | 0,192 |
| offset | 14 | 34,1 | −0,921 | −1,545 | 0,114 | 0,140 | 0,100 | 0,104 |
| offset | 15 | 46,5 | −0,921 | −0,303 | 0,224 | 0,265 | 0,182 | 0,212 |
| offset | 18 | 34,3 | −7,839 | +1,730 | 0,043 | 0,516 | 0,310 | 0,203 |
| offset | 20 | 43,9 | +6,370 | +1,801 | 0,033 | 0,526 | 0,317 | 0,203 |
| offset | 25 | 65,1 | +0,002 | −0,000 | 0,999 | 0,000 | 0,000 | 0,000 |
| offset | 28 | 75,9 | +0,002 | +0,002 | 0,998 | 0,001 | 0,001 | 0,000 |
| offset | 30 | 67,9 | +0,002 | +0,000 | 0,997 | 0,001 | 0,001 | 0,001 |

Der Mittelwertabzug vor der FFT legt einen bei DC zentrierten Klumpen auf den Nachbarbin. +0,001 MHz und +0,002 MHz sind ein beziehungsweise zwei Bins.

## EXAMPLES

Die vorab festgelegten Beispiele sind je Pfad die gültige Aufnahme am Median-RMS und die mit dem höchsten RMS. Zusätzlich die Offset-Aufnahme, deren Peak in +4…+8 MHz liegt und die unter den signalhaltigen den höchsten Peak hat. Angegeben ist der Leistungsanteil je 1-MHz-Bin von −8 bis +8. Roh-IQ liegt nicht in der Datei.

Produkt 14, RMS 13,2, Cap 220, unter der Schwelle. Der Peak liegt auf dem Bin −7,921 MHz, die Bins sind flach:

`-8:0,13 -7:0,06 -6:0,07 -5:0,06 -4:0,04 -3:0,03 -2:0,03 -1:0,07 +0:0,05 +1:0,06 +2:0,05 +3:0,06 +4:0,07 +5:0,05 +6:0,09 +7:0,10`

Produkt 9, RMS 86,9, Cap 220, Peak +0,001 MHz, 0,995 in ±2 MHz:

`-8:0,00 -7:0,00 -6:0,00 -5:0,00 -4:0,00 -3:0,00 -2:0,00 -1:0,41 +0:0,58 +1:0,00`

Offset 11, RMS 20,7, Cap 224, unter der Schwelle, Peak −0,921 MHz, flach.

Offset 12, RMS 89,9, Cap 224, Peak +0,001 MHz, 0,793 in ±2 MHz:

`-8:0,03 -7:0,02 -6:0,01 -5:0,00 -4:0,00 -3:0,00 -2:0,00 -1:0,37 +0:0,42 +1:0,00 +2:0,01 +3:0,02 +4:0,03 +5:0,03 +6:0,03 +7:0,02`

Offset 20, RMS 43,9, Cap 224, Peak +6,370 MHz, 0,033 in ±2 MHz, 0,526 in +4…+8 MHz, 0,203 in −7,5…−5 MHz. Schwerpunkt +1,801 MHz.

## GATES, NACH DEM LAUF

| Gate | Ergebnis |
| --- | --- |
| H1 | nicht erfüllt. Produkt 6, Offset 12, verlangt 8 und 8 |
| H2 | nicht erfüllt. Signal-Peak-Median −4,346 MHz, P10 bei −7,921 MHz, ±2-Median 0,482 |
| H3 | nicht erfüllt. ±2-Median 0,225, +4…+8-Median 0,214 |
| H4 | nicht erfüllt. Signal-Peak-Median −0,460 MHz, P90 +5,649 MHz liegt in der oberen Bande, P10 nicht |
| Schwerpunkt um +7 MHz | nicht erfüllt. Offset-Signal-Median +0,001 MHz |
| Spiegel 0,10 unter der oberen Bande | nicht erfüllt. Spiegel-Median 0,195, oberer Median 0,214 |
| PASS | nein |

## INTERPRETATION

### FACT

- Der Sender blieb von der ersten Armierung bis zur Abschlusszeile auf Kanal 1, `on=1`, Flood an.
- 28 von 28 gültigen Produkt-Aufnahmen stehen auf `306666` und Cap 220. 26 von 26 gültigen Offset-Aufnahmen stehen auf `302aaa` und Cap 224, mit der Kante 220 → 224.
- Die leisen Offset-Aufnahmen tragen Cap 224. Ein stehengebliebener 2412-Code ist in den gültigen Offset-Aufnahmen nicht vorhanden.
- H1 bis H4 sind nicht erfüllt. Die vorab festgelegte Frage ist mit Nein beantwortet.
- Zwei Produkt-Aufnahmen, Index 9 und 26, tragen 0,995 und 0,988 in ±2 MHz, Peaks bei +1 kHz und +2 kHz, Cap 220.
- Vier Offset-Aufnahmen, Index 12, 25, 28 und 30, tragen 0,793 bis 0,999 in ±2 MHz bei Cap 224. Ihre Peaks liegen bei +1 kHz oder +2 kHz. Das sind die vier höchsten Offset-RMS-Werte dieser Reihe.
- Vier Offset-Aufnahmen, Index 2, 7, 18 und 20, tragen 0,487 bis 0,527 in +4…+8 MHz und 0,033 bis 0,085 in ±2 MHz, ebenfalls Cap 224. Zwei davon haben den Peak bei +6,276 MHz und +6,370 MHz. Ihr Spiegelanteil liegt bei 0,20. Ihre Schwerpunkte liegen bei +1,27 MHz bis +1,83 MHz.
- Viele leise Aufnahmen haben den Peak auf einem festen Bin: Produkt −7,921 MHz, Offset −0,921 MHz. Dieselben Bins gewinnen auch in signalhaltigen Aufnahmen, deren Bandleistung flach bleibt.

### INFERENCE

- Der wiederkehrende Einzelbin ist kein Abbild des SoftAP. Er gewinnt, wenn keine schmale Konzentration da ist.
- Dieselbe Registerlage `302aaa` / Cap 224 trägt in diesem Lauf sowohl ein DC-Bild als auch ein Bild am oberen Rand. Der Cap-Code trennt die beiden Bilder nicht.
- Eine stabile Verschiebung um etwa +7 MHz ist aus dem Median nicht ableitbar. Auch die vier Randaufnahmen haben den Schwerpunkt bei etwa +1,7 MHz, nicht bei +7 MHz.

### HYPOTHESIS

- Der SoftAP-Flood ist bursthaft. Ein Teil der leisen Aufnahmen hat den Burst verfehlt. Das erklärt nicht, warum laute Offset-Aufnahmen unter demselben Cap-Code einmal bei DC und einmal am oberen Rand liegen.

### UNKNOWN

- Absolute LO-Frequenz.
- Ob die zwei Bilder innerhalb eines Tune-Aufrufs wechseln oder nur von Aufruf zu Aufruf.
- Warum einzelne Lesungen `000000` liefern.

### REJECTED

- Der Offset-Pfad ist in dieser Reihe reproduzierbar ein um etwa +7 MHz verschobenes Luftsignal.
- `302aaa` ist eine gemessene Frequenz von 2405 MHz.
- Cap 224 ist ein belegter optimaler VCO-Code.
- Die leisen Offset-Aufnahmen liefen noch auf Cap 220.
- `post_r62_1=00` auf dem Produktpfad ist ein Cap-Code. `edge=0`.
- Ein eSpDR-Sweep oder eine Zigbee-Suche folgt aus diesem Lauf.

## CONCLUSION

Die Paarung mit der AUS-Aufnahme ist aus der Beweisführung draußen. Der Sender blieb an, und jede gültige Aufnahme zählt. Der Offset-Pfad steht dabei reproduzierbar auf `302aaa` und Cap 224. Die Lautstärke und die spektrale Lage tun das nicht. Unter diesem einen Registerbild liegen laute Aufnahmen bei DC und laute Aufnahmen am oberen Rand. Der Median der signalhaltigen Offset-Aufnahmen liegt bei einem Peak von −0,46 MHz und einem Schwerpunkt von +1 kHz.

Der nächste sinnvolle Schritt ist nicht der eSpDR-Sweep und nicht die Zigbee-Suche. Offen ist, warum derselbe Nach-Offset-Zustand zwei Luftbilder liefert. Diese Messung trennt das nicht, weil jeder `PLLCAP` neu abstimmt.
