# Grenze nach A-2026-137 und dem konsolidierten RF-Bericht

Stand 2026-12-04. Quelle des Inventars: technology-audit `1e9792d`, Audit A-2026-137. Die Registerwörter und der eine CW stammen aus `pll-probe/REPORT.md` und den Luftreihen, nicht aus dem Inventar. `.88` bleibt zu. Keine neue Messung in diesem Dokument.

## Was feststeht

`.88` ist das Hash-belegte Image `iq.0.3.4`. `.89` ist `iq.0.3.6`. Beide sind ESP32-S3 rev. 0.1, 8 MB Flash, 2 MB PSRAM, 40-MHz-Quarz, Arduino-ESP32 3.3.11, ESP-IDF 5.5.5, FreeRTOS V10.5.1. Dieselbe Partitionstabelle, keine `phy`-Partition. Secure Boot und Flash-Encryption auf beiden S3 aus. Der Source-Tree `0.3.6` beschreibt `.89`.

240 MHz und `CONFIG_FREERTOS_HZ=1000` sind die Konfiguration des Arduino-SDK. Die laufende CPU-Frequenz, die APB-Frequenz und die Wahl 320/480 MHz sind nicht gelesen. Die digitale System-PLL ist nicht der 2,4-GHz-Synthesizer.

Produkt-`CAP16` geht über `set_chanfreq`. `set_rf_freq_offset` liegt nicht auf diesem Pfad. `libesp_phy.a` liegt im SDK. Welche Objekte daraus in `iq.0.3.6` gebunden sind, ist offen. CAP16 auf der Leitung ist `I=int8`, `Q=-int8`, die oberen 8 Bit der 10-Bit-Felder. CAP20 ist im Produkt nicht implementiert. Rate-Code 6 ist 16 MS/s. 16380 Samples sind 1,02375 ms.

## SDM-Wort

Im gebundenen Blob von Firmware 0.3.2 rechnet `rfpll_set_freq` mit Trunkierung:

`W = trunc(f_Hz × 65536 / 30 MHz) − 32×65536`

| MHz | Trunkierung | eSpDR-Rundung | Produktpfad, gelesen |
|---:|---|---|---|
| 2405 | `302aaa` | `302aab` | `306666` |
| 2412 | `306666` | `306666` | `306666` |
| 2437 | `313bbb` | `313bbc` | `313bbb` |
| 2462 | `321111` | `321111` | nicht gelesen |

`set_chanfreq` übergibt die MHz-Zahl nicht an diese Formel. Der zweite Hop ist `rom_chan_to_freq`: Kanal 0 oder über 14 ergibt 2412, Kanal 14 ergibt 2484, Kanal 1 bis 13 ergibt `2412+(n-1)*5`. `2405` ist kein Kanal 1 bis 14 und liefert das 2412-Wort. `2437` liefert das Trunkierungswort. Eine Regel „jede Frequenz unter 2412 wird 2412“ ist nicht gemessen. Das 1-MHz-Raster bleibt zu.

`302aaa` auf dem Offset-Pfad von `.89` mit Firmware 0.3.6 ist das Modellwort, keine gemessene LO-Frequenz. Leere Lesungen `000000` bleiben ein ungeklärtes Lesefenster.

## Der eine CW

Firmware 0.3.2, Empfänger `.88`, Sender damals der NCO-Pfad auf `.89`. Produktpeak `+507812,5 Hz`, Offsetpeak `+7503906,25 Hz`, Differenz ein Bin unter 7 MHz. Der untere Peak ist der +500-kHz-Ton. Die Register nach diesem Offset-Aufruf waren `000000`. Die gehaltene Luftreihe auf `.89` mit Firmware 0.3.6 liest bei jedem gültigen Offset `302aaa` und Cap 224. Laute Aufnahmen liegen dort nicht reproduzierbar 7 MHz über dem Produktpfad. Dieselbe Registerzeile trägt ein DC-Bild und ein Bild am oberen Rand. Die Gates H1 bis H4 sind offen.

## Was der konsolidierte Bericht zu weit zieht

Der 7-MHz-Abstand ist diese eine Aufnahme. `0x65:0` Bit 4 ist auf den gemessenen 2,4-GHz-Zeilen gelöscht. Der 5/6-Modus erklärt die Bandbreite nicht. Der 512er-Cap-Scan ist im Blob vorhanden und auf diesem Silizium nicht abgetastet. Beobachtet sind Cap 220 und 224. `0x62:12[3:2]=0` mit `0x62:7[1]=1` ist das Fenster, das der offene Scanner akzeptiert. Es ist kein Lock auf eine angeforderte Hertz-Zahl. BLE in der Feature-Zeile ist kein nachgewiesener laufender Host. Die Teiler `480/6`, `480/12` und `480/30` als Herkunft der Dump-Raten bleiben eine Hypothese.

## Folge

Jede RF-Aussage nennt Board und Firmware. `.88` wird nicht auf 0.3.6 nachgezogen. Der nächste Firmwareversuch ist ein Lab-Befehl: einmal Offset stimmen, danach mehrere Dumps ohne `set_chanfreq` und ohne `set_rf_freq_offset`, WLAN dazwischen nicht neu starten. Gleiches Bild auf allen lauten Dumps dieses einen Tune heißt, der Wechsel sitzt in der Abstimmung. Beide Bilder in diesem Tune heißt, er sitzt danach. Das ist keine Hertz-Aussage. Eine absolute Frequenz braucht einen Sender mit bekannter Hertz-Zahl. ELF und Link-Map von `iq.0.3.6` bleiben die Offline-Frage, welche PHY-Objekte gebunden sind.
