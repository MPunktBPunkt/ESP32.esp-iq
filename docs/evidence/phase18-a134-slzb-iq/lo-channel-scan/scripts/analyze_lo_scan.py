#!/usr/bin/env python3
"""Analyze LO channel scan RAWs: BB peak, EXTERNAL_RF class, mapping, plots."""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

ROOT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(ROOT / "tools"))

from cap16_offdc import ARTIFACT_BAND_HZ, MIRROR_BAND_HZ  # noqa: E402
from cap16_raw_format import format_check, time_domain_metrics  # noqa: E402
from iqviz import decode_cap16, hann, fft_radix2, next_pow2_le  # noqa: E402

OUT = ROOT / "docs/evidence/phase18-a134-slzb-iq/lo-channel-scan"
FS = 16_000_000
# Near-DC band for LO=RF expectation (exclude artifact/mirror)
NEAR_DC_HZ = 250_000.0  # ±250 kHz around 0, but we'll mask artifact if overlapping


def spectrum(payload: bytes):
    z = decode_cap16(payload)[2]
    n = next_pow2_le(len(z))
    win = hann(n)
    X = fft_radix2([z[k] * win[k] for k in range(n)])
    power = [abs(x) ** 2 for x in X]
    half = n // 2
    power_s = power[half:] + power[:half]
    freqs = [(k - n / 2) * FS / n for k in range(n)]
    tot = sum(power_s) or 1e-18
    return freqs, power_s, tot, n


def band_energy(freqs, power, tot, lo, hi):
    return sum(p for f, p in zip(freqs, power) if lo <= f <= hi) / tot


def obw90(freqs, power) -> float | None:
    # 90% occupied bandwidth around peak in non-artifact region
    mask = [
        (f, p)
        for f, p in zip(freqs, power)
        if not (ARTIFACT_BAND_HZ[0] <= f <= ARTIFACT_BAND_HZ[1])
        and not (MIRROR_BAND_HZ[0] <= f <= MIRROR_BAND_HZ[1])
    ]
    if not mask:
        return None
    tot = sum(p for _, p in mask) or 1e-18
    # cumulative from peak outward is hard; use contiguous power above threshold around peak
    fpk, _ = max(mask, key=lambda t: t[1])
    # sort by freq, find minimal width containing 90% around peak via expand
    ordered = sorted(mask, key=lambda t: t[0])
    # simpler: power-weighted span of bins above 10% of peak until 90% energy near peak
    peak_p = max(p for _, p in mask)
    thr = 0.1 * peak_p
    near = [(f, p) for f, p in ordered if abs(f - fpk) < 5e6 and p >= thr]
    if len(near) < 2:
        return None
    return float(near[-1][0] - near[0][0])


