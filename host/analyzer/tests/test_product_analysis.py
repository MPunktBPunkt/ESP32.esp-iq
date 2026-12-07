#!/usr/bin/env python3
"""One capture, one analysis, several views. No second FFT stack.

The stored loopback iqcaps are the two directions. A synthetic 2 MHz tone
must not come back as a 1 MHz transmitter setting. Invalid captures are
not a measurement.
"""
from __future__ import annotations

import cmath
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "host" / "analyzer-web"))
sys.path.insert(0, str(ROOT / "host" / "analyzer"))
sys.path.insert(0, str(ROOT / "host" / "analyzer" / "sources"))

from iqcap_source import load_iqcap  # noqa: E402
from product_analysis import build_analysis, no_capture  # noqa: E402
from server import loopback_verdict, measured_spectrum  # noqa: E402

FS = 16_000_000
EVIDENCE = ROOT / "docs" / "evidence" / "product-spectrum"
KNOWN = {
    "89-to-88.iqcap": 1_000_000.0,
    "88-to-89.iqcap": 1_003_906.25,
}
VSA_STATUS = {
    "EVM": "REQUIRES_VSA_MODEL",
    "MER": "REQUIRES_VSA_MODEL",
    "Phase Error": "REQUIRES_REFERENCE",
    "Magnitude Error": "REQUIRES_REFERENCE",
    "Carrier Frequency Error": "REQUIRES_VSA_MODEL",
    "I/Q Offset": "NOT_IMPLEMENTED",
    "I/Q Imbalance": "REQUIRES_REFERENCE",
    "Gain Imbalance": "REQUIRES_REFERENCE",
    "Quadrature Error": "REQUIRES_REFERENCE",
    "Power": "UNKNOWN",
}


class Tone:
    def __init__(self, samples, rate, crc="abcdef01", valid=True, count=None):
        self.capture_id = "synthetic-tone"
        self.valid = valid
        self.payload_crc32 = crc
        self.z = list(samples)
        self.i = [sample.real for sample in self.z]
        self.q = [sample.imag for sample in self.z]
        self.sample_count = len(self.z) if count is None else count
        self.sample_rate_hz = rate


def expect_error(cap, code: str) -> None:
    try:
        build_analysis(cap)
    except ValueError as exc:
        if str(exc) != code:
            raise SystemExit(f"expected {code}, got {exc}")
    else:
        raise SystemExit(f"{code} was accepted as a measurement")


