"""Trigger conditions — evaluate Capture IQ/spectrum (relative BB only)."""
from __future__ import annotations

import math
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Protocol

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from iqviz import spectrum as iqviz_spectrum  # noqa: E402

from capture import Capture  # noqa: E402


@dataclass
class TriggerHit:
    trigger_sample: int
    score: float
    reason: str
    metrics: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict:
        return asdict(self)


class TriggerCondition(Protocol):
    name: str

    def evaluate(self, capture: Capture) -> list[TriggerHit]:
        ...

    def params_dict(self) -> dict:
        ...


def _window_rms(z: list[complex], i0: int, i1: int) -> float:
    seg = z[i0:i1] or [0j]
    return math.sqrt(sum(abs(x) ** 2 for x in seg) / len(seg))


def _window_peak(z: list[complex], i0: int, i1: int) -> float:
    seg = z[i0:i1] or [0j]
    return max(abs(x) for x in seg)


@dataclass
class PowerTrigger:
    """RMS over sliding windows > threshold (relative int8/complex RMS)."""

    threshold: float = 40.0
    window_samples: int = 256
    hop_samples: int = 128
    hold_windows: int = 1  # consecutive windows above thr
    name: str = "POWER"

    def params_dict(self) -> dict:
        return {
            "type": self.name,
            "threshold": self.threshold,
            "window_samples": self.window_samples,
            "hop_samples": self.hop_samples,
            "hold_windows": self.hold_windows,
            "units": "relative_complex_rms",
        }

    def evaluate(self, capture: Capture) -> list[TriggerHit]:
        z = capture.z
        n = len(z)
        w = max(8, min(self.window_samples, n))
        hop = max(1, min(self.hop_samples, w))
        hits: list[TriggerHit] = []
        streak = 0
        streak_start = 0
        for i0 in range(0, n - w + 1, hop):
            i1 = i0 + w
            rms = _window_rms(z, i0, i1)
            if rms >= self.threshold:
                if streak == 0:
                    streak_start = i0
                streak += 1
                if streak >= self.hold_windows:
                    trig = streak_start + w // 2
                    hits.append(
                        TriggerHit(
                            trigger_sample=trig,
                            score=rms,
                            reason=f"rms={rms:.2f}>={self.threshold}",
                            metrics={"rms": rms, "i0": streak_start, "i1": i1},
                        )
                    )
                    streak = 0
            else:
                streak = 0
        return _dedupe_hits(hits, min_sep=w)


@dataclass
class IqTrigger:
    """|IQ| peak magnitude threshold."""

    threshold: float = 60.0
    window_samples: int = 128
    hop_samples: int = 64
    name: str = "IQ"

    def params_dict(self) -> dict:
        return {
            "type": self.name,
            "threshold": self.threshold,
            "window_samples": self.window_samples,
            "hop_samples": self.hop_samples,
            "units": "relative_magnitude",
        }

    def evaluate(self, capture: Capture) -> list[TriggerHit]:
        z = capture.z
        n = len(z)
        w = max(8, min(self.window_samples, n))
        hop = max(1, min(self.hop_samples, w))
        hits: list[TriggerHit] = []
        for i0 in range(0, n - w + 1, hop):
            i1 = i0 + w
            pk = _window_peak(z, i0, i1)
            if pk >= self.threshold:
                hits.append(
                    TriggerHit(
                        trigger_sample=i0 + w // 2,
                        score=pk,
                        reason=f"|IQ|_peak={pk:.2f}>={self.threshold}",
                        metrics={"peak": pk, "i0": i0, "i1": i1},
                    )
                )
        return _dedupe_hits(hits, min_sep=w)


