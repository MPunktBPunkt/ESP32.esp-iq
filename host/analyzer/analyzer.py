"""UI-independent Analyzer Core."""
from __future__ import annotations

import math
import sys
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))

from iqviz import spectrum as iqviz_spectrum  # noqa: E402

from capture import Capture, Knowledge, absolute_rf_hz
from events import Event, SelectionRange
from quality import MeasurementQuality, classify_frequency_bb, evaluate_quality


@dataclass
class SpectrumResult:
    frequencies_bb_hz: list[float]
    magnitude_dbfs: list[float]
    peak_bb_hz: float
    peak_dbfs: float
    rms: float
    fft_size: int
    sample_rate_hz: int
    window: str
    selection: dict
    quality: dict
    trust_region: dict
    peak_frequency_trusted: bool
    peak_trust_label: str
    peak_reason: str
    absolute_peak: dict

    def to_dict(self) -> dict:
        return {
            "frequencies_bb_hz": self.frequencies_bb_hz,
            "magnitude_dbfs": self.magnitude_dbfs,
            "peak_bb_hz": self.peak_bb_hz,
            "peak_dbfs": self.peak_dbfs,
            "rms": self.rms,
            "fft_size": self.fft_size,
            "sample_rate_hz": self.sample_rate_hz,
            "window": self.window,
            "selection": self.selection,
            "quality": self.quality,
            "trust_region": self.trust_region,
            "peak_frequency_trusted": self.peak_frequency_trusted,
            "peak_trust_label": self.peak_trust_label,
            "peak_reason": self.peak_reason,
            "absolute_peak": self.absolute_peak,
            "axis_note": (
                "Baseband-relative Hz; dBFS relative — absolute RF Hz / dBm UNKNOWN "
                "(A-2026-127 C-RX-010)"
            ),
        }


def _slice(capture: Capture, sel: SelectionRange | None) -> tuple[int, int, list[complex]]:
    n = len(capture.z)
    if sel is None:
        return 0, n, capture.z
    i0 = max(0, min(n, sel.start_sample))
    i1 = max(i0 + 1, min(n, sel.end_sample))
    return i0, i1, capture.z[i0:i1]


