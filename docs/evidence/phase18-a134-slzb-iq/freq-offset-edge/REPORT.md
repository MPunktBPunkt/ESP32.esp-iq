# PLLPROBE offset edge, FW 0.3.4 on .89

## STATUS

PARTIAL

## QUESTION

Verändert der vorhandene Aufruf `set_rf_freq_offset(0, mhz, 0)` den beobachteten RFPLL-Zustand gegenüber dem Zustand unmittelbar davor?

In den lesbaren Proben ja: `W` wechselte von `306666` nach `302aaa`. Das trat zweimal hintereinander auf einem Boot auf. Der folgende Boot lieferte viermal `00`.

## TEST ENVIRONMENT

- Gerät: ESP32-S3 `.89`, `/dev/ttyACM1`, USB-Serial `54CE025095`
- MAC `68:b6:b3:2b:c5:68`, STA-IP `192.168.178.89`, Name `HuProbe`
- Chip: ESP32-S3 Revision v0.1, Crystal 40 MHz, Modul N8R2, Flash 8 MiB, PSRAM 2 MiB
- Vor dem Flash antwortete dasselbe Gerät bei 2_000_000 Baud auf `INFO` mit `NCO-IQ-TX`
- Nach dem Flash: Bootzeile `=== ESP-Hub v0.3.4 ===`, `IQSTATUS supported=1`
- Firmwarestand: HEAD `6d9892a`, dazu die uncommittete PLLPROBE-Kantenlesung in `ProjectConfig.h`, `EspSdrCaptureAdapter.cpp`, `IqCaptureTypes.h`, `IqSerialLab.cpp`. `FW_VERSION` im Working Tree ist `0.3.4`
- Pfad: vorhandenes Kommando `PLLPROBE <product|offset> <mhz>`. Kein neues Kommando
- `.88` / `/dev/ttyACM0` wurde nicht geöffnet und nicht geflasht
- Datum: 2026-12-03. Die letzte Doppelprobe startete 2026-12-03T20:35:25Z
- Kein Watchdog, keine Exception, kein Guru-Meditation-Log. Öffnen des Ports startete das Gerät neu (`rst:0x1 (POWERON)`)

## CALL PATH

`PLLPROBE offset <mhz>` liest `path=1` und ruft `EspSdrCaptureAdapter::probePll` auf. Das ruft `tune_rx(1, mhz, …, snap)` auf.

Für 2405 ist `use=2405` und kein Wi-Fi-Kanal. Der Quelltext macht dann:

1. `ckgen_force_normal()` auf `0x65` Host 1 Reg 0, nur wenn Bit 4 gesetzt ist
2. `set_chanfreq(2412, 0)`
3. `read_offset_edge()` über das vorhandene `i2c_read`
4. `set_rf_freq_offset(0, 2405, 0)`
5. `read_offset_edge()` noch einmal
6. bestehendes `stop_tx_tone`, Pbus, 3 ms, `rom_rx_gain_force(0, 0)`
7. die bisherige Schlusslesung `fill_pll_snap`

Die Antwort `chanfreq=2412 offset=1 edge=1 req=2405` entspricht diesem Pfad.

2412 liegt auf dem Raster `(mhz-2412)%5==0`. `PLLPROBE offset 2412` setzt deshalb nur `set_chanfreq(2412, 0)`. `set_rf_freq_offset` wird nicht aufgerufen. Die Antwort war `offset=0 edge=0`. `PLLPROBE product 2412` ist Pfad 0 und ruft ebenfalls nur `set_chanfreq(2412, 0)` auf.

`edge=0` bedeutet, dass die Pre/Post-Felder nicht gelesen wurden. Die gedruckten Nullen sind die vorbelegte Struktur, keine Messung.

## MEASUREMENTS

`0x62` ist `r7,r12` Host 1. `0x63` ist `r0,r3,r4,r5` Host 1. `0x65` ist Host 1 Reg 0. `0x67` ist `h0:4,h0:5,h1:4,h1:5`.

