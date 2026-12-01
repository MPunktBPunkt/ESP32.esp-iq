# Phase 1 — SLZB-06 forensics

Secrets from `/config` (Wi‑Fi PSK, etc.) are **not** recorded here.

## Device / firmware

| Item | Value | Class |
|------|-------|-------|
| Hostname | SLZB-06 | FACT (`/config`) |
| IP | 192.168.178.133 | FACT |
| TCP serial port | 6638 | FACT (`/config.port`, metrics, TCP connect) |
| Baud | 115200 | FACT (`/config.baud`) |
| coordMode | 1 (network/socket coordinator mode) | FACT (`api2?action=1&param=coordMode`) |
| Radio FW / Z-Stack date | 20240710 | FACT (logs, ZNP metadata, ioBroker) |
| Chip (ZNP) | CC2652 | FACT (`zigpy-znp` node_info.model) |
| Manufacturer | Texas Instruments | FACT (ZNP) |
| IEEE | `00:12:4b:00:2f:8e:55:d1` | FACT (ZNP + ioBroker) |
| Channel | 11 | FACT (ZNP network_info + ioBroker) |
| PAN ID | 5706 (0x164A) | FACT (ZNP / ioBroker native) |
| Extended PAN ID | `1e:93:2b:53:f6:d2:ce:46` | FACT (ZNP; endian/display vs ioBroker string `46ced2f6532b931e`) |
| Network device table | empty (coordinator only) | FACT (ioBroker `No devices` / getDevices) |
| TX power | not read as numeric dBm | UNKNOWN (`tx_power=None` in ZNP network_info) |
| ESP/web FW | whtnwFw 20240830 in `/config` | FACT |
| Device temp (metrics) | ~66–67 °C observed | FACT (ephemeral) |

## Interfaces

| Interface | Observation | Class |
|-----------|-------------|-------|
| HTTP `/config` | JSON settings | FACT |
| HTTP `/metrics` | Prometheus-like socket client gauges | FACT |
| HTTP `api2` | actions 0..8 (page/param/scan/hex/cmd/log/flash/…) | FACT (JS + probes) |
| `api2` `API_CMD` | includes `CMD_ZB_ENERGY_SCAN`, RST, LED, IEEE R/W | FACT (JS enum) |
| Energy scan while ZNP client held port | `{"energy":false}` / scan err | FACT |
| `API_SEND_HEX` | present in UI JS | FACT (exists); **effective RF TX behavior** UNKNOWN (not proven here) |
| SSH | connection refused | FACT |
| Exclusive TCP 6638 | one client; ioBroker herdsman holds when enabled | FACT |

## TX mechanisms evaluated

| Mechanism | Result | Class |
|-----------|--------|-------|
| ioBroker `letsPairing` / permit join | Opens network (“Opened zigbee Network for N seconds”) | FACT (logs) |
| Permit-join as continuous RF source on empty net | Not shown to produce dense CAP16-visible energy | UNKNOWN / weak |
| `CMD_ZB_ENERGY_SCAN` | RX measurement, not TX source | REJECTED as TX |
| Continuous CW from SLZB | No proven API | UNKNOWN / likely unavailable |
| **zigpy-znp `AF.DataRequest` broadcast** | `Status.SUCCESS` repeatedly (thousands/session) | **FACT — selected TX** |
| Raw 802.15.4 PHY test tone | Not found on this interface set | UNKNOWN |

## Selected TX chain

```text
Host zigpy-znp
  → TCP 192.168.178.133:6638
  → ZNP AF.DataRequest (Dst=0xFFFF, Cluster 0x0006, short payload)
  → CC2652 MAC/PHY (expected 802.15.4 on ch11)
  → RF
```

Priority match: reproducible short coordinator-originated traffic (not a single hand-crafted PSDU editor, but deterministic ZNP frame TX with SUCCESS status).
