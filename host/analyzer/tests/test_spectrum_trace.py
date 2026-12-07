#!/usr/bin/env python3
"""Spectrum trace math. Average is linear power, not a mean of dB."""
from __future__ import annotations

import cmath
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "host" / "analyzer-web"))
sys.path.insert(0, str(ROOT / "tools"))

from product_analysis import build_analysis, complex_spectrum  # noqa: E402
from spectrum_trace import SpectrumTrace, display_peak, mean_power, relative_db, smooth_display  # noqa: E402

FS = 16_000_000


def spec(power, fs=FS):
    n = len(power)
    freqs = [((k - n / 2) * fs / n) for k in range(n)]
    return {
        "power": list(power),
        "frequencies_bb_hz": freqs,
        "fft_size": n,
        "sample_rate_hz": fs,
        "frequency_resolution_hz": fs / n,
        "window": "hann",
    }


class Tone:
    def __init__(self, samples):
        self.capture_id = "trace-tone"
        self.valid = True
        self.payload_crc32 = "abcdef01"
        self.z = list(samples)
        self.i = [sample.real for sample in self.z]
        self.q = [sample.imag for sample in self.z]
        self.sample_count = len(self.z)
        self.sample_rate_hz = FS


def main() -> None:
    rows = [[1.0, 1.0], [3.0, 5.0], [7.0, 1.0], [9.0, 1.0]]
    if mean_power(rows) != [5.0, 2.0]:
        raise SystemExit(f"average 4 {mean_power(rows)}")
    if mean_power([rows[0]]) != rows[0]:
        raise SystemExit("average 1")
    averaged_db = relative_db(mean_power([[1.0, 100.0], [100.0, 1.0]]))
    db_mean = [
        (relative_db([1.0, 100.0])[i] + relative_db([100.0, 1.0])[i]) / 2 for i in range(2)
    ]
    if averaged_db != [0.0, 0.0]:
        raise SystemExit(f"power mean dB {averaged_db}")
    if averaged_db == db_mean:
        raise SystemExit("power mean matched a mean of dB")
    print("PASS linear average, not a mean of dB")

    normal = SpectrumTrace()
    normal.configure("normal", 8)
    one = normal.push(spec([1.0, 5.0, 3.0]))
    if one["power"] != [1.0, 5.0, 3.0] or one["count"] != 1:
        raise SystemExit(f"normal {one['power']}")
    if one["peak_bin_shifted"] != 1:
        raise SystemExit(f"normal peak {one['peak_bin_shifted']}")
    again = normal.push(spec([4.0, 1.0, 1.0]))
    if again["power"] != [4.0, 1.0, 1.0]:
        raise SystemExit("normal kept history")
    print("PASS normal")

    avg = SpectrumTrace()
    avg.configure("average", 1)
    only = avg.push(spec([1.0, 5.0, 3.0]))
    if only["power"] != [1.0, 5.0, 3.0] or only["magnitude_dbfs"] != one["magnitude_dbfs"]:
        raise SystemExit("average 1 is not normal")
    four = SpectrumTrace()
    four.configure("average", 4)
    got = None
    for row in rows:
        got = four.push(spec(row))
    if got["count"] != 4 or got["target"] != 4 or got["power"] != [5.0, 2.0]:
        raise SystemExit(f"average 4 {got['power']} {got['count']}")
    print("PASS average 1 and average 4")

    hold = SpectrumTrace()
    hold.configure("max_hold", 8)
    hold.push(spec([1.0, 5.0, 3.0]))
    top = hold.push(spec([2.0, 4.0, 6.0]))
    if top["power"] != [2.0, 5.0, 6.0]:
        raise SystemExit(f"max {top['power']}")
    if top["peak_bin_shifted"] != 2:
        raise SystemExit("max-hold peak is not the held trace")
    print("PASS max hold")

    low = SpectrumTrace()
    low.configure("min_hold", 8)
    low.push(spec([1.0, 5.0, 3.0]))
    bottom = low.push(spec([2.0, 4.0, 6.0]))
    if bottom["power"] != [1.0, 4.0, 3.0]:
        raise SystemExit(f"min {bottom['power']}")
    if bottom["peak_bin_shifted"] != 1:
        raise SystemExit("min-hold peak followed the last capture")
    print("PASS min hold")

    hold.clear()
    fresh = hold.push(spec([1.0, 1.0, 4.0]))
    if fresh["power"] != [1.0, 1.0, 4.0] or fresh["count"] != 1:
        raise SystemExit(f"clear kept old max {fresh['power']}")
    print("PASS clear")

    changed = SpectrumTrace()
    changed.configure("max_hold", 8)
    changed.push(spec([1.0, 5.0, 3.0], 16_000_000))
    reset = changed.push(spec([9.0, 1.0, 1.0], 80_000_000))
    if not reset["axis_reset"] or reset["power"] != [9.0, 1.0, 1.0] or reset["count"] != 1:
        raise SystemExit(f"axis mix {reset['axis_reset']} {reset['power']} {reset['count']}")
    print("PASS axis reset")

    tuned = SpectrumTrace()
    tuned.configure("max_hold", 8)
    first = spec([1.0, 5.0, 3.0])
    first["tune_label_mhz"] = 2412
    second = spec([2.0, 4.0, 6.0])
    second["tune_label_mhz"] = 2437
    tuned.push(first)
    moved = tuned.push(second)
    if not moved["axis_reset"] or moved["power"] != [2.0, 4.0, 6.0] or moved["count"] != 1:
        raise SystemExit(f"tune mix {moved['axis_reset']} {moved['power']} {moved['count']}")
    if moved["tune_label_mhz"] != 2437:
        raise SystemExit("tune label was dropped")
    print("PASS tune label resets the trace")

    raw = [0.0, 9.0, 0.0, 8.0, 8.0, 8.0]
    if smooth_display(raw, "off") != raw:
        raise SystemExit("VBW off changed the trace")
    freqs = [-3_000_000.0, -2_000_000.0, -1_000_000.0, 1_000_000.0, 2_000_000.0, 3_000_000.0]
    plain = display_peak(freqs, raw, "off")
    soft = display_peak(freqs, raw, "low")
    if plain["peak_bin_shifted"] != 1:
        raise SystemExit(f"raw peak {plain['peak_bin_shifted']}")
    if soft["peak_bin_shifted"] == plain["peak_bin_shifted"]:
        raise SystemExit("VBW peak stayed on the unsmoothed bin")
    if soft["magnitude_dbfs"] == raw:
        raise SystemExit("VBW low did not smooth")
    if smooth_display(raw, "low")[1] != 3.0:
        raise SystemExit("VBW low window")
    print("PASS display smoothing")

    samples = [cmath.rect(80.0, 2.0 * math.pi * 2_000_000 * k / FS) for k in range(8192)]
    measured = complex_spectrum(samples, FS)
    traced = SpectrumTrace()
    traced.configure("normal", 8)
    drawn = traced.push(measured)
    if max(abs(a - b) for a, b in zip(drawn["magnitude_dbfs"], measured["magnitude_dbfs"])) > 1e-9:
        raise SystemExit("normal trace dB left the Hann FFT")
    if drawn["peak_bb_hz"] != measured["peak_bb_hz"]:
        raise SystemExit("normal peak left the capture peak")
    built = build_analysis(Tone(samples))
    if built["processing"]["iq_filter"]["status"] != "NOT_IMPLEMENTED":
        raise SystemExit("filter was implemented")
    if built["views"]["iq_filter"] != "NOT_IMPLEMENTED":
        raise SystemExit("filter view")
    print("PASS normal matches the Hann FFT, filter is not implemented")


if __name__ == "__main__":
    main()
