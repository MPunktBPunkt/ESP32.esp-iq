"""UI-independent Analyzer Core (Phase 15 + 17A measurement foundation)."""
from __future__ import annotations

import math
import sys
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))

from iqviz import spectrum as iqviz_spectrum  # noqa: E402

from capture import Capture, Knowledge, absolute_rf_hz
from characterization import bandwidth_model, characterize_capture
from events import Event, SelectionRange
from overlays import build_spectrum_overlays
from quality import MeasurementQuality, classify_frequency_bb, evaluate_quality
from status_model import build_pipeline_status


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
    # Phase 17A axis / bandwidth
    frequency_axis: dict
    bandwidths: dict
    overlays: list
    frequency_resolution_hz: float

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
            "frequency_resolution_hz": self.frequency_resolution_hz,
            "selection": self.selection,
            "quality": self.quality,
            "trust_region": self.trust_region,
            "peak_frequency_trusted": self.peak_frequency_trusted,
            "peak_trust_label": self.peak_trust_label,
            "peak_reason": self.peak_reason,
            "absolute_peak": self.absolute_peak,
            "frequency_axis": self.frequency_axis,
            "bandwidths": self.bandwidths,
            "overlays": self.overlays,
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


def _frequency_axis(capture: Capture, fs: int, nfft: int) -> dict:
    lo = capture.lo_programmed_mhz
    center = capture.center_frequency
    return {
        "bb_lower_hz": -fs / 2,
        "bb_upper_hz": fs / 2,
        "bb_unit": "Hz",
        "display_unit_preferred": "MHz",
        "center_frequency": center.to_dict(),
        "lo_programmed_mhz": lo,
        "lo_role": "command_label_only",
        "absolute_rf_hz": "UNKNOWN",
        "absolute_rf_note": (
            "LO programmed MHz is a SerialLab/IQ CFG command label; "
            "calibrated absolute RF Hz UNKNOWN (A-127 C-RX-010)"
        ),
        "fs_hz": fs,
        "fft_size": nfft,
        "frequency_resolution_hz": fs / nfft if nfft else None,
        "window": "hann",
        "iq_bandwidth_hz": fs,  # complex BB span Fs (±Fs/2)
    }


def calculate_spectrum(
    capture: Capture,
    selection: SelectionRange | None = None,
    *,
    max_points: int = 1024,
    include_wifi_ch6_overlay: bool = True,
) -> SpectrumResult:
    i0, i1, z = _slice(capture, selection)
    spec = iqviz_spectrum(z, capture.sample_rate_hz)
    freqs = spec["freqs_hz"]
    dbfs = spec["dbfs"]
    nfft = spec["fft_size"]
    bin_hz = capture.sample_rate_hz / nfft
    peak_bb = float(spec["peak_freq_hz"])
    peak_db = float(spec["peak_dbfs"])

    q = evaluate_quality(capture, peak_bb_hz=peak_bb, fft_bin_hz=bin_hz)
    cls = classify_frequency_bb(peak_bb, q)
    if abs(peak_bb) <= bin_hz:
        cls = {
            "f_bb_hz": peak_bb,
            "label": "VISIBLE_NOT_TRUSTED",
            "frequency_trusted": False,
            "reason": "near_dc_mapping_contaminated",
        }

    abs_pk = absolute_rf_hz(capture.center_frequency, peak_bb).to_dict()
    ch = characterize_capture(capture)
    bw = bandwidth_model(capture, ch)
    obw_meta = ch.method_notes.get("obw") or {}
    occ_lo = obw_meta.get("f_lo_hz")
    occ_hi = obw_meta.get("f_hi_hz")

    overlays = build_spectrum_overlays(
        fs_hz=capture.sample_rate_hz,
        trust_lower_hz=q.trust_region.lower_bb_hz,
        trust_upper_hz=q.trust_region.upper_bb_hz,
        peak_bb_hz=peak_bb,
        occupied_lo_hz=occ_lo,
        occupied_hi_hz=occ_hi,
        lo_programmed_mhz=capture.lo_programmed_mhz,
        include_wifi_ch6=include_wifi_ch6_overlay,
    )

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
        frequency_resolution_hz=bin_hz,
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
        frequency_axis=_frequency_axis(capture, capture.sample_rate_hz, nfft),
        bandwidths=bw,
        overlays=overlays,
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


