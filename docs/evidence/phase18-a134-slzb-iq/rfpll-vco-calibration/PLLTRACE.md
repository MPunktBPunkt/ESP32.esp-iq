# Ein Tune-Trace, Firmware 0.3.8 auf .89

> **Methodisch eingeschränkt.** Die Hooks dieses Laufs hatten vier Argumente. Beim Mask-Write ist das vierte geloggte Wort `msb`; `lsb` und `data` stehen nicht im Log. Die Cap-Folge, die hier bei 220 beginnt, und der 100-Poll über etwa 3 ms sind deshalb keine Primärevidenz für die detaillierte PLL-Rekonstruktion. Der JSON-Log bleibt als historischer Lauf erhalten. Nachfolger: `docs/evidence/pllstate-abi-2026-12/` und technology-audit A-2026-185.

Empfänger `.89`, `/dev/ttyACM1`, Serial `54CE025095`, MAC `68:b6:b3:2b:c5:68`. Firmware `0.3.8`. ELF SHA-256 `7ce3dd3ede0a731be50c9eecb10ef8bac93dbf4e24b6f14be9f9384a8d80ec39`. Bin SHA-256 `b4cab3cc81c0202357b3b218e4ebd0a6cf675f5707af380f3658fe888c9d6997`. Hostfenster `2026-12-04T12:10:29Z` bis `2026-12-04T12:10:41Z`. SoftAP auf `/dev/ttyUSB0`, Serial `0258691B`, Kanal 1, Beacon an. `.88` wurde nicht geöffnet.

`PLLTRACE` macht einmal `set_chanfreq(2412, 0)` und einmal `set_rf_freq_offset(0, 2405, 0)`. Danach kein zweiter Aufruf und kein WLAN-Neustart zwischen den zwei CAP16. N=16380, Rate 6. Der Produktpfad `CAP16` ist unverändert.

Gerätezeit ab dem ersten Snapshot: der Offset-Aufruf läuft von 534 µs bis 4470 µs. Danach stehen die beobachteten Bytes `W=302aaa` und Cap 224 bis zum letzten Snapshot bei 180285 µs. Beide CAP16 haben den Peak bei −2 Bins, das sind −1953.60 Hz bei 16000000/16380 Hz pro Bin. Die Bildklasse bleibt das DC-Bild. Die Abtastwerte sind nicht bitgleich.

Während des Offset-Aufrufs hat der Log 290 Aufrufe über vier Zeiger der PHY-Tabelle gesehen, nur Blöcke `0x62` und `0x63`. `0x62:1` wurde 13-mal geschrieben, die Werte sind 220, 219, 221, 222, 223, 224, 225, 226, 227, 228, 229, 230 und zuletzt wieder 224. Ein 512-Schritte-Lauf ist in diesem Log nicht enthalten.

Rohdaten: `plltrace.json`, `plltrace-cap0.bin`, `plltrace-cap1.bin`. Der Bericht mit der Klassifikation steht in technology-audit A-2026-139.
