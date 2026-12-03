# RF / LO / Capture — Source-Level Audit (A-2026-134)

```yaml
schema: esp-iq.rf_lo_capture_source_audit.v1
audit_id: A-2026-134
phase: source-audit
esp_iq_base: 3f5cc83
upstream: ESPARGOS/esp-sdr@3ab3b65bb62f2d9427ee33c2c3b627427e729294
desk: technology-audit/audits/esp32-iq-capture-2026-11/desk/esp-sdr
method: source + prior register audit; no new RAW campaign
```

## Executive Summary

| Key | Value |
|-----|-------|
| **LO_RANGE** | esp-iq soft clamp **2400–2484 MHz** via `set_chanfreq`; upstream FREQ software **100–6000 MHz**; absolute RF lock **UNKNOWN** |
| **RF_BANDWIDTH** | Analog filter **exists upstream** (`BANDWIDTH`, BBTOP I2C, S3 ~13–69 MHz two-sided approx.); **not ported** in esp-iq CAP path → PHY auto |
| **SAMPLE_RATES** | S3: **80 / 40 / 16 MS/s** (rate codes **0 / 1 / 6**); hardware dump clocks, no software resampling |
| **CAPTURE_LENGTH** | Single snapshot **N ≤ 16380** words (`IQ_WORDS` / `IQ_CAP16_MAX_SAMPLES`) = ~64 KiB SRAM aperture |
| **CAP16** | **FOUND** in esp-iq + upstream — wire format **16 bit/sample (8+8)**, not “16 MS/s” |
| **CAP20** | **FOUND in upstream esp-sdr@3ab3b65**; **NOT_FOUND in esp-iq product source** — wire format **20 bit/sample (10+10 packed)**, not “20 MS/s” |
| **DUMP_CTRL** | S3 `0x60033d5c`: n[14:0], rate bits 15/16, done 18, trig 19, enable 31 |
| **MAX_N** | **16380** = snapshot SRAM aperture (HW bank + SW ceiling); field width alone would allow ≤32767 |
| **RAW_FORMAT** | PHY 10-bit I/Q → CAP16 upper 8 → signed int8 `(I, Q_wire)` with **`Q_math = −Q_wire`** |
| **NCO** | **TX-side** construct in lab paths; **not** the RX LO setter for CAP16 |
| **ADC** | Undocumented modem dump; I[9:0], Q[19:10] signed 10-bit + gain[27:20] per word |
| **PLL** | Upstream: `set_chanfreq` ± `set_rf_freq_offset` + optional alternate LO; esp-iq ports **only `set_chanfreq`** (no offset helper) |

---

## TEST 0 — Repo / vendor inventory

| Item | Result | Class |
|------|--------|-------|
| esp-iq HEAD (pre this commit) | `3f5cc83` | FACT |
| git submodules (esp-iq) | **none** for esp-sdr | FACT |
| esp-sdr in product tree | **not vendored**; CAP16 logic **ported** | FACT |
| Upstream pin in adapter | `ESPARGOS/esp-sdr@3ab3b65bb62f2d9427ee33c2c3b627427e729294` | FACT |
| Desk clone (audit SoT for CAP20) | `technology-audit/.../desk/esp-sdr` @ same commit | FACT |
| Hub base pin | `esp-hub-base` via `SYNC.md` / manifest (orthogonal to CAP dump) | FACT |

Full file list: `SOURCE-INVENTORY.md`.

---

## TEST 1 — CAP16 path (end-to-end)

```
Host LabRx: IQ CFG <n> <rate> <freqMhz>
         → CAP16 <n> <rate>
         ↓
IqSerialLab.cpp          parse CFG / CAP16
         ↓
IqCaptureController      validate N/rate; allocate payload; CRC
         ↓
EspSdrCaptureAdapter::capture
         ↓
prepare_rx(freqMhz)      set_chanfreq + PBUS RX power/clock + AGC(manual=0)
         ↓
dump_once(n, rateCode)   SRAM owner → DUMP_LANE → DUMP_CTRL pulse → wait done
         ↓
IQ_BUFFER @ 0x3fcd0000   n × uint32 words (10-bit I/Q + gain)
         ↓
pack_iq8_to              I[9:2], Q[19:12] → int8 wire bytes
         ↓
esp_rom_crc32_le         CRC of packed bytes
         ↓
Serial: "DATA n crc us\n" + payload
```

