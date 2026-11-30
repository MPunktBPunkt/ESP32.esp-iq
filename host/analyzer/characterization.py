"""Generic SignalCharacterizer — UI-independent RF measurement descriptors.

No PHY/protocol identification. Occupied BW is a relative measurement only.
"""
from __future__ import annotations

import math
import sys
from dataclasses import asdict, dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))

from iqviz import spectrum as iqviz_spectrum  # noqa: E402

from capture import Capture  # noqa: E402
from quality import evaluate_quality  # noqa: E402


class MetricStatus(str, Enum):
    VALID = "VALID"
    ESTIMATED = "ESTIMATED"
    UNKNOWN = "UNKNOWN"
    NOT_APPLICABLE = "NOT_APPLICABLE"


@dataclass
class Metric:
    value: float | None
    status: str
    unit: str | None = None
    note: str | None = None

    def to_dict(self) -> dict:
        return asdict(self)


def _m(value: float | None, status: MetricStatus, unit: str | None = None, note: str | None = None) -> Metric:
    return Metric(value=value, status=status.value, unit=unit, note=note)


@dataclass
class SignalCharacterization:
    rms: Metric
    peak: Metric
    crest_factor: Metric
    dc_offset_i: Metric
    dc_offset_q: Metric
    dc_offset_complex: Metric
    i_rms: Metric
    q_rms: Metric
    clipping_count: Metric
    clipping_ratio: Metric
    sample_count: Metric
    sample_rate_hz: Metric
    capture_duration_s: Metric
    noise_floor_dbfs: Metric
    snr_db: Metric
    spectral_centroid_hz: Metric
    occupied_bandwidth_hz: Metric
    occupied_bandwidth_pct: Metric
    peak_frequency_bb_hz: Metric
    spectral_spread_hz: Metric
    saturation: Metric
    signal_present: Metric
    method_notes: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict:
        d = {k: (v.to_dict() if isinstance(v, Metric) else v) for k, v in asdict(self).items()}
        return d


def occupied_bandwidth(
    freqs_hz: list[float],
    dbfs: list[float],
    *,
    power_fraction: float = 0.90,
) -> tuple[float | None, float | None, dict]:
    """Relative OBW via cumulative power integration on FFT bins.

    Returns (obw_hz, centroid_hz, meta). Does NOT claim absolute RF or PHY type.
    """
    if not freqs_hz or not dbfs or len(freqs_hz) != len(dbfs):
        return None, None, {"error": "empty_spectrum"}
    # linear power from relative dBFS (peak-normalized → absolute scale arbitrary)
    p = [10 ** (d / 10.0) for d in dbfs]
    total = sum(p)
    if total <= 0:
        return None, None, {"error": "zero_power"}
    # sort by frequency for contiguous integration
    pairs = sorted(zip(freqs_hz, p), key=lambda x: x[0])
    freqs = [f for f, _ in pairs]
    powers = [pp for _, pp in pairs]
    # centroid
    centroid = sum(f * pp for f, pp in zip(freqs, powers)) / total
    # cumulative from strongest bins (power-sorted) → classic %power OBW
    # For occupied BW as contiguous span containing fraction of power around centroid:
    # walk outward from centroid until fraction reached.
    idx_c = min(range(len(freqs)), key=lambda i: abs(freqs[i] - centroid))
    target = power_fraction * total
    acc = powers[idx_c]
    lo = hi = idx_c
    while acc < target and (lo > 0 or hi < len(powers) - 1):
        left = powers[lo - 1] if lo > 0 else -1.0
        right = powers[hi + 1] if hi < len(powers) - 1 else -1.0
        if right >= left and hi < len(powers) - 1:
            hi += 1
            acc += powers[hi]
        elif lo > 0:
            lo -= 1
            acc += powers[lo]
        else:
            hi += 1
            acc += powers[hi]
    obw = freqs[hi] - freqs[lo]
    meta = {
        "method": "contiguous_power_from_centroid",
        "power_fraction": power_fraction,
        "f_lo_hz": freqs[lo],
        "f_hi_hz": freqs[hi],
        "window": "hann",
        "note": (
            "Relative OBW on peak-normalized FFT; multi-signal and noise-only "
            "captures may inflate OBW. Not a PHY identifier."
        ),
    }
    return float(obw), float(centroid), meta