def calculate_spectrum(
    capture: Capture, selection: SelectionRange | None = None, *, max_points: int = 1024
) -> SpectrumResult:
    i0, i1, z = _slice(capture, selection)
    spec = iqviz_spectrum(z, capture.sample_rate_hz)
    freqs = spec["freqs_hz"]
    dbfs = spec["dbfs"]
    # Prefer peak excluding exact DC bin for tone finds when possible
    nfft = spec["fft_size"]
    bin_hz = capture.sample_rate_hz / nfft
    peak_bb = float(spec["peak_freq_hz"])
    peak_db = float(spec["peak_dbfs"])

    q = evaluate_quality(capture, peak_bb_hz=peak_bb, fft_bin_hz=bin_hz)
    cls = classify_frequency_bb(peak_bb, q)
    # Re-evaluate frequency trust with peak-specific near-DC
    if abs(peak_bb) <= bin_hz:
        cls = {
            "f_bb_hz": peak_bb,
            "label": "VISIBLE_NOT_TRUSTED",
            "frequency_trusted": False,
            "reason": "near_dc_mapping_contaminated",
        }

    abs_pk = absolute_rf_hz(capture.center_frequency, peak_bb).to_dict()

    step = max(1, len(freqs) // max_points)
    return SpectrumResult(
        frequencies_bb_hz=freqs[::step],
        magnitude_dbfs=dbfs[::step],
        peak_bb_hz=peak_bb,
        peak_dbfs=peak_db,
        rms=q.rms,
        fft_size=nfft,
        sample_rate_hz=capture.sample_rate_hz,
        window=spec["window"],
        selection={
            "capture_id": capture.capture_id,
            "start_sample": i0,
            "end_sample": i1,
        },
        quality=q.to_dict(),
        trust_region=q.trust_region.to_dict(),
        peak_frequency_trusted=bool(cls["frequency_trusted"]),
        peak_trust_label=str(cls["label"]),
        peak_reason=str(cls["reason"]),
        absolute_peak=abs_pk,
    )


def calculate_iq(
    capture: Capture, selection: SelectionRange | None = None, *, max_points: int = 2000
) -> dict:
    i0, i1, _ = _slice(capture, selection)
    i_vals = capture.i[i0:i1]
    q_vals = capture.q[i0:i1]
    fs = capture.sample_rate_hz
    step = max(1, len(i_vals) // max_points)
    t = [(i0 + k) / fs for k in range(0, len(i_vals), step)]
    ii = i_vals[::step]
    qq = q_vals[::step]
    mag = [math.hypot(a, b) for a, b in zip(ii, qq)]
    phase = [math.atan2(b, a) for a, b in zip(ii, qq)]
    return {
        "t_s": t,
        "i": ii,
        "q": qq,
        "magnitude": mag,
        "phase_rad": phase,
        "selection": {
            "capture_id": capture.capture_id,
            "start_sample": i0,
            "end_sample": i1,
        },
    }


def calculate_constellation(
    capture: Capture, selection: SelectionRange | None = None, *, max_points: int = 4000
) -> dict:
    i0, i1, _ = _slice(capture, selection)
    i_vals = capture.i[i0:i1]
    q_vals = capture.q[i0:i1]
    step = max(1, len(i_vals) // max_points)
    return {
        "i": i_vals[::step],
        "q": q_vals[::step],
        "selection": {
            "capture_id": capture.capture_id,
            "start_sample": i0,
            "end_sample": i1,
        },
    }


def calculate_waterfall(frames: list[dict], *, max_bins: int = 256) -> dict:
    """Waterfall from capture history — each frame is one CAP16/analysis row."""
    rows = []
    meta = []
    for fr in frames:
        dbfs = fr.get("magnitude_dbfs") or []
        if not dbfs:
            continue
        step = max(1, len(dbfs) // max_bins)
        rows.append(dbfs[::step])
        meta.append(
            {
                "capture_id": fr.get("capture_id"),
                "timestamp_utc": fr.get("timestamp_utc"),
                "peak_bb_hz": fr.get("peak_bb_hz"),
                "trust_label": fr.get("peak_trust_label"),
            }
        )
    return {"rows": rows, "frames": meta, "note": "Burst-history waterfall — not continuous stream"}


def detect_events(capture: Capture) -> list[Event]:
    """Energy-island bursts — no protocol classification."""
    mag = [abs(z) for z in capture.z]
    n = len(mag)
    if n == 0:
        return []
    thr = sorted(mag)[int(0.75 * (n - 1))]
    events: list[Event] = []
    in_b = False
    start = 0
    for idx, m in enumerate(mag):
        if not in_b and m >= thr and thr > 0:
            in_b = True
            start = idx
        elif in_b and m < thr * 0.5:
            in_b = False
            if idx - start >= 32:
                events.append(_mk_event(capture, start, idx, mag))
    if in_b and n - start >= 32:
        events.append(_mk_event(capture, start, n, mag))
    if not events:
        events.append(_mk_event(capture, 0, n, mag))
    return events[:64]


def _mk_event(capture: Capture, i0: int, i1: int, mag: list[float]) -> Event:
    window = mag[i0:i1] or [0.0]
    peak = max(window)
    rms = math.sqrt(sum(x * x for x in window) / len(window))
    return Event(
        id=f"{capture.capture_id}:{i0}:{i1}",
        capture_id=capture.capture_id,
        start_sample=i0,
        end_sample=i1,
        timestamp=capture.timestamp_utc,
        peak=peak,
        rms=rms,
        center_frequency_bb_hz=None,
        bandwidth_hz=None,
        modulation=None,
        decoder=None,
        decode_status=None,
        protocol_frame=None,
    )


def evaluate_capture_quality(capture: Capture) -> MeasurementQuality:
    return evaluate_quality(capture)


def analyze_capture(
    capture: Capture, selection: SelectionRange | None = None
) -> dict:
    """Full analyzer pass — UI consumes this dict."""
    if selection is None:
        selection = SelectionRange(capture.capture_id, 0, capture.sample_count)
    spec = calculate_spectrum(capture, selection)
    iq = calculate_iq(capture, selection)
    cst = calculate_constellation(capture, selection)
    events = detect_events(capture)
    return {
        "capture": capture.to_meta_dict(),
        "selection": selection.to_dict(),
        "spectrum": spec.to_dict(),
        "iq": iq,
        "constellation": cst,
        "events": [e.to_dict() for e in events],
        "quality": spec.quality,
        "modes_prepared": ["Free", "WLAN", "Bluetooth", "Zigbee"],
        "modes_note": "Protocol modes prepared only — not implemented in Phase 15",
    }
