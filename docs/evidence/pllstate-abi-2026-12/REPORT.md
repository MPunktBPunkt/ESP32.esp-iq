# PLLSTATE nach der Masken-ABI

Laborbild auf USB `54CE025095` (`.89`, MAC `68:b6:b3:2b:c5:68`, ESP32-S3 rev v0.1, 40 MHz Quarz). `.88` (`54CE026242`) wurde nicht geöffnet. Kein SoftAP, keine kalibrierte CW-Quelle, kein Spektrumanalysator. Banner weiterhin `0.4.2`, weil `FW_VERSION` für diesen Labor-Trace nicht erhöht wurde. Das Image ist `ESPHUB_IQ_LAB=1`.

App-Bin SHA-256 `d5fa84671dfc70854d173c3027279f2c44b554ebcdf56a20b211b26b5bb2d56c`. ELF SHA-256 `49b8366415690ce97d3679da732c1865f8303791debb2ede96742e4a1b1d80a8`.

`OLD` ist `docs/evidence/phase18-a134-slzb-iq/rfpll-vco-calibration/plltrace.json` und technology-audit A-2026-139. Die Hooks hatten vier Argumente. Daraus werden keine neuen PLL-Schlüsse gezogen.

`NEW` sind die JSON- und CAP16-Dateien in diesem Verzeichnis. Jede Zeile `PLLI2C` nennt `op`, `fn`, `msb`, `lsb`, `value`, `data` und `ret`. Felder, die der Aufruf nicht hat, stehen als `-`.

## Instrument

[FACT] Im Labor-ELF übergibt `hook198` vor `callx8` sechs Registerargumente: Block, Host, Reg, msb, lsb, data. `hook194` übergibt fünf. Der Lauf `chan-2412-r6` meldet `abi=2`, `abi_match=1` und die rev0-Adressen `400357f8`, `40035880`, `4003589c`, `400358d8`.

[MEASURED] Ein Mask-Write auf `0x62:00` im Lauf `off-2405-r6` stimmt mit dem verschachtelten Vollbyte überein. Gelesen `0xa8`, Maske msb=6 lsb=6 data=1, geschrieben `0xe8`. Danach msb=5 data=0 schreibt `0xc8`, msb=5 data=1 schreibt `0xe8`, msb=6 data=0 schreibt wieder `0xa8`. Der alte Log hatte an diesen Stellen nur `msb` gesehen.

[REJECTED] Der 3-ms-Timeout mit 100 Polls auf `0x62:07` ist in keinem neuen Lauf das RF-Verhalten. `set_chanfreq` liest `0x62:07` einmal als Vollbyte `0x03` und danach Bit 2, Rückgabe 0. `set_rf_freq_offset(0, 2405, 0)` pollt Bit 1 zweimal: erst Vollbyte `0x01` und Maskenwert 0, 31 µs später Vollbyte `0x03` und Maskenwert 1. Der Offset-Aufruf selbst dauert 968 µs (`s1` 476 bis 1444).

## VCO-Cap im Offset-Pfad

Ein Lauf, `PLLSTATE OFF 2405`, nach einem nicht geloggten `set_chanfreq(2412)`.

[OBSERVED] Die Suche schreibt `0x62:01` in dieser Reihenfolge: `0xe0`, `0xdf`, `0xde`, `0xdd`, `0xdc`, `0xdb`, `0xe1` … `0xe6`, dann wieder `0xe0`. Das ist 224, abwärts bis 219, dann 225 bis 230, dann 224. `0x62:12` ist `0x04` nach 219 und `0x08` nach 230, sonst `0x00`. Der Abstand der `0x62:01`-Writes liegt bei 53 bis 58 µs.

[OBSERVED] Vor dem ersten dieser Writes liest `read_pll_cap` `0x62:05` als `0xe0`. Der Snap davor hatte `0xdc`. Zwischen dem Snap und diesem Read ist kein geloggter Write auf `0x62:01` oder `0x62:05`. Am Ende stehen `0x62:01` und `0x62:05` beide auf `0xe0`, das Frequenzwort auf `302aaa`.

