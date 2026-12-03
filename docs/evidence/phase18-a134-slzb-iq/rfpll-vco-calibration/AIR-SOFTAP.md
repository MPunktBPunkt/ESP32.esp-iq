# Luftprobe SoftAP Kanal 1, FW 0.3.5 auf .89

## STATUS

Der Produktpfad legt das nominelle 2412-MHz-Signal nahe an DC. Der Offset-Pfad tut das in der einen starken Aufnahme nicht. Eine LO-Frequenz von 2405 MHz ist damit nicht belegt.

`302aaa` bleibt das Modellwort. Zigbee-Empfang bleibt `NOT_PROVEN`.

## QUESTION

Liegt die Energie eines fremden Senders auf nominell 2412 MHz nach `set_rf_freq_offset(0, 2405, 0)` etwa 7 MHz höher im Basisband als nach `set_chanfreq(2412)`?

## STIMULUS

Classic ESP32, nicht S3, `/dev/ttyUSB0`, USB-Serial `0258691B`, Firmware `lab/softap-rf-source`. SSID `espiq-lab-tx`, MAC `C8:C9:A3:CB:7B:09`.

Der Port blieb während der Aufnahmen offen. Belegt vor den Captures: `STATUS on=1 ch=1 freq_mhz=2412 flood=1`. Danach `OFF`, Antwort `on=0`. OFDM und UDP-Bursts, kein Dauerton, keine kalibrierte Frequenz.

`.88` wurde nicht geöffnet und nicht geflasht. Empfänger ist `.89`, `/dev/ttyACM1`, Serial `54CE025095`, Firmware 0.3.5. `PLLCAP`, N=16380, Rate 6, 16 MS/s, Fenster 1,024 ms. Dekodierung `I = int8`, `Q = -int8`, Hann-FFT. Die Cap-Bytes wurden in diesen Captures nicht mitgelesen. Der Registerbefund steht in `REPORT.md` und `probe.json`.

Eine frühere Datei `air-softap.json` ist ungültig. Dort hat das Schließen von `/dev/ttyUSB0` den Sender neu gestartet, und `setup()` schaltet den Access Point aus. Die Zahlen dort sind kein ON/OFF-Vergleich.

## A PRIORI

Median der gültigen ON-Captures:

- Anteil −2…+2 MHz auf dem Produktpfad größer als auf dem Offset-Pfad
- Anteil +5…+7,5 MHz auf dem Offset-Pfad größer als auf dem Produktpfad
- Median-RMS jedes ON-Satzes größer als der Median-RMS desselben Pfads bei OFF

Ein flaches Spektrum hätte im 16-MHz-Band etwa 0,25 im ±2-MHz-Fenster und etwa 0,16 in jedem 2,5-MHz-Randfenster.

## MEASUREMENTS

Gültige Captures, Incomplete ausgelassen. Rohwerte in `air-softap-held.json`.

| Satz | n gültig | Median RMS | Median −2…+2 | Median +5…+7,5 | Median −7,5…−5 |
| --- | --- | --- | --- | --- | --- |
| ON product 2412 | 6 | 38,5 | 0,703 | 0,046 | 0,040 |
| ON offset 2405 | 6 | 13,7 | 0,240 | 0,202 | 0,206 |
| OFF product | 3 | 18,5 | 0,227 | 0,190 | 0,162 |
| OFF offset | 3 | 12,9 | 0,247 | 0,173 | 0,206 |

Drei Produkt-Captures liegen klar über dem OFF-Maximum von 20: RMS 88, 56 und 81. Dort liegt der Anteil −2…+2 MHz bei 0,984, 0,984 und 0,984. Die beiden Randfenster bleiben unter 0,005.

Auf dem Offset-Pfad liegt eine Aufnahme bei RMS 45, über dem OFF-Maximum von 18. Anteil −2…+2 MHz dort 0,032, +5…+7,5 MHz 0,317, −7,5…−5 MHz 0,205. Eine zweite liegt bei RMS 26 mit 0,146 / 0,232 / 0,201. Die übrigen Offset-ON-Aufnahmen bleiben im OFF-RMS und sind spektral flach. Diese Trennung an dem OFF-Maximum ist nachträglich. Die vorab festgelegte Größe ist der Median.

## INTERPRETATION

### FACT

- Der SoftAP war während der gültigen Serie an, Kanal 1, Flood an, und wurde danach ausgeschaltet.
- Die drei starken Produkt-Aufnahmen tragen 98 % der FFT-Leistung in ±2 MHz.
- Der Median erfüllt die beiden Bandvergleiche: 0,703 > 0,240 und 0,202 > 0,046.
- Der Produkt-RMS-Median liegt über dem OFF-Median, 38 gegen 18.
- Der Offset-RMS-Median liegt bei 13,7 gegen 12,9 OFF. Der Unterschied ist klein.
- In der einen starken Offset-Aufnahme ist ±2 MHz fast leer, und das positive Randfenster ist größer als das negative, 0,32 gegen 0,21.

### INFERENCE

- `set_chanfreq(2412)` auf diesem Boot sieht den nominellen 2412-MHz-Sender bei Basisband nahe 0. Das passt zum bekannten Parken auf Kanal 1.
- Dieselbe Senderlage ist auf dem Offset-Pfad in der starken Aufnahme nicht bei DC. Das Spektrum ist dorthin nicht nur flach verschoben: ein einzelner Burst trägt mehr Leistung bei +5…+7,5 MHz als bei −2…+2 MHz.

### HYPOTHESIS

- Die Differenz entspricht den früher gemessenen etwa 7 MHz. Dafür ist eine OFDM-Breite von 20 MHz in einem 1-ms-Fenster und ein einzelner starker Offset-Burst zu wenig. Das negative Fenster ist nicht leer.

### UNKNOWN

- Absolute LO-Frequenz in Hertz.
- Ob die Aufnahme mit RMS 45 denselben Kondensatorcode 224 trug. Die Bytes wurden dabei nicht gelesen.
- Ob die flachen Offset-Aufnahmen den Burst verfehlt haben oder der Pfad dort leise war.

### REJECTED

- Diese Probe belegt LO = 2405 MHz.
- Der Median der Offset-Ränder allein ist ein +7-MHz-Lobe. Positives und negatives Fenster liegen im Median gleich, 0,202 und 0,206, also nahe an einem flachen Spektrum.
- `air-softap.json` ist eine Messung mit eingeschaltetem Sender.

## CONCLUSION

Der Produktpfad empfängt den Kanal-1-SoftAP nahe DC. Der Offset-Pfad empfängt ihn dort nicht, soweit die eine starke Aufnahme reicht, und zeigt in ihr mehr Leistung am oberen Rand als bei DC. Das ist mit einer Verschiebung um einige Megahertz verträglich und legt die Empfangsfrequenz nicht auf 2405 MHz fest. Der Cap-Befund aus den acht Boots bleibt davon unberührt: `0x62:1` wechselt von `dc` nach `e0`.
