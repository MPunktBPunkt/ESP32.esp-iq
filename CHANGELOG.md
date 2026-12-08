# Changelog

## 0.4.2 — 2026-12-08

Patch. `TX RADIO release` is the acquire. `free` (also the bare command) suspends the station so IQ playback can take the PHY. `keep` leaves the station up, and `TX START` then answers `ERR wifi_shared` because this image cannot play IQ while the station owns the PHY. `TX STOP` and `TX RADIO restore` both return the product state: playback stopped, PHY handed back, station associated with the saved credentials, and the existing web server listening again. Neither reboots the board. A second stop or restore while the station is already up is a success. A failed reconnect leaves the hold set and answers `ERR wifi_restore`. The station driver is asked for fewer DMA buffers than Arduino's defaults, and modem sleep stays off. Beside the RX dump reservation that leaves a DMA block large enough for CCMP, so the web server can answer. Listeners are closed before the station driver is destroyed and opened again after the station has an address. A web response that the peer stops reading is abandoned within two seconds, so that one client cannot keep port 80 from accepting the next request.

- A lab image (`ESPHUB_IQ_LAB=1`) logs `rom_i2c_readReg_Mask` and `rom_i2c_writeReg_Mask` with every argument and prints `PLLI2C`. `PLLSTATE` is that lab tune. The product image still leaves `ESPHUB_IQ_LAB` at 0. This does not state an absolute RF frequency.
- The RF research phase closes on technology-audit A-2026-185. The FW 0.3.8 PLLTRACE log stays method-limited. Absolute RF stays UNKNOWN.

## 0.4.1 — 2026-12-08

Local trial of `TX RADIO restore`. `WiFi.begin()` with no arguments did not associate after `WiFi.mode(WIFI_OFF)`, so the station stayed down. Not a released image.

## 0.4.0 — 2026-12-06

Minor, not 0.5.0 and not another 0.3 patch: IQ10 playback is a new product function. The CAP16 dump, pack, CRC, and IQTX path are unchanged, so this is not a major break of the RX contract.

- `TX STATUS`, `TX CONFIG <channel> <rate_msps>`, `TX LOAD`, `TX START`, and `TX STOP` call the existing S3 `iq_tx` loop. The rate command accepts only 40. The channel is a WLAN label. Replies say `freq_abs=UNKNOWN` and `power_dbm=UNKNOWN`.
- `TX RADIO release` is the explicit handoff A-2026-175 requires. `TX START` does not drop the hub STA by itself. While the hub still holds the radio, start answers `ERR radio_busy`.
- NCO clear stays forced on. `iq_tx_set_rf_mhz` is not called. There is no amplitude command, no modulator, and no PHY name.
- Capture while playback is running answers `radio_busy`.
- The playback file calls rftest entry points that Arduino's `libesp_phy` does not ship. The image links `librftest.a` and `libbttestmode.a` from esp-phy-lib `59c1234`, the blob ESP-IDF v5.5.5 pins, which is the IDF inside Arduino-ESP32 3.3.11. `libbttestmode.a` resolves `bt_testmode_init` for `rftest_init`. It is not a BLE command.
- The vendored playback file's own SRAM reservation is omitted. `EspSdrCaptureAdapter` already reserves `0x3fcb0000..0x3fce0000`, and a second reservation of `0x3fcd0000..0x3fce0000` aborts boot. The write address is unchanged.
- The PHY prelude asks for dynamic Wi-Fi buffers. The Arduino sdkconfig default is eight static TX DMA buffers, and those do not fit beside that RX reservation. The prelude is still torn down before playback. A failed init names the prelude call and the `esp_err` code.

## 0.3.9 — 2026-12-06

Patch, not 0.4.0: the CAP16 dump, pack, CRC, and IQTX path are unchanged, and TX is not in this image. The product serial contract is the existing `IQ` commands. `RX` names are aliases of those commands, with the same argument order and the same replies.

- `IQ CFG` / `RX CONFIG` reject a bad sample count, rate code, or channel label instead of accepting it and failing later. The megahertz argument stays a `set_chanfreq` label. `freq_abs` is reported as UNKNOWN.
- `IQ TRIGGER` / `RX TRIGGER` store POWER, PEAK, or IQ for the existing host engine. BAND is rejected. Defaults 40, 15, and 60 are the host software defaults, not the A-2026-172 held-out scores.
- `PLLPROBE`, `PLLCAP`, `PLLHOLD`, `PLLTRACE`, `CAP16NW`, `CADENCE`, and `SENTINEL` compile only with `ESPHUB_IQ_LAB=1`. The product build leaves that switch off.
- The device capture button uses the current configuration instead of forcing 4096 samples at rate 0.

## 0.9.6 — 2026-12-03

### Phase 2H — Unicast MAC window ↔ CAP16 RX decision

- Dense CAP16 during `0x6DE4` MAC_NO_ACK windows @ LO2403/2407; overlap PROVEN
- No reproducible Zigbee-band A-vs-IDLE effect ⇒ `SLZB_RF_AT_CAP16: NOT_OBSERVED`; RX-side hypothesis strengthened
- Report: `docs/evidence/phase18-a134-slzb-iq/phase2h-rx-decision/PHASE2H-RX-DECISION-REPORT.md`