| Layer | File | Symbol / register |
|-------|------|-------------------|
| Host | `host/analyzer/tests/live_a134_phase2i_slzb_stimulus.py` | `LabRx.cap16` → `IQ CFG` then `CAP16` |
| UART | `esp-iq/src/iq/IqSerialLab.cpp` | `CAP16 `, `IQ CFG ` |
| Controller | `IqCaptureController.cpp` | `capture()` |
| Types | `IqCaptureTypes.h` | `IQ_CAP16_MAX_SAMPLES=16380`, `IqRateCode` |
| Tune | `EspSdrCaptureAdapter.cpp` | `prepare_rx` → `set_chanfreq(use,0)` |
| Dump | same | `DUMP_CTRL_REG=0x60033d5c`, `DUMP_LANE_REG=0x60033d90`, `SRAM_OWNER_REG=0x600c101c` |
| Buffer | same | `IQ_BUFFER=((uint32_t*)0x3fcd0000)` |
| Pack | same | `pack_iq8_to` |
| CRC/TX | same + SerialLab | zlib CRC32 + `DATA` framing |

**DMA:** Snapshot path uses the **modem dump engine → fixed SRAM bank**, not a host-visible DMA ring. Continuous/ring modes exist **upstream only** (`ring_capture.c`); not in esp-iq CAP16 adapter.

---

## TEST 2–3 — CAP20

### Search basis (esp-iq product)

`rg` over product `*.{c,cpp,h,hpp,py}` (excluding evidence dumps): **0 hits** for `CAP20`, `CAP_20`, `CAPTURE20`, `20BIT`, `pack_iq20`.

### Upstream (desk esp-sdr@3ab3b65)

**CAP20 = FOUND.**

| Item | Value | Class |
|------|-------|-------|
| Command | `CAP20 <n> <rate>` | FACT (`burst_commands.h`) |
| CAP16 relation | `CAP16` rewrites to `CAP20` then packs **format 16** | FACT |
| Same dump? | **Yes** — same `capture(n, rate, format)` / DUMP_CTRL | FACT |
| Meaning of “20” | **20 bits per complex sample** (10+10), **not** 20 MS/s | FACT (`protocol.md`, `burst_capture.h`) |
| Packer | `pack_iq()` — LSB-first packed; `ceil(n*20/8)` bytes | FACT |
| Max N | same `IQ_WORDS` (16380 on S3) | FACT |
| Rates | same divider codes | FACT |
| CRC | same zlib over packed bytes | FACT |

### Comparison

| Property | CAP16 | CAP20 |
|----------|-------|-------|
| Source (esp-iq) | `pack_iq8_to` | **NOT implemented** |
| Source (esp-sdr) | `pack_iq8` / format 16 | `pack_iq` / format 20 |
| Command | `CAP16 n rate` | `CAP20 n rate` |
| Dump register | same DUMP_CTRL | same |
| Mode | snapshot | snapshot |
| Sample width (wire) | 16 bit/sample (8+8) | 20 bit/sample (10+10 packed) |
| Native ADC fields | 10+10 (truncated to 8+8) | 10+10 (full) |
| Sample rate | independent (0/1/6) | independent (0/1/6) |
| Max N | 16380 | 16380 |
| Duration | N/Fs | N/Fs (identical aperture) |
| Buffer | same IQ_BUFFER | same |
| Host format | 2×int8 `(I,−Q)` | packed IQ10 `(I,−Q)` |
| RF meaning | none (packing only) | none (packing only) |
| Bandwidth | unaffected | unaffected |

**FACT:** CAP20 does **not** raise Max N or capture duration vs CAP16. It only preserves ADC LSBs.

---

## TEST 4 — FREQ / LO / NCO

### esp-iq call chain for “FREQ 2437”

There is **no** standalone `FREQ` UART command in esp-iq SerialLab. Frequency is set by:

1. `IQ CFG <n> <rate> <2437>` → `cfg.freqMhz = 2437`
2. `CAP16 …` → `prepare_rx(2437)` → `set_chanfreq(2437, 0)` (Wi‑Fi grid) + PBUS RX enable

Units: **integer MHz**. Soft range check: outside **2400…2484** → forced **2412** (log + clamp). Non-WiFi labels inside that window: **still call `set_chanfreq(requested)`** (no `set_rf_freq_offset` port).

### Upstream esp-sdr