@dataclass
class BandTrigger:
    """Energy in BB band [f0,f1] above relative threshold (FFT window)."""

    band_start_bb_hz: float = -2e6
    band_stop_bb_hz: float = 2e6
    threshold_dbfs: float = -15.0  # relative to window peak (0 dBFS = peak)
    # Also allow absolute-ish mean mag gate via min_band_rms
    min_band_fraction: float = 0.15  # fraction of total power in band
    window_samples: int = 1024
    hop_samples: int = 512
    name: str = "BAND"

    def params_dict(self) -> dict:
        return {
            "type": self.name,
            "band_start_bb_hz": self.band_start_bb_hz,
            "band_stop_bb_hz": self.band_stop_bb_hz,
            "threshold_dbfs": self.threshold_dbfs,
            "min_band_fraction": self.min_band_fraction,
            "window_samples": self.window_samples,
            "hop_samples": self.hop_samples,
            "frequency_reference": "baseband_relative",
        }

    def evaluate(self, capture: Capture) -> list[TriggerHit]:
        z = capture.z
        n = len(z)
        fs = capture.sample_rate_hz
        w = max(64, min(self.window_samples, n))
        hop = max(1, min(self.hop_samples, w))
        f0, f1 = sorted((self.band_start_bb_hz, self.band_stop_bb_hz))
        hits: list[TriggerHit] = []
        for i0 in range(0, n - w + 1, hop):
            seg = z[i0 : i0 + w]
            spec = iqviz_spectrum(seg, fs)
            freqs = spec["freqs_hz"]
            dbfs = spec["dbfs"]
            band_bins = [
                (f, d) for f, d in zip(freqs, dbfs) if f0 <= f <= f1
            ]
            if not band_bins:
                continue
            peak_in = max(d for _, d in band_bins)
            # power fraction approx via linear magnitudes from dbfs
            lin_all = [10 ** (d / 20) for d in dbfs]
            lin_band = [10 ** (d / 20) for _, d in band_bins]
            frac = (sum(x * x for x in lin_band) / max(sum(x * x for x in lin_all), 1e-18))
            if peak_in >= self.threshold_dbfs and frac >= self.min_band_fraction:
                hits.append(
                    TriggerHit(
                        trigger_sample=i0 + w // 2,
                        score=peak_in,
                        reason=(
                            f"band[{f0:.0f},{f1:.0f}] peak_dbfs={peak_in:.1f} "
                            f"frac={frac:.3f}"
                        ),
                        metrics={
                            "peak_dbfs_in_band": peak_in,
                            "band_power_fraction": frac,
                            "i0": i0,
                            "i1": i0 + w,
                        },
                    )
                )
        return _dedupe_hits(hits, min_sep=w // 2)


@dataclass
class PeakTrigger:
    """Global/sliding spectral peak above relative dBFS and optional band."""

    threshold_dbfs: float = -6.0
    band_start_bb_hz: float | None = None
    band_stop_bb_hz: float | None = None
    min_rms: float = 15.0
    window_samples: int = 1024
    hop_samples: int = 512
    name: str = "PEAK"

    def params_dict(self) -> dict:
        return {
            "type": self.name,
            "threshold_dbfs": self.threshold_dbfs,
            "band_start_bb_hz": self.band_start_bb_hz,
            "band_stop_bb_hz": self.band_stop_bb_hz,
            "min_rms": self.min_rms,
            "window_samples": self.window_samples,
            "hop_samples": self.hop_samples,
            "frequency_reference": "baseband_relative",
        }

    def evaluate(self, capture: Capture) -> list[TriggerHit]:
        z = capture.z
        n = len(z)
        fs = capture.sample_rate_hz
        w = max(64, min(self.window_samples, n))
        hop = max(1, min(self.hop_samples, w))
        hits: list[TriggerHit] = []
        for i0 in range(0, n - w + 1, hop):
            seg = z[i0 : i0 + w]
            rms = math.sqrt(sum(abs(x) ** 2 for x in seg) / len(seg))
            if rms < self.min_rms:
                continue
            spec = iqviz_spectrum(seg, fs)
            peak_f = float(spec["peak_freq_hz"])
            peak_db = float(spec["peak_dbfs"])
            if self.band_start_bb_hz is not None and self.band_stop_bb_hz is not None:
                lo, hi = sorted((self.band_start_bb_hz, self.band_stop_bb_hz))
                if not (lo <= peak_f <= hi):
                    continue
            # iqviz peak_dbfs is relative to max in window → peak is always ~0.
            # Use second-peak margin: require non-DC energy via rms gate already;
            # score by |peak_f| and rms instead when threshold_dbfs≈0.
            # Practical: fire if rms ok and peak not only DC (or band match).
            if abs(peak_f) < (fs / w):  # DC-only peak
                # still allow if band includes DC and user asked — skip for PEAK forensics
                if self.band_start_bb_hz is None:
                    continue
            hits.append(
                TriggerHit(
                    trigger_sample=i0 + w // 2,
                    score=rms,
                    reason=f"peak_bb={peak_f:.0f}Hz rms={rms:.1f}",
                    metrics={"peak_bb_hz": peak_f, "peak_dbfs": peak_db, "rms": rms, "i0": i0},
                )
            )
        return _dedupe_hits(hits, min_sep=w // 2)


def _dedupe_hits(hits: list[TriggerHit], min_sep: int) -> list[TriggerHit]:
    if not hits:
        return []
    hits = sorted(hits, key=lambda h: h.trigger_sample)
    out = [hits[0]]
    for h in hits[1:]:
        if h.trigger_sample - out[-1].trigger_sample >= min_sep:
            out.append(h)
        elif h.score > out[-1].score:
            out[-1] = h
    return out
