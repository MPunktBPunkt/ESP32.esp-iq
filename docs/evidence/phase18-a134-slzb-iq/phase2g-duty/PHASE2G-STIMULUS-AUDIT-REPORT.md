# Phase 2G Stimulus Audit

```yaml
audit_id: A-2026-134
phase: 2G-stimulus-audit
date: 2026-12-03
product_repo: ESP32.esp-iq
head_measurement: 2ef693b
status: PARTIAL
```

## Status

| Layer | Status |
|-------|--------|
| PHASE2G measurement | **COMPLETE** (unchanged) |
| PHASE2G stimulus assurance | **INCOMPLETE** |
| SLZB_CH11_RF | **NOT_PROVEN** |
| 3B ring | **NOT_IMPLEMENTED** |

## 1. Original Phase 2G Measurement

FACT (unchanged): N=16380, LO2403/2407, 200 TX + 100 IDLE each, format_check 600/600, no reproducible Off-DC TX > IDLE_max.

Measurement SoT: `PHASE2G-REPORT.md`.

## 2. Broadcast / ACK Finding

| Property | Result | Class |
|----------|--------|-------|
| `DstAddr = 0xFFFF` | Zigbee NWK broadcast | **FACT** (`live_a134_phase2g_duty.py`) |
| `DstEndpoint = 0xFF` | broadcast endpoint | **FACT** |
| `Options = TransmitOptions.NONE` | no APS ACK requested | **FACT** |
| Broadcast MAC-ACK | **NOT_APPLICABLE / NO_ACK_EXPECTED** | FACT (IEEE 802.15.4 broadcast) |
| `tx_ok` meaning | AF.DataRequest **SREQ Status=SUCCESS** (stack accepted request) | **FACT** |
| `tx_ok` ⇒ MAC-ACK | **REJECTED** | correction |
| `tx_ok` ⇒ proven RF burst | **REJECTED** | correction |

**Corrected inference (do not delete prior text elsewhere — mark REJECTED):**  
Earlier wording that treated flood `tx_ok` / “stack TX confirmed” as evidence of MAC-ACK’d or RF-proven on-air frames is **REJECTED**. Phase 2G already noted `tx_ok ≠ on-air frames`; this audit tightens that to: **broadcast has no MAC-ACK path at all**.

## 3. TX Power Semantics

| Item | Value | Class |
|------|-------|-------|
| Requested | `SYS.SetTxPower.Req(TXPower=5)` via `--tx-power-dbm 5` | **FACT** |
| zigpy_znp API label | `TXPower` documented as **dBm** | **FACT** (local `zigpy_znp/commands/sys.py`) |
| `StatusOrPower` logged | yes (`tx_power_rsp` / `tx_power_rsp_StatusOrPower`) | **FACT** |
| Phase 2G observed rsp | `0` (both LOs) | **FACT** |
| rsp meaning | Z-Stack 3.30+: status SUCCESS **or** older stacks: applied power — ambiguous | **UNKNOWN** which |
| Effective RF output dBm | — | **UNKNOWN** |
| `"5" = 5 dBm` absolute RF | not proven by rsp alone | **NOT FACT** |
| ioBroker `transmitPower` | `null` on `system.adapter.zigbee.0` | **FACT** (config only) |

## 4. Existing RAW Recheck

Offline only (existing Phase 2G RAWs). LO2403: 8 TX with `E_offdc > IDLE_p99`, **0** with `E_offdc > IDLE_max`.

| Finding | Class |
|---------|-------|
| 7/8 outlier Off-DC spectral peaks ≈ **+527…+539 kHz** | FACT |
| That band sits at the **+540 kHz mirror** of the known −540 kHz artifact; Off-DC definition `[+0.5,+3.0] MHz` **includes** this lobe | FACT / metric-definition note |
| No TX-only coherent Zigbee-like Off-DC structure vs IDLE | INFERENCE |
| Consistent with floor/ADC/artifact variance | INFERENCE |

