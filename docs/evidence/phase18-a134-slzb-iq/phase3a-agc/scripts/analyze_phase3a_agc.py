#!/usr/bin/env python3
"""Phase 3A offline AGC/Gain characterization — recomputes metrics from RAW bins.

Uses CAP16-RAW-FORMAT definitions (adc_counts² / Hann band fraction). Does NOT
trust legacy sidecar windows.*.energy for slope fits.
"""
from __future__ import annotations

import json
import math
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(ROOT / "tools"))

from cap16_raw_format import format_check, inventory_format_block, time_domain_metrics  # noqa: E402
from iqviz import decode_cap16, hann, fft_radix2, next_pow2_le  # noqa: E402

OUT = ROOT / "docs/evidence/phase18-a134-slzb-iq/phase3a-agc"
CHAR_D = ROOT / "docs/evidence/phase18-a134-slzb-iq/phase2e-rx-characterization/char_d_level/raw"
CHAR_A = ROOT / "docs/evidence/phase18-a134-slzb-iq/phase2e-rx-characterization/char_a_cw/raw"
KD_2437 = ROOT / "docs/evidence/phase18-a134-slzb-iq/phase2k/d/lo2437/primary_p3/raw"
KD_2405 = ROOT / "docs/evidence/phase18-a134-slzb-iq/phase2k/d/lo2405/primary_p3/raw"
WLAN = ROOT / "docs/evidence/phase18-a134-slzb-iq/phase2f-rf-anchor/external_rf_2462/raw"
RATE = 6
FS = 16_000_000
TONE_HZ = 3_000_000.0
M540_HZ = -540_000.0
HALF = 250_000.0


def band_metrics(payload: bytes, centers: dict[str, float], fs: int = FS) -> dict:
    z = decode_cap16(payload)[2]
    n = next_pow2_le(len(z))
    win = hann(n)
    X = fft_radix2([z[k] * win[k] for k in range(n)])
    power = [abs(x) ** 2 for x in X]
    mags = [abs(x) for x in X]
    half = n // 2
    power_s = power[half:] + power[:half]
    mags_s = mags[half:] + mags[:half]
    freqs = [(k - n / 2) * fs / n for k in range(n)]
    tot = sum(power_s) or 1e-18
    cg = sum(win)
    fs_ref = 127.0 * cg
    out = {}
    for name, c0 in centers.items():
        idxs = [i for i, f in enumerate(freqs) if abs(f - c0) <= HALF]
        if not idxs:
            out[name] = {"E_band": 0.0, "peak_hz": None, "peak_db_fs": None}
            continue
        e = sum(power_s[i] for i in idxs) / tot
        j = max(idxs, key=lambda i: mags_s[i])
        out[name] = {
            "E_band": e,
            "peak_hz": freqs[j],
            "peak_db_fs": 20.0 * math.log10(max(mags_s[j] / fs_ref, 1e-18)),
        }
    # floor: away from DC, tone, artifact
    floor_idxs = [
        i
        for i, f in enumerate(freqs)
        if abs(f) > 1.5e6
        and abs(f - TONE_HZ) > 1.0e6
        and abs(f - M540_HZ) > 1.0e6
        and abs(f) < 7e6
    ]
    e_floor = sum(power_s[i] for i in floor_idxs) / tot if floor_idxs else 0.0
    out["floor"] = {"E_band": e_floor, "nbins": len(floor_idxs)}
    # SNR_rel from tone vs floor densities
    n_tone = sum(1 for f in freqs if abs(f - TONE_HZ) <= HALF) or 1
    n_floor = len(floor_idxs) or 1
    tone_e = out.get("tone", {}).get("E_band") or 0.0
    snr = (tone_e / n_tone) / max(e_floor / n_floor, 1e-18)
    out["SNR_rel"] = snr
    out["SNR_rel_db"] = 10.0 * math.log10(max(snr, 1e-18))
    return out