def raw_iq_metrics(capture: Capture, selection: SelectionRange | None = None) -> dict:
    """Time-domain IQ metrics for Raw IQ Scatter view — not a constellation."""
    i0, i1, z = _slice(capture, selection)
    n = len(z)
    fs = capture.sample_rate_hz
    if n == 0:
        return {"error": "empty", "view": "raw_iq_scatter"}
    i_vals = [float(x.real) for x in z]
    q_vals = [float(x.imag) for x in z]
    mags = [abs(x) for x in z]
    rms = math.sqrt(sum(m * m for m in mags) / n)
    peak = max(mags)
    i_rms = math.sqrt(sum(x * x for x in i_vals) / n)
    q_rms = math.sqrt(sum(x * x for x in q_vals) / n)
    dc_i = sum(i_vals) / n
    dc_q = sum(q_vals) / n
    clip = sum(
        1
        for a, b in zip(capture.i[i0:i1], capture.q[i0:i1])
        if abs(a) >= 127 or abs(b) >= 127
    )
    return {
        "view": "raw_iq_scatter",
        "subtitle": "Raw complex samples — time-domain scatter (not demod constellation)",
        "i_rms": i_rms,
        "q_rms": q_rms,
        "total_rms": rms,
        "peak": peak,
        "crest_factor": (peak / rms) if rms > 1e-12 else None,
        "dc_offset_i": dc_i,
        "dc_offset_q": dc_q,
        "dc_offset_complex": abs(complex(dc_i, dc_q)),
        "clipping_count": clip,
        "clipping_ratio": clip / n,
        "sample_count": n,
        "sample_rate_hz": fs,
        "capture_duration_s": n / fs if fs else None,
        "selection": {
            "capture_id": capture.capture_id,
            "start_sample": i0,
            "end_sample": i1,
        },
    }


def calculate_constellation(
    capture: Capture, selection: SelectionRange | None = None, *, max_points: int = 4000
) -> dict:
    """Backward-compatible name — returns Raw IQ scatter + metrics."""
    i0, i1, _ = _slice(capture, selection)
    i_vals = capture.i[i0:i1]
    q_vals = capture.q[i0:i1]
    step = max(1, len(i_vals) // max_points)
    metrics = raw_iq_metrics(capture, selection)
    return {
        "i": i_vals[::step],
        "q": q_vals[::step],
        "view": "raw_iq_scatter",
        "title": "Raw IQ Scatter",
        "subtitle": metrics["subtitle"],
        "metrics": metrics,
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
    capture: Capture,
    selection: SelectionRange | None = None,
    *,
    n_trigger_events: int = 0,
) -> dict:
    """Full analyzer pass — UI consumes this dict."""
    if selection is None:
        selection = SelectionRange(capture.capture_id, 0, capture.sample_count)
    spec = calculate_spectrum(capture, selection)
    iq = calculate_iq(capture, selection)
    cst = calculate_constellation(capture, selection)
    energy_events = detect_events(capture)
    ch = characterize_capture(capture)
    signal_present = bool(ch.signal_present.value)
    pipe = build_pipeline_status(
        capture_valid=bool(capture.valid),
        signal_present=signal_present,
        signal_presence_status=ch.signal_present.status,
        n_energy_islands=len(energy_events),
        n_trigger_events=n_trigger_events,
    )
    return {
        "capture": capture.to_meta_dict(),
        "selection": selection.to_dict(),
        "spectrum": spec.to_dict(),
        "iq": iq,
        "constellation": cst,  # Raw IQ Scatter payload
        "raw_iq": cst,
        "characterization": ch.to_dict(),
        "bandwidths": spec.bandwidths,
        "pipeline_status": pipe.to_dict(),
        "events": [e.to_dict() for e in energy_events],
        "quality": spec.quality,
        "modes_prepared": ["Free", "WLAN", "Bluetooth", "Zigbee"],
        "modes_note": (
            "Protocol modes prepared only — Phase 17A does NOT claim WLAN/BLE detection"
        ),
        "phase": "17A",
    }