def analyze_file(path: Path, wifich: dict | None) -> dict:
    raw = path.read_bytes()
    meta = json.loads(path.with_suffix(".json").read_text())
    lo = int(meta["lo_mhz"])
    td = time_domain_metrics(raw)
    fc = format_check(raw, sample_count=meta.get("sample_count") or meta["format"]["sample_count"])
    freqs, power, tot, nfft = spectrum(raw)
    e_art = band_energy(freqs, power, tot, *ARTIFACT_BAND_HZ)
    e_mir = band_energy(freqs, power, tot, *MIRROR_BAND_HZ)
    e_dc = band_energy(freqs, power, tot, -NEAR_DC_HZ, NEAR_DC_HZ)
    # peak excluding artifact+mirror
    cand = [
        (f, p)
        for f, p in zip(freqs, power)
        if not (ARTIFACT_BAND_HZ[0] <= f <= ARTIFACT_BAND_HZ[1])
        and not (MIRROR_BAND_HZ[0] <= f <= MIRROR_BAND_HZ[1])
    ]
    fpk, ppk = max(cand, key=lambda t: t[1])
    # near-DC peak (for LO=RF expectation)
    near = [(f, p) for f, p in cand if abs(f) <= 1.5e6]
    if near:
        fnd, pnd = max(near, key=lambda t: t[1])
    else:
        fnd, pnd = 0.0, 0.0

    # EXTERNAL_RF heuristic
    # Strong evidence if STA WLAN channel matches LO and energy near DC elevated
    present = "UNKNOWN"
    reason = []
    if wifich and wifich.get("mhz") == lo and wifich.get("ok"):
        # WLAN STA channel: expect energy near DC
        if e_dc > 0.05 and abs(fnd) < 1.0e6:
            present = "YES"
            reason.append("WIFICH_match_and_near_DC_energy")
        else:
            present = "UNKNOWN"
            reason.append("WIFICH_match_but_weak_near_DC")
    # Relative: near-DC energy vs artifact — if e_dc >> typical floor later
    return {
        "lo_mhz": lo,
        "nominal_rf_mhz": lo,
        "file": str(path.relative_to(ROOT)),
        "format_ok": fc.get("ok"),
        "rail": fc.get("rail"),
        "clip_frac": td["clip_frac"],
        "rms": td["rms"],
        "E_total": td["E_total"],
        "E_artifact": e_art,
        "E_mirror": e_mir,
        "E_near_dc": e_dc,
        "peak_frequency_hz": fpk,
        "peak_baseband_hz": fpk,
        "peak_frac": ppk / tot,
        "near_dc_peak_hz": fnd,
        "near_dc_peak_frac": pnd / tot,
        "expected_bb_hz": 0.0,
        "frequency_error_hz": fnd,  # measured near-DC peak vs 0
        "OBW90_hz": obw90(freqs, power),
        "channel_tags": meta.get("channel_tags"),
        "EXTERNAL_RF_PRESENT": present,
        "EXTERNAL_RF_reason": reason,
        "nfft": nfft,
        "sample_count": meta["format"]["sample_count"],
        "sample_rate_hz": meta["format"]["sample_rate_hz"],
        "capture_duration_us": meta["format"]["aperture_s"] * 1e6,
        "sha256": meta.get("raw_sha256"),
        "_freqs": freqs,
        "_power": power,
        "_tot": tot,
    }


