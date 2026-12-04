# Ein Offset-Tune, acht Dumps, Firmware 0.3.7 auf .89

`.88` ist nicht geöffnet. Produkt-`CAP16` ist unverändert. `302aaa` bleibt das Modellwort. Zigbee-Empfang bleibt `NOT_PROVEN`.

## AUFBAU

Empfänger `.89`, `/dev/ttyACM1`, Serial `54CE025095`, MAC `68:b6:b3:2b:c5:68`, Firmware 0.3.7. Der Befehl `PLLHOLD` stimmt einmal ab und ruft danach nur `dump_once`. Zwischen den Dumps liegen 80 ms. `set_chanfreq` und `set_rf_freq_offset` laufen in dieser Lücke nicht. WLAN wird erst nach dem achten Dump neu gestartet.

Sender: Classic ESP32, `/dev/ttyUSB0`, Serial `0258691B`, SoftAP `espiq-lab-tx`, Kanal 1, Flood an. Der Port blieb offen. Am Ende der Reihe meldete der Sender `on=1`, `flood=1`.

Aufnahme: N=16380, Rate 6, 16 MS/s, Hann, `I=int8`, `Q=-int8`. Laut ist eine Aufnahme ab RMS 25,943, derselbe Schnitt wie in `AIR-HOLD.md`. DC-Bild: laut und mindestens die Hälfte der Leistung in ±2 MHz. Oberes Bild: laut, unter 0,20 in ±2 MHz und mindestens 0,40 in +4…+8 MHz.

## ERGEBNIS

Eine Abstimmung, Offset 2405. Kante `306666` / Cap 220 nach `302aaa` / Cap 224. `edge=1`. Danach `w=302aaa`, `r63_0=17`, `r62_1=e0`, `r62_2=88`, `r62_7=03`, `r62_12=00`. Kein Leerbild.

| i | Bild | RMS | Peak | ±2 MHz | +4…+8 MHz | W | Cap |
| --- | --- | ---: | ---: | ---: | ---: | --- | ---: |
| 0 | leise | 11,4 | −0,923 MHz | 0,254 | 0,223 | `302aaa` | 224 |
| 1 | DC | 69,8 | −0,002 MHz | 0,989 | 0,003 | `302aaa` | 224 |
| 2 | DC | 89,8 | +0,001 MHz | 0,875 | 0,063 | `302aaa` | 224 |
| 3 | DC | 71,4 | −0,002 MHz | 0,989 | 0,003 | `302aaa` | 224 |
| 4 | DC | 68,8 | +0,002 MHz | 0,989 | 0,003 | `302aaa` | 224 |
| 5 | DC | 66,5 | +0,002 MHz | 0,989 | 0,004 | `302aaa` | 224 |
| 6 | DC | 66,5 | +0,002 MHz | 0,990 | 0,003 | `302aaa` | 224 |
| 7 | DC | 78,9 | −0,008 MHz | 0,962 | 0,012 | `302aaa` | 224 |

Acht von acht CRC-gültig, keiner eine konstante Schiene. Sieben laute Dumps sind das DC-Bild. Keiner ist das obere Bild. Die leise Aufnahme liegt auf dem bekannten festen Bin nahe −0,92 MHz. Registerwort und Cap-Byte sind über alle acht Dumps gleich.

## WAS DAS HEISST

In diesem einen Tune bleibt das laute Bild das DC-Bild. Der Wechsel, den die früheren Reihen bei gleicher Registerzeile zwischen DC und oberem Rand gesehen haben, liegt zwischen den Abstimmungen. Er liegt nicht in den 80-ms-Abständen nach dieser Abstimmung.

Das sagt nicht, dass jeder Offset-Tune das DC-Bild wählt. Es sagt, dass dieser Tune eines gewählt und gehalten hat. Eine absolute LO-Frequenz ist daraus nicht ablesbar. Der SoftAP ist kein kalibrierter Sender.

Rohwerte: `pllhold.json`. Ein zweiter Tune derselben Art steht in `PLLHOLD-2.md`.