[REJECTED] Die alte Schrittfolge „Start 220, dann 219, dann 221…230, dann 224“ beschreibt diesen Lauf nicht. Die Grenzen 219 und 230 und der Endwert 224 kommen wieder vor. Der Start und die Richtung sind andere. Eine einzelne Beobachtung ist keine Kennlinie und kein Beweis, dass 224 die Mitte eines stabilen VCO-Fensters ist.

In diesem Offset-Lauf gibt es keine Zugriffe auf `0x65`, `0x66` oder `0x67`.

## set_chanfreq

[MEASURED] Liegt das Radio schon auf dem assoziierten Kanal, loggt `set_chanfreq` sieben regi2c-Zugriffe und keinen Cap-Walk. Die sieben sind: Read `0x62:05`, Read `0x62:07`, Read-Mask `0x62:07` Bit 2, dann Block `0x6b` Host 0. Der RX-Tail danach ist gehookt und enthält keinen regi2c-Zugriff. Seine Dauer ist die 3 ms im Tail, nicht eine PLL-Schleife.

[MEASURED] Wechselt das Wort, ist der neue Cap-Wert schon der erste geloggte Read von `0x62:05`. Ein Write auf `0x62` oder `0x63` geht in diesen Läufen nicht durch die vier gehookten Slots. Beispiele nach einem Before-Stand von `306666` / Cap `0xdc`:

| Label | Wort danach | Cap `0x62:01` = `0x62:05` | `0x6000e0c4` | `0x6000e150` | `0x6000e170` |
|---|---|---|---|---|---|
| 2400 | `301111` | `0xe3` (227) | `c1422804` | `102000ff` | `00040000` |
| 2405 | `306666` | `0xdc` (220) | `c1422818` | `10c000ff` | `00180000` |
| 2410 | `306666` | `0xdc` (220) | `c1422818` | `10c000ff` | `00180000` |
| 2412 | `306666` | `0xdc` (220) | `c1422818` | `10c000ff` | `00180000` |
| 2437 | `313bbb` | `0xca` (202) | `c142284a` | `125000ff` | `004a0000` |
| 2452 | `31bbbb` | `0xbf` (191) | `c1422868` | `134000ff` | `00680000` |
| 2457 | `31e666` | `0xbc` (188) | `c1422872` | `139000ff` | `00720000` |
| 2467 | `323bbb` | `0xb4` (180) | `c1422886` | `143000ff` | `00860000` |
| 2472 | `326666` | `0xb1` (177) | `c1422890` | `148000ff` | `00900000` |

[OBSERVED] Die drei MMIO-Wörter codieren bei den Labels, die sie ändern, `f_label − 2400`, außer beim Label 2400: dort steht Delta 2, passend zum Wort `301111` und nicht zum Wort `300000`. Bei 2405, 2410 und 2412 bleiben die Wörter auf Delta 12. `0x6001c130` bleibt `00002a00`. Das ist eine beobachtete Kodierung, keine Zuordnung zu einem Teiler oder zu einer absoluten LO-Frequenz.

`0x65:00` bleibt auf jedem Radio-Up-Snap `0x63`. Bit 4 ist 0. `0x66:02/03/04/08` bleibt `50,08,6b,c3`. `0x67` Host 0 und 1, Reg 4 und 5, bleibt `1f`. Keiner der Traces schreibt `0x65`, `0x66` oder `0x67`.

[OBSERVED] Block `0x6b` Host 0 wird bei jedem `set_chanfreq` geschrieben. Zwischen 2405, 2410 und 2412 ist der Write gleich: Maske `0x6b:01` msb=3 lsb=0 data=`0xb`, `0x6b:02` data=`0x5f`. Andere Labels schreiben andere Bytes (`0x5d`, `0x5b`, data `0xa`). Der Block ist damit kein Unterschied zwischen diesen drei Labels.

## 2405 und 2410 gegen 2412