def high_floor(payload: bytes, rms_thr: float = 80.0, m540_frac_thr: float = 0.2) -> dict:
    td = time_domain_metrics(payload)
    bm = band_metrics(payload, {"m540": M540_HZ, "tone": TONE_HZ})
    m540 = bm["m540"]["E_band"]
    flag = bool(td["rms"] >= rms_thr or m540 >= m540_frac_thr)
    return {
        "high_floor": flag,
        "rms": td["rms"],
        "m540_E_band": m540,
        "rail": format_check(payload)["rail"],
    }


def loglog_slope(xs: list[float], ys: list[float]) -> dict:
    """Ordinary least squares on log10(x), log10(y); slope≈2 ⇒ E~amp²."""
    pts = [(math.log10(x), math.log10(y)) for x, y in zip(xs, ys) if x > 0 and y > 0]
    if len(pts) < 2:
        return {"slope": None, "r2": None, "n": 0}
    mx = sum(p[0] for p in pts) / len(pts)
    my = sum(p[1] for p in pts) / len(pts)
    num = sum((p[0] - mx) * (p[1] - my) for p in pts)
    den = sum((p[0] - mx) ** 2 for p in pts) or 1e-18
    slope = num / den
    intercept = my - slope * mx
    ss_tot = sum((p[1] - my) ** 2 for p in pts) or 1e-18
    ss_res = sum((p[1] - (slope * p[0] + intercept)) ** 2 for p in pts)
    return {
        "slope": slope,
        "intercept": intercept,
        "r2": 1.0 - ss_res / ss_tot,
        "n": len(pts),
        "expected_linear_power_slope": 2.0,
    }


def analyze_char_d() -> dict:
    rows = []
    idle = next(CHAR_D.glob("LEVEL_IDLE_*.bin"))
    idle_raw = idle.read_bytes()
    idle_td = time_domain_metrics(idle_raw)
    idle_bm = band_metrics(idle_raw, {"tone": TONE_HZ, "m540": M540_HZ})
    idle_hf = high_floor(idle_raw)
    for p in sorted(CHAR_D.glob("LEVEL_TX_amp*.bin")):
        m = re.search(r"amp(\d+)", p.name)
        amp = int(m.group(1)) if m else None
        raw = p.read_bytes()
        meta = json.loads(p.with_suffix(".json").read_text())
        td = time_domain_metrics(raw)
        bm = band_metrics(raw, {"tone": TONE_HZ, "m540": M540_HZ})
        hf = high_floor(raw)
        fc = format_check(raw, sample_count=4096)
        rows.append(
            {
                "amp": amp,
                "file": p.name,
                "sha256": meta.get("raw_sha256"),
                "E_total": td["E_total"],
                "rms": td["rms"],
                "clip_frac": td["clip_frac"],
                "max_abs_I": td["max_abs_I"],
                "max_abs_Q": td["max_abs_Q"],
                "E_tone": bm["tone"]["E_band"],
                "tone_peak_hz": bm["tone"]["peak_hz"],
                "tone_peak_db_fs": bm["tone"]["peak_db_fs"],
                "E_floor": bm["floor"]["E_band"],
                "SNR_rel_db": bm["SNR_rel_db"],
                "E_m540": bm["m540"]["E_band"],
                "high_floor": hf["high_floor"],
                "format_check_ok": fc["ok"],
                "legacy_tx_E": (meta.get("metrics") or {}).get("energy"),
            }
        )
    amps = [r["amp"] for r in rows]
    fit_all = loglog_slope(amps, [r["E_total"] for r in rows])
    fit_tone = loglog_slope(amps, [r["E_tone"] for r in rows])
    # exclude dip region 150-200
    hi = [r for r in rows if r["amp"] is not None and r["amp"] >= 300]
    fit_hi_e = loglog_slope([r["amp"] for r in hi], [r["E_total"] for r in hi])
    fit_hi_t = loglog_slope([r["amp"] for r in hi], [r["E_tone"] for r in hi])
    dip = [r for r in rows if r["amp"] in (150, 200)]
    return {
        "idle": {
            "file": idle.name,
            **idle_td,
            "E_tone": idle_bm["tone"]["E_band"],
            "E_floor": idle_bm["floor"]["E_band"],
            "high_floor": idle_hf,
        },
        "points": rows,
        "fits": {
            "E_total_all": fit_all,
            "E_tone_all": fit_tone,
            "E_total_amp_ge_300": fit_hi_e,
            "E_tone_amp_ge_300": fit_hi_t,
        },
        "dip_150_200": dip,
    }


