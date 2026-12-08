# Stand, RF-Empfang auf .89, 2026-12-04

`.89` läuft nach dem Tune-Trace mit Firmware 0.3.8. Die PLLHOLD-Reihen davor sind Firmware 0.3.7, die Luftreihen davor 0.3.6. `.88` ist nicht geöffnet und nicht geflasht. Produkt-`CAP16` ruft `set_rf_freq_offset` nicht auf. Zigbee-Empfang bleibt `NOT_PROVEN`.

## STATUS

Ein Basisband-Spektrum lässt sich aufnehmen und im Labor aus dem CAP16-Dump zeichnen. Die Weboberfläche zeigt es nicht. Sicher ist das Bild nur auf dem Produktpfad und nur in den Aufnahmen, die den Senderburst treffen. Ein Empfang bei 2405 MHz ist nicht belegt. Der Offset-Pfad ist nicht reproduzierbar ein verschobenes Luftsignal.

## WAS STEHT

Empfänger `.89`, `/dev/ttyACM1`, Serial `54CE025095`, MAC `68:b6:b3:2b:c5:68`. Sender für die Luftreihen: Classic ESP32, `/dev/ttyUSB0`, Serial `0258691B`, SoftAP `espiq-lab-tx`, Kanal 1. Der Port muss offen bleiben, sonst schaltet `setup()` den Access Point aus.

Aufnahme: `PLLCAP`, N=16380, Rate 6, 16 MS/s, Fenster 1,02375 ms, Hann, `I=int8`, `Q=-int8`, Binbreite 977 Hz. CAP16 ist das 8+8-Format. 16 MS/s ist der Rate-Code, nicht der Name des Formats.

Register, gültige Aufnahmen der gehaltenen Reihe `AIR-HOLD.md`, Lauf 2026-12-04T06:06:18Z:

| Pfad | n | W | Cap | Kante |
| --- | --- | --- | --- | --- |
| Produkt | 28 von 30 | `306666` | 220 (`dc`) | `edge=0`, `post_*` ungelesen |
| Offset | 26 von 30 | `302aaa` | 224 (`e0`) | 220 → 224, `306666` → `302aaa` |

`0x62:2=88`, `0x62:7=03`, `0x62:11=48`, `0x62:12=00` auf beiden Pfaden. `0x62:12[3:2]` ist 0 und `0x62:7[1]` ist 1. Das ist das Fenster, das eSpDR als 0 akzeptiert. Es ist kein Lock auf eine angeforderte Hertz-Zahl. CKGEN `0x65:0` Bit 4 ist auf den gemessenen 2,4-GHz-Zeilen gelöscht. Der 5/6-Modus erklärt die Bandbreite nicht.

`set_chanfreq(2405)` schreibt auf diesem Chip das 2412-Wort `306666`. Die ROM-Trunkierung für nominell 2405 MHz ist `302aaa`. eSpDR rundet auf `302aab`. `302aaa` bleibt das Modellwort.

Zwei Produkt-Aufnahmen, Index 9 und 26, tragen 0,995 und 0,988 der Leistung in ±2 MHz. Der Peak liegt einen beziehungsweise zwei Bins neben der Mitte. Das ist das Kanal-1-Signal relativ zum geparkten LO.

Ein früherer CW, FW 0.3.2, N=4096, Bin 3906,25 Hz: TX `FREQ 2412` plus ein +500-kHz-Ton. Produkt-Peak +507812,5 Hz, Offset-Peak +7503906,25 Hz, Differenz ein Bin unter 7 MHz. Der untere Peak ist der Ton. Die Register nach diesem Offset-Aufruf waren das Leerbild `000000`, nicht `302aaa`. Quelle: `pll-probe/REPORT.md`.

## PROBLEM

Dieselbe Offset-Registerzeile liefert zwei Luftbilder. In `AIR-HOLD.md` liegen die vier höchsten Offset-RMS-Werte, Index 12, 25, 28 und 30, bei 0,793 bis 0,999 in ±2 MHz. Vier andere, Index 2, 7, 18 und 20, liegen bei 0,487 bis 0,527 in +4…+8 MHz und unter 0,09 in ±2 MHz. Alle acht tragen `302aaa` und Cap 224. Der Median-Peak der zwölf signalhaltigen Offset-Aufnahmen ist −0,46 MHz, der Schwerpunkt-Median +1 kHz. Die vorab festgelegten Gates H1 bis H4 sind nicht erfüllt.

