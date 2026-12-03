# Reanalyse BB ≈ −7 MHz, vorhandene 2G/2H-Rohdaten

## STATUS

FAIL gegen das Erfolgskriterium. Kein reproduzierbarer TX-Überschuss im Band −8…−6 MHz gegenüber IDLE.

Keine neue Firmware, kein Flash, kein RFPLL-Tuning. Dekodierung `I = int8(b0)`, `Q = -int8(b1)`, Hann-FFT, NFFT 8192, Fs 16 MS/s, wie in den Sidecars.

## QUESTION

Liegt in den vorhandenen Captures mit Label LO2403/LO2407 ein 802.15.4-artiger Überschuss bei BB ≈ −7 MHz, wenn man den Produkt-LO als 2412 MHz annimmt?

## FORMULA CHECK

`LO = 960 + 30 × W / 65536` liefert rechnerisch:

| W | MHz |
| --- | --- |
| `306666` | 2411.999817 |
| `313bbb` | 2436.999664 |
| `321111` | 2461.999969 |
| `302aaa` | 2404.999695 |

Das ist Arithmetik. Sie ersetzt keine externe Frequenzmessung der alten Captures. Diese Rohdaten enthalten kein W.

## DATA

| Satz | TX | IDLE | Rolle |
| --- | --- | --- | --- |
| 2H LO2403 | 29 Klasse A | 30 | MAC-Fenster-Überlapp, aus `phase2h_analysis_lo2403.json` |
| 2H LO2407 | 14 Klasse A | 15 | gleich |
| 2G LO2403 | 200 | 100 | Dateiname TX/IDLE |
| 2G LO2407 | 200 | 100 | Dateiname TX/IDLE |

Energie ist der Anteil `sum(|X|^2)` im Band an der gesamten FFT. Clip-Anteil liegt in allen vier Sätzen bei etwa 0,24…0,26, RMS etwa 70.

## MEASUREMENTS

Median TX / Median IDLE:

| Satz | −8…−6 MHz | −7,5…−6,5 MHz | +1…+3 MHz | −3…−1 MHz | +6…+8 MHz |
| --- | --- | --- | --- | --- | --- |
| 2H 2403 | 1,12 ; 0/29 über IDLE-Max | 1,10 ; 0/29 | 0,87 ; 1/29 | 0,97 ; 1/29 | 1,15 ; 0/29 |
| 2H 2407 | 0,88 ; 0/14 | 1,11 ; 0/14 | 0,83 ; 0/14 | 1,00 ; 0/14 | 0,81 ; 0/14 |
| 2G 2403 | 0,99 ; 1/200 | 0,96 ; 1/200 | 1,06 ; 1/200 | 1,11 ; 3/200 | 1,07 ; 4/200 |
| 2G 2407 | 1,05 ; 4/200 | 1,04 ; 4/200 | 1,00 ; 0/200 | 0,99 ; 0/200 | 1,00 ; 4/200 |

Der Bandanteil bei −8…−6 MHz ist etwa 0,006…0,007, auf der positiven Nyquist-Kante +6…+8 MHz ebenso. Der stärkste Median-Bin außerhalb ±0,7 MHz liegt bei etwa −0,89 MHz, nicht bei −7 MHz.

Einzelne Median-Bin-Verhältnisse (2H 2403: 9,3 bei +1,34 MHz; 2H 2407: 183 bei −0,90 MHz) sind einzelne FFT-Bins bei kleiner Stichprobe. Die integrierten Bänder bewegen sich nicht.

## INTERPRETATION

### FACT

- Die vier W-Werte ergeben unter der 30-MHz-Formel die genannten MHz auf weniger als 1 kHz.
- In 443 TX- und 245 IDLE-Captures der Sätze 2G und 2H ist der Median im Band −8…−6 MHz zwischen TX und IDLE innerhalb etwa ±12 %.
- Kein Klasse-A-Capture der Phase 2H liegt in diesem Band über dem IDLE-Maximum.
- Die positive Kante +6…+8 MHz trägt denselben kleinen Anteil.
- Die Rohdaten tragen die Labels 2403 und 2407. Ein mitgeschriebenes W gibt es dort nicht.

### INFERENCE

- Ein 802.15.4-Lobe bei −7 MHz ist in diesen Aufnahmen nicht vom IDLE-Floor zu trennen.
- Das alte Suchfenster +2/−2 MHz und das neue Fenster −7 MHz liefern an diesen Dateien dasselbe negative TX−IDLE-Ergebnis.

### HYPOTHESIS

- Die alten Off-Grid-Aufrufe standen auf dem 2412-Wort `306666`. Das ist der spätere Produktpfad, nicht eine Messung in diesen Dateien.
- `302aaa` entspräche unter derselben Formel 2405 MHz. Die eine lesbare Offset-Probe bleibt ein Registerbefund.

### UNKNOWN

- Ob der LO in den 2G/2H-Läufen 2412 MHz, 2405 MHz oder ein anderer Wert war.
- Ob ein SLZB-Signal unter dem geclippten Floor lag oder außerhalb des 1,024-ms-Fensters.
- Absolute RF-Lage von `302aaa`.

### REJECTED

- Diese Reanalyse hebt `SLZB_CH11_RF` auf PROVEN.
- Ein einzelner FFT-Bin mit hohem Median-Verhältnis ist ein Zigbee-Lobe.
- Die Formelzeile allein beweist, dass die historischen Labels absolute LO-Frequenzen waren.

## CONCLUSION

Das Erfolgskriterium ist nicht erfüllt. In den vorhandenen 2G/2H-Rohdaten gibt es keinen reproduzierbaren Überschuss bei BB ≈ −7 MHz während des TX-Stimulus. Die nächste Hardwarefrage bleibt die Wiederholbarkeit von `306666 → 302aaa`, nicht eine weitere Zigbee-Suche auf dem alten Label 2405.
