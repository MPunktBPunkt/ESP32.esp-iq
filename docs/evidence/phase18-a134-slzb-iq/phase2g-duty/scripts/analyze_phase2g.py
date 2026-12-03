#!/usr/bin/env python3
"""Phase 2G offline analysis: TX/IDLE distributions, Off-DC vs −540 kHz, best PSD plots."""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(ROOT / "tools"))

from cap16_offdc import (  # noqa: E402
    ARTIFACT_BAND_HZ,
    ARTIFACT_CENTER_HZ,
    OFFDC_BANDS_HZ,
    MIRROR_BAND_HZ,
)
from cap16_raw_format import format_check, time_domain_metrics  # noqa: E402
from iqviz import decode_cap16, hann, fft_radix2, next_pow2_le  # noqa: E402

OUT = ROOT / "docs/evidence/phase18-a134-slzb-iq/phase2g-duty"
RAW = OUT / "raw"
FS = 16_000_000
M540 = ARTIFACT_CENTER_HZ
# Central Off-DC contract (tools/cap16_offdc.py): exclude −540 kHz artifact AND +540 kHz mirror
OFFDC_BANDS = list(OFFDC_BANDS_HZ)


def percentile(xs: list[float], p: float) -> float:
    if not xs:
        return float("nan")
    ys = sorted(xs)
    k = (len(ys) - 1) * (p / 100.0)
    f = math.floor(k)
    c = math.ceil(k)
    if f == c:
        return ys[int(k)]
    return ys[f] * (c - k) + ys[c] * (k - f)


def spectrum_power(payload: bytes, fs: int = FS):
    z = decode_cap16(payload)[2]
    n = next_pow2_le(len(z))
    win = hann(n)
    X = fft_radix2([z[k] * win[k] for k in range(n)])
    power = [abs(x) ** 2 for x in X]
    half = n // 2
    power_s = power[half:] + power[:half]
    freqs = [(k - n / 2) * fs / n for k in range(n)]
    # dB relative to median floor (robust) and peak-norm for plots
    tot = sum(power_s) or 1e-18
    return freqs, power_s, tot, n


def band_frac(freqs, power, tot, lo, hi) -> float:
    return sum(p for f, p in zip(freqs, power) if lo <= f <= hi) / tot


def analyze_file(path: Path) -> dict:
    raw = path.read_bytes()
    meta = json.loads(path.with_suffix(".json").read_text())
    td = time_domain_metrics(raw)
    fc = format_check(raw, sample_count=meta.get("sample_count") or meta.get("format", {}).get("sample_count"))
    freqs, power, tot, nfft = spectrum_power(raw)
    e_art = band_frac(freqs, power, tot, ARTIFACT_BAND_HZ[0], ARTIFACT_BAND_HZ[1])
    e_mirror = band_frac(freqs, power, tot, MIRROR_BAND_HZ[0], MIRROR_BAND_HZ[1])
    e_off = sum(band_frac(freqs, power, tot, a, b) for a, b in OFFDC_BANDS)
    # peak in off-dc
    off_bins = [(f, p) for f, p in zip(freqs, power) if any(a <= f <= b for a, b in OFFDC_BANDS)]
    if off_bins:
        fpk, ppk = max(off_bins, key=lambda t: t[1])
        peak_off_frac = ppk / tot
    else:
        fpk, peak_off_frac = None, 0.0
    return {
        "file": path.name,
        "kind": meta.get("capture_type"),
        "lo": meta.get("lo_mhz"),
        "sha256": meta.get("raw_sha256"),
        "format_ok": fc.get("ok"),
        "rail": fc.get("rail"),
        "E_total": td["E_total"],
        "rms": td["rms"],
        "clip_frac": td["clip_frac"],
        "E_artifact": e_art,
        "E_mirror": e_mirror,
        "E_offdc": e_off,
        "offdc_peak_hz": fpk,
        "offdc_peak_frac": peak_off_frac,
        "nfft": nfft,
        "bytes": len(raw),
    }


def dist(vals: list[float]) -> dict:
    return {
        "n": len(vals),
        "min": min(vals) if vals else None,
        "p50": percentile(vals, 50),
        "p95": percentile(vals, 95),
        "p99": percentile(vals, 99),
        "max": max(vals) if vals else None,
        "mean": sum(vals) / len(vals) if vals else None,
    }


def compare(tx: list[dict], idle: list[dict], key: str) -> dict:
    tvals = [r[key] for r in tx]
    ivals = [r[key] for r in idle]
    idle_max = max(ivals) if ivals else float("inf")
    idle_p99 = percentile(ivals, 99) if ivals else float("inf")
    return {
        "tx": dist(tvals),
        "idle": dist(ivals),
        "count_tx_gt_idle_max": sum(1 for v in tvals if v > idle_max),
        "count_tx_gt_idle_p99": sum(1 for v in tvals if v > idle_p99),
        "idle_max": idle_max,
        "idle_p99": idle_p99,
    }