| Term | Meaning | Class |
|------|---------|-------|
| **`FREQ <MHz>`** | Command names the **receive LO** (`rx_lo.h`: “frequency command always names the receive LO”) | FACT |
| Software range | `RX_FREQ_MIN=100` … `RX_FREQ_MAX=6000` | FACT |
| Tune path (S3) | `s3_tune` → `set_chanfreq` on Wi‑Fi grid **or** `set_chanfreq(2412)` + `set_rf_freq_offset(...)` off-grid | FACT |
| Accept ≠ lock | protocol.md: accepting FREQ does not guarantee PLL lock | FACT |
| **LO** | Receive local oscillator / RF center reference for baseband | FACT (usage) |
| **NCO** | Not used as RX LO in CAP path; lab TX uses NCO-clear discrimination | FACT |

### Definitions used going forward

| Name | Precise meaning in this stack |
|------|-------------------------------|
| **FREQ / freqMhz** | Host/firmware **requested receive LO label** (MHz integer) |
| **LO** | Same intended RF center for RX (esp-iq lab jargon = `freqMhz`) |
| **NCO** | Digital TX carrier/offset construct — **orthogonal** to CAP16 LO set |
| **RF center (absolute)** | Physical RF Hz on air — **UNKNOWN** without external SA |

---

## TEST 5 — LO frequency range

```
SOURCE_LO_MIN (esp-iq soft):     2400 MHz   # prepare_rx clamp lower
SOURCE_LO_MAX (esp-iq soft):     2484 MHz   # prepare_rx clamp upper
SOURCE_FREQ_MIN (upstream cmd):  100 MHz    # RX_FREQ_MIN
SOURCE_FREQ_MAX (upstream cmd):  6000 MHz   # RX_FREQ_MAX
HARDWARE_LO_MIN:                 UNKNOWN    # no Espressif TRM LO span in tree
HARDWARE_LO_MAX:                 UNKNOWN
ACTUAL_VALIDATED_BY_US:          2402–2480 MHz accepted by esp-iq CAP16 (measurement FACT; not absolute RF cal)
```

| Limit class | Value |
|-------------|-------|
| SOURCE_LIMIT (esp-iq) | 2400–2484 soft clamp; Wi‑Fi grid preferred |
| SOURCE_LIMIT (esp-sdr FREQ) | 100–6000 |
| HARDWARE_LIMIT | UNKNOWN (undocumented PHY) |
| ACTUAL_MEASUREMENT | LO settings 2402–2480 produced format-valid CAP16 on .88 |

---

## TEST 6 — RF bandwidth (do not mix)

| Kind | In source? | Values | Physical meaning |
|------|------------|--------|------------------|
| **Analog RF/IF filter** | Upstream `BANDWIDTH` → `rx_bandwidth_dcap` → I2C BBTOP | S3 advertised **[13,69,1,0]** MHz; `0` = open | Approximate **two-sided** usable BW (noise FFT), not precision −3 dB |
| **esp-iq CAP path** | **No BANDWIDTH port** | PHY auto (`rx_filter` not used) | Default calibrated filter |
| **ADC / dump Nyquist** | Rate codes | ±40 / ±20 / ±8 MHz for 80/40/16 MS/s | Digital complex Nyquist of IQ stream |
| **FFT analysis BW** | Host | window/NFFT choice | Analysis only |
| **Decimation** | Snapshot CAP | **None** on S3 CAP path (comment: “No software resampling”) | — |

**REJECTED mix:** “±10 MHz RX bandwidth” as if it were the DUMP_CTRL rate or Max N. Any ~10 MHz usable observation remains **measurement INFERENCE**, not a hard-coded source constant.

---

## TEST 7 — Sample rates

| Requested code | Hardware rate | DUMP_CTRL | Class |
|---------------:|--------------:|-----------|-------|
| 0 | 80 MS/s | no rate bits | FACT |
| 1 | 40 MS/s | bit15 | FACT |
| 6 | 16 MS/s | bit16 | FACT |
| other | rejected | — | FACT (`IQ_ERR_BAD_RATE` / upstream `ERR rate`) |

Upstream comment (S3 `receiver.c`): verified with B210; bit15 halves 80→40; bit16 selects 16 MS/s HW path.

`capture_duration = N / Fs` with Fs from the table — **FACT as math** when Fs is the dump IQ rate (as coded).

| N | Fs | Duration |
|--:|---:|---------:|
| 16380 | 16e6 | **1023.75 µs** |
| 16380 | 40e6 | 409.50 µs |
| 16380 | 80e6 | 204.75 µs |

---

## TEST 8 — DUMP_CTRL / RATE / N

S3 `DUMP_CTRL @ 0x60033d5c` (esp-iq + upstream):

