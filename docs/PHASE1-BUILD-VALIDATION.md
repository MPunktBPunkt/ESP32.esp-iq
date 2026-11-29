# Phase 1 — Build / Define-Gate Validation

```yaml
date: 2026-11-29
board: ESP32-S3 N8R2 (.88)
mac: 68:b6:b3:29:33:9c
ip: 192.168.178.88
uart: /dev/ttyACM0 (CH343 1a86:55d3)
flash_port: /dev/ttyACM1 (Espressif USB-JTAG 303a:1001)
fqbn: esp32:esp32:esp32s3:PSRAM=enabled,FlashSize=8M,PartitionScheme=min_spiffs
arduino_core: esp32:esp32 3.3.11
hub_base: 1.12.0 @ 82019757887ecc982de0af0debc51fc22c78f8c9
consumer_fw: 0.1.0
repo_commits: see git log (vendor + define-gate + validation)
```

## Build commands

```bash
IQ=1 ./scripts/build.sh esp32s3   # ON
IQ=0 ./scripts/build.sh esp32s3   # OFF
arduino-cli upload -p /dev/ttyACM1 --fqbn 'esp32:esp32:esp32s3:PSRAM=enabled,FlashSize=8M,PartitionScheme=min_spiffs' \
  --input-dir esp-iq/build/esp32.esp32.esp32s3.iq1
```

## Binary hashes

See `docs/evidence/phase1/bin-sha256.txt`.

| Image | Size | SHA-256 (prefix) |
|-------|------|------------------|
| `iq.0.1.0.iq1.esp32s3.bin` | 1251504 | `d6014691…` |
| `iq.0.1.0.iq0.esp32s3.bin` | 1247520 | `d8a59c4a…` |

## Tests

| ID | Result | Evidence |
|----|--------|----------|
| TEST-P1-01 Build OFF | **PASS** | compile OK, bin produced |
| TEST-P1-02 Build ON | **PASS** | compile OK, bin produced |
| TEST-P1-03 OFF → no IQ path | **PASS** | no `[IQ]`/`iqEnabled`/`/api/iq` strings in OFF bin; boot log no `[MOD] begin iq`; `/api/ui/tabs` → `[]` |
| TEST-P1-04 ON → module init | **PASS** | boot: `[MOD] begin iq` + `[IQ] module enabled` + `initialized`; `/api/iq/status` 200 |
| TEST-P1-05 Hub regression | **PASS** | WiFi AutoConnect, Web UI gzip 200, Hub heartbeat `hub_ok`, `/api/status` 200 |
| TEST-P1-06 S3 flash/boot | **PASS** | upload verified; ready state on `.88` |

## Runtime excerpts (ON)

```text
=== ESP-Hub v0.1.0 ===
[HW] Chip=ESP32-S3 …
[WiFi] IP: 192.168.178.88 …
[WEB] http://192.168.178.88/
[MOD] begin iq
[IQ] module enabled
[IQ] module initialized (phase1, capture=deferred)
[IQ] targetSupported=1
[BC] hub_ok arg=0
[SYS] state=ready
```

`/api/iq/status`:

```json
{"module":"iq","enabled":true,"targetSupported":true,"capturing":false,"phase":"1-build","begun":true,"fw":"0.1.0"}
```

## Notes

- Serial application log is on **UART CH343 `/dev/ttyACM0`**, not USB-JTAG ACM1 (ROM only).
- NVS device name may still show prior product (`bt-analyzer`) — Hub/WiFiManager persistence; not an IQ defect.
- OFF `/api/iq/status` returned HTTP **302** (no IQ route registered) — not a 200 IQ payload.
- Vendor check: `python3 esp-iq/tools/hub_base_sync.py check` → **CLEAN**.
- Hub working HEAD during Phase 1 was `f8c9f93…` while pin remains `8201975…` (sync uses pin).

## Classification

| Tag | Item |
|-----|------|
| FACT | ON/OFF S3 builds succeed |
| FACT | Define gate removes IQ strings/registration when OFF |
| FACT | IqModule begin observable on `.88` when ON |
| FACT | Hub WiFi/Web/Heartbeat still reach ready |
| INFERENCE | Module boundary ready for Phase-2 CAP16 adapter |
| HYPOTHESIS | Future EspSdrCaptureBackend fits under `src/iq/` without core forks |
| UNKNOWN | CAP16 transport performance inside this hub image |
| REJECTED | PlatformIO for this product; RFMonitor merge; fake capture PASS |
