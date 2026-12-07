"""One CAP16 capture becomes one AnalysisResult.

Spectrum, constellation, and the I/Q view read this object. Building it
does not open a serial port and does not start another capture.
"""
from __future__ import annotations

import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))

from iqviz import spectrum as iq_spectrum  # noqa: E402

OFF_DC_HZ = 200_000.0

LIMITS = {
    "absolute_rf": "UNKNOWN",
    "power_dbm": "UNKNOWN",
    "eirp": "UNKNOWN",
    "phy": "NOT_PROVEN",
}


def off_dc_peak(freqs, values, min_hz: float = OFF_DC_HZ) -> tuple[int, float]:
    """Strongest bin with |f| >= min_hz. The values are whatever the trace displays."""
    best_i = None
    best = None
    for index, (freq, mag) in enumerate(zip(freqs, values)):
        if abs(float(freq)) < min_hz:
            continue
        mag = float(mag)
        if best is None or mag > best:
            best = mag
            best_i = index
    if best_i is None or best is None:
        raise ValueError("no_off_dc_bin")
    return best_i, best


def complex_spectrum(samples, sample_rate_hz: int, *, min_hz: float = OFF_DC_HZ) -> dict:
    """FFT of complex baseband samples. Same path as the product spectrum.

    The peak is the strongest shifted bin with |f| >= min_hz. A transmitter
    tone setting is not an input and is not written into the result.
    """
    rows = list(samples)
    if len(rows) < 2:
        raise ValueError("empty_fft")
    try:
        full = iq_spectrum(rows, int(sample_rate_hz))
    except ZeroDivisionError as exc:
        raise ValueError("flat_fft") from exc
    freqs = [float(freq) for freq in full["freqs_hz"]]
    mags = [float(mag) for mag in full["dbfs"]]
    power = [float(p) for p in full["power"]]
    n = int(full["fft_size"])
    if n < 2 or len(freqs) != n or len(mags) != n or len(power) != n:
        raise ValueError("empty_fft")
    if max(mags) - min(mags) < 1e-3:
        raise ValueError("flat_fft")
    best_i, best = off_dc_peak(freqs, mags, min_hz)
    return {
        "frequencies_bb_hz": freqs,
        "magnitude_dbfs": mags,
        "power": power,
        "peak_bb_hz": freqs[best_i],
        "peak_relative_db": best,
        "peak_bin": (best_i + n // 2) % n,
        "peak_bin_shifted": best_i,
        "fft_size": n,
        "window": full["window"],
        "frequency_resolution_hz": float(sample_rate_hz) / n,
        "sample_rate_hz": int(sample_rate_hz),
    }


def component_spectrum(values, sample_rate_hz: int) -> dict:
    """FFT of one real component, Q or I held at 0. Reuses complex_spectrum."""
    return complex_spectrum([complex(float(value), 0.0) for value in values], int(sample_rate_hz))


def iq_statistics(i_vals: list[int], q_vals: list[int]) -> dict:
    """Sample statistics. These are not power, EVM, or a calibrated I/Q offset."""
    n = len(i_vals)
    i_mean = sum(i_vals) / n
    q_mean = sum(q_vals) / n
    i_rms = math.sqrt(sum(float(v) * float(v) for v in i_vals) / n)
    q_rms = math.sqrt(sum(float(v) * float(v) for v in q_vals) / n)
    complex_rms = math.sqrt(
        sum((float(i) * float(i)) + (float(q) * float(q)) for i, q in zip(i_vals, q_vals)) / n
    )
    peak = max(math.hypot(float(i), float(q)) for i, q in zip(i_vals, q_vals))
    clips = sum(1 for i, q in zip(i_vals, q_vals) if abs(i) >= 127 or abs(q) >= 127)
    return {
        "status": "AVAILABLE_NOW",
        "sample_count": n,
        "i_mean": i_mean,
        "q_mean": q_mean,
        "i_rms": i_rms,
        "q_rms": q_rms,
        "complex_rms": complex_rms,
        "peak_magnitude_counts": peak,
        "clip_count": clips,
        "note": "Means, RMS, and clip count of the CAP16 samples. Not dBm and not a VSA impairment.",
    }


def vsa_catalog() -> list[dict]:
    """Classification only. Every value stays None until a real estimator exists."""
    needs_model = (
        "Needs a symbol rate, a modulation model, reference symbols, "
        "timing recovery, and carrier recovery. None of that is implemented."
    )
    needs_reference = (
        "Needs reference symbols or a stated modulation. "
        "The raw samples do not provide that reference."
    )
    return [
        {"name": "EVM", "status": "REQUIRES_VSA_MODEL", "value": None, "because": needs_model},
        {"name": "MER", "status": "REQUIRES_VSA_MODEL", "value": None, "because": needs_model},
        {"name": "Phase Error", "status": "REQUIRES_REFERENCE", "value": None, "because": needs_reference},
        {"name": "Magnitude Error", "status": "REQUIRES_REFERENCE", "value": None, "because": needs_reference},
        {
            "name": "Carrier Frequency Error",
            "status": "REQUIRES_VSA_MODEL",
            "value": None,
            "because": (
                "A baseband FFT peak is not a carrier-frequency error. "
                "Absolute RF is UNKNOWN, and no carrier recovery is implemented."
            ),
        },
        {
            "name": "I/Q Offset",
            "status": "NOT_IMPLEMENTED",
            "value": None,
            "because": (
                "The sample means are available as statistics. "
                "A calibrated I/Q-offset figure is not implemented."
            ),
        },
        {
            "name": "I/Q Imbalance",
            "status": "REQUIRES_REFERENCE",
            "value": None,
            "because": needs_reference,
        },
        {
            "name": "Gain Imbalance",
            "status": "REQUIRES_REFERENCE",
            "value": None,
            "because": needs_reference,
        },
        {
            "name": "Quadrature Error",
            "status": "REQUIRES_REFERENCE",
            "value": None,
            "because": needs_reference,
        },
        {
            "name": "Power",
            "status": "UNKNOWN",
            "value": None,
            "because": "Sample counts are not dBm. Power and EIRP stay UNKNOWN.",
        },
    ]


def _component(values, sample_rate_hz: int, capture_id: str, which: str) -> dict:
    try:
        spec = component_spectrum(values, sample_rate_hz)
    except ValueError as exc:
        return {
            "status": "NOT_AVAILABLE",
            "capture_id": capture_id,
            "error": str(exc),
            "note": f"FFT of {which} from this capture was not usable. No new capture was started.",
        }
    spec = dict(spec)
    spec["status"] = "AVAILABLE_NOW"
    spec["capture_id"] = capture_id
    spec["note"] = (
        f"FFT of {which} with the other component set to 0. "
        "Same capture. Not a new measurement. Relative dB, not dBm. Absolute RF UNKNOWN."
    )
    return spec


def build_analysis(cap) -> dict:
    """AnalysisResult for one valid CAP16 capture.

    Rejects a missing CRC, a sample-count mismatch, and an empty buffer.
    Those are not drawn as a measurement.
    """
    if cap is None:
        raise ValueError("no_capture")
    crc = str(cap.payload_crc32 or "")
    if not cap.valid or len(crc) != 8:
        raise ValueError("invalid_crc")
    i_vals = list(cap.i)
    q_vals = list(cap.q)
    samples = list(cap.z)
    n = len(samples)
    if n < 2 or not i_vals or not q_vals:
        raise ValueError("empty")
    if cap.sample_count != n or len(i_vals) != n or len(q_vals) != n:
        raise ValueError("sample_count")
    capture_id = cap.capture_id
    measured = complex_spectrum(samples, int(cap.sample_rate_hz))
    i_spec = _component(i_vals, int(cap.sample_rate_hz), capture_id, "I")
    q_spec = _component(q_vals, int(cap.sample_rate_hz), capture_id, "Q")
    i_status = i_spec["status"]
    q_status = q_spec["status"]
    return {
        "state": "COMPLETE",
        "capture_id": capture_id,
        "sample_count": n,
        "sample_rate_hz": int(cap.sample_rate_hz),
        "crc32": crc,
        "valid": True,
        "views_share_capture": True,
        "tab_switch_captures": False,
        "samples": {"count": n, "sample_rate_hz": int(cap.sample_rate_hz)},
        "iq": {
            "capture_id": capture_id,
            "i": i_vals,
            "q": q_vals,
            "label": "I and Q versus sample index",
        },
        "constellation": {
            "capture_id": capture_id,
            "i": i_vals,
            "q": q_vals,
            "label": "I/Q Scatter / Constellation",
            "modulation": None,
            "classification": "NOT_IMPLEMENTED",
            "note": "The points are the CAP16 samples. No modulation is identified.",
        },
        "fft": measured,
        "frequency_axis": {
            "bb_lower_hz": -int(cap.sample_rate_hz) / 2,
            "bb_upper_hz": int(cap.sample_rate_hz) / 2,
            "absolute_rf_hz": "UNKNOWN",
            "display": "baseband MHz",
            "view_center_role": "baseband window, not an RF carrier",
        },
        "magnitude_db": measured["magnitude_dbfs"],
        "peak": {
            "capture_id": capture_id,
            "bb_hz": measured["peak_bb_hz"],
            "relative_db": measured["peak_relative_db"],
            "bin": measured["peak_bin"],
            "bin_shifted": measured["peak_bin_shifted"],
            "source": "strongest FFT bin with |f| >= 200 kHz, from the CAP16 samples",
        },
        "iq_statistics": iq_statistics(i_vals, q_vals),
        "i_spectrum": i_spec,
        "q_spectrum": q_spec,
        "symbols": {
            "status": "NOT_IMPLEMENTED",
            "rows": None,
            "capture_id": capture_id,
            "because": (
                "No symbol rate, timing recovery, carrier recovery, "
                "modulation model, or symbol decision is implemented."
            ),
        },
        "result_summary": {
            "status": "NOT_IMPLEMENTED",
            "measured_values": None,
            "metrics": vsa_catalog(),
        },
        "vsa": vsa_catalog(),
        "limits": dict(LIMITS),
        "processing": {
            "order": ["cap16", "iq", "iq_filter", "fft", "trace", "views"],
            "iq_filter": {
                "status": "NOT_IMPLEMENTED",
                "future": True,
                "because": (
                    "A later step may sit between the I/Q samples and the FFT. "
                    "No FIR, IIR, low pass, high pass, band pass, or notch is implemented."
                ),
            },
            "trace": "Spectrum trace only. Constellation and I/Q stay the last capture.",
        },
        "views": {
            "spectrum": "AVAILABLE_NOW",
            "constellation": "AVAILABLE_NOW",
            "iq": "AVAILABLE_NOW",
            "i_spectrum": i_status,
            "q_spectrum": q_status,
            "symbols": "NOT_IMPLEMENTED",
            "result_summary": "NOT_IMPLEMENTED",
            "iq_filter": "NOT_IMPLEMENTED",
        },
    }


def no_capture() -> dict:
    return {
        "state": "NO_CAPTURE",
        "capture_id": None,
        "analysis": None,
        "message": "NO CAPTURE. Press ACQUIRE to start a measurement.",
        "views_share_capture": False,
        "tab_switch_captures": False,
        "symbols": {"status": "NOT_IMPLEMENTED", "rows": None},
        "result_summary": {"status": "NOT_IMPLEMENTED", "measured_values": None, "metrics": vsa_catalog()},
        "limits": dict(LIMITS),
    }