def analyze_char_a() -> dict:
    rows = []
    for p in sorted(CHAR_A.glob("CW_LO2437_TX_*.bin")):
        m = re.search(r"df([+-]\d+)MHz", p.name)
        df_mhz = int(m.group(1)) if m else None
        raw = p.read_bytes()
        td = time_domain_metrics(raw)
        center = (df_mhz or 0) * 1e6
        bm = band_metrics(raw, {"tone": center if center else 1e3, "m540": M540_HZ})
        rows.append(
            {
                "df_mhz": df_mhz,
                "file": p.name,
                "E_total": td["E_total"],
                "rms": td["rms"],
                "clip_frac": td["clip_frac"],
                "E_tone": bm["tone"]["E_band"],
                "tone_peak_hz": bm["tone"]["peak_hz"],
                "tone_peak_db_fs": bm["tone"]["peak_db_fs"],
                "SNR_rel_db": bm["SNR_rel_db"],
            }
        )
    return {"points": rows, "note": "amp fixed 500 in Char-A; relative gain vs Δf"}


def analyze_2kd() -> dict:
    def pack(folder: Path, lo: int) -> dict:
        txs = sorted(folder.glob("*_TX_*.bin"))
        idles = sorted(folder.glob("*_IDLE_*.bin"))
        def stats(paths):
            out = []
            for p in paths:
                raw = p.read_bytes()
                meta = json.loads(p.with_suffix(".json").read_text())
                td = time_domain_metrics(raw)
                bm = band_metrics(raw, {"tone": TONE_HZ, "m540": M540_HZ})
                hf = high_floor(raw)
                out.append(
                    {
                        "file": p.name,
                        "tx_amp": meta.get("tx_amp"),
                        "E_total": td["E_total"],
                        "rms": td["rms"],
                        "clip_frac": td["clip_frac"],
                        "E_tone": bm["tone"]["E_band"],
                        "tone_peak_db_fs": bm["tone"]["peak_db_fs"],
                        "E_m540": bm["m540"]["E_band"],
                        "SNR_rel_db": bm["SNR_rel_db"],
                        "high_floor": hf["high_floor"],
                    }
                )
            return out
        tx = stats(txs)
        idle = stats(idles)
        def med(key, rows):
            xs = sorted(r[key] for r in rows if r.get(key) is not None)
            return xs[len(xs) // 2] if xs else None
        return {
            "lo": lo,
            "tx_amp_nominal": tx[0]["tx_amp"] if tx else None,
            "n_tx": len(tx),
            "n_idle": len(idle),
            "tx_median_E_total": med("E_total", tx),
            "idle_median_E_total": med("E_total", idle),
            "tx_median_E_tone": med("E_tone", tx),
            "idle_median_E_tone": med("E_tone", idle),
            "tx_median_SNR_rel_db": med("SNR_rel_db", tx),
            "tx_median_clip": med("clip_frac", tx),
            "tx_high_floor_frac": sum(1 for r in tx if r["high_floor"]) / max(len(tx), 1),
            "idle_high_floor_frac": sum(1 for r in idle if r["high_floor"]) / max(len(idle), 1),
            "tx": tx,
            "idle": idle,
        }

    a = pack(KD_2437, 2437)
    b = pack(KD_2405, 2405)
    return {
        "lo2437": a,
        "lo2405": b,
        "compression_note": "Compare median TX E_tone / SNR at same tx_amp across LOs",
    }


def analyze_wlan() -> dict:
    rows = []
    for p in sorted(WLAN.glob("*.bin")):
        raw = p.read_bytes()
        td = time_domain_metrics(raw)
        fc = format_check(raw)
        rows.append(
            {
                "file": p.name,
                "E_total": td["E_total"],
                "rms": td["rms"],
                "clip_frac": td["clip_frac"],
                "max_abs_I": td["max_abs_I"],
                "max_abs_Q": td["max_abs_Q"],
                "format_check_ok": fc["ok"],
            }
        )
    return {"points": rows}


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "summaries").mkdir(exist_ok=True)
    (OUT / "scripts").mkdir(exist_ok=True)
    report = {
        "schema": "esp-iq.phase3a_agc.v1",
        "format": inventory_format_block(),
        "metric_contract": "docs/CAP16-RAW-FORMAT.md",
        "char_d": analyze_char_d(),
        "char_a": analyze_char_a(),
        "phase2k_d": analyze_2kd(),
        "wlan_anchors": analyze_wlan(),
    }
    # Decision helpers
    cd = report["char_d"]
    dip_amps = {r["amp"]: r["E_total"] for r in cd["dip_150_200"]}
    e50 = next(r["E_total"] for r in cd["points"] if r["amp"] == 50)
    e150 = dip_amps.get(150)
    continuous = e150 is not None and e150 < e50  # drop then recover
    kd = report["phase2k_d"]
    report["decisions"] = {
        "amp_response_linear_all": cd["fits"]["E_total_all"],
        "amp_response_linear_ge300": cd["fits"]["E_total_amp_ge_300"],
        "dip_150_200_E_total": dip_amps,
        "dip_looks_continuous_not_single_step": continuous,
        "clipping_onset": {
            "first_amp_clip_gt_1pct": next(
                (r["amp"] for r in cd["points"] if r["clip_frac"] > 0.01), None
            ),
            "amp500_clip_frac": next(r["clip_frac"] for r in cd["points"] if r["amp"] == 500),
            "amp500_max_abs": next(
                (r["max_abs_I"], r["max_abs_Q"]) for r in cd["points"] if r["amp"] == 500
            ),
        },
        "lo2405_vs_2437_tone_visible": {
            "lo2437_tx_E_tone_med": kd["lo2437"]["tx_median_E_tone"],
            "lo2405_tx_E_tone_med": kd["lo2405"]["tx_median_E_tone"],
            "lo2437_SNR_db": kd["lo2437"]["tx_median_SNR_rel_db"],
            "lo2405_SNR_db": kd["lo2405"]["tx_median_SNR_rel_db"],
            "both_tone_bands_elevated_vs_idle": (
                (kd["lo2437"]["tx_median_E_tone"] or 0)
                > 2 * (kd["lo2437"]["idle_median_E_tone"] or 1e-9)
                and (kd["lo2405"]["tx_median_E_tone"] or 0)
                > 2 * (kd["lo2405"]["idle_median_E_tone"] or 1e-9)
            ),
        },
        "high_floor_corr_with_gain_state": {
            "char_d_any_high_floor": any(r["high_floor"] for r in cd["points"]),
            "lo2405_idle_high_floor_frac": kd["lo2405"]["idle_high_floor_frac"],
            "lo2437_idle_high_floor_frac": kd["lo2437"]["idle_high_floor_frac"],
            "note": "High-floor dominated by LO2405 dataset, not Char-D amp steps @2437",
        },
    }
    path = OUT / "summaries" / "phase3a_agc_latest.json"
    path.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps({"wrote": str(path), "decisions": report["decisions"]}, indent=2))


if __name__ == "__main__":
    main()
