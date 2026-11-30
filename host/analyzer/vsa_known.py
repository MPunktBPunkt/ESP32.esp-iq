"""Known-waveform VSA helpers — CW / dual-tone / 16-QAM (not protocol decode)."""
from __future__ import annotations

import math
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))

from iqviz import spectrum as iqviz_spectrum  # noqa: E402

from capture import Capture  # noqa: E402
from characterization import characterize_capture  # noqa: E402
from quality import evaluate_quality  # noqa: E402
from waveforms.qam16 import SYMBOLS_16QAM, rrc_taps  # noqa: E402


def _top_peaks(freqs: list[float], dbfs: list[float], k: int = 8, exclude_dc: bool = True, dc_hz: float = 0.0) -> list[dict]:
    pairs = list(zip(freqs, dbfs))
    if exclude_dc:
        pairs = [(f, d) for f, d in pairs if abs(f - dc_hz) > (freqs[1] - freqs[0] if len(freqs) > 1 else 1)]
    pairs.sort(key=lambda x: x[1], reverse=True)
    out = []
    for f, d in pairs:
        if any(abs(f - o["freq_hz"]) < abs(freqs[1] - freqs[0]) * 2 for o in out):
            continue
        out.append({"freq_hz": float(f), "dbfs": float(d)})
        if len(out) >= k:
            break
    return out


def measure_cw_point(
    capture: Capture,
    *,
    requested_f_bb_hz: float,
    near_dc_hz: float = 1e6,
) -> dict[str, Any]:
    """One CW sweep point — no frequency correction applied."""
    ch = characterize_capture(capture)
    q = evaluate_quality(capture, peak_bb_hz=ch.peak_frequency_bb_hz.value)
    spec = iqviz_spectrum(capture.z, capture.sample_rate_hz)
    peaks = _top_peaks(spec["freqs_hz"], spec["dbfs"], k=5)
    observed = peaks[0]["freq_hz"] if peaks else float(spec["peak_freq_hz"])
    # prefer peak near requested when multiple
    if peaks:
        observed = min(peaks, key=lambda p: abs(p["freq_hz"] - requested_f_bb_hz))["freq_hz"]
    err = observed - requested_f_bb_hz
    # image at -requested
    image = next((p for p in peaks if abs(p["freq_hz"] + requested_f_bb_hz) < 150e3), None)
    wanted = next((p for p in peaks if abs(p["freq_hz"] - requested_f_bb_hz) < 150e3), None)
    image_rej = None
    if wanted and image:
        image_rej = wanted["dbfs"] - image["dbfs"]  # dB (relative); higher = better rejection
    near_dc = abs(requested_f_bb_hz) < near_dc_hz or abs(observed) < near_dc_hz
    return {
        "requested_frequency_hz": requested_f_bb_hz,
        "observed_peak_frequency_hz": observed,
        "frequency_error_hz": err,
        "peak_level_dbfs": float(spec["peak_dbfs"]),
        "rms": q.rms,
        "noise_floor_dbfs": ch.noise_floor_dbfs.value,
        "snr_estimate_db": ch.snr_db.value,
        "snr_status": ch.snr_db.status,
        "clipping_ratio": ch.clipping_ratio.value,
        "image_level_dbfs": None if not image else image["dbfs"],
        "image_rejection_db": image_rej,
        "image_status": "ESTIMATED" if image_rej is not None else "UNKNOWN",
        "measurement_trust": q.spectrum_trust,
        "peak_trust": q.frequency_trust and not near_dc,
        "near_dc_special": near_dc,
        "quality": q.to_dict(),
        "peaks": peaks,
        "note": "No frequency correction applied; absolute RF UNKNOWN",
    }