| Bits | Encoding |
|-----:|----------|
| 0–14 | sample/word count `n` |
| 15 | 40 MS/s |
| 16 | 16 MS/s |
| 18 | done (HW) |
| 19 | trigger pulse |
| 31 | enable (`0x80000000`) |

esp-iq encode:

```c
rate_bits = rateCode==1 ? (1<<15) : rateCode==6 ? (1<<16) : 0;
ctrl = 0x80000000u | rate_bits | n;
```

| Question | Answer | Class |
|----------|--------|-------|
| Is N=16380 HW max? | **Snapshot bank size** (`IQ_WORDS`); 16380×4≈65520 B ≈ 64 KiB aperture | FACT |
| Is it only CAP16 transport? | **No** — same limit for CAP/CAP16/CAP20 upstream | FACT |
| Can field hold larger n? | bits[14:0] ≤ 32767 numerically; aperture still 16380 | FACT |
| Longer aperture? | Multi-dump / ring / Stage-2 — not larger single snapshot N | FACT |

**N=16380 @ 16 MS/s ≈ 1.024 ms** = **HARDWARE SNAPSHOT APERTURE LIMIT** (as coded) × rate, **not** a CAP16-only software quirk.

---

## TEST 9 — Duration vs bandwidth

| Quantity | Implementation value |
|----------|----------------------|
| RF analog BW | Upstream controllable; **esp-iq default PHY** |
| Sample rate Fs | 80/40/16 MS/s |
| N | ≤16380 |
| Capture duration | `N/Fs` |
| FFT bandwidth | host analysis ≤ Fs (Nyquist ±Fs/2) |

Higher `RATE` → higher Fs / wider **digital** Nyquist. Analog filter is **independent** upstream; in esp-iq it is **not** commanded per capture.

---

## TEST 10 — 10-bit → int8 (source proof)

`EspSdrCaptureAdapter.cpp` `pack_iq8_to` (exact esp-sdr `pack_iq8`):

```c
out[2*j]     = (uint8_t)((w >> 2) & 255);   // I[9:2]
out[2*j + 1] = (uint8_t)((w >> 12) & 255);  // Q[19:12] = Q_wire
```

Host (`iqviz.decode_cap16`): reinterpret as signed int8; **`Q_math = -Q_wire`**.

Upstream CAP20 uses `pack_iq` (full 20 bits) — **different wire**, same dump words.

---

## TEST 11 — Upstream primary sources

| Need | Primary source |
|------|----------------|
| RF tuning | `esp32s3/receiver.c` `s3_tune`, `rx_lo.h`, `rx_tuning.h` |
| LO range (software) | `RX_FREQ_MIN/MAX` |
| RF bandwidth | `rx_bandwidth.h`, `BANDWIDTH` cmd, `burst_limits.h` |
| Sample rate | `receiver.c` rate_bits comments + `LIMITS?` |
| ADC / word | `how-it-works.md` bit layout |
| Capture modes | `burst_commands.h`, `burst_capture.h`, `protocol.md` |

No web speculation used.

---

## TEST 12 — Prior claims vs source

| Bisheriger Claim | Source-Evidence | Ergebnis |
|------------------|-----------------|----------|
| LO 2402–2480 funktioniert | esp-iq accepts + CAP16 OK; absolute RF UNKNOWN | **FACT** (accept/capture); RF cal still **UNKNOWN** |
| LO kann frei gesetzt werden | Upstream 100–6000; esp-iq clamps 2400–2484; no lock check | **PARTIAL FACT** / **INFERENCE** if “free+locked” |
| ±10 MHz RX-Bandbreite | Not a source constant; analog ≤~69 MHz open; Nyquist rate-dependent | **INFERENCE** (meas) / not SOURCE FACT |
| ±40 MHz bei rate0 | Digital Nyquist @ 80 MS/s | **FACT** (Nyquist math); ≠ analog BW |
| 16 MS/s | rate code 6 | **FACT** |
| 40 MS/s | rate code 1 | **FACT** |
| 80 MS/s | rate code 0 | **FACT** |
| N=16380 max | `IQ_WORDS` / aperture | **FACT** |
| Capture ≈1.024 ms | N/16e6 | **FACT** (math @ rate6) |
| CAP16 = 16-bit | protocol: 16 bits/sample wire | **FACT** |
| CAP16 = 16 MS/s | conflation | **REJECTED** as identity |
| CAP20 existiert | upstream yes; esp-iq no | **FACT** (split) |
| NCO = LO | NCO is TX path | **REJECTED** |
| FREQ = absolute RF | FREQ/LO label; absolute UNKNOWN | **REJECTED** as absolute claim |