def characterize_capture(capture: Capture, *, obw_fraction: float = 0.90) -> SignalCharacterization:
    z = capture.z
    n = len(z)
    fs = capture.sample_rate_hz
    q = evaluate_quality(capture)

    if n == 0:
        unk = lambda u=None: _m(None, MetricStatus.UNKNOWN, u)  # noqa: E731
        return SignalCharacterization(
            rms=unk("relative"),
            peak=unk("relative"),
            crest_factor=unk(""),
            dc_offset_i=unk(""),
            dc_offset_q=unk(""),
            dc_offset_complex=unk(""),
            i_rms=unk(""),
            q_rms=unk(""),
            clipping_count=unk("count"),
            clipping_ratio=unk("ratio"),
            sample_count=_m(0, MetricStatus.VALID, "samples"),
            sample_rate_hz=_m(float(fs), MetricStatus.VALID, "Hz"),
            capture_duration_s=_m(0.0, MetricStatus.VALID, "s"),
            noise_floor_dbfs=unk("dBFS"),
            snr_db=_m(None, MetricStatus.NOT_APPLICABLE, "dB"),
            spectral_centroid_hz=unk("Hz"),
            occupied_bandwidth_hz=unk("Hz"),
            occupied_bandwidth_pct=_m(obw_fraction * 100, MetricStatus.VALID, "%"),
            peak_frequency_bb_hz=unk("Hz"),
            spectral_spread_hz=unk("Hz"),
            saturation=_m(1.0 if q.saturation else 0.0, MetricStatus.VALID, "bool"),
            signal_present=_m(0.0, MetricStatus.UNKNOWN, "bool"),
            method_notes={"error": "empty_capture"},
        )

    i_vals = [float(x.real) for x in z]
    q_vals = [float(x.imag) for x in z]
    mags = [abs(x) for x in z]
    rms = math.sqrt(sum(m * m for m in mags) / n)
    peak = max(mags)
    i_rms = math.sqrt(sum(x * x for x in i_vals) / n)
    q_rms = math.sqrt(sum(x * x for x in q_vals) / n)
    dc_i = sum(i_vals) / n
    dc_q = sum(q_vals) / n
    dc_c = abs(complex(dc_i, dc_q))
    crest = (peak / rms) if rms > 1e-12 else None
    # int8 clip heuristic
    clip = sum(1 for a, b in zip(capture.i, capture.q) if abs(a) >= 127 or abs(b) >= 127)
    clip_ratio = clip / n

    spec = iqviz_spectrum(z, fs)
    freqs = spec["freqs_hz"]
    dbfs = spec["dbfs"]
    peak_f = float(spec["peak_freq_hz"])
    # noise floor: median of bins excluding peak neighborhood
    sorted_db = sorted(dbfs)
    noise_floor = sorted_db[len(sorted_db) // 2]
    peak_db = float(spec["peak_dbfs"])  # ~0 by construction
    # SNR estimate: peak vs median — ESTIMATED only; relative dBFS scale
    snr = peak_db - noise_floor if not q.saturation else None
    snr_status = MetricStatus.ESTIMATED if snr is not None else MetricStatus.NOT_APPLICABLE

    obw, centroid, obw_meta = occupied_bandwidth(freqs, dbfs, power_fraction=obw_fraction)
    # also 95/99 for reporting
    obw95, _, meta95 = occupied_bandwidth(freqs, dbfs, power_fraction=0.95)
    obw99, _, meta99 = occupied_bandwidth(freqs, dbfs, power_fraction=0.99)

    # spectral spread ≈ 2nd moment
    p = [10 ** (d / 10.0) for d in dbfs]
    pt = sum(p) or 1e-18
    c = centroid if centroid is not None else 0.0
    spread = math.sqrt(sum(((f - c) ** 2) * pp for f, pp in zip(freqs, p)) / pt)

    # signal presence: RMS above noise-proxy OR off-DC power fraction
    lin = [10 ** (d / 20) for d in dbfs]
    lin_off = [10 ** (d / 20) for f, d in zip(freqs, dbfs) if abs(f) >= (fs / max(spec["fft_size"], 1))]
    frac_off = (sum(x * x for x in lin_off) / max(sum(x * x for x in lin), 1e-18)) if lin else 0.0
    present = (not q.saturation and rms >= 8.0 and (frac_off >= 0.15 or peak > rms * 1.05)) or (
        q.saturation and rms >= 170
    )
    # quiet near-DC-only → may still be "energy" but weak signal_present
    if rms < 5.0:
        present = False
        present_status = MetricStatus.VALID
    elif frac_off < 0.05 and abs(peak_f) < (fs / spec["fft_size"]) * 2:
        present = True  # DC/carrier-like energy exists
        present_status = MetricStatus.ESTIMATED
    else:
        present_status = MetricStatus.ESTIMATED if present else MetricStatus.VALID

    duration = n / fs if fs else None

    return SignalCharacterization(
        rms=_m(rms, MetricStatus.VALID, "relative_complex_rms"),
        peak=_m(peak, MetricStatus.VALID, "relative_magnitude"),
        crest_factor=_m(crest, MetricStatus.VALID if crest is not None else MetricStatus.UNKNOWN, ""),
        dc_offset_i=_m(dc_i, MetricStatus.VALID, "counts"),
        dc_offset_q=_m(dc_q, MetricStatus.VALID, "counts"),
        dc_offset_complex=_m(dc_c, MetricStatus.VALID, "counts"),
        i_rms=_m(i_rms, MetricStatus.VALID, "counts"),
        q_rms=_m(q_rms, MetricStatus.VALID, "counts"),
        clipping_count=_m(float(clip), MetricStatus.VALID, "samples"),
        clipping_ratio=_m(clip_ratio, MetricStatus.VALID, "ratio"),
        sample_count=_m(float(n), MetricStatus.VALID, "samples"),
        sample_rate_hz=_m(float(fs), MetricStatus.VALID, "Hz"),
        capture_duration_s=_m(duration, MetricStatus.VALID if duration is not None else MetricStatus.UNKNOWN, "s"),
        noise_floor_dbfs=_m(noise_floor, MetricStatus.ESTIMATED, "dBFS_rel", "median bin"),
        snr_db=_m(snr, snr_status, "dB_rel", "peak_dbfs - median_dbfs"),
        spectral_centroid_hz=_m(centroid, MetricStatus.ESTIMATED if centroid is not None else MetricStatus.UNKNOWN, "Hz_bb"),
        occupied_bandwidth_hz=_m(obw, MetricStatus.ESTIMATED if obw is not None else MetricStatus.UNKNOWN, "Hz"),
        occupied_bandwidth_pct=_m(obw_fraction * 100.0, MetricStatus.VALID, "%"),
        peak_frequency_bb_hz=_m(peak_f, MetricStatus.VALID, "Hz_bb"),
        spectral_spread_hz=_m(spread, MetricStatus.ESTIMATED, "Hz_bb"),
        saturation=_m(1.0 if q.saturation else 0.0, MetricStatus.VALID, "bool"),
        signal_present=_m(1.0 if present else 0.0, present_status, "bool"),
        method_notes={
            "fft_size": spec["fft_size"],
            "window": spec["window"],
            "obw": obw_meta,
            "obw_90_hz": obw,
            "obw_95_hz": obw95,
            "obw_99_hz": obw99,
            "obw_95_meta": meta95,
            "obw_99_meta": meta99,
            "off_dc_power_fraction": frac_off,
            "disclaimer": (
                "No absolute RF Hz / dBm; OBW is relative measurement only; "
                "not WLAN/BLE identification"
            ),
        },
    )


def bandwidth_model(capture: Capture, characterization: SignalCharacterization | None = None) -> dict:
    """Separate Capture / Trust / Occupied bandwidths — never conflate."""
    fs = capture.sample_rate_hz
    from a127_sot import SOT

    ch = characterization or characterize_capture(capture)
    obw = ch.occupied_bandwidth_hz
    return {
        "digital_capture_bandwidth": {
            "fs_hz": fs,
            "bb_lower_hz": -fs / 2,
            "bb_upper_hz": fs / 2,
            "half_bandwidth_hz": fs / 2,
            "note": "Digital Nyquist ±Fs/2 — not automatically trusted",
        },
        "trusted_measurement_bandwidth": {
            "bb_lower_hz": -SOT.trusted_bb_hz,
            "bb_upper_hz": SOT.trusted_bb_hz,
            "half_bandwidth_hz": SOT.trusted_bb_hz,
            "citation": SOT.citations.get("trusted_span"),
            "note": "A-127 trusted analysis span",
        },
        "signal_occupied_bandwidth": {
            "estimate_hz": obw.value,
            "status": obw.status,
            "power_fraction_pct": ch.occupied_bandwidth_pct.value,
            "method": ch.method_notes.get("obw"),
            "obw_90_hz": ch.method_notes.get("obw_90_hz"),
            "obw_95_hz": ch.method_notes.get("obw_95_hz"),
            "obw_99_hz": ch.method_notes.get("obw_99_hz"),
            "note": "Relative OBW — not a protocol claim",
        },
    }