## 0.9.5 — 2026-12-03

### Phase 2G-STIMULUS-CONFIRM (MAC-level TX)

- Unicast AF.DataConfirm `MAC_NO_ACK` ×40 ⇒ `MAC_TX_ATTEMPT: PROVEN`; broadcast SUCCESS gate NOT_PROVEN
- Off-DC metric excludes +540 kHz mirror (`tools/cap16_offdc.py`); prior 8 outliers mostly resolved
- Report: `docs/evidence/phase18-a134-slzb-iq/phase2g-duty/PHASE2G-CONFIRM-REPORT.md`

## 0.9.4 — 2026-12-03

### Phase 2G stimulus assurance audit

- Qualify broadcast `tx_ok` (no MAC-ACK) and TXPower absolute dBm as UNKNOWN
- WSDCGQ short `0x6DE4`; unicast verify NOT_VERIFIED (DataConfirm timeout)
- Report: `docs/evidence/phase18-a134-slzb-iq/phase2g-duty/PHASE2G-STIMULUS-AUDIT-REPORT.md`

## 0.9.3 — 2026-12-03

### Phase 2G live + format contract completion

- CAP16 RAW format: full 10-bit→`>>2`→int8 reinterpret + Q_wire polarity documented (`docs/CAP16-RAW-FORMAT.md`)
- Live Phase 2G: N=16380 @ LO2403/2407, 600 format-gated dumps; Off-DC TX NOT_OBSERVED vs IDLE → `SLZB_BURST_IN_APERTURE: NOT_OBSERVED`
- Report: `docs/evidence/phase18-a134-slzb-iq/phase2g-duty/PHASE2G-REPORT.md`

## 0.9.2 — 2026-12-03

### Format contract + Phase 3A

- `docs/CAP16-RAW-FORMAT.md` + `tools/cap16_raw_format.py` — self-describing RAW sidecar `format` / `format_check` (Q_wire=−Q, aperture, device, metric units)
- Phase 3 plan + PHY aperture note (`IQ_CAP16_MAX_SAMPLES=16380` hard dump limit): `docs/evidence/phase18-a134-slzb-iq/PHASE3-PLAN.md`
- Phase 3A offline AGC/Gain report: `phase3a-agc/PHASE3A-AGC-CHARACTERIZATION-REPORT.md` (no clean E∝amp²; clip @ amp500; high-floor ≠ amp @2437)

## 0.9.1 — 2026-11-30

### Documentation

- Overall status report `docs/STATUS-OVERALL-2026-11-30.md` (Phase 0–17B)
- A-2026-133 index sync; Zigbee capture follow-on renumbered to A-2026-134

## 0.9.0-phase17b — 2026-11-30

### Phase 17B (RF/IQ Characterization; FW unchanged)

- KnownWaveform CW / Dual-Tone / RRC 16-QAM generators (IQ10)
- CW sweep + frequency linearity (ESTIMATED, no silent correction)
- Dual-tone / IQ-sense / known 16-QAM equalized views (Raw vs Symbol vs EQ)
- RTL-SDR compare helper (USB seen; open failed this host; antenna LIMITED)
- Report `docs/PHASE17B-RF-IQ-CHARACTERIZATION.md`, evidence `docs/evidence/phase17b/`
- Audit A-2026-133

## 0.8.0-phase17a — 2026-11-30

### Phase 17A (Measurement & Spectrum Foundation; FW unchanged)

- Spectrum frequency axis + Capture/Trust/Occupied bandwidth model + overlays
- SignalCharacterizer + relative OBW; pipeline status (signal ≠ event ≠ PHY)
- Constellation → Raw IQ Scatter with time-domain metrics
- Offline 36/36; live FritzBox CH6 measurement + LO-offset docs (no WLAN ID claim)
- Report `docs/PHASE17A-MEASUREMENT-AND-SPECTRUM.md`, evidence `docs/evidence/phase17a/`

## 0.7.0-phase16 — 2026-11-30

### Phase 16 (RF Trigger + Burst Forensics; FW unchanged)

- UI-independent `TriggerEngine` (POWER/BAND/PEAK/IQ) + ARM/DISARM/ABORT state machine
- Software pre/post marks inside CAP16/IQCAP window (no fake continuous stream)
- Extended Event model, Burst Explorer, Event Timeline, cross-view event linking
- Event → IQCAP forensic export with trigger evidence; trigger ≠ measurement trust
- Offline TRIG 18/18 + controlled .89→.88 RF matrix
- Report `docs/PHASE16-TRIGGER-AND-RF-FORENSICS.md`, evidence `docs/evidence/phase16/`

## 0.6.0-phase15 — 2026-11-30

### Phase 15 (Analyzer Core + Live CAP16; FW unchanged)

- Shared Capture + A-127 trust gate (`host/analyzer/`)
- Live SerialLab CAP16 → analyze → freeze → IQCAP export
- Web UI trust badges / ±5 MHz guides / waterfall history
- Report `docs/PHASE15-LIVE-IQ-ANALYZER.md`, evidence `docs/evidence/phase15/`