def fit_frequency_linearity(points: list[dict]) -> dict[str, Any]:
    """f_RX = a * f_TX + b from non-near-DC points with measurement_trust preferred."""
    usable = [
        p
        for p in points
        if not p.get("near_dc_special")
        and p.get("observed_peak_frequency_hz") is not None
        and abs(p.get("rms") or 0) < 170
    ]
    if len(usable) < 2:
        return {"status": "UNKNOWN", "n": len(usable), "note": "insufficient points"}
    xs = [p["requested_frequency_hz"] for p in usable]
    ys = [p["observed_peak_frequency_hz"] for p in usable]
    n = len(xs)
    mx = sum(xs) / n
    my = sum(ys) / n
    num = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    den = sum((x - mx) ** 2 for x in xs) or 1e-18
    a = num / den
    b = my - a * mx
    yhat = [a * x + b for x in xs]
    ss_res = sum((y - yh) ** 2 for y, yh in zip(ys, yhat))
    ss_tot = sum((y - my) ** 2 for y in ys) or 1e-18
    r2 = 1 - ss_res / ss_tot
    residuals = [y - yh for y, yh in zip(ys, yhat)]
    errors = [p["frequency_error_hz"] for p in usable]
    return {
        "status": "ESTIMATED",
        "slope": a,
        "intercept_hz": b,
        "r_squared": r2,
        "mean_error_hz": sum(errors) / n,
        "std_error_hz": math.sqrt(sum((e - sum(errors) / n) ** 2 for e in errors) / n),
        "max_abs_error_hz": max(abs(e) for e in errors),
        "n_points": n,
        "residuals_hz": residuals,
        "requested_hz": xs,
        "observed_hz": ys,
        "note": "Linear fit on non-near-DC unsaturated points; not a calibration correction",
    }