| Test | Base/Requested | Offset Target | pre_W | post_W | pre 0x62 | post 0x62 | pre 0x63 | post 0x63 | pre 0x65 | post 0x65 | pre 0x67 | post 0x67 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| A product 2412 | set_chanfreq(2412, 0) | nicht aufgerufen | NOT_SAMPLED | NOT_SAMPLED | NOT_SAMPLED | NOT_SAMPLED | NOT_SAMPLED | NOT_SAMPLED | NOT_SAMPLED | NOT_SAMPLED | NOT_SAMPLED | NOT_SAMPLED |
| B1 offset 2405 | set_chanfreq(2412, 0), req 2405 | set_rf_freq_offset(0, 2405, 0) | 000000 | 000000 | 00,00 | 00,00 | 00,00,00,00 | 00,00,00,00 | 00 | 00 | 20,20,20,20 | 20,20,20,20 |
| B2 offset 2405 | gleich | gleich | 000000 | 000000 | 00,00 | 00,00 | 00,00,00,00 | 00,00,00,00 | 00 | 00 | 20,20,20,20 | 20,20,20,20 |
| C offset 2412 | set_chanfreq(2412, 0) | nicht aufgerufen, Raster | NOT_SAMPLED | NOT_SAMPLED | NOT_SAMPLED | NOT_SAMPLED | NOT_SAMPLED | NOT_SAMPLED | NOT_SAMPLED | NOT_SAMPLED | NOT_SAMPLED | NOT_SAMPLED |
| D offset 2405 | set_chanfreq(2412, 0), req 2405 | set_rf_freq_offset(0, 2405, 0) | 306666 | 302aaa | 03,00 | 03,00 | 17,30,66,66 | 17,30,2a,aa | 63 | 63 | 20,20,20,20 | 20,20,20,20 |
| E1 offset 2405 | gleich | gleich | 000000 | 000000 | 00,00 | 00,00 | 00,00,00,00 | 00,00,00,00 | 00 | 00 | 1f,1f,1f,1f | 1f,1f,1f,1f |
| E2 product 2412 | set_chanfreq(2412, 0) | nicht aufgerufen | NOT_SAMPLED | NOT_SAMPLED | NOT_SAMPLED | NOT_SAMPLED | NOT_SAMPLED | NOT_SAMPLED | NOT_SAMPLED | NOT_SAMPLED | NOT_SAMPLED | NOT_SAMPLED |
| E3 offset 2405 | set_chanfreq(2412, 0), req 2405 | set_rf_freq_offset(0, 2405, 0) | 000000 | 000000 | 00,00 | 00,00 | 00,00,00,00 | 00,00,00,00 | 00 | 00 | 1f,1f,1f,1f | 1f,1f,1f,1f |
| F1 offset 2405 | gleich | gleich | 000000 | 000000 | 00,00 | 00,00 | 00,00,00,00 | 00,00,00,00 | 00 | 00 | 20,20,20,20 | 20,20,20,20 |
| F2 offset 2405 | gleich | gleich | 000000 | 000000 | 00,00 | 00,00 | 00,00,00,00 | 00,00,00,00 | 00 | 00 | 20,20,20,20 | 20,20,20,20 |

Schlusslesung nach Pbus, nur wo sie eine eigene Messung ist:

- A: `w_h1=000000`, `0x63:0=00`, `0x62=00,00`, `0x65=00`, `0x67=20,20,20,20`
- B1, B2, C: gleich, `0x67=20`
- D: `w_h1=302aaa`, `w_h0=302aaa`, `0x63:0=17`, `0x62=03,00`, `0x65=63`, Bit 4 = 0, `0x67=20,20,20,20`
- E1, E3: SDM-Bytes `00`, `0x67=1f,1f,1f,1f`. E2 Schlusslesung ebenfalls `00` und `0x67=1f`
- F1, F2: SDM-Bytes `00`, `0x67=20`

Bit 4 von `0x65` war in jeder gelesenen Probe 0.

## INTERPRETATION

### FACT

- `PLLPROBE offset 2405` setzt `offset=1` und `edge=1`. Der Aufruf ist `set_rf_freq_offset(0, 2405, 0)` nach `set_chanfreq(2412, 0)`.
- Probe D: unmittelbar davor `W=306666` (`0x63` = `17,30,66,66`), unmittelbar danach `W=302aaa` (`17,30,2a,aa`). Die Schlusslesung bleibt `302aaa`.
- In Probe D bleiben `0x62` bei `03,00`, `0x63:0` bei `17`, `0x65` bei `63` mit Bit 4 = 0 und `0x67` bei `20,20,20,20`.
- `PLLPROBE product 2412` und `PLLPROBE offset 2412` melden `offset=0`. Der Offset-Aufruf findet dort nicht statt.
- Sechs Proben von `PLLPROBE offset 2405` liefern vor und nach dem Aufruf die Bytes `00` für `0x62`, `0x63` und `0x65`, während `0x67` in derselben Lesung `20` oder `1f` liefert.
- Das Gerät blieb danach über `IQSTATUS` erreichbar.