def main() -> None:
    empty = no_capture()
    if empty["state"] != "NO_CAPTURE" or empty["analysis"] is not None:
        raise SystemExit(f"empty state {empty['state']}")
    if empty["symbols"]["rows"] is not None:
        raise SystemExit("empty state invented symbols")
    print("PASS no capture")

    for name, expected_hz in KNOWN.items():
        cap = load_iqcap(EVIDENCE / name)
        analysis = build_analysis(cap)
        direct = measured_spectrum(cap.z, cap.sample_rate_hz)
        if analysis["capture_id"] != cap.capture_id:
            raise SystemExit(f"{name} capture id")
        if not analysis["views_share_capture"] or analysis["tab_switch_captures"]:
            raise SystemExit(f"{name} views do not share the capture")
        shared = (
            analysis["constellation"]["capture_id"],
            analysis["iq"]["capture_id"],
            analysis["peak"]["capture_id"],
            analysis["i_spectrum"]["capture_id"],
            analysis["q_spectrum"]["capture_id"],
        )
        if set(shared) != {cap.capture_id}:
            raise SystemExit(f"{name} view capture ids {shared}")
        if analysis["constellation"]["i"] is not analysis["iq"]["i"]:
            raise SystemExit(f"{name} constellation is not the I/Q dataset")
        if analysis["constellation"]["q"] is not analysis["iq"]["q"]:
            raise SystemExit(f"{name} constellation Q is not the I/Q dataset")
        if analysis["iq"]["i"] != list(cap.i) or analysis["iq"]["q"] != list(cap.q):
            raise SystemExit(f"{name} I/Q values are not the CAP16 samples")
        if analysis["constellation"]["modulation"] is not None:
            raise SystemExit(f"{name} named a modulation")
        if analysis["fft"]["peak_bb_hz"] != expected_hz or analysis["peak"]["bb_hz"] != expected_hz:
            raise SystemExit(f"{name} peak {analysis['peak']['bb_hz']} != {expected_hz}")
        if analysis["fft"]["magnitude_dbfs"] != direct["magnitude_dbfs"]:
            raise SystemExit(f"{name} spectrum is not measured_spectrum")
        if analysis["magnitude_db"] is not analysis["fft"]["magnitude_dbfs"]:
            raise SystemExit(f"{name} magnitude series is a second spectrum")
        if analysis["i_spectrum"]["status"] != "AVAILABLE_NOW":
            raise SystemExit(f"{name} I spectrum {analysis['i_spectrum']}")
        if analysis["q_spectrum"]["status"] != "AVAILABLE_NOW":
            raise SystemExit(f"{name} Q spectrum {analysis['q_spectrum']}")
        if analysis["i_spectrum"]["fft_size"] != analysis["fft"]["fft_size"]:
            raise SystemExit(f"{name} I spectrum used another FFT size")
        if analysis["symbols"]["status"] != "NOT_IMPLEMENTED" or analysis["symbols"]["rows"] is not None:
            raise SystemExit(f"{name} invented symbols")
        if analysis["result_summary"]["measured_values"] is not None:
            raise SystemExit(f"{name} result summary has a value")
        got = {row["name"]: row["status"] for row in analysis["vsa"]}
        if got != VSA_STATUS or any(row["value"] is not None for row in analysis["vsa"]):
            raise SystemExit(f"{name} vsa catalog {got}")
        if analysis["limits"]["absolute_rf"] != "UNKNOWN" or analysis["limits"]["power_dbm"] != "UNKNOWN":
            raise SystemExit(f"{name} limits {analysis['limits']}")
        if analysis["limits"]["eirp"] != "UNKNOWN" or analysis["limits"]["phy"] != "NOT_PROVEN":
            raise SystemExit(f"{name} phy limits")
        if "tone_hz" in analysis or "tx" in analysis:
            raise SystemExit(f"{name} copied a transmitter setting")
        print(
            f"PASS {name} capture {cap.capture_id} peak {expected_hz} Hz "
            f"fft {analysis['fft']['fft_size']} crc {cap.payload_crc32}"
        )

    tone_hz = 2_000_000.0
    samples = [cmath.rect(80.0, 2.0 * math.pi * tone_hz * k / FS) for k in range(8192)]
    tone = build_analysis(Tone(samples, FS))
    if abs(tone["peak"]["bb_hz"] - tone_hz) > tone["fft"]["frequency_resolution_hz"] / 2:
        raise SystemExit(f"2 MHz peak {tone['peak']['bb_hz']}")
    if tone["peak"]["bb_hz"] == 1_000_000.0:
        raise SystemExit("2 MHz tone was reported as the 1 MHz transmitter setting")
    if tone["constellation"]["i"] is not tone["iq"]["i"]:
        raise SystemExit("synthetic views diverged")
    print(f"PASS synthetic 2 MHz peak {tone['peak']['bb_hz']} Hz")

    base = load_iqcap(EVIDENCE / "89-to-88.iqcap")
    expect_error(Tone([], FS, count=0), "empty")
    expect_error(Tone([0j, 1j], FS, crc=""), "invalid_crc")
    expect_error(Tone([0j, 1j], FS, valid=False), "invalid_crc")
    short = Tone(samples, FS, count=len(samples) - 1)
    expect_error(short, "sample_count")
    try:
        build_analysis(None)
    except ValueError as exc:
        if str(exc) != "no_capture":
            raise SystemExit(f"none {exc}")
    else:
        raise SystemExit("None was a measurement")
    print("PASS invalid captures rejected")

    if loopback_verdict(started=True, capture_ok=True, crc_ok=True, peak_hz=1_000_000.0) != "PASS":
        raise SystemExit("loopback pass")
    if loopback_verdict(started=True, capture_ok=True, crc_ok=True, peak_hz=2_000_000.0) != "FAIL":
        raise SystemExit("loopback accepted a 2 MHz peak as the tone window")
    if loopback_verdict(started=False, capture_ok=True, crc_ok=True, peak_hz=1_000_000.0) != "FAIL":
        raise SystemExit("loopback passed without TX start")
    if loopback_verdict(started=True, capture_ok=False, crc_ok=False, peak_hz=None) != "FAIL":
        raise SystemExit("loopback passed an empty capture")
    print("PASS loopback verdict")
    print(f"PASS shared views on {base.capture_id}")


if __name__ == "__main__":
    main()
