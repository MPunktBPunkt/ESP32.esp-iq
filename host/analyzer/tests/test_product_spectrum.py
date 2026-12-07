#!/usr/bin/env python3
"""The product spectrum peak is an FFT bin of the CAP16 samples.

The stored loopback iqcaps are real captures. A 2 MHz tone must not come
back as the 1 MHz transmitter setting.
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
from server import measured_spectrum  # noqa: E402

FS = 16_000_000
EVIDENCE = ROOT / "docs" / "evidence" / "product-spectrum"
KNOWN = {
    "89-to-88.iqcap": 1000000.0,
    "88-to-89.iqcap": 1003906.25,
}


def main() -> None:
    for name, expected_hz in KNOWN.items():
        cap = load_iqcap(EVIDENCE / name)
        if cap.sample_count != 16380:
            raise SystemExit(f"{name} sample_count {cap.sample_count}")
        if int(cap.sample_rate_hz) != FS:
            raise SystemExit(f"{name} fs {cap.sample_rate_hz}")
        if not cap.payload_crc32 or len(str(cap.payload_crc32)) != 8:
            raise SystemExit(f"{name} crc {cap.payload_crc32}")
        first = measured_spectrum(cap.z, cap.sample_rate_hz)
        second = measured_spectrum(cap.z, cap.sample_rate_hz)
        if first["fft_size"] != 8192 or first["window"] != "hann":
            raise SystemExit(f"{name} fft {first['fft_size']} {first['window']}")
        if len(first["frequencies_bb_hz"]) != 8192 or len(first["magnitude_dbfs"]) != 8192:
            raise SystemExit(f"{name} series length")
        if max(first["magnitude_dbfs"]) - min(first["magnitude_dbfs"]) < 1.0:
            raise SystemExit(f"{name} flat series")
        if first["peak_bb_hz"] != expected_hz:
            raise SystemExit(f"{name} peak {first['peak_bb_hz']} != {expected_hz}")
        if name.startswith("88-to-89") and first["peak_bb_hz"] == 1_000_000.0:
            raise SystemExit(f"{name} peak copied the transmitter setting")
        if first["frequencies_bb_hz"][first["peak_bin_shifted"]] != first["peak_bb_hz"]:
            raise SystemExit(f"{name} peak is not a plotted bin")
        nfft = first["fft_size"]
        idx = first["peak_bin"]
        signed = (idx if idx < nfft / 2 else idx - nfft) * first["frequency_resolution_hz"]
        if abs(signed - first["peak_bb_hz"]) > 1e-6:
            raise SystemExit(f"{name} bin {idx} does not match the peak")
        if first["peak_bb_hz"] != second["peak_bb_hz"] or first["peak_bin"] != second["peak_bin"]:
            raise SystemExit(f"{name} not reproducible")
        if first["magnitude_dbfs"] != second["magnitude_dbfs"]:
            raise SystemExit(f"{name} spectrum changed between calls")
        print(
            f"PASS {name} peak {first['peak_bb_hz']} Hz bin {first['peak_bin']} "
            f"fft {first['fft_size']} crc {cap.payload_crc32}"
        )

    tone_hz = 2_000_000.0
    samples = [cmath.rect(1.0, 2.0 * math.pi * tone_hz * k / FS) for k in range(8192)]
    spec = measured_spectrum(samples, FS)
    if abs(spec["peak_bb_hz"] - tone_hz) > spec["frequency_resolution_hz"] / 2:
        raise SystemExit(f"2 MHz tone peak {spec['peak_bb_hz']}")
    if spec["peak_bb_hz"] == 1_000_000.0:
        raise SystemExit("2 MHz tone was reported as the 1 MHz transmitter setting")
    print(f"PASS synthetic 2 MHz peak {spec['peak_bb_hz']} Hz bin {spec['peak_bin']}")

    try:
        measured_spectrum([0j] * 8192, FS)
    except ValueError as exc:
        if str(exc) != "flat_fft":
            raise SystemExit(f"flat fft error {exc}")
    else:
        raise SystemExit("all-zero samples produced a spectrum")
    print("PASS flat fft rejected")


if __name__ == "__main__":
    main()