Before ist nach `wifi_cycle_restore` der assoziierte Zustand, hier Wort `306666`, nicht der vorige Labor-Label. Läufe, deren Before `0x66:08=c2` und `0x62`/`0x63`/`0x65` als Null zeigt, sind unten getrennt und nicht Teil des Vergleichs.

[MEASURED] Gültige Läufe, N=16380, Radio up, kein SoftAP:

| Lauf | RMS | Varianz I/Q | stärkstes Bin außer DC |
|---|---|---|---|
| 2405, 16 MS/s | 71.8 | 7.8 | −540.2 kHz, Nachbarbin ebenfalls hoch |
| 2405, 40 MS/s | 98.1 | 0.92 | +534.8 kHz |
| 2405, 80 MS/s | 71.2 | 12.3 | −542.1 kHz |
| 2410, 16 MS/s, Retry | 97.4 | 0.98 | −517.7 kHz, breit |
| 2412, 16 MS/s | 12.4, später 8.6 | ≈ 0.99 | kein vergleichbares Bin |
| 2412, 40 und 80 MS/s | 8.4 und 8.8 | ≈ 0.98 | kein vergleichbares Bin |

[MEASURED] Für 2405 und 2410 sind `0x62`, `0x63`, `0x65:00`, `0x66`, `0x67:04/05` und die vier MMIO-Wörter bytegleich mit 2412, einschließlich Wort `306666` und Cap `0xdc`. Die sieben geloggten Zugriffe sind gleich. Ein Δ in dieser Menge ist leer.

[HYPOTHESIS] Die lautere CAP16-Energie kommt aus einem anderen Teil des PHY-/RF-Zustands. Dieser Lauf zeigt den anderen Teil nicht. Es ist kein belegter PLL-Fehler und kein belegtes Mischprodukt.

[REJECTED] Das früher genannte I/Q-Varianzverhältnis von etwa 23 und die ±445-kHz-Lage sind in diesen Fenstern nicht wieder gemessen. Die Energie liegt breit um etwa 520 bis 540 kHz. Bei 16 und 80 MS/s bleibt das 2405-Bin innerhalb weniger Kilohertz beieinander; 40 MS/s zeigt das positive Spiegelbild. Das ist eine Basisbandbeobachtung, keine LO-Frequenz.

## 40 MHz, 480 MHz, Teiler

[OBSERVED] In diesen Fenstern ohne SoftAP und ohne externe CW liegt bei 2405 kein schmales Bin auf −5.000 MHz oder −7.922 MHz. `0x66` ändert sich nicht, während Wort und Cap sich auf anderen Labels ändern. Die Korrelation mit 40 MHz oder 480 MHz wird durch diese Läufe nicht zusätzlich gestützt und hier nicht als PLL-Spur bezeichnet.

[OBSERVED] `0x65:00` Bit 4 bleibt 0 über die Labels oben, über den Cap-Walk und über beide Frequenzwörter `302aaa` und `306666`. Eine Korrelation mit Kanal, Cap oder Wort ist in diesem Datensatz nicht da. Es wurde nichts in `0x65` geschrieben.

[UNKNOWN] Absoluter LO, Seite einer Mischung, ein 5/6-Teiler, die physikalische Breite eines Cap-Schritts, und welcher ungelesene Zustand 2405 und 2410 von 2412 unterscheidet.

## Radio down

[OBSERVED] Einzelne Folgekommandos starten, bevor die Station zurück ist. Dann sind `0x66:08=c2`, `0x62`/`0x63`/`0x65` lesen 0, `0x6000e0c4` beginnt mit `c3` statt `c1`, und CAP16 ist ein konstantes Rail (RMS 175.4). `0x67` liest dabei weiter `1f`. Betroffen im ersten Durchgang: 2410 und 2452. Im Retry: der erste 2452 und der zweite 2412-Versuch. Ein späterer Versuch derselben Kommandos, nachdem `0x66:08=c3` ist, liefert die Zeile oben. `retry-2412-a1.json` ist so ein Down-Lauf; der erste gültige 2412-Retry dieses zweiten Boots ist dadurch überschrieben. Gültig bleiben `chan-2412-r6` und `retry-2412-a2`.