---

## TEST 13 — Mechanisms vs LO-scan anomalies

Can source explain elevated RMS @ 2402–2411, quiet CH11 aperture, LO2469 outlier?

| Mechanism in source | Present in esp-iq? | Explains anomaly? |
|---------------------|--------------------|-------------------|
| Off-grid `set_rf_freq_offset` | **No** (not ported) | Possible for non-grid LOs — **HYPOTHESIS**, not proven |
| Alternate LO divider (1842–2209) | Upstream only; N/A in 2.4 GHz | **No** for 2402–2480 |
| Analog BANDWIDTH/GAIN regimes | No BANDWIDTH cmd; AGC auto | Could vary — **UNKNOWN** |
| PLL lock verify | None | Accept≠lock — **UNKNOWN** contributor |
| Hard-coded 2402–2411 special case | **Not found** | **NOT_OBSERVED** in source |

**Do not claim** source causes the LO-scan RMS regimes. Mechanisms exist that *could* affect tune/filter/gain; attribution remains **UNKNOWN**.

---

## TEST 14 — CAP20 relevance (special finding)

1. Alternate **pack** mode on **same** dump — **YES** (upstream).
2. Different sample **resolution** (full 10-bit) — **YES**.
3. Different sample **rate** — **NO**.
4. Different max N — **NO**.
5. Bypass N=16380 — **NO**.
6. Multi-ms single capture — **NO** (same aperture).
7. Usable for analyzer — only after host CAP20 unpacker + format contract.
8. RAW impact — new wire layout; current CAP16 SoT insufficient alone.
9. Upstream unused by esp-iq — **YES**.

**Minimal next implementierungsschritt (description only):**  
Port `pack_iq` + `CAP20` SerialLab command mirroring esp-sdr `burst_commands.h`, add host unpacker + format schema `esp-iq.cap20_raw_format.v1`, keep N≤16380. **Do not** expect longer apertures from CAP20 alone.

---

## FACTS

- CAP16 in esp-iq is ported esp-sdr dump + `pack_iq8`; pin `3ab3b65`.
- CAP16 names **16-bit wire samples**; rate is separate (0/1/6).
- CAP20 exists upstream as **20-bit packed IQ10**; absent from esp-iq source.
- Single-shot Max N = **16380** = S3 dump SRAM aperture.
- DUMP_CTRL encodes N and rate; trigger/done handshake as documented.
- esp-iq LO set = `set_chanfreq` with soft 2400–2484 clamp; no `set_rf_freq_offset`.
- Upstream FREQ software window 100–6000 MHz; FREQ names receive LO.
- Analog BW control exists upstream; **not** in esp-iq CAP path.
- Q wire polarity: `Q_math = −Q_wire` (protocol + packer).

## INFERENCES

- Lab “±10 MHz usable” is empirical, not a firmware constant.
- Off-grid LO accuracy on esp-iq may differ from full esp-sdr (missing offset path).
- Short ~1 ms apertures routinely miss bursty WLAN (timing), independent of LO code.

## UNKNOWN

- Hardware PLL/VCO absolute min/max (no TRM).
- Absolute RF Hz vs FREQ label without SA.
- Cause of LO-scan high-RMS pocket / LO2469 outlier.
- Whether enabling CAP20 would change RF detection quality (resolution only).

## REJECTED

- CAP16 ≡ 16 MS/s.
- CAP20 ≡ 20 MS/s.
- NCO ≡ RX LO.
- FREQ accept ≡ absolute RF calibration.
- CAP20 as a way past N=16380 / multi-ms single dump.
- ±40 MHz Nyquist ≡ analog RF filter width.

## NEXT STEP (max 3)

1. **Decide:** remain CAP16-only vs port CAP20 unpack (resolution only; same N).
2. **If off-grid LO accuracy matters:** evaluate porting `set_rf_freq_offset` / `s3_tune` parity from esp-sdr (forensics/measurement first).
3. **Longer aperture:** Stage-2 multi-dump/ring — not CAP20, not larger N on DUMP_CTRL snapshot.

---

## Classification reminder

Measurement campaigns (WLAN scan, Phase 2G/2H) remain valid as **measurement FACTS**. This audit converts packing/rate/N/CAP20 **naming** and **limits** to **SOURCE FACTS**, and corrects conflations above.