Der SoftAP füllt das kurze Fenster nur manchmal. Von 30 Produkt-Aufnahmen sind sechs über der festgelegten RMS-Schwelle 25,943, und nur zwei davon sind das saubere DC-Bild. Leise Aufnahmen haben den Peak oft auf einem festen Bin, Produkt −7,921 MHz, Offset −0,921 MHz. Das ist kein Abbild des Senders.

Jeder `PLLCAP` stimmt neu ab. `CAP16` und `CAP16NW` gehen über `prepare_rx` und damit über `set_chanfreq`. Es gibt keinen Befehl, der einmal den Offset setzt und danach mehrere Dumps ohne neue Abstimmung nimmt. Die zwei Bilder lassen sich so nicht einer Abstimmung oder der Zeit danach zuordnen.

Eine absolute Hertz-Referenz ist nicht angeschlossen. Der Dauerstrich von FW 0.3.2 lief auf `.89`. `.89` ist jetzt der Empfänger. `.88` bleibt für diese Tests zu. Der Classic-ESP32 ist ein SoftAP, kein referenzierter CW.

Fünf Aufnahmen der gehaltenen Reihe lieferten `ERR incomplete` und `W=000000`. Eine Offset-Aufnahme lieferte keine Registerzeile. `000000` ist das Leerbild, kein PLL-Wort.

## WAS FOLGT DARUS NICHT

- Cap 224 oder `302aaa` ist eine gemessene Frequenz von 2405 MHz.
- Der Offset-Pfad verschiebt das Luftsignal reproduzierbar um etwa 7 MHz.
- Der 512er-Cap-Scan von eSpDR ist auf diesem Silizium abgetastet. Beobachtet sind die Endpunkte 220 und 224. Im PHY-Blob heißt eine Funktion `rfpll_cap_init_cal`. Der Durchlauf ist nicht gesehen.
- Ein eSpDR-Sweep, eine Zigbee-Suche, ein 1-MHz-`FREQ`-Raster, weitere ROM-Zerlegung oder ein Tausch auf `.88`.
- Die digitale BBPLL, 320 oder 480 MHz, ist die 2,4-GHz-RFPLL. Espressif veröffentlicht für `0x62`, `0x63`, `0x65` und `0x67` keine TRM-Feldkarte.

## OFFEN

Absolute LO-Frequenz. Warum einzelne Lesungen `000000` sind.

Zwei Offset-Tunes auf Firmware 0.3.7, jeweils acht Dumps ohne neuen `set_chanfreq` und ohne `set_rf_freq_offset`, haben je sieben laute Dumps im DC-Bild geliefert. Das obere Bild ist in keinem der beiden Tunes erschienen. Wort `302aaa` und Cap 224 blieben innerhalb jedes Tune gleich. Der Wechsel der früheren Reihen sitzt zwischen Abstimmungen. Diese zwei Tunes haben beide das DC-Bild gewählt. Das sagt nicht, dass jeder weitere Tune dasselbe tut, und es ist keine Hertz-Aussage.

Ein einzelner Tune-Trace auf Firmware 0.3.8 hat denselben Byte-Wechsel `306666`/220 nach `302aaa`/224 während `set_rf_freq_offset(0, 2405, 0)` gesehen und danach beide CAP16 bei −2 Bins im DC-Bild gehalten. Der Schreiblog dieses einen Aufrufs enthält 13 Werte auf `0x62:1`, nicht 512. Einzelheit: `PLLTRACE.md`. Klassifikation: technology-audit A-2026-139. Dieser Log ist methodisch eingeschränkt: die Masken-Hooks hatten vier Argumente. Er ist nicht die Primärevidenz der Cap-Suche. Der korrigierte Lauf ist A-2026-185, Folge 224 abwärts bis 219, aufwärts bis 230, Ende 224.

Einzelreihen: `AIR-SOFTAP.md`, `AIR-PAIRS.md`, `AIR-HOLD.md`, `PLLHOLD.md`, `PLLHOLD-2.md`, `PLLTRACE.md`, `BOUNDARY.md`, `REPORT.md`, `pll-probe/REPORT.md`.
