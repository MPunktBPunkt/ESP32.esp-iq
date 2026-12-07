"""Spectrum trace over successive CAP16 FFTs.

Average is the arithmetic mean of linear bin power, |FFT|^2, after the
existing Hann FFT. The dB trace is 10*log10 of that mean relative to its
own peak. dB values are not averaged. Max hold and min hold compare the
same linear power, then convert once. This is not an I/Q filter and not
a measurement of RF noise power.
"""
from __future__ import annotations

import math

from product_analysis import off_dc_peak

MODES = ("normal", "average", "max_hold", "min_hold")
AVERAGE_COUNTS = (1, 4, 8, 16, 32, 64)
DEFINITION = (
    "Arithmetic mean of fftshifted |FFT(Hann * samples)|^2. "
    "Displayed dB is 10*log10(power / max power) of that trace. "
    "Not a mean of dB values. Not dBm. Not an I/Q filter."
)


def relative_db(power: list[float]) -> list[float]:
    """Peak-normalized dB of linear power. 0 dB is the strongest bin of this trace."""
    peak = max(power) if power else 0.0
    if peak <= 0.0 or not math.isfinite(peak):
        raise ValueError("flat_fft")
    return [10.0 * math.log10(max(value / peak, 1e-24)) for value in power]


def mean_power(rows: list[list[float]]) -> list[float]:
    count = len(rows)
    width = len(rows[0])
    return [sum(row[index] for row in rows) / count for index in range(width)]


def max_power(held: list[float] | None, current: list[float]) -> list[float]:
    if held is None:
        return list(current)
    return [max(old, new) for old, new in zip(held, current)]


def min_power(held: list[float] | None, current: list[float]) -> list[float]:
    if held is None:
        return list(current)
    return [min(old, new) for old, new in zip(held, current)]


VBW_BINS = {"off": 1, "low": 3, "medium": 7, "high": 15}
VBW_DEFINITION = (
    "Moving average of the displayed relative-dB bins. "
    "Off is 1 bin and leaves the trace unchanged. "
    "Low, medium, and high use 3, 7, and 15 bins. "
    "This follows the trace. It is not the capture average, not an I/Q filter, and not an RF filter."
)


def axis_key(spec: dict) -> tuple:
    freqs = spec["frequencies_bb_hz"]
    label = spec.get("tune_label_mhz")
    return (
        int(spec["sample_rate_hz"]),
        int(spec["fft_size"]),
        len(freqs),
        float(freqs[0]),
        float(freqs[-1]),
        None if label is None else int(label),
    )


def smooth_display(values: list[float], level: str = "off") -> list[float]:
    """Smooth the drawn dB trace. Off returns the same values."""
    if level not in VBW_BINS:
        raise ValueError("vbw")
    rows = [float(value) for value in values]
    width = VBW_BINS[level]
    if width <= 1:
        return rows
    half = width // 2
    count = len(rows)
    smoothed = []
    for index in range(count):
        start = max(0, index - half)
        stop = min(count, index + half + 1)
        window = rows[start:stop]
        smoothed.append(sum(window) / len(window))
    return smoothed


def display_peak(freqs: list[float], values: list[float], level: str = "off") -> dict:
    """Peak of the curve that is drawn, after display smoothing."""
    shown = smooth_display(values, level)
    index, mag = off_dc_peak(freqs, shown)
    return {
        "magnitude_dbfs": shown,
        "peak_bin_shifted": index,
        "peak_bb_hz": freqs[index],
        "peak_relative_db": mag,
        "vbw": level,
        "bins": VBW_BINS[level],
    }


class SpectrumTrace:
    def __init__(self) -> None:
        self.mode = "normal"
        self.averages = 8
        self.held = 0
        self.cleared = False
        self._powers: list[list[float]] = []
        self._max: list[float] | None = None
        self._min: list[float] | None = None
        self._key: tuple | None = None

    def clear(self) -> None:
        self._powers = []
        self._max = None
        self._min = None
        self._key = None
        self.held = 0
        self.cleared = True

    def configure(self, mode: str, averages: int) -> None:
        if mode not in MODES:
            raise ValueError("trace_mode")
        if int(averages) not in AVERAGE_COUNTS:
            raise ValueError("averages")
        averages = int(averages)
        if mode != self.mode:
            self.clear()
            self.mode = mode
        self.averages = averages
        if self.mode == "average" and len(self._powers) > averages:
            self._powers = self._powers[-averages:]

    def _accept_axis(self, spec: dict) -> bool:
        key = axis_key(spec)
        reset = self._key is not None and key != self._key
        if reset:
            self._powers = []
            self._max = None
            self._min = None
            self.held = 0
        self._key = key
        return reset

    def push(self, spec: dict) -> dict:
        power = [float(value) for value in spec["power"]]
        if len(power) != len(spec["frequencies_bb_hz"]):
            raise ValueError("axis")
        reset = self._accept_axis(spec)
        self.cleared = False
        if self.mode == "normal":
            shown = power
            self._powers = []
            self._max = None
            self._min = None
            self.held = 1
            count, target = 1, 1
        elif self.mode == "average":
            self._max = None
            self._min = None
            self._powers.append(power)
            if len(self._powers) > self.averages:
                self._powers = self._powers[-self.averages :]
            shown = mean_power(self._powers)
            self.held = len(self._powers)
            count, target = self.held, self.averages
        elif self.mode == "max_hold":
            self._powers = []
            self._min = None
            self._max = max_power(self._max, power)
            self.held += 1
            shown = self._max
            count, target = self.held, self.held
        else:
            self._powers = []
            self._max = None
            self._min = min_power(self._min, power)
            self.held += 1
            shown = self._min
            count, target = self.held, self.held
        db = relative_db(shown)
        best_i, best = off_dc_peak(spec["frequencies_bb_hz"], db)
        n = int(spec["fft_size"])
        return {
            "mode": self.mode,
            "count": count,
            "target": target,
            "axis_reset": reset,
            "definition": DEFINITION,
            "power": shown,
            "frequencies_bb_hz": list(spec["frequencies_bb_hz"]),
            "magnitude_dbfs": db,
            "peak_bb_hz": spec["frequencies_bb_hz"][best_i],
            "peak_relative_db": best,
            "peak_bin": (best_i + n // 2) % n,
            "peak_bin_shifted": best_i,
            "fft_size": n,
            "window": spec.get("window") or "hann",
            "frequency_resolution_hz": spec["frequency_resolution_hz"],
            "sample_rate_hz": int(spec["sample_rate_hz"]),
            "tune_label_mhz": spec.get("tune_label_mhz"),
        }

    def status(self) -> dict:
        return {
            "mode": self.mode,
            "count": self.held,
            "target": self.averages if self.mode == "average" else self.held,
            "cleared": self.cleared,
            "definition": DEFINITION,
        }
