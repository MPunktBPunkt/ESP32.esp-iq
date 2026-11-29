#!/usr/bin/env python3
"""Phase-4 IQ quality characterization for ESP32.esp-iq.

Synthetic frequency/amplitude matrix + real CAP16/IQCAP characterization.
No BLE demod. No absolute dBm claims.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import random
import statistics
import zlib
from pathlib import Path

from iqcap_tool import read_iqcap, write_iqcap
from iqviz import (
    decode_cap16,
    fft_radix2,
    hann,
    magnitude,
    next_pow2_le,
    render_scatter,
    render_spectrum,
    render_time_plot,
    render_waterfall,
    rms,
    spectrum,
)


FS = 80_000_000
N = 4096


def make_payload(
    sample_rate_hz: int,
    sample_count: int,
    tones: list[tuple[float, float, float]] | None = None,
    dc_i: float = 0.0,
    dc_q: float = 0.0,
    noise_sigma: float = 0.0,
    seed: int = 1,
) -> bytes:
    """tones: list of (freq_hz, amplitude, phase_rad). amplitude in 0..1 of full-scale."""
    rng = random.Random(seed)
    tones = tones or []
    payload = bytearray()
    for n in range(sample_count):
        i = dc_i
        q = dc_q
        for f, a, ph in tones:
            phase = 2.0 * math.pi * f * n / sample_rate_hz + ph
            i += 127.0 * a * math.cos(phase)
            q += 127.0 * a * math.sin(phase)
        if noise_sigma > 0:
            i += rng.gauss(0.0, noise_sigma * 127.0)
            q += rng.gauss(0.0, noise_sigma * 127.0)
        i_s = int(max(-127, min(127, round(i))))
        q_s = int(max(-127, min(127, round(q))))
        payload.append(i_s & 0xFF)
        payload.append((-q_s) & 0xFF)  # wire = -Q
    return bytes(payload)


def write_synth_iqcap(out: Path, payload: bytes, meta: dict) -> None:
    header = {
        "format": "iqcap",
        "version": 1,
        "sample_rate_hz": FS,
        "sample_count": N,
        "capture_us": int(N * 1_000_000 / FS),
        "wire_format": "cap16_i_negq_int8",
        "q_negated_on_wire": True,
        "payload_length": len(payload),
        "payload_crc32": f"{zlib.crc32(payload) & 0xFFFFFFFF:08x}",
        "payload_sha256": hashlib.sha256(payload).hexdigest(),
        "center_frequency_hz": "UNKNOWN",
        "source": {"project": "synthetic", "audit": "A-2026-125", "kind": "phase4-matrix"},
        "capture_timestamp_utc": "UNKNOWN",
        **meta,
    }
    write_iqcap(out, header, payload)


def stdev(xs: list[float]) -> float:
    return statistics.pstdev(xs) if len(xs) > 1 else 0.0


def characterize(payload: bytes, sample_rate_hz: int) -> dict:
    i_vals, q_vals, z = decode_cap16(payload)
    mags = [magnitude(v) for v in z]
    phases = [math.atan2(v.imag, v.real) for v in z]
    dphase = []
    for a, b in zip(phases, phases[1:]):
        d = b - a
        while d > math.pi:
            d -= 2 * math.pi
        while d < -math.pi:
            d += 2 * math.pi
        dphase.append(d)

    spec = spectrum(z, sample_rate_hz)
    freqs = spec["freqs_hz"]
    dbfs = spec["dbfs"]
    nfft = spec["fft_size"]
    # DC bin after fftshift is at nfft/2
    dc_idx = nfft // 2
    dc_db = dbfs[dc_idx]

    # Top peaks excluding near-DC (±2 bins)
    ranked = sorted(range(nfft), key=lambda k: dbfs[k], reverse=True)
    peaks = []
    for idx in ranked:
        if abs(idx - dc_idx) <= 2:
            continue
        peaks.append({"freq_hz": freqs[idx], "dbfs": dbfs[idx], "bin": idx})
        if len(peaks) >= 5:
            break

    # Image check around dominant non-DC peak
    image = None
    if peaks:
        f0 = peaks[0]["freq_hz"]
        # find bin closest to -f0
        neg_idx = min(range(nfft), key=lambda k: abs(freqs[k] + f0))
        image = {
            "tone_freq_hz": f0,
            "tone_dbfs": peaks[0]["dbfs"],
            "image_freq_hz": freqs[neg_idx],
            "image_dbfs": dbfs[neg_idx],
            "image_rejection_db": peaks[0]["dbfs"] - dbfs[neg_idx],
        }

    # Energy in +f vs -f (excluding DC neighborhood)
    pos = sum(10 ** (db / 10) for idx, db in enumerate(dbfs) if freqs[idx] > 0 and abs(idx - dc_idx) > 2)
    neg = sum(10 ** (db / 10) for idx, db in enumerate(dbfs) if freqs[idx] < 0 and abs(idx - dc_idx) > 2)
    total = pos + neg
    # occupied-energy estimate: bins above (median + 6 dB) of non-DC
    floor_ref = statistics.median([db for idx, db in enumerate(dbfs) if abs(idx - dc_idx) > 2])
    occupied_bins = sum(1 for idx, db in enumerate(dbfs) if abs(idx - dc_idx) > 2 and db >= floor_ref + 6)

    mean_i = statistics.fmean(i_vals)
    mean_q = statistics.fmean(q_vals)
    rms_i = rms(i_vals)
    rms_q = rms(q_vals)
    # AC RMS after DC removal
    ac_i = [x - mean_i for x in i_vals]
    ac_q = [x - mean_q for x in q_vals]
    ac_rms_i = rms(ac_i)
    ac_rms_q = rms(ac_q)

    return {
        "sample_count": len(i_vals),
        "sample_rate_hz": sample_rate_hz,
        "fft_size": nfft,
        "window": "hann",
        "bin_resolution_hz": sample_rate_hz / nfft,
        "i": {
            "min": min(i_vals),
            "max": max(i_vals),
            "mean": mean_i,
            "stdev": stdev(i_vals),
            "rms": rms_i,
            "ac_rms": ac_rms_i,
        },
        "q": {
            "min": min(q_vals),
            "max": max(q_vals),
            "mean": mean_q,
            "stdev": stdev(q_vals),
            "rms": rms_q,
            "ac_rms": ac_rms_q,
        },
        "dc_offset": {"i_mean": mean_i, "q_mean": mean_q, "complex_dc_mag": math.hypot(mean_i, mean_q)},
        "iq_amplitude_ratio_rms": (rms_i / rms_q) if rms_q else None,
        "iq_amplitude_ratio_ac_rms": (ac_rms_i / ac_rms_q) if ac_rms_q else None,
        "complex_rms": rms(mags),
        "peak_magnitude": max(mags),
        "phase": {
            "mean_delta_rad": statistics.fmean(dphase) if dphase else 0.0,
            "stdev_delta_rad": stdev(dphase) if dphase else 0.0,
        },
        "spectrum": {
            "dc_dbfs": dc_db,
            "dominant_peaks": peaks,
            "pos_energy_frac": (pos / total) if total else None,
            "neg_energy_frac": (neg / total) if total else None,
            "occupied_bins_above_median_plus_6db": occupied_bins,
            "noise_floor_median_dbfs": floor_ref,
        },
        "image": image,
        "baseband_axis_hz": [freqs[0], 0.0, freqs[-1]],
        "payload_sha256": hashlib.sha256(payload).hexdigest(),
        "_plot": {"i": i_vals, "q": q_vals, "freqs": freqs, "dbfs": dbfs},
    }


def nearest_bin_hz(fs: int, nfft: int, f: float) -> float:
    # signed frequency of closest FFT bin after shift
    k = round(f * nfft / fs)
    return k * fs / nfft


def run_synthetic_matrix(out_dir: Path) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    cases = [
        {"id": "dc", "tones": [], "dc_i": 0.25, "dc_q": -0.10, "expect_peak_hz": 0.0, "peak_tol_bins": 1},
        {"id": "tone_p1M", "tones": [(1e6, 0.7, 0.0)], "expect_peak_hz": 1e6},
        {"id": "tone_m1M", "tones": [(-1e6, 0.7, 0.0)], "expect_peak_hz": -1e6},
        {"id": "tone_p10M", "tones": [(10e6, 0.7, 0.0)], "expect_peak_hz": 10e6},
        {"id": "tone_m10M", "tones": [(-10e6, 0.7, 0.0)], "expect_peak_hz": -10e6},
        {"id": "two_tones", "tones": [(5e6, 0.55, 0.0), (-12e6, 0.45, 0.3)], "expect_peaks_hz": [5e6, -12e6]},
        {"id": "amp_0p3", "tones": [(8e6, 0.3, 0.0)], "expect_peak_hz": 8e6, "expect_amp": 0.3},
        {"id": "amp_0p9", "tones": [(8e6, 0.9, 0.0)], "expect_peak_hz": 8e6, "expect_amp": 0.9},
        {"id": "phase_pi2", "tones": [(7e6, 0.7, math.pi / 2)], "expect_peak_hz": 7e6},
        {"id": "noise", "tones": [], "noise_sigma": 0.15, "expect_peak_hz": None},
        {"id": "tone_plus_noise", "tones": [(6e6, 0.6, 0.0)], "noise_sigma": 0.08, "expect_peak_hz": 6e6},
    ]

    results = []
    waterfall_rows = []
    for case in cases:
        payload = make_payload(
            FS,
            N,
            tones=case.get("tones"),
            dc_i=case.get("dc_i", 0.0) * 127.0,
            dc_q=case.get("dc_q", 0.0) * 127.0,
            noise_sigma=case.get("noise_sigma", 0.0),
            seed=42,
        )
        iqcap = out_dir / f"{case['id']}.iqcap"
        write_synth_iqcap(iqcap, payload, {"case_id": case["id"], "tones": case.get("tones")})
        ch = characterize(payload, FS)
        # drop plot arrays from JSON
        plot = ch.pop("_plot")
        render_time_plot(plot["i"], plot["q"], out_dir / f"{case['id']}.time.png")
        render_scatter(plot["i"], plot["q"], out_dir / f"{case['id']}.scatter.png")
        render_spectrum(plot["freqs"], plot["dbfs"], out_dir / f"{case['id']}.spectrum.png")
        waterfall_rows.append(plot["dbfs"])

        ok = True
        notes = []
        bin_hz = FS / ch["fft_size"]
        if "expect_peak_hz" in case and case["expect_peak_hz"] is not None:
            # for DC case, use spectrum dc / peak_freq after shift via dominant including DC
            if case["id"] == "dc":
                # peak should be at DC (0 Hz) — use dc_db being max or within 1 dB of max
                max_db = max(plot["dbfs"])
                ok = ch["spectrum"]["dc_dbfs"] >= max_db - 0.5
                notes.append(f"dc_dbfs={ch['spectrum']['dc_dbfs']:.2f} max={max_db:.2f}")
            else:
                obs = ch["spectrum"]["dominant_peaks"][0]["freq_hz"] if ch["spectrum"]["dominant_peaks"] else None
                exp = nearest_bin_hz(FS, ch["fft_size"], case["expect_peak_hz"])
                tol = case.get("peak_tol_bins", 1) * bin_hz
                ok = obs is not None and abs(obs - exp) <= tol + 1e-6
                notes.append(f"exp≈{exp} obs={obs} tol={tol}")
                # image rejection for single-sided tones
                if case["id"] in {"tone_p1M", "tone_m1M", "tone_p10M", "tone_m10M"} and ch["image"]:
                    notes.append(f"image_rej_db={ch['image']['image_rejection_db']:.2f}")
        if "expect_peaks_hz" in case:
            obs_peaks = [p["freq_hz"] for p in ch["spectrum"]["dominant_peaks"][:2]]
            ok_flags = []
            for ef in case["expect_peaks_hz"]:
                exp = nearest_bin_hz(FS, ch["fft_size"], ef)
                ok_flags.append(any(abs(op - exp) <= bin_hz + 1e-6 for op in obs_peaks))
            ok = all(ok_flags)
            notes.append(f"expect={case['expect_peaks_hz']} obs={obs_peaks}")
        if case.get("expect_amp") is not None:
            # relative amplitude check vs amp_0p9 / amp_0p3 ratio of complex_rms
            notes.append(f"complex_rms={ch['complex_rms']:.3f}")

        results.append(
            {
                "id": case["id"],
                "ok": ok,
                "notes": notes,
                "characterization": ch,
            }
        )
        (out_dir / f"{case['id']}.quality.json").write_text(json.dumps(results[-1], indent=2) + "\n")

    # amplitude ratio between amp cases
    amp_map = {r["id"]: r for r in results}
    amp_ratio = None
    if "amp_0p3" in amp_map and "amp_0p9" in amp_map:
        a = amp_map["amp_0p3"]["characterization"]["complex_rms"]
        b = amp_map["amp_0p9"]["characterization"]["complex_rms"]
        amp_ratio = {
            "rms_0p3": a,
            "rms_0p9": b,
            "ratio_obs": (a / b) if b else None,
            "ratio_exp": 0.3 / 0.9,
            "ok": b > 0 and abs((a / b) - (0.3 / 0.9)) < 0.08,
        }
        amp_map["amp_0p3"]["ok"] = amp_map["amp_0p3"]["ok"] and amp_ratio["ok"]
        amp_map["amp_0p9"]["ok"] = amp_map["amp_0p9"]["ok"] and amp_ratio["ok"]

    render_waterfall(waterfall_rows, out_dir / "synthetic_burst_waterfall.png")
    summary = {
        "ok": all(r["ok"] for r in results),
        "fs_hz": FS,
        "n": N,
        "bin_hz": FS / 4096,
        "amplitude_ratio_check": amp_ratio,
        "cases": [{"id": r["id"], "ok": r["ok"], "notes": r["notes"]} for r in results],
    }
    (out_dir / "synthetic_matrix_summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    return summary


def _resample_row(row: list[float], width: int) -> list[float]:
    if len(row) == width:
        return row
    if len(row) == 0 or width <= 0:
        return [0.0] * width
    out = []
    last = len(row) - 1
    for i in range(width):
        src = i * last / (width - 1) if width > 1 else 0.0
        lo = int(src)
        hi = min(lo + 1, last)
        t = src - lo
        out.append(row[lo] * (1.0 - t) + row[hi] * t)
    return out


def run_real_characterization(iqcaps: list[Path], out_dir: Path) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    rows = []
    reports = []
    for p in iqcaps:
        header, payload, info = read_iqcap(p)
        ch = characterize(payload, int(header["sample_rate_hz"]))
        plot = ch.pop("_plot")
        stem = p.stem
        render_time_plot(plot["i"], plot["q"], out_dir / f"{stem}.time.png")
        render_scatter(plot["i"], plot["q"], out_dir / f"{stem}.scatter.png")
        render_spectrum(plot["freqs"], plot["dbfs"], out_dir / f"{stem}.spectrum.png")
        rows.append(plot["dbfs"])
        report = {
            "iqcap": str(p),
            "header": header,
            "iqcap_info": info,
            "characterization": ch,
        }
        (out_dir / f"{stem}.quality.json").write_text(json.dumps(report, indent=2) + "\n")
        reports.append(report)

    # capture-to-capture comparison
    cmp_rows = []
    for r in reports:
        c = r["characterization"]
        cmp_rows.append(
            {
                "file": Path(r["iqcap"]).name,
                "sample_count": c["sample_count"],
                "mean_i": c["i"]["mean"],
                "mean_q": c["q"]["mean"],
                "rms_i": c["i"]["rms"],
                "rms_q": c["q"]["rms"],
                "ac_rms_i": c["i"]["ac_rms"],
                "ac_rms_q": c["q"]["ac_rms"],
                "iq_ratio_ac": c["iq_amplitude_ratio_ac_rms"],
                "complex_rms": c["complex_rms"],
                "peak_mag": c["peak_magnitude"],
                "dc_mag": c["dc_offset"]["complex_dc_mag"],
                "dc_dbfs": c["spectrum"]["dc_dbfs"],
                "top_peak_hz": c["spectrum"]["dominant_peaks"][0]["freq_hz"] if c["spectrum"]["dominant_peaks"] else None,
                "top_peak_dbfs": c["spectrum"]["dominant_peaks"][0]["dbfs"] if c["spectrum"]["dominant_peaks"] else None,
                "pos_energy_frac": c["spectrum"]["pos_energy_frac"],
                "neg_energy_frac": c["spectrum"]["neg_energy_frac"],
                "payload_sha256": c["payload_sha256"],
            }
        )

    # Align waterfall rows (captures may use different FFT sizes / sample counts).
    wf_w = min(len(r) for r in rows) if rows else 0
    aligned = [_resample_row(r, wf_w) for r in rows]
    render_waterfall(aligned, out_dir / "real_burst_waterfall.png")
    summary = {
        "ok": True,
        "captures": cmp_rows,
        "notes": [
            "center_frequency_hz in IQCAP is host-configured metadata from CAP path; baseband FFT remains relative.",
            "No absolute RF power / dBm calibration.",
        ],
    }
    (out_dir / "real_capture_summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    return summary


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("synthetic-matrix")
    p.add_argument("--out", required=True)

    p = sub.add_parser("real-captures")
    p.add_argument("--inputs", nargs="+", required=True)
    p.add_argument("--out", required=True)

    args = ap.parse_args()
    if args.cmd == "synthetic-matrix":
        summary = run_synthetic_matrix(Path(args.out))
        print(json.dumps({"ok": summary["ok"], "cases": summary["cases"], "amplitude_ratio_check": summary["amplitude_ratio_check"]}, indent=2))
        return 0 if summary["ok"] else 1
    if args.cmd == "real-captures":
        summary = run_real_characterization([Path(x) for x in args.inputs], Path(args.out))
        print(json.dumps(summary, indent=2))
        return 0
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
