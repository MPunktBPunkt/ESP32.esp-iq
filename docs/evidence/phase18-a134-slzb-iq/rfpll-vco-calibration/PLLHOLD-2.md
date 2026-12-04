# Zweiter Offset-Tune, acht Dumps, Firmware 0.3.7 auf .89

Gleicher Befehl wie `PLLHOLD.md`, neuer Boot. `.88` ist nicht geöffnet. Produkt-`CAP16` ist unverändert. `302aaa` bleibt das Modellwort. Zigbee-Empfang bleibt `NOT_PROVEN`.

## AUFBAU

Empfänger `.89`, `/dev/ttyACM1`, Serial `54CE025095`, Firmware 0.3.7. `PLLHOLD offset 8 16380 6 2405`. Ein Tune, danach nur `dump_once`, 80 ms Abstand, kein neues `set_chanfreq` und kein neues `set_rf_freq_offset`.

Sender: Classic ESP32, `/dev/ttyUSB0`, Serial `0258691B`, SoftAP `espiq-lab-tx`, Kanal 1, Flood an. Der Port blieb offen. Am Ende `on=1`, `flood=1`. Lauf `2026-12-04T11:47:13Z` bis `11:47:41Z`.

Laut ab RMS 25,943. DC-Bild: laut und mindestens die Hälfte der Leistung in ±2 MHz. Oberes Bild: laut, unter 0,20 in ±2 MHz und mindestens 0,40 in +4…+8 MHz.

## ERGEBNIS

Kante `306666` / Cap 220 nach `302aaa` / Cap 224. `edge=1`. Danach `w=302aaa`, `r63_0=17`, `r62_1=e0`, `r62_2=88`, `r62_7=03`, `r62_12=00`. Kein Leerbild.

| i | Bild | RMS | Peak | ±2 MHz | +4…+8 MHz | W | Cap |
| --- | --- | ---: | ---: | ---: | ---: | --- | ---: |
| 0 | leise | 13,0 | −0,923 MHz | 0,247 | 0,237 | `302aaa` | 224 |
| 1 | DC | 88,2 | −0,006 MHz | 0,980 | 0,006 | `302aaa` | 224 |
| 2 | DC | 71,5 | +0,002 MHz | 0,991 | 0,003 | `302aaa` | 224 |
| 3 | DC | 67,9 | −0,002 MHz | 0,989 | 0,004 | `302aaa` | 224 |
| 4 | DC | 75,8 | −0,002 MHz | 0,990 | 0,003 | `302aaa` | 224 |
| 5 | DC | 75,8 | +0,002 MHz | 0,989 | 0,004 | `302aaa` | 224 |
| 6 | DC | 88,4 | +0,006 MHz | 0,980 | 0,006 | `302aaa` | 224 |
| 7 | DC | 80,6 | +0,002 MHz | 0,989 | 0,003 | `302aaa` | 224 |

Acht von acht CRC-gültig, keine konstante Schiene. Sieben laute Dumps sind das DC-Bild. Keiner ist das obere Bild. Die leise Aufnahme liegt wieder auf dem Bin bei −0,923 MHz. Wort und Cap bleiben über alle acht Dumps gleich.

## WAS DAS HEISST

Zwei aufeinanderfolgende Offset-Tunes auf dieser Firmware haben das DC-Bild gehalten. Der zweite Tune hat das obere Bild nicht gewählt. Zusammen mit dem ersten Lauf sind das vierzehn laute Dumps in zwei Tunes, alle DC, bei demselben Wort `302aaa` und Cap 224.

Das hebt den Befund der früheren Reihen nicht auf. Dort lagen DC-Bild und oberes Bild unter derselben Registerzeile, aber jeder Dump war ein neuer Tune. Diese zwei Tunes zeigen nur, dass ein Tune sein Bild hält und dass diese beiden das DC-Bild waren. Sie zeigen nicht, dass jeder künftige Offset-Tune das DC-Bild wählt. Eine LO-Frequenz ist daraus nicht ablesbar.

Rohwerte: `pllhold-2.json`. Der erste Lauf bleibt `PLLHOLD.md`.