def write_psd_compare(tx_path: Path, idle_path: Path, out_png: Path, title: str) -> None:
    try:
        from PIL import Image, ImageDraw
    except ImportError:
        return
    def db_curve(path: Path):
        freqs, power, tot, _ = spectrum_power(path.read_bytes())
        # peak-normalize for display
        mx = max(power) or 1e-18
        db = [10 * math.log10(max(p / mx, 1e-18)) for p in power]
        return freqs, db

    f1, d1 = db_curve(tx_path)
    f2, d2 = db_curve(idle_path)
    w, h = 1200, 600
    img = Image.new("RGB", (w, h), "white")
    draw = ImageDraw.Draw(img)
    # axes
    margin = 50
    fmin, fmax = -8e6, 8e6
    dbmin, dbmax = -60, 0

    def xy(f, db):
        x = margin + (f - fmin) / (fmax - fmin) * (w - 2 * margin)
        y = margin + (dbmax - db) / (dbmax - dbmin) * (h - 2 * margin)
        return x, y

    # artifact band
    x0, _ = xy(M540 - 250e3, 0)
    x1, _ = xy(M540 + 250e3, 0)
    draw.rectangle([x0, margin, x1, h - margin], fill=(255, 230, 230))
    # off-dc hatches (light)
    for a, b in OFFDC_BANDS:
        xa, _ = xy(a, 0)
        xb, _ = xy(b, 0)
        draw.rectangle([xa, margin, xb, h - margin], outline=(200, 200, 255))

    def plot(freqs, db, color):
        pts = []
        for f, v in zip(freqs, db):
            if fmin <= f <= fmax:
                pts.append(xy(f, max(dbmin, min(dbmax, v))))
        if len(pts) > 1:
            draw.line(pts, fill=color, width=1)

    plot(f2, d2, (120, 120, 120))
    plot(f1, d1, (200, 30, 30))
    draw.text((margin, 10), title + "  red=TX grey=IDLE  pink=−540k±250k", fill="black")
    out_png.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_png)


def analyze_lo(lo: int) -> dict:
    files = sorted(RAW.glob(f"P2G_*_LO{lo}_*.bin"))
    rows = [analyze_file(p) for p in files]
    tx = [r for r in rows if r["kind"] == "TX"]
    idle = [r for r in rows if r["kind"] == "IDLE"]
    cmp_off = compare(tx, idle, "E_offdc")
    cmp_art = compare(tx, idle, "E_artifact")
    cmp_tot = compare(tx, idle, "E_total")
    # best TX by E_offdc
    best = max(tx, key=lambda r: r["E_offdc"]) if tx else None
    # paired idle: median E_offdc idle file
    idle_sorted = sorted(idle, key=lambda r: r["E_offdc"])
    idle_ref = idle_sorted[len(idle_sorted) // 2] if idle_sorted else None
    plots = {}
    if best and idle_ref:
        png = OUT / "plots" / f"psd_lo{lo}_bestTX_vs_IDLE.png"
        write_psd_compare(
            RAW / best["file"],
            RAW / idle_ref["file"],
            png,
            f"LO{lo} best-TX(E_offdc) vs median-IDLE",
        )
        plots["best_tx_vs_idle"] = str(png.relative_to(ROOT))
        plots["best_tx_file"] = best["file"]
        plots["idle_ref_file"] = idle_ref["file"]
    # Fall decision
    # SUPPORTED if several TX exceed idle max on Off-DC
    n_gt = cmp_off["count_tx_gt_idle_max"]
    if n_gt >= 5 and (cmp_off["tx"]["p95"] or 0) > (cmp_off["idle"]["max"] or 1):
        burst = "SUPPORTED"
        offdc = "TX_ELEVATED"
    elif n_gt >= 1:
        burst = "WEAK_PARTIAL"
        offdc = "SPARSE_OUTLIERS"
    else:
        burst = "NOT_OBSERVED"
        offdc = "NOT_OBSERVED"
    return {
        "lo": lo,
        "n_tx": len(tx),
        "n_idle": len(idle),
        "format_ok_frac": sum(1 for r in rows if r["format_ok"]) / max(len(rows), 1),
        "rail_frac": sum(1 for r in rows if r["rail"]) / max(len(rows), 1),
        "E_offdc": cmp_off,
        "E_artifact": cmp_art,
        "E_total": cmp_tot,
        "SLZB_BURST_IN_APERTURE": burst,
        "OFF_DC_SIGNAL": offdc,
        "plots": plots,
        "rows": rows,
    }


def main() -> None:
    (OUT / "plots").mkdir(parents=True, exist_ok=True)
    (OUT / "summaries").mkdir(exist_ok=True)
    los = sorted({int(p.name.split("_LO")[1].split("_")[0]) for p in RAW.glob("P2G_*.bin")})
    per = {str(lo): analyze_lo(lo) for lo in los}
    # strip heavy rows from top summary duplicate
    slim = {}
    for k, v in per.items():
        slim[k] = {kk: vv for kk, vv in v.items() if kk != "rows"}
        (OUT / "summaries" / f"phase2g_analysis_lo{k}.json").write_text(json.dumps(v, indent=2) + "\n")
    summary = {
        "schema": "esp-iq.phase2g_analysis.v1",
        "offdc_bands_hz": OFFDC_BANDS,
        "artifact_hz": [M540 - 250e3, M540 + 250e3],
        "per_lo": slim,
    }
    # global verdict
    bursts = [v["SLZB_BURST_IN_APERTURE"] for v in slim.values()]
    if any(b == "SUPPORTED" for b in bursts):
        global_burst = "SUPPORTED"
    elif any(b == "WEAK_PARTIAL" for b in bursts):
        global_burst = "WEAK_PARTIAL"
    else:
        global_burst = "NOT_OBSERVED"
    summary["SLZB_BURST_IN_APERTURE"] = global_burst
    summary["SLZB_CH11_RF"] = "NOT_PROVEN"  # never auto-PROVEN without structure/attribution
    if global_burst == "SUPPORTED":
        summary["SLZB_CH11_RF"] = "SUPPORTED_PENDING_STRUCTURE"  # not PROVEN
    path = OUT / "summaries" / "phase2g_analysis_latest.json"
    path.write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps({"wrote": str(path), "SLZB_BURST_IN_APERTURE": global_burst, "los": list(slim)}, indent=2))


if __name__ == "__main__":
    main()