### INFERENCE

- In Probe D hat `set_rf_freq_offset(0, 2405, 0)` den beobachteten RFPLL-SDM-Wert `W` verändert. Geändert haben sich nur `0x63:3`, `0x63:4` und `0x63:5`.

### HYPOTHESIS

- Die Bytes `00` bei gleichzeitig gelesenem `0x67` sind derselbe vorübergehende Lesezustand, der auf einem anderen Gerät schon beobachtet wurde. Das ist für `.89` nicht belegt.

### UNKNOWN

- Absolute RF-Frequenz, RF-LO in Hz, Wirkung von `0x67` = `20` oder `1f`, ein PLL-Lock-Indikator, der VCO-Kapazitätscode, die BBTOP-Frequenzwirkung und die tatsächliche HF-Wirkung des Offset-Pfades.
- Ob `00` ein gelesenes Register oder eine fehlgeschlagene Transaktion ist. Die Lese-Funktion kehrte zurück und lieferte für `0x67` ein anderes Byte.
- `set_rf_freq_offset(0, 2412, 0)`. Der vorhandene `PLLPROBE`-Pfad führt diesen Aufruf nicht aus.
- Eine lesbare `PLLPROBE product 2412`-Probe auf `.89`. Beide Schlusslesungen lieferten `W=000000`.

### REJECTED

- `W=302aaa` bedeutet, dass der RF-LO auf 2405 MHz steht.
- `pre_W=000000` und `post_W=000000` bei `edge=0` sind eine Messung. Das sind ungelesene Felder.
- Die sechs Null-Proben beweisen, dass der Aufruf wirkungslos ist.

## REPEAT

Gleicher Befehl, `PLLPROBE offset 2405`, Firmware 0.3.4, `.89` `/dev/ttyACM1`. Kein Codewechsel zwischen den Läufen. Öffnen des Ports startet das Gerät neu.

Serie 1, ein Boot, Start 2026-12-03T21:15:10Z, acht Aufrufe:

| # | pre_W | post_W | Schluss-W | 0x63:0 | 0x67 |
| --- | --- | --- | --- | --- | --- |
| 1 | 306666 | 302aaa | 302aaa | 17 | 1f,1f,1f,1f |
| 2 | 306666 | 302aaa | 302aaa | 17 | 1f,1f,1f,1f |
| 3–8 | 000000 | 000000 | 000000 | 00 | 1f,1f,1f,1f |

Bei 1 und 2 bleiben `0x62` bei `03,00` und `0x65` bei `63`, Bit 4 = 0. `edge=1`, `chanfreq=2412`, `offset=1`. Ab Probe 3 ist `pre_W` schon `000000`, also vor `set_rf_freq_offset`.

Serie 2, neuer Boot direkt danach, vier Aufrufe: alle `edge=1`, `pre_W=post_W=000000`, `0x63:0=00`, `0x67=20,20,20,20`.

Die Kante `306666 → 302aaa` ist damit auf einem Boot zweimal gleich gemessen und auf dem nächsten Boot nicht wieder aufgetreten.

## RELATION TO RFBASE

Die Datei `docs/evidence/phase18-a134-slzb-iq/freq-baseline/REPORT.md` bleibt unverändert. Sie stammt von `.88`, MAC `68:b6:b3:29:33:9c`, Firmware 0.3.3, Pfad `set_chanfreq`:

- 2412 → `W=306666`
- 2437 → `W=313bbb`
- 2462 → `W=321111`
- 2405 → `W=306666`

Probe D auf `.89` beginnt nach `set_chanfreq(2412, 0)` bei demselben Byte `306666` und steht nach `set_rf_freq_offset(0, 2405, 0)` bei `302aaa`. Das ist ein anderes Byte als das RFBASE-Ergebnis von `set_chanfreq(2405, 0)`.

## CONCLUSION

`set_rf_freq_offset(0, 2405, 0)` ändert einen lesbaren Wert `W` von `306666` auf `302aaa`. Auf einem Boot geschah das zweimal hintereinander, danach lieferten sechs Aufrufe `000000` schon vor dem Offset-Aufruf. Der nächste Boot blieb bei vier Aufrufen auf `000000`. `set_rf_freq_offset(0, 2412, 0)` wurde nicht ausgeführt.
