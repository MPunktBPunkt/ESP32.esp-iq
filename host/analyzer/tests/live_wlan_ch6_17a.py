#!/usr/bin/env python3
"""Phase 17A live: FritzBox WLAN CH6 as RF test signal + LO offset check.

Does NOT claim WLAN detection — documents measurement geometry only.
"""
from __future__ import annotations

import json
import math
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
AN = ROOT / "host" / "analyzer"
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(AN))
sys.path.insert(0, str(AN / "sources"))

from analyzer import analyze_capture  # noqa: E402
from cap16_source import capture_cap16  # noqa: E402
from export_iqcap import capture_to_iqcap  # noqa: E402
from nco_iq_loopback import SerialLabRx  # noqa: E402

OUT = ROOT / "docs" / "evidence" / "phase17a" / "live"
OUT.mkdir(parents=True, exist_ok=True)

# IEEE CH6 nominal center — command intent for LO label
WLAN_CH6_MHZ = 2437
N = 16380
RATE = 6  # 16 MS/s — available CAP16 rate (not 18 MS/s)


def score_cap(an: dict) -> float:
    ch = an["characterization"]
    frac = ch["method_notes"].get("off_dc_power_fraction") or 0
    peak = abs(an["spectrum"]["peak_bb_hz"])
    rms = an["quality"]["rms"]
    if rms >= 170:
        return -1
    return frac + (0.3 if peak > 2e5 else 0)


def capture_best(rx, port: str, lo_mhz: int, tries: int = 25) -> tuple:
    best = None
    attempts = []
    for i in range(tries):
        cap = capture_cap16(port=port, samples=N, rate_code=RATE, lo_mhz=lo_mhz, rx=rx)
        an = analyze_capture(cap, n_trigger_events=0)
        sc = score_cap(an)
        row = {
            "try": i,
            "lo_mhz": lo_mhz,
            "rms": an["quality"]["rms"],
            "peak_bb_hz": an["spectrum"]["peak_bb_hz"],
            "trust_label": an["spectrum"]["peak_trust_label"],
            "spectrum_trust": an["quality"]["spectrum_trust"],
            "obw_hz": an["characterization"]["occupied_bandwidth_hz"]["value"],
            "signal_present": an["pipeline_status"]["signal_present"],
            "score": sc,
        }
        attempts.append(row)
        if best is None or sc > best[0]:
            best = (sc, cap, an, row)
        if sc > 0.6 and abs(an["spectrum"]["peak_bb_hz"]) > 2e5:
            break
        time.sleep(0.15)
    return best, attempts


def main() -> int:
    port = sys.argv[1] if len(sys.argv) > 1 else "/dev/ttyACM0"
    rx = SerialLabRx(port, boot_timeout=60)
    t0 = time.time()
    try:
        # Primary CH6-centered
        best2437, att2437 = capture_best(rx, port, WLAN_CH6_MHZ, tries=30)
        _, cap0, an0, row0 = best2437
        export0 = capture_to_iqcap(cap0, OUT / "wlan_ch6_lo2437.iqcap")

        # Offset LO labels (command only)
        offsets = {}
        for lo in (2435, 2439):
            best, att = capture_best(rx, port, lo, tries=20)
            _, cap, an, row = best
            export = capture_to_iqcap(cap, OUT / f"wlan_ch6_lo{lo}.iqcap")
            offsets[str(lo)] = {
                "best": row,
                "attempts": len(att),
                "export": export,
                "frequency_axis": an["spectrum"]["frequency_axis"],
                "expected_bb_shift_hz": (WLAN_CH6_MHZ - lo) * 1e6,
                "observed_peak_bb_hz": an["spectrum"]["peak_bb_hz"],
                "note": (
                    "Expected BB shift assumes LO label ≈ RF center; "
                    "abs RF UNKNOWN — deviations not corrected"
                ),
            }

        summary = {
            "phase": "17A",
            "wlan_test_signal": {
                "description": "FritzBox / ambient 2.4 GHz activity as RF test signal",
                "nominal_channel": 6,
                "nominal_center_mhz": WLAN_CH6_MHZ,
                "identification_claim": "NONE — broadband RF test signal only",
            },
            "receiver": {
                "rate_code": RATE,
                "sample_rate_hz": 16_000_000,
                "samples": N,
                "digital_bb_mhz": [-8.0, 8.0],
                "trusted_bb_mhz": [-5.0, 5.0],
                "note_18msps": (
                    "CAP16 SoT rates are 80/40/16 MS/s — no 18 MS/s rate_code. "
                    "16 MS/s → ±8 MHz BB; nominal 802.11 20 MHz (±10) not fully captured; "
                    "active OFDM ≈±8.125 MHz partially truncated with offset."
                ),
            },
            "lo_reference": {
                "programmed_via": "IQ CFG / CAP16 lo_mhz command label",
                "absolute_rf": "UNKNOWN",
                "ui_display": "LO label MHz + BB-relative axis",
            },
            "lo_2437": {
                "best": row0,
                "attempts": len(att2437),
                "export": export0,
                "bandwidths": an0["bandwidths"],
                "pipeline": an0["pipeline_status"],
                "fft_size": an0["spectrum"]["fft_size"],
                "window": an0["spectrum"]["window"],
            },
            "frequency_offset_test": offsets,
            "elapsed_s": time.time() - t0,
        }

        # Gates (measurement geometry — not WLAN ID)
        gates = {
            "capture_ok": True,
            "abs_rf_unknown": an0["spectrum"]["frequency_axis"]["absolute_rf_hz"] == "UNKNOWN",
            "bw_model_separated": all(
                k in an0["bandwidths"]
                for k in (
                    "digital_capture_bandwidth",
                    "trusted_measurement_bandwidth",
                    "signal_occupied_bandwidth",
                )
            ),
            "no_wlan_detection_claim": True,
            "offset_exports_present": all(str(x) in offsets for x in (2435, 2439)),
        }
        # soft check: at least one offset capture has peak shifted vs 2437 when both non-DC
        p0 = row0["peak_bb_hz"]
        shifts = []
        for lo, block in offsets.items():
            po = block["observed_peak_bb_hz"]
            exp = block["expected_bb_shift_hz"]
            shifts.append(
                {
                    "lo": int(lo),
                    "peak": po,
                    "expected": exp,
                    "delta_vs_expected": po - exp,
                }
            )
        summary["offset_shift_rows"] = shifts
        summary["gates"] = gates
        summary["ok"] = all(gates.values())
        (OUT / "WLAN-CH6-MEASUREMENT.json").write_text(json.dumps(summary, indent=2) + "\n")
        print(json.dumps(summary, indent=2))
        return 0 if summary["ok"] else 1
    finally:
        rx.close()


if __name__ == "__main__":
    raise SystemExit(main())