def classify_external(rows: list[dict], wifich: dict | None) -> None:
    """Refine EXTERNAL_RF using scan-wide floor statistics."""
    # floor reference: median E_near_dc across all LOs
    edc = sorted(r["E_near_dc"] for r in rows)
    med = edc[len(edc) // 2]
    p90 = edc[int(0.9 * (len(edc) - 1))]
    for r in rows:
        lo = r["lo_mhz"]
        # already YES from WIFICH
        if r["EXTERNAL_RF_PRESENT"] == "YES":
            continue
        # strong near-DC relative to scan median
        if r["E_near_dc"] > max(3.0 * med, p90) and abs(r["near_dc_peak_hz"]) < 800e3:
            r["EXTERNAL_RF_PRESENT"] = "YES"
            r["EXTERNAL_RF_reason"].append(
                f"E_near_dc={r['E_near_dc']:.4f}>3*median({med:.4f}) or >p90"
            )
        elif r["E_near_dc"] < 1.5 * med and abs(r["peak_frequency_hz"]) > 1.5e6:
            # energy not near DC; likely floor / artifact-dominated
            r["EXTERNAL_RF_PRESENT"] = "NO"
            r["EXTERNAL_RF_reason"].append("near_DC_not_elevated_vs_scan_floor")
        else:
            r["EXTERNAL_RF_PRESENT"] = "UNKNOWN"
            if not r["EXTERNAL_RF_reason"]:
                r["EXTERNAL_RF_reason"].append("ambiguous_vs_scan_floor")
        # WLAN STA special: if LO==WIFICH force YES if any near-dc
        if wifich and wifich.get("mhz") == lo and wifich.get("ok"):
            if r["E_near_dc"] > med:
                r["EXTERNAL_RF_PRESENT"] = "YES"
                r["EXTERNAL_RF_reason"].append("WIFICH_STA_channel")


def plot_psd(row: dict, out_png: Path, title: str) -> None:
    freqs, power, tot = row["_freqs"], row["_power"], row["_tot"]
    # downsample
    step = max(1, len(freqs) // 2000)
    med = sorted(p for p in power if p > 0)[len(power) // 2] or 1e-18
    db = [10 * math.log10((p + 1e-30) / med) for p in power]
    fig, ax = plt.subplots(figsize=(9, 3.5))
    ax.plot([f / 1e6 for f in freqs[::step]], db[::step], color="steelblue", lw=0.8)
    ax.axvspan(ARTIFACT_BAND_HZ[0] / 1e6, ARTIFACT_BAND_HZ[1] / 1e6, color="magenta", alpha=0.15, label="−540k art.")
    ax.axvspan(MIRROR_BAND_HZ[0] / 1e6, MIRROR_BAND_HZ[1] / 1e6, color="orange", alpha=0.15, label="+540k mir.")
    ax.axvline(0, color="k", ls="--", lw=0.6)
    ax.axvline(row["near_dc_peak_hz"] / 1e6, color="crimson", ls=":", lw=0.8, label=f"nearDC peak {row['near_dc_peak_hz']/1e3:.1f}k")
    ax.set_xlim(-8, 8)
    ax.set_ylim(-10, 45)
    ax.set_xlabel("BB freq (MHz)")
    ax.set_ylabel("PSD dB rel median")
    ax.set_title(title)
    ax.legend(fontsize=7, loc="upper right")
    ax.grid(True, alpha=0.3)
    fig.tight_layout()
    out_png.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_png, dpi=110)
    plt.close(fig)


def linear_fit(xs: list[float], ys: list[float]) -> dict:
    n = len(xs)
    if n < 2:
        return {"a": None, "b": None, "n": n}
    mx = sum(xs) / n
    my = sum(ys) / n
    num = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    den = sum((x - mx) ** 2 for x in xs) or 1e-18
    a = num / den
    b = my - a * mx
    resid = [y - (a * x + b) for x, y in zip(xs, ys)]
    rmse = math.sqrt(sum(r * r for r in resid) / n)
    return {"a": a, "b": b, "n": n, "rmse_hz": rmse, "model": "RF_est = a*LO + b with RF_est=LO+BB"}


def main() -> int:
    live = json.loads((OUT / "summaries" / "scan_live_latest.json").read_text())
    wifich = live.get("wifich")
    rows = []
    for cap in live["captures"]:
        path = ROOT / cap["file"]
        rows.append(analyze_file(path, wifich))
    classify_external(rows, wifich)

    # plots: all WLAN LOs + BLE adv + heatmap
    for r in rows:
        tags = r.get("channel_tags") or {}
        lo = r["lo_mhz"]
        if tags.get("wlan_channels"):
            ch = tags["wlan_channels"][0]
            plot_psd(
                r,
                OUT / "plots" / "wlan" / f"psd_wlan_ch{ch:02d}_lo{lo}.png",
                f"WLAN CH{ch} LO={lo} RF?={r['EXTERNAL_RF_PRESENT']} nearDC={r['near_dc_peak_hz']/1e3:.1f}kHz",
            )
        if any(c in (37, 38, 39) for c in (tags.get("ble_channels") or [])):
            for c in tags["ble_channels"]:
                if c in (37, 38, 39):
                    plot_psd(
                        r,
                        OUT / "plots" / "ble" / f"psd_ble_ch{c}_lo{lo}.png",
                        f"BLE CH{c} LO={lo} RF?={r['EXTERNAL_RF_PRESENT']}",
                    )

    # heatmap: LO vs PSD near ±8 MHz (downsampled)
    los = [r["lo_mhz"] for r in rows]
    # build matrix of dB vs freq for |f|<8MHz
    f_grid = None
    mat = []
    for r in rows:
        freqs, power = r["_freqs"], r["_power"]
        med = sorted(p for p in power if p > 0)[len(power) // 2] or 1e-18
        # select ±8 MHz
        pairs = [(f, 10 * math.log10((p + 1e-30) / med)) for f, p in zip(freqs, power) if abs(f) <= 8e6]
        # resample to fixed bins
        nbin = 160
        edges = [-8e6 + i * (16e6 / nbin) for i in range(nbin + 1)]
        centers = [(edges[i] + edges[i + 1]) / 2 for i in range(nbin)]
        if f_grid is None:
            f_grid = centers
        acc = [[] for _ in range(nbin)]
        for f, db in pairs:
            idx = min(nbin - 1, max(0, int((f + 8e6) / (16e6 / nbin))))
            acc[idx].append(db)
        mat.append([sum(v) / len(v) if v else -20 for v in acc])

    fig, ax = plt.subplots(figsize=(10, 5))
    im = ax.imshow(
        mat,
        aspect="auto",
        origin="lower",
        extent=[-8, 8, min(los), max(los)],
        cmap="viridis",
        vmin=-5,
        vmax=35,
    )
    ax.set_xlabel("BB freq (MHz)")
    ax.set_ylabel("LO (MHz)")
    ax.set_title("LO channel scan PSD heatmap (dB rel median)")
    fig.colorbar(im, ax=ax, fraction=0.02, label="dB")
    # mark WIFICH
    if wifich and wifich.get("mhz"):
        ax.axhline(wifich["mhz"], color="red", ls="--", lw=0.8, label=f"WIFICH {wifich['mhz']}")
        ax.legend(fontsize=8)
    fig.tight_layout()
    fig.savefig(OUT / "plots" / "heatmap_lo_vs_bb.png", dpi=120)
    plt.close(fig)

    # scatter LO vs measured RF = LO + near_dc_peak for YES only
    yes = [r for r in rows if r["EXTERNAL_RF_PRESENT"] == "YES"]
    xs = [float(r["lo_mhz"]) * 1e6 for r in yes]
    ys = [r["lo_mhz"] * 1e6 + r["near_dc_peak_hz"] for r in yes]
    fit = linear_fit(xs, ys)
    fig, ax = plt.subplots(figsize=(6, 5))
    if yes:
        ax.scatter([x / 1e6 for x in xs], [y / 1e6 for y in ys], c="crimson", s=40, label="EXTERNAL_RF YES")
    ax.plot([2400, 2485], [2400, 2485], "k--", lw=0.8, label="RF=LO ideal")
    if fit["a"] is not None and fit["n"] >= 2:
        ax.plot(
            [2400, 2485],
            [(fit["a"] * x * 1e6 + fit["b"]) / 1e6 for x in (2400, 2485)],
            color="steelblue",
            lw=1,
            label=f"fit a={fit['a']:.4f} b={fit['b']/1e6:.2f}MHz",
        )
    ax.set_xlabel("LO setting (MHz)")
    ax.set_ylabel("measured RF = LO + nearDC peak (MHz)")
    ax.set_title("LO→RF mapping (YES anchors only)")
    ax.grid(True, alpha=0.3)
    ax.legend(fontsize=8)
    fig.tight_layout()
    fig.savefig(OUT / "plots" / "lo_rf_mapping_scatter.png", dpi=120)
    plt.close(fig)

    # strip heavy arrays before save
    slim = []
    for r in rows:
        s = {k: v for k, v in r.items() if not k.startswith("_")}
        slim.append(s)

    # tables
    wlan_rows = [r for r in slim if (r.get("channel_tags") or {}).get("wlan_channels")]
    bt_rows = [r for r in slim if (r.get("channel_tags") or {}).get("bt_classic_channels")]
    ble_rows = [r for r in slim if (r.get("channel_tags") or {}).get("ble_channels")]

    out = {
        "schema": "esp-iq.lo_channel_scan.v1",
        "wifich": wifich,
        "n_captures": len(slim),
        "format_ok": sum(1 for r in slim if r["format_ok"]),
        "EXTERNAL_RF_YES": sum(1 for r in slim if r["EXTERNAL_RF_PRESENT"] == "YES"),
        "EXTERNAL_RF_NO": sum(1 for r in slim if r["EXTERNAL_RF_PRESENT"] == "NO"),
        "EXTERNAL_RF_UNKNOWN": sum(1 for r in slim if r["EXTERNAL_RF_PRESENT"] == "UNKNOWN"),
        "LO_MIN_TESTED": min(r["lo_mhz"] for r in slim),
        "LO_MAX_TESTED": max(r["lo_mhz"] for r in slim),
        "RF_MIN_VERIFIED": min((r["lo_mhz"] + r["near_dc_peak_hz"] / 1e6) for r in yes) if yes else None,
        "RF_MAX_VERIFIED": max((r["lo_mhz"] + r["near_dc_peak_hz"] / 1e6) for r in yes) if yes else None,
        "linear_fit_LO_to_RF": fit,
        "rows": slim,
        "wlan_n": len(wlan_rows),
        "bt_classic_n": len(bt_rows),
        "ble_n": len(ble_rows),
        "plots": {
            "heatmap": "docs/evidence/phase18-a134-slzb-iq/lo-channel-scan/plots/heatmap_lo_vs_bb.png",
            "mapping": "docs/evidence/phase18-a134-slzb-iq/lo-channel-scan/plots/lo_rf_mapping_scatter.png",
        },
    }
    (OUT / "summaries" / "scan_analysis_latest.json").write_text(json.dumps(out, indent=2) + "\n")
    print(
        json.dumps(
            {k: out[k] for k in out if k != "rows"},
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