Plots: `plots/stimulus_audit/lo2403_outliers8_vs_idle_psd.png`, `…/lo2403_offdc_peak_hist.png`  
Summary: `summaries/stimulus_audit_lo2403_outliers.json`

## 5. WSDCGQ Address

| Field | Value | Class |
|-------|-------|-------|
| IEEE | `0x00158d0005447a81` | FACT |
| Short (NWK) | **`0x6DE4`** (28132) | **FACT** |
| Source | ioBroker `zigbee.0` `sendTo getDevices` → `info.device.nwk` | FACT |
| Live at audit | available=true, LQI high pre-test | FACT |
| Type | EndDevice (`lumi.weather`) | FACT |

## 6. Unicast Verification

Harness: `host/analyzer/tests/live_a134_phase2g_unicast_verify.py` + `--dst-short` on duty harness.  
Evidence dir: `docs/evidence/phase18-a134-slzb-iq/phase2g-stimulus-audit/` (no overwrite of Phase 2G RAWs).

| Metric | Result |
|--------|--------|
| Requests | 40 unicast → `0x6DE4` EP1 |
| `tx_ok` (SREQ) | 40 |
| `tx_fail` | 0 |
| `data_confirm_ok` | **0** |
| `data_confirm_timeout` | **40** |
| `StatusOrPower` | 0 |
| CAP16 during test | **skipped** (ACK path not verified) |
| `UNICAST_STIMULUS` | **NOT_VERIFIED** |
| `UNICAST_ACK_EVIDENCE` | **FAIL** |

INFERENCE: sleepy EndDevice + no AF.DataConfirm within 2 s ⇒ no MAC-delivery confirmation in this probe. SREQ accepts alone remain non-proof (same class as broadcast `tx_ok`).

## 7. Corrected Evidence Chain

```text
AF.DataRequest broadcast 0xFFFF
  → SREQ SUCCESS (= tx_ok)
  → NOT MAC-ACK
  → NOT proven RF aperture energy

SYS.SetTxPower(TXPower=5)
  → requested value FACT
  → absolute RF dBm UNKNOWN

Phase2G CAP16 Off-DC TX vs IDLE
  → NOT_OBSERVED (measurement FACT stands)
```

## 8. FACT / INFERENCE / UNKNOWN / REJECTED

| Class | Content |
|-------|---------|
| FACT | Broadcast dest; measurement COMPLETE; Off-DC NOT_OBSERVED; WSDCGQ nwk=0x6DE4; unicast SREQ 40/40; DataConfirm 0/40; StatusOrPower=0 logged |
| INFERENCE | +530 kHz outlier peaks = artifact mirror bleed into Off-DC metric; sleepy-ED explains missing DataConfirm |
| UNKNOWN | Absolute TX power dBm; whether SREQ-accepted frames always left the radio; true on-air duty |
| REJECTED | `tx_ok`⇒MAC-ACK; `tx_ok`⇒RF proven; `400 TX dumps`⇒`400 proven strong RF bursts`; `"5"`⇒proven `5 dBm` RF |

## 9. Final Verdict

```text
PHASE2G_MEASUREMENT: COMPLETE
PHASE2G_STIMULUS_ASSURANCE: INCOMPLETE
STIMULUS_RF_ASSURANCE: INCOMPLETE
BROADCAST_ACK_EVIDENCE: NOT_APPLICABLE
TX_POWER_ABSOLUTE: UNKNOWN
SLZB_BURST_IN_APERTURE: NOT_OBSERVED
SLZB_CH11_RF: NOT_PROVEN
RF_STIMULUS_PROVEN: NO
3B_RING: NOT_IMPLEMENTED
```

## 10. Next Step

Next information gain is on the **stimulus side** (unicast/ACK or independent TX-power/RF proof), **not** larger CAP16 volume or Stage-2 ring. No 3B in this audit.