def analyze_dual_tone(
    capture: Capture,
    *,
    f1_hz: float,
    f2_hz: float,
    amp_tol_db: float = 12.0,
) -> dict[str, Any]:
    spec = iqviz_spectrum(capture.z, capture.sample_rate_hz)
    peaks = _top_peaks(spec["freqs_hz"], spec["dbfs"], k=10)
    def near(f0: float) -> dict | None:
        cands = [p for p in peaks if abs(p["freq_hz"] - f0) < 200e3]
        return min(cands, key=lambda p: abs(p["freq_hz"] - f0)) if cands else None

    t1, t2 = near(f1_hz), near(f2_hz)
    sep = None if not (t1 and t2) else abs(t1["freq_hz"] - t2["freq_hz"])
    adiff = None if not (t1 and t2) else abs(t1["dbfs"] - t2["dbfs"])
    imd_targets = [2 * f1_hz - f2_hz, 2 * f2_hz - f1_hz, 3 * f1_hz - 2 * f2_hz, 3 * f2_hz - 2 * f1_hz]
    noise = sorted(spec["dbfs"])[len(spec["dbfs"]) // 2]
    imd_found = []
    for f in imd_targets:
        p = near(f)
        if p and p["dbfs"] > noise + 8:  # require clear margin over median
            # exclude if it's actually a fundamental
            if abs(f - f1_hz) < 200e3 or abs(f - f2_hz) < 200e3:
                continue
            imd_found.append({"freq_hz": f, "observed": p, "status": "ESTIMATED"})
    q = evaluate_quality(capture)
    return {
        "tone1": t1,
        "tone2": t2,
        "frequency_separation_hz": sep,
        "expected_separation_hz": abs(f1_hz - f2_hz),
        "amplitude_difference_db": adiff,
        "noise_floor_dbfs": noise,
        "spurious_peaks": peaks[2:6],
        "imd": imd_found,
        "imd_note": "Only reported if > median+8 dB; not claimed from noise",
        "quality": q.to_dict(),
        "detected": t1 is not None and t2 is not None,
    }


def analyze_qam16_known(capture: Capture, *, sps: int = 8, beta: float = 0.25) -> dict[str, Any]:
    """Recover known 16-QAM constellation from pulse-shaped capture (heuristic).

    Pipeline: DC remove → matched RRC → downsample at best offset → nearest-neighbour
    to alphabet. Metrics mostly ESTIMATED — not a full blind equalizer VSA.
    """
    z = list(capture.z)
    n = len(z)
    if n < sps * 32:
        return {"status": "UNKNOWN", "error": "too_short"}
    dc = sum(z) / n
    z = [c - dc for c in z]
    # matched filter (RRC again ≈ raised cosine cascade approximation for known TX RRC)
    h = rrc_taps(sps, beta)
    # correlate / filter
    y = [0j] * (n + len(h) - 1)
    for i, xv in enumerate(z):
        for j, hv in enumerate(h):
            y[i + j] += xv * hv
    # trim to capture length mid
    start = len(h) // 2
    y = y[start : start + n]
    # find best timing offset by max average |sample|
    best_off, best_score = 0, -1.0
    for off in range(sps):
        samp = y[off::sps]
        if len(samp) < 16:
            continue
        score = sum(abs(c) for c in samp) / len(samp)
        if score > best_score:
            best_score, best_off = score, off
    symbols_raw = y[best_off::sps]
    # complex gain: scale to alphabet RMS
    alph = [complex(i, q) / math.sqrt(10) for i in (-3, -1, 1, 3) for q in (-3, -1, 1, 3)]
    rms_s = math.sqrt(sum(abs(c) ** 2 for c in symbols_raw) / max(len(symbols_raw), 1)) or 1.0
    rms_a = math.sqrt(sum(abs(c) ** 2 for c in alph) / len(alph))
    gain = rms_a / rms_s
    # phase: use mean arg of decisions
    eqs = [c * gain for c in symbols_raw]
    # coarse phase via average of unit vectors toward decisions
    ph_acc = 0j
    for c in eqs[: min(64, len(eqs))]:
        d = min(alph, key=lambda a: abs(c - a))
        if abs(c) > 1e-9 and abs(d) > 1e-9:
            ph_acc += (d / abs(d)) * (abs(c) / c)
    phase = math.atan2(ph_acc.imag, ph_acc.real) if abs(ph_acc) > 1e-12 else 0.0
    rot = complex(math.cos(phase), math.sin(phase))
    eqs = [c * rot for c in eqs]
    # EVM
    evms = []
    decisions = []
    for c in eqs:
        d = min(alph, key=lambda a: abs(c - a))
        decisions.append(d)
        evms.append(abs(c - d) / (abs(d) or 1.0))
    rms_evm = math.sqrt(sum(e * e for e in evms) / max(len(evms), 1)) if evms else None
    # symbol errors vs repeating alphabet pattern (best cyclic align)
    pattern = alph  # one period
    best_err = len(decisions)
    for shift in range(len(pattern)):
        err = 0
        for i, d in enumerate(decisions):
            exp = pattern[(i + shift) % len(pattern)]
            if abs(d - exp) > 0.1:
                err += 1
        best_err = min(best_err, err)
    return {
        "status": "ESTIMATED",
        "view_modes": {
            "raw_iq_scatter": "time-domain complex samples",
            "symbol_scatter": "sampled after matched filter, before eq",
            "equalized_16qam": "gain+phase corrected nearest-alphabet",
        },
        "symbol_count": len(symbols_raw),
        "valid_symbol_count": len(eqs),
        "symbol_error_count": best_err,
        "symbol_error_rate": best_err / max(len(eqs), 1),
        "evm_rms": rms_evm,
        "evm_peak": max(evms) if evms else None,
        "gain_error": gain,
        "phase_error_rad": phase,
        "cfo_estimate_hz": None,
        "cfo_status": "NOT_APPLICABLE",
        "timing_offset_samples": best_off,
        "timing_status": "ESTIMATED",
        "constellation_rotation_rad": phase,
        "constellation_scale": gain,
        "symbol_scatter": [{"re": c.real, "im": c.imag} for c in symbols_raw[:512]],
        "equalized_constellation": [{"re": c.real, "im": c.imag} for c in eqs[:512]],
        "alphabet": [{"re": a.real, "im": a.imag} for a in alph],
        "dc_removed": {"re": dc.real, "im": dc.imag},
        "sps": sps,
        "beta": beta,
        "note": "Known-waveform recovery; not WLAN/OFDM; metrics ESTIMATED",
    }