## 0.5.0-phase14 — 2026-11-30

### Phase 14 (architecture + V0 web UI; FW unchanged)

- Analyzer architecture / UI / trigger / data model / roadmap specs (`docs/PHASE14-*.md`)
- V0 web host `host/analyzer-web/` — IQCAP offline + cross-view SelectionRange
- Decision: Web+Python V0/V1; Avalonia optional later; IQCAP remains IQ SoT

## 0.4.0-phase13 — 2026-11-30

### Phase 13 (host/lab; FW unchanged)

- BLE 1M controlled PHY robustness + HOLD/CAP class rates (`tools/phase13/`)
- Blind whitening/CRCInit search: UNIQUE on controlled CAP16 (C-PHY-020); ambient FINAL OPEN
- Report `docs/PHASE13-BLE-ROBUSTNESS-AND-BLIND-AMBIENT.md`, evidence `docs/evidence/phase13/`
- Verdict: PARTIAL_TRACK_A_PASS

## 0.3.0 — 2026-11-29

### Phase 8 (host/lab; FW unchanged)

- Raw-IQ loopback on ESP32SDR `TXLOAD`/`TXDMA`: vector accept FACT; RF during TXDMA = PA CW only (**PARTIAL**)
- No digital IQ BB peak on `.88` → C-TX-005 arbitrary-IQ RF remains HYPOTHESIS
- `tools/raw_iq_loopback.py`, `docs/PHASE8-RAW-IQ-TX-LOOPBACK.md`, `docs/evidence/phase8/`

### Phase 7 (host/lab; FW unchanged)

- CW loopback characterization: `tools/cw_loopback.py` → stable BB peak lock + relative TX→RX frequency mapping FACT
- Evidence `docs/evidence/phase7/cw-loopback/`, report `docs/PHASE7-CW-LOOPBACK.md`
- Absolute RF Hz and dBm still UNKNOWN; polar/raw-IQ/BLE still HYPOTHESIS

### Phase 6 (host/lab; FW unchanged)

- External SoftAP RF loopback against `.88` CAP16/IQTX (`lab/softap-rf-source/`, `tools/iq_loopback_gate.py`)
- S3 `TXTONE` on `.89` (ESP32SDR) → `.88` CAP16 USB SerialLab; C-TX-002/003 FACT for tone energy
- SoftAP ON/OFF RMS PASS (ch1/ch6); polar/raw-IQ still HYPOTHESIS
- `docs/PHASE6-RF-LOOPBACK.md`, `docs/evidence/phase6/`

### Phase 5

- `IqRemoteTcp`: IQTX v1 TCP server (port 8745) for finished CAP16 bursts
- Host: `tools/iqtx_proto.py`, `iqtx_recv.py`, `iq_remote_gate.py`
- Remote gates PASS on `.88` (10× sequence, bit-identity, waterfall)
- CAP16 dump/pack path unchanged; RF generator reference remains UNKNOWN
- `docs/PHASE5-RF-REMOTE.md`, `docs/IQTX-TRANSPORT.md`

## 0.2.0-hostviz — 2026-11-29

### Phase 3

- `tools/iqcap_tool.py`: CAP16 -> IQCAP v1 container
- `tools/iqviz.py`: decode, stats, FFT, spectrum, scatter, burst waterfall
- reference IQCAP files + hashes under `docs/evidence/phase3/`
- synthetic `+10 MHz` tone FFT validation
- `docs/PHASE3-IQ-VISUALIZATION.md`

## 0.2.0 — 2026-11-29

### Phase 2

- EspSdrCaptureAdapter: S3 dump → pack_iq8 → CRC (pin `3ab3b65`)
- IqCaptureController + SerialLab (`CAP16` / `IQ CAP`)
- Lab PASS: 4096 & 16380 @ 80 MS/s, host CRC roundtrip
- WiFi stop/start recovery after dump retune
- `tools/cap16_host.py` + `docs/PHASE2-CAP16-CAPTURE.md`

## 0.1.0 — 2026-11-29

### Phase 1

- Vendor esp-hub-base **1.12.0** @ `82019757887ecc982de0af0debc51fc22c78f8c9`
- Hub sync wrappers (`hub_base_sync.py`, `pack_ui.py`) — check CLEAN
- `IqModule` BaseModule + `ESPHUB_ENABLE_IQ_MODULE` ON/OFF gate
- S3 `.88` flash/boot validated (Serial + `/api/iq/status`)
- Docs: `PHASE1-BUILD-VALIDATION.md`, `PHASE1-BUILD-INTEGRATION.md`

## 0.0.1 — 2026-11-29

### Phase 0

- Repository scaffold (`ESP32.esp-iq`)
- Family README + `PROJECT-DECISION.md`
- Architecture / forensics docs
- Stub `IqModule` + `ESPHUB_ENABLE_IQ_MODULE` gate (core not vendored yet)
- Linkage plan for technology-audit **A-2026-125** / Claims `C-IQMOD-*`
