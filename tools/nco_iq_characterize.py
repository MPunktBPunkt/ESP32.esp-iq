#!/usr/bin/env python3
"""Phase-10 quantitative characterization of research/iq-tx + NCO-clear path.

Reuses nco_iq_loopback TX/RX helpers. Suites: frequency, repeatability, amplitude,
phase, burst presence, retrigger, optional thermal timeline.

Absolute RF Hz / dBm remain UNKNOWN. Relative BB accuracy is the measurand.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import statistics
import sys
import time
import zlib
from pathlib import Path

from iqviz import render_spectrum
from nco_iq_loopback import (
    DAC_FS,
    RATE_HZ,
    NcoIqTx,
    SerialLabRx,
    capture_during_hold,
    is_cw_contaminated,
    peak_near,
    strip,
    tone_iq10,
)


def vec_meta(raw: bytes, f_hz: float, amp: int, phase: float, n: int) -> dict:
    return {
        "n": n,
        "f_hz": f_hz,
        "amp": amp,
        "phase_rad": phase,
        "dac_fs_hz": DAC_FS,
        "packing": "IQ10 I[9:0]|Q[19:10]<<10 LE",
        "sha256": hashlib.sha256(raw).hexdigest(),
        "crc32": f"{zlib.crc32(raw) & 0xFFFFFFFF:08x}",
        "theo_burst_us": n / DAC_FS * 1e6,
    }


def pick_tone_hz(row: dict, expected: float, tol: float, bin_hz: float) -> float | None:
    if is_cw_contaminated(row, bin_hz):
        return None
    for key in ("abs_peak_hz", "top_nondc_peak_hz"):
        v = row.get(key)
        if v is not None and abs(v - expected) <= tol:
            return float(v)
    # soft: nearest of the two to expected if within 2*tol
    cands = [row.get("abs_peak_hz"), row.get("top_nondc_peak_hz")]
    cands = [float(c) for c in cands if c is not None]
    if not cands:
        return None
    best = min(cands, key=lambda x: abs(x - expected))
    return best if abs(best - expected) <= 2 * tol else None


def stats(xs: list[float]) -> dict:
    if not xs:
        return {"n": 0}
    return {
        "n": len(xs),
        "mean": statistics.fmean(xs),
        "stdev": statistics.stdev(xs) if len(xs) > 1 else 0.0,
        "min": min(xs),
        "max": max(xs),
        "median": statistics.median(xs),
    }


def linear_fit(xs: list[float], ys: list[float]) -> dict:
    """y ≈ a + b*x ; pure python."""
    n = len(xs)
    if n < 2:
        return {"ok": False, "n": n}
    mx, my = statistics.fmean(xs), statistics.fmean(ys)
    den = sum((x - mx) ** 2 for x in xs)
    if den == 0:
        return {"ok": False, "n": n, "reason": "zero_x_variance"}
    b = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / den
    a = my - b * mx
    resid = [y - (a + b * x) for x, y in zip(xs, ys)]
    ss_tot = sum((y - my) ** 2 for y in ys)
    ss_res = sum(r ** 2 for r in resid)
    r2 = 1.0 - ss_res / ss_tot if ss_tot else 0.0
    return {
        "ok": True,
        "n": n,
        "intercept_hz": a,
        "slope": b,
        "r_squared": r2,
        "residual_rms_hz": math.sqrt(statistics.fmean([r ** 2 for r in resid])),
        "residuals_hz": resid,
    }


def capture_clean(
    tx: NcoIqTx,
    rx: SerialLabRx,
    hold_ms: int,
    samples: int,
    rate: int,
    expected: float,
    tol: float,
    bin_hz: float,
    max_tries: int = 4,
) -> tuple[str, dict, float | None]:
    last = ("", {}, None)
    for _ in range(max_tries):
        reply, cap = capture_during_hold(tx, rx, hold_ms, samples, rate)
        row = strip(cap)
        mz = pick_tone_hz(row, expected, tol, bin_hz)
        last = (reply, row | {"hold_reply": reply, "payload_sha256": cap["payload_sha256"]}, mz)
        if mz is not None:
            return last
        time.sleep(0.08)
    return last


def run_frequency(tx, rx, out: Path, args, bin_hz: float, tol: float) -> dict:
    d = out / "frequency"
    d.mkdir(parents=True, exist_ok=True)
    tx.nco(True)
    points = []
    for f_hz in args.freqs:
        raw = tone_iq10(args.n_tx, f_hz, args.amp, fs=DAC_FS)
        meta = vec_meta(raw, f_hz, args.amp, 0.0, args.n_tx)
        (d / f"tx_{int(f_hz)}.iq10").write_bytes(raw)
        (d / f"tx_{int(f_hz)}.json").write_text(json.dumps(meta, indent=2) + "\n")
        tx.load_iq10(raw)
        measured = []
        reps = []
        for i in range(args.n_sweep):
            reply, row, mz = capture_clean(tx, rx, args.hold_ms, args.samples, args.rate, f_hz, tol, bin_hz)
            reps.append(row | {"i": i, "measured_hz": mz, "error_hz": (mz - f_hz) if mz is not None else None})
            if mz is not None:
                measured.append(mz)
            print(f"  freq {f_hz/1e6:.2f}M i={i} meas={mz} rms={row.get('complex_rms'):.1f}")
            time.sleep(0.1)
        err = [m - f_hz for m in measured]
        pt = {
            "expected_hz": f_hz,
            "vector": meta,
            "n_rep": args.n_sweep,
            "n_lock": len(measured),
            "lock_rate": len(measured) / args.n_sweep,
            "measured_hz": measured,
            "error_hz": err,
            "error_stats": stats(err),
            "measured_stats": stats(measured),
            "rms_stats": stats([r["complex_rms"] for r in reps]),
            "reps": reps,
        }
        points.append(pt)
        (d / f"f_{int(f_hz)}_reps.json").write_text(json.dumps(pt, indent=2) + "\n")

    xs = [p["expected_hz"] for p in points if p["measured_stats"].get("n", 0)]
    ys = [p["measured_stats"]["mean"] for p in points if p["measured_stats"].get("n", 0)]
    all_err = [e for p in points for e in p["error_hz"]]
    report = {
        "suite": "frequency",
        "points": points,
        "aggregate_error_hz": stats(all_err),
        "linear_fit_meas_vs_expected": linear_fit(xs, ys),
        "tol_hz": tol,
        "bin_hz": bin_hz,
        "nco_clear": 1,
        "amp": args.amp,
        "dac_fs_hz": DAC_FS,
    }
    (d / "frequency_summary.json").write_text(json.dumps(report, indent=2) + "\n")
    return report


def run_repeatability(tx, rx, out: Path, args, bin_hz: float, tol: float) -> dict:
    d = out / "repeatability"
    d.mkdir(parents=True, exist_ok=True)
    f_hz = args.repeat_hz
    tx.nco(True)
    raw = tone_iq10(args.n_tx, f_hz, args.amp, fs=DAC_FS)
    meta = vec_meta(raw, f_hz, args.amp, 0.0, args.n_tx)
    (d / "tx_vector.iq10").write_bytes(raw)
    (d / "tx_vector.json").write_text(json.dumps(meta, indent=2) + "\n")
    tx.load_iq10(raw)
    reps = []
    measured = []
    for i in range(args.n_rep):
        reply, row, mz = capture_clean(tx, rx, args.hold_ms, args.samples, args.rate, f_hz, tol, bin_hz)
        reps.append(row | {"i": i, "measured_hz": mz, "error_hz": (mz - f_hz) if mz is not None else None})
        if mz is not None:
            measured.append(mz)
        print(f"  repeat i={i} meas={mz} rms={row.get('complex_rms'):.1f} peak_db={row.get('abs_peak_dbfs')}")
        time.sleep(0.12)
    report = {
        "suite": "repeatability",
        "expected_hz": f_hz,
        "vector": meta,
        "n": args.n_rep,
        "n_lock": len(measured),
        "lock_rate": len(measured) / args.n_rep,
        "peak_hz_stats": stats(measured),
        "error_hz_stats": stats([m - f_hz for m in measured]),
        "rms_stats": stats([r["complex_rms"] for r in reps]),
        "peak_dbfs_clean": stats(
            [r["abs_peak_dbfs"] for r in reps if r.get("measured_hz") is not None and r.get("abs_peak_dbfs") is not None]
        ),
        "reps": reps,
        "tol_hz": tol,
    }
    (d / "repeatability_summary.json").write_text(json.dumps(report, indent=2) + "\n")
    return report


def run_amplitude(tx, rx, out: Path, args, bin_hz: float, tol: float) -> dict:
    d = out / "amplitude"
    d.mkdir(parents=True, exist_ok=True)
    f_hz = args.repeat_hz
    tx.nco(True)
    levels = []
    for amp in args.amps:
        raw = tone_iq10(args.n_tx, f_hz, amp, fs=DAC_FS)
        meta = vec_meta(raw, f_hz, amp, 0.0, args.n_tx)
        (d / f"tx_amp_{amp}.iq10").write_bytes(raw)
        (d / f"tx_amp_{amp}.json").write_text(json.dumps(meta, indent=2) + "\n")
        tx.load_iq10(raw)
        reps = []
        measured = []
        rmses = []
        peaks_db = []
        for i in range(args.n_amp):
            reply, row, mz = capture_clean(tx, rx, args.hold_ms, args.samples, args.rate, f_hz, tol, bin_hz)
            reps.append(row | {"i": i, "measured_hz": mz})
            if mz is not None:
                measured.append(mz)
                rmses.append(row["complex_rms"])
                if row.get("abs_peak_dbfs") is not None:
                    peaks_db.append(row["abs_peak_dbfs"])
            print(f"  amp {amp} i={i} meas={mz} rms={row.get('complex_rms'):.1f}")
            time.sleep(0.1)
        # spur check: among clean, any large peak far from expected?
        spur_flags = []
        for r in reps:
            if r.get("measured_hz") is None:
                continue
            nd = r.get("top_nondc_peak_hz")
            if nd is not None and abs(nd - f_hz) > 2 * tol and abs(nd) > 5 * bin_hz:
                spur_flags.append(nd)
        levels.append(
            {
                "amp": amp,
                "vector": meta,
                "n_lock": len(measured),
                "lock_rate": len(measured) / args.n_amp,
                "rms_mean": statistics.fmean(rmses) if rmses else None,
                "rms_stats": stats(rmses),
                "peak_dbfs_stats": stats(peaks_db),
                "freq_error_stats": stats([m - f_hz for m in measured]),
                "spurious_nondc_peaks": spur_flags,
                "reps": reps,
            }
        )
        (d / f"amp_{amp}_reps.json").write_text(json.dumps(levels[-1], indent=2) + "\n")

    amps = [L["amp"] for L in levels if L["rms_mean"] is not None]
    rms_means = [L["rms_mean"] for L in levels if L["rms_mean"] is not None]
    mono = all(rms_means[i] <= rms_means[i + 1] * 1.15 for i in range(len(rms_means) - 1)) if len(rms_means) > 1 else False
    # clipping heuristic: rms growth flattens / lock drops / spur rises at high amp
    report = {
        "suite": "amplitude",
        "f_hz": f_hz,
        "levels": levels,
        "rms_vs_amp_fit": linear_fit([float(a) for a in amps], rms_means) if len(amps) >= 2 else {"ok": False},
        "monotonic_rms_approx": mono,
        "note": "RX RMS/peak_dbfs are relative int8 CAP units — not dBm",
    }
    (d / "amplitude_summary.json").write_text(json.dumps(report, indent=2) + "\n")
    return report


def run_phase(tx, rx, out: Path, args, bin_hz: float, tol: float) -> dict:
    d = out / "phase"
    d.mkdir(parents=True, exist_ok=True)
    f_hz = args.repeat_hz
    tx.nco(True)
    blocks = {}
    for name, phase in (("phase0", 0.0), ("phase90", math.pi / 2)):
        raw = tone_iq10(args.n_tx, f_hz, args.amp, phase_rad=phase, fs=DAC_FS)
        meta = vec_meta(raw, f_hz, args.amp, phase, args.n_tx)
        (d / f"tx_{name}.iq10").write_bytes(raw)
        (d / f"tx_{name}.json").write_text(json.dumps(meta, indent=2) + "\n")
        tx.load_iq10(raw)
        reps = []
        measured = []
        for i in range(args.n_phase):
            reply, row, mz = capture_clean(tx, rx, args.hold_ms, args.samples, args.rate, f_hz, tol, bin_hz)
            reps.append(row | {"i": i, "measured_hz": mz, "image": row.get("image")})
            if mz is not None:
                measured.append(mz)
            print(f"  {name} i={i} meas={mz} rms={row.get('complex_rms'):.1f}")
            time.sleep(0.1)
        # save one spectrum plot from last successful
        for r in reversed(reps):
            if r.get("measured_hz") is not None:
                # need payload — re-capture once for plot
                break
        reply, cap = capture_during_hold(tx, rx, args.hold_ms, args.samples, args.rate)
        plot = cap.get("_plot")
        if plot:
            render_spectrum(plot["freqs"], plot["dbfs"], d / f"{name}_spectrum.png")
        blocks[name] = {
            "phase_rad": phase,
            "vector": meta,
            "n_lock": len(measured),
            "peak_hz_stats": stats(measured),
            "rms_stats": stats([r["complex_rms"] for r in reps]),
            "reps": reps,
        }
        (d / f"{name}_reps.json").write_text(json.dumps(blocks[name], indent=2) + "\n")

    p0 = blocks["phase0"]["peak_hz_stats"].get("mean")
    p90 = blocks["phase90"]["peak_hz_stats"].get("mean")
    report = {
        "suite": "phase",
        "f_hz": f_hz,
        "blocks": blocks,
        "same_frequency": (
            p0 is not None
            and p90 is not None
            and abs(p0 - p90) <= tol
            and abs(p0 - f_hz) <= 2 * tol
        ),
        "note": "Absolute RX phase not calibrated; compare peak stability + IQ time structure qualitatively",
    }
    (d / "phase_summary.json").write_text(json.dumps(report, indent=2) + "\n")
    return report


def run_burst(tx, rx, out: Path, args, bin_hz: float, tol: float) -> dict:
    d = out / "burst"
    d.mkdir(parents=True, exist_ok=True)
    f_hz = args.repeat_hz
    tx.nco(True)
    raw = tone_iq10(args.n_tx, f_hz, args.amp, fs=DAC_FS)
    meta = vec_meta(raw, f_hz, args.amp, 0.0, args.n_tx)
    tx.load_iq10(raw)
    # during HOLD
    during = []
    for i in range(5):
        reply, row, mz = capture_clean(tx, rx, args.hold_ms, args.samples, args.rate, f_hz, tol, bin_hz)
        during.append(row | {"i": i, "measured_hz": mz})
        time.sleep(0.1)
    # after STOP — ambient
    tx.stop()
    time.sleep(0.3)
    after = []
    for i in range(5):
        header, payload = rx.cap16(args.samples, args.rate)
        from nco_iq_loopback import summarize

        row = strip(summarize(payload, RATE_HZ[args.rate]))
        after.append(row | {"i": i, "cap_header": header})
        time.sleep(0.1)
    during_rms = [r["complex_rms"] for r in during]
    # Exclude CW-contaminated after-STOP frames (tone-prep bleed / incomplete settle).
    after_clean = [r for r in after if not is_cw_contaminated(r, bin_hz)]
    after_rms = [r["complex_rms"] for r in (after_clean or after)]
    n_lock = sum(1 for r in during if r.get("measured_hz") is not None)
    rf_present = n_lock >= max(3, len(during) // 2) and statistics.median(during_rms) > statistics.median(
        after_rms
    ) + args.min_delta_rms
    report = {
        "suite": "burst",
        "vector": meta,
        "theo_waveform_us": meta["theo_burst_us"],
        "theo_note": (
            "HW loops buffer (BIT19); HOLD is software RF-on window, not single-shot waveform length. "
            "CAP16 is a short snapshot — not a precision envelope timer."
        ),
        "hold_ms": args.hold_ms,
        "during_hold": {
            "n_lock": n_lock,
            "rms_stats": stats(during_rms),
            "reps": during,
        },
        "after_stop": {
            "rms_stats": stats([r["complex_rms"] for r in after]),
            "rms_stats_clean": stats(after_rms),
            "n_cw_contaminated": sum(1 for r in after if is_cw_contaminated(r, bin_hz)),
            "reps": after,
        },
        "rf_present_during": rf_present,
    }
    (d / "burst_summary.json").write_text(json.dumps(report, indent=2) + "\n")
    print(
        "  burst during_rms",
        report["during_hold"]["rms_stats"].get("mean"),
        "after",
        report["after_stop"]["rms_stats"].get("mean"),
        "present",
        report["rf_present_during"],
    )
    return report


def run_retrigger(tx, rx, out: Path, args, bin_hz: float, tol: float) -> dict:
    d = out / "retrigger"
    d.mkdir(parents=True, exist_ok=True)
    f_hz = args.repeat_hz
    tx.nco(True)
    raw = tone_iq10(args.n_tx, f_hz, args.amp, fs=DAC_FS)
    meta = vec_meta(raw, f_hz, args.amp, 0.0, args.n_tx)
    (d / "tx_vector.iq10").write_bytes(raw)
    (d / "tx_vector.json").write_text(json.dumps(meta, indent=2) + "\n")
    tx.load_iq10(raw)  # load once — re-HOLD without reload
    gaps = args.retrigger_gaps_ms
    blocks = {}
    for gap in gaps:
        reps = []
        measured = []
        for i in range(args.n_retrigger):
            if i and gap > 0:
                time.sleep(gap / 1000.0)
            reply, row, mz = capture_clean(tx, rx, args.hold_ms, args.samples, args.rate, f_hz, tol, bin_hz)
            # HOLD already stops; next iteration re-triggers via hold()
            reps.append(
                row
                | {
                    "i": i,
                    "measured_hz": mz,
                    "error_hz": (mz - f_hz) if mz is not None else None,
                    "gap_ms_before": gap if i else 0,
                }
            )
            if mz is not None:
                measured.append(mz)
            print(f"  retrig gap={gap} i={i} meas={mz} rms={row.get('complex_rms'):.1f} reply={str(row.get('hold_reply'))[:40]}")
        blocks[str(gap)] = {
            "gap_ms": gap,
            "n": args.n_retrigger,
            "n_lock": len(measured),
            "lock_rate": len(measured) / args.n_retrigger,
            "peak_hz_stats": stats(measured),
            "error_hz_stats": stats([m - f_hz for m in measured]),
            "rms_stats": stats([r["complex_rms"] for r in reps]),
            "reps": reps,
        }
        (d / f"gap_{gap}_reps.json").write_text(json.dumps(blocks[str(gap)], indent=2) + "\n")

    # compare gap=0 vs larger — look for lock drop / spur increase
    report = {
        "suite": "retrigger",
        "vector": meta,
        "load_once": True,
        "blocks": blocks,
        "mcu_retrigger_rf_ok": all(b["lock_rate"] >= 0.5 for b in blocks.values()),
        "scope_note": (
            "MCU re-HOLD of same SRAM buffer. NOT continuous new-sample stream. "
            "C-TX-009 elevation only for reproducible multi-burst retrigger, not 80 Msps continuous."
        ),
    }
    (d / "retrigger_summary.json").write_text(json.dumps(report, indent=2) + "\n")
    return report


def run_thermal(tx, rx, out: Path, args, bin_hz: float, tol: float) -> dict:
    d = out / "thermal"
    d.mkdir(parents=True, exist_ok=True)
    f_hz = args.repeat_hz
    tx.nco(True)
    raw = tone_iq10(args.n_tx, f_hz, args.amp, fs=DAC_FS)
    meta = vec_meta(raw, f_hz, args.amp, 0.0, args.n_tx)
    tx.load_iq10(raw)
    t0 = time.time()
    marks = args.thermal_minutes
    series = []
    for mark in marks:
        # wait until mark
        while (time.time() - t0) / 60.0 < mark - 0.05:
            time.sleep(1.0)
        elapsed = (time.time() - t0) / 60.0
        reps = []
        measured = []
        for i in range(args.n_thermal):
            reply, row, mz = capture_clean(tx, rx, args.hold_ms, args.samples, args.rate, f_hz, tol, bin_hz)
            reps.append(row | {"i": i, "measured_hz": mz, "error_hz": (mz - f_hz) if mz is not None else None})
            if mz is not None:
                measured.append(mz)
            time.sleep(0.1)
        point = {
            "target_min": mark,
            "elapsed_min": elapsed,
            "n_lock": len(measured),
            "peak_hz_stats": stats(measured),
            "error_hz_stats": stats([m - f_hz for m in measured]),
            "rms_stats": stats([r["complex_rms"] for r in reps]),
            "reps": reps,
            "temperature_c": None,
            "temperature_note": "UNKNOWN — no independent DUT temperature sensor in this harness",
        }
        series.append(point)
        (d / f"t_{mark}min.json").write_text(json.dumps(point, indent=2) + "\n")
        print(
            f"  thermal t≈{elapsed:.1f}m peak_mean={point['peak_hz_stats'].get('mean')} "
            f"rms={point['rms_stats'].get('mean')}"
        )

    means = [p["peak_hz_stats"]["mean"] for p in series if p["peak_hz_stats"].get("n")]
    report = {
        "suite": "thermal",
        "vector": meta,
        "series": series,
        "peak_drift_hz": (max(means) - min(means)) if len(means) >= 2 else None,
        "observed_change": "FACT" if means and (max(means) - min(means)) > tol else "NOT_OBSERVED_OR_WITHIN_TOL",
        "cause": "UNKNOWN",
        "thermal_inference": "INFERENCE only if temperature independently measured — here UNKNOWN",
    }
    (d / "thermal_summary.json").write_text(json.dumps(report, indent=2) + "\n")
    return report


def _as_dict(x) -> dict:
    return x if isinstance(x, dict) else {}


def classify(report: dict) -> dict:
    gates = {}
    freq = _as_dict(report.get("frequency"))
    agg = _as_dict(freq.get("aggregate_error_hz"))
    fit = _as_dict(freq.get("linear_fit_meas_vs_expected"))
    gates["frequency"] = {
        "ok": bool(
            agg.get("n", 0) >= 10
            and abs(agg.get("mean", 999)) < 100e3
            and fit.get("r_squared", 0) > 0.95
        ),
        "error_mean_hz": agg.get("mean"),
        "error_stdev_hz": agg.get("stdev"),
        "fit_r2": fit.get("r_squared"),
    }
    rep = _as_dict(report.get("repeatability"))
    err = _as_dict(rep.get("error_hz_stats"))
    gates["repeatability"] = {
        "ok": bool(rep.get("lock_rate", 0) >= 0.6 and err.get("stdev", 999) < 100e3),
        "lock_rate": rep.get("lock_rate"),
        "error_stdev_hz": err.get("stdev"),
    }
    amp = _as_dict(report.get("amplitude"))
    gates["amplitude"] = {
        "ok": bool(amp.get("levels") and sum(1 for L in amp["levels"] if L.get("rms_mean") is not None) >= 3),
        "monotonic_rms_approx": amp.get("monotonic_rms_approx"),
    }
    # Suite key is phase_iq — report["phase"] is the integer phase id.
    phase = _as_dict(report.get("phase_iq") or report.get("phase_suite"))
    if not phase and isinstance(report.get("phase"), dict):
        phase = report["phase"]
    gates["phase"] = {"ok": bool(phase.get("same_frequency")), "same_frequency": phase.get("same_frequency")}
    burst = _as_dict(report.get("burst"))
    gates["burst"] = {
        "ok": bool(burst.get("rf_present_during")),
        "rf_present_during": burst.get("rf_present_during"),
    }
    retr = _as_dict(report.get("retrigger"))
    gates["retrigger"] = {
        "ok": bool(retr.get("mcu_retrigger_rf_ok")),
        "mcu_retrigger_rf_ok": retr.get("mcu_retrigger_rf_ok"),
    }
    therm = _as_dict(report.get("thermal"))
    gates["thermal"] = {
        "ok": therm.get("series") is not None and len(therm.get("series") or []) >= 3,
        "observed_change": therm.get("observed_change"),
        "cause": therm.get("cause"),
        "peak_drift_hz": therm.get("peak_drift_hz"),
    }
    required = ("frequency", "repeatability", "amplitude", "retrigger")
    # Suites not run → gate ok False; pass_core only if all required present+ok
    present_ok = [
        k for k in required if gates[k]["ok"] and _as_dict(report.get(k))
    ]
    ran_required = [k for k in required if _as_dict(report.get(k))]
    pass_core = len(ran_required) == len(required) and all(gates[k]["ok"] for k in required)
    return {
        "verdict": "PASS" if pass_core else ("PARTIAL" if present_ok else "FAIL"),
        "gates": gates,
        "pass_core": pass_core,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--tx-port", default="/dev/ttyACM2")
    ap.add_argument("--rx-port", default="/dev/ttyACM0")
    ap.add_argument("--out", default="docs/evidence/phase10")
    ap.add_argument("--rx-mhz", type=int, default=2412)
    ap.add_argument("--samples", type=int, default=8192)
    ap.add_argument("--rate", type=int, default=0)
    ap.add_argument("--n-tx", type=int, default=4096)
    ap.add_argument("--hold-ms", type=int, default=350)
    ap.add_argument("--amp", type=int, default=350)
    ap.add_argument("--amps", type=int, nargs="+", default=[50, 100, 150, 250, 350, 450])
    ap.add_argument("--freqs", type=float, nargs="+", default=[0.5e6, 1e6, 2e6, 3e6, 4e6, 5e6])
    ap.add_argument("--repeat-hz", type=float, default=2e6)
    ap.add_argument("--n-sweep", type=int, default=5)
    ap.add_argument("--n-rep", type=int, default=10)
    ap.add_argument("--n-amp", type=int, default=5)
    ap.add_argument("--n-phase", type=int, default=5)
    ap.add_argument("--n-retrigger", type=int, default=8)
    ap.add_argument("--retrigger-gaps-ms", type=int, nargs="+", default=[200, 50, 0])
    ap.add_argument("--n-thermal", type=int, default=5)
    ap.add_argument("--thermal-minutes", type=float, nargs="+", default=[0, 5, 10, 20, 30])
    ap.add_argument("--min-delta-rms", type=float, default=0.5)
    ap.add_argument(
        "--suites",
        nargs="+",
        default=["frequency", "repeatability", "amplitude", "phase", "burst", "retrigger", "thermal"],
        choices=["frequency", "repeatability", "amplitude", "phase", "burst", "retrigger", "thermal"],
    )
    args = ap.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    tx = NcoIqTx(args.tx_port)
    rx = SerialLabRx(args.rx_port)
    report: dict = {
        "phase": 10,
        "tx_firmware": "lab/nco_iq_tx_idf (esp32-iq-tx NCO-clear)",
        "prior": {
            "phase8": "ESP32SDR IQ-dependent RF NOT OBSERVED",
            "phase9": "research/iq-tx NCO-clear IQ-dependent RF FACT scoped",
        },
        "config": {
            "dac_fs_hz": DAC_FS,
            "rx_mhz": args.rx_mhz,
            "n_tx": args.n_tx,
            "hold_ms": args.hold_ms,
            "amp_default": args.amp,
        },
    }
    try:
        print("INFO", tx.info())
        print("RX CFG", rx.cfg(args.samples, args.rate, args.rx_mhz))
        tx.nco(True)
        # OFF baseline for bin_hz
        _, pay = rx.cap16(args.samples, args.rate)
        from nco_iq_loopback import summarize

        base = strip(summarize(pay, RATE_HZ[args.rate]))
        bin_hz = base.get("bin_resolution_hz") or (RATE_HZ[args.rate] / 8192)
        tol = max(3 * bin_hz, 50e3)
        report["baselines"] = {"off": base, "tol_hz": tol, "bin_hz": bin_hz}
        print("OFF rms", base["complex_rms"], "tol", tol)

        if "frequency" in args.suites:
            print("=== FREQUENCY ===")
            report["frequency"] = run_frequency(tx, rx, out, args, bin_hz, tol)
        if "repeatability" in args.suites:
            print("=== REPEATABILITY ===")
            report["repeatability"] = run_repeatability(tx, rx, out, args, bin_hz, tol)
        if "amplitude" in args.suites:
            print("=== AMPLITUDE ===")
            report["amplitude"] = run_amplitude(tx, rx, out, args, bin_hz, tol)
        if "phase" in args.suites:
            print("=== PHASE ===")
            report["phase_iq"] = run_phase(tx, rx, out, args, bin_hz, tol)
        if "burst" in args.suites:
            print("=== BURST ===")
            report["burst"] = run_burst(tx, rx, out, args, bin_hz, tol)
        if "retrigger" in args.suites:
            print("=== RETRIGGER ===")
            report["retrigger"] = run_retrigger(tx, rx, out, args, bin_hz, tol)
        if "thermal" in args.suites:
            print("=== THERMAL TIMELINE ===")
            report["thermal"] = run_thermal(tx, rx, out, args, bin_hz, tol)

        cls = classify(report)
        report.update(cls)
        report["claims"] = {
            "C-TX-005": "FACT scoped — unchanged; Phase 10 adds quantitative characterization",
            "C-TX-014": "FACT — NCO causal (Phase 9); not re-litigated",
            "C-TX-009": (
                "FACT scoped MCU retrigger bursts"
                if (report.get("retrigger") or {}).get("mcu_retrigger_rf_ok")
                else "INFERENCE — insufficient retrigger evidence"
            ),
            "continuous_80Msps_stream": "NOT CLAIMED",
            "absolute_RF_Hz": "UNKNOWN",
            "dBm": "UNKNOWN",
        }
        print("VERDICT", report["verdict"], json.dumps(cls["gates"], indent=2))
    finally:
        try:
            tx.stop()
        except Exception:
            pass
        tx.close()
        rx.close()

    (out / "phase10_summary.json").write_text(json.dumps(report, indent=2) + "\n")
    print("WROTE", out / "phase10_summary.json")
    return 0 if report.get("pass_core") else 1


if __name__ == "__main__":
    sys.exit(main())
