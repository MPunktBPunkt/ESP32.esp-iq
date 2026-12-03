#!/usr/bin/env python3
"""Correlate Phase 2H CAP16 dumps with unicast MAC_TX windows; Off-DC / Zigbee bands."""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(ROOT / "tools"))

from cap16_offdc import (  # noqa: E402
    ARTIFACT_BAND_HZ,
    MIRROR_BAND_HZ,
    OFFDC_BANDS_HZ,
)
from cap16_raw_format import format_check, time_domain_metrics  # noqa: E402
from iqviz import decode_cap16, hann, fft_radix2, next_pow2_le  # noqa: E402

OUT = ROOT / "docs/evidence/phase18-a134-slzb-iq/phase2h-rx-decision"
RAW = OUT / "raw"
FS = 16_000_000
NEAR_S = 0.100

# CH11 RF models at given LO (Hz baseband)
def zigbee_candidate_bands(lo_mhz: int) -> dict:
    # IEEE 802.15.4 ch11 = 2405 MHz (FACT standard); local LO→RF map outside WLAN anchor = INFERENCE
    ieee_rf = 2405.0
    user_rf = 2410.0  # stated in phase prompt; not treated as FACT
    return {
        "ieee_ch11_rf_mhz": ieee_rf,
        "ieee_bb_center_hz": (ieee_rf - lo_mhz) * 1e6,
        "ieee_band_hz": ((ieee_rf - lo_mhz) * 1e6 - 1.0e6, (ieee_rf - lo_mhz) * 1e6 + 1.0e6),
        "prompt_rf_mhz": user_rf,
        "prompt_bb_center_hz": (user_rf - lo_mhz) * 1e6,
        "prompt_band_hz": ((user_rf - lo_mhz) * 1e6 - 1.0e6, (user_rf - lo_mhz) * 1e6 + 1.0e6),
        "note": "IEEE 2405 FACT for ch11 numbering; prompt 2410 listed separately; LO→RF absolute not PROVEN",
    }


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


def spectrum_power(payload: bytes):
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


def band_frac(freqs, power, tot, lo, hi) -> float:
    return sum(p for f, p in zip(freqs, power) if lo <= f <= hi) / tot


def analyze_bin(path: Path, lo: int) -> dict:
    raw = path.read_bytes()
    meta = json.loads(path.with_suffix(".json").read_text())
    td = time_domain_metrics(raw)
    fc = format_check(raw, sample_count=meta.get("sample_count") or meta.get("format", {}).get("sample_count"))
    freqs, power, tot, nfft = spectrum_power(raw)
    zb = zigbee_candidate_bands(lo)
    e_art = band_frac(freqs, power, tot, *ARTIFACT_BAND_HZ)
    e_mir = band_frac(freqs, power, tot, *MIRROR_BAND_HZ)
    e_off = sum(band_frac(freqs, power, tot, a, b) for a, b in OFFDC_BANDS_HZ)
    e_ieee = band_frac(freqs, power, tot, *zb["ieee_band_hz"])
    e_prompt = band_frac(freqs, power, tot, *zb["prompt_band_hz"])
    # peak in ieee band
    ieee_bins = [(f, p) for f, p in zip(freqs, power) if zb["ieee_band_hz"][0] <= f <= zb["ieee_band_hz"][1]]
    if ieee_bins:
        fpk, ppk = max(ieee_bins, key=lambda t: t[1])
    else:
        fpk, ppk = None, 0.0
    # global peak away from artifact+mirror+DC±200k
    cand = [
        (f, p)
        for f, p in zip(freqs, power)
        if abs(f) > 200e3
        and not (ARTIFACT_BAND_HZ[0] <= f <= ARTIFACT_BAND_HZ[1])
        and not (MIRROR_BAND_HZ[0] <= f <= MIRROR_BAND_HZ[1])
    ]
    if cand:
        fg, pg = max(cand, key=lambda t: t[1])
    else:
        fg, pg = None, 0.0
    timing = meta.get("timing") or {}
    return {
        "file": path.name,
        "kind": meta.get("capture_type"),
        "lo": lo,
        "format_ok": fc.get("ok"),
        "rail": fc.get("rail"),
        "E_total": td["E_total"],
        "rms": td["rms"],
        "clip_frac": td["clip_frac"],
        "E_artifact": e_art,
        "E_mirror": e_mir,
        "E_offdc": e_off,
        "E_zigbee_ieee_band": e_ieee,
        "E_zigbee_prompt_band": e_prompt,
        "ieee_peak_hz": fpk,
        "ieee_peak_frac": (ppk / tot) if tot else 0.0,
        "off_artifact_peak_hz": fg,
        "off_artifact_peak_frac": (pg / tot) if tot else 0.0,
        "t_CAP16_est_start": timing.get("t_CAP16_est_start"),
        "t_CAP16_est_end": timing.get("t_CAP16_est_end"),
        "nfft": nfft,
        "sha256": meta.get("raw_sha256"),
    }


def intervals_overlap(a0, a1, b0, b1) -> bool:
    return a0 <= b1 and b0 <= a1


def classify(cap: dict, windows: list[list[float]]) -> str:
    t0 = cap.get("t_CAP16_est_start")
    t1 = cap.get("t_CAP16_est_end")
    if t0 is None or t1 is None:
        return "D"
    if not windows:
        return "C"
    best_gap = None
    for w0, w1 in windows:
        if intervals_overlap(t0, t1, w0, w1):
            return "A"
        # gap to window
        if t1 < w0:
            gap = w0 - t1
        elif t0 > w1:
            gap = t0 - w1
        else:
            gap = 0.0
        best_gap = gap if best_gap is None else min(best_gap, gap)
    if best_gap is not None and best_gap <= NEAR_S:
        return "B"
    return "C"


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


def analyze_live(live_path: Path) -> dict:
    live = json.loads(live_path.read_text())
    lo = int(live["lo"])
    zb = zigbee_candidate_bands(lo)
    windows = []
    mac_events = []
    for r in (live.get("unicast") or {}).get("requests") or []:
        if r.get("MAC_TX_ATTEMPT_WINDOW") == "PROVEN" and r.get("MAC_TX_window"):
            windows.append(list(r["MAC_TX_window"]))
            mac_events.append(r)

    idle_rows = []
    for r in live.get("idle") or []:
        p = RAW / r["file"]
        row = analyze_bin(p, lo)
        row["class"] = "IDLE"
        idle_rows.append(row)

    tx_rows = []
    for r in live.get("tx_caps") or []:
        p = RAW / r["file"]
        row = analyze_bin(p, lo)
        # prefer timing from live row if present
        if r.get("timing"):
            row["t_CAP16_est_start"] = r["timing"].get("t_CAP16_est_start")
            row["t_CAP16_est_end"] = r["timing"].get("t_CAP16_est_end")
        row["class"] = classify(row, windows)
        tx_rows.append(row)

    by = {k: [r for r in tx_rows if r["class"] == k] for k in ("A", "B", "C", "D")}

    def metric_block(rows: list[dict], key: str) -> dict:
        return dist([r[key] for r in rows])

    cmp = {}
    for key in ("E_offdc", "E_zigbee_ieee_band", "E_zigbee_prompt_band", "E_artifact", "E_total", "rms"):
        cmp[key] = {
            "A": metric_block(by["A"], key),
            "B": metric_block(by["B"], key),
            "C": metric_block(by["C"], key),
            "IDLE": metric_block(idle_rows, key),
        }

    # Primary no-stimulus control = IDLE (C is often sparse: ~12 s MAC windows swallow dense CAP16)
    a_ieee = [r["E_zigbee_ieee_band"] for r in by["A"]]
    c_ieee = [r["E_zigbee_ieee_band"] for r in by["C"]]
    idle_ieee = [r["E_zigbee_ieee_band"] for r in idle_rows]
    a_off = [r["E_offdc"] for r in by["A"]]
    c_off = [r["E_offdc"] for r in by["C"]]
    idle_off = [r["E_offdc"] for r in idle_rows]

    def elevated_vs(control_vals, a_vals) -> dict:
        if len(a_vals) < 3 or len(control_vals) < 3:
            return {"ok": False, "reason": "insufficient_n"}
        c_max = max(control_vals)
        c_p95 = percentile(control_vals, 95)
        n_gt_max = sum(1 for v in a_vals if v > c_max)
        n_gt_p99 = sum(1 for v in a_vals if v > percentile(control_vals, 99))
        ok = n_gt_max >= 3 and percentile(a_vals, 50) > c_p95
        return {
            "ok": ok,
            "control_max": c_max,
            "control_p95": c_p95,
            "A_p50": percentile(a_vals, 50),
            "count_A_gt_control_max": n_gt_max,
            "count_A_gt_control_p99": n_gt_p99,
        }

    vs_idle_ieee = elevated_vs(idle_ieee, a_ieee)
    vs_idle_off = elevated_vs(idle_off, a_off)
    vs_c_ieee = elevated_vs(c_ieee, a_ieee) if len(c_ieee) >= 3 else {"ok": False, "reason": "C_sparse"}
    vs_c_off = elevated_vs(c_off, a_off) if len(c_off) >= 3 else {"ok": False, "reason": "C_sparse"}

    zigbee_effect = (
        "OBSERVED"
        if vs_idle_ieee.get("ok") or vs_idle_off.get("ok") or vs_c_ieee.get("ok") or vs_c_off.get("ok")
        else "NOT_OBSERVED"
    )
    if len(by["A"]) < 3:
        corr = "INCONCLUSIVE" if len(by["A"]) == 0 else "PARTIAL"
    else:
        corr = "PROVEN"

    if corr == "INCONCLUSIVE":
        decision = "TIMING_CORRELATION_INCONCLUSIVE"
        rx_hyp = "UNKNOWN"
        slzb = "NOT_PROVEN"
    elif zigbee_effect == "OBSERVED":
        decision = "FALL_A_SIGNAL"
        rx_hyp = "WEAKENED"
        slzb = "PARTIAL"
    else:
        decision = "FALL_B_NO_SIGNAL"
        rx_hyp = "STRONGLY_SUPPORTED"
        slzb = "NOT_PROVEN"

    return {
        "schema": "esp-iq.phase2h_rx_decision.v1",
        "lo": lo,
        "live": str(live_path.relative_to(ROOT)),
        "zigbee_bands": zb,
        "offdc_bands_hz": OFFDC_BANDS_HZ,
        "artifact_band_hz": list(ARTIFACT_BAND_HZ),
        "mirror_band_hz": list(MIRROR_BAND_HZ),
        "mac_events_n": len(mac_events),
        "mac_MAC_NO_ACK_n": sum(1 for e in mac_events if e.get("DataConfirm_status") == 233),
        "n_idle": len(idle_rows),
        "n_tx": len(tx_rows),
        "class_counts": {k: len(by[k]) for k in by},
        "distributions": cmp,
        "A_vs_IDLE": {"E_zigbee_ieee_band": vs_idle_ieee, "E_offdc": vs_idle_off},
        "A_vs_C": {"E_zigbee_ieee_band": vs_c_ieee, "E_offdc": vs_c_off},
        "control_note": "IDLE is primary no-stimulus control; class C often sparse under ~12s MAC_NO_ACK windows",
        "CAP16_OVERLAP": corr,
        "ZIGBEE_BAND_EFFECT": zigbee_effect,
        "decision": decision,
        "RX_SIDE_HYPOTHESIS": rx_hyp,
        "SLZB_CH11_RF": slzb,
        "CONTROL_89": "NOT_RUN",
        "rows_idle": idle_rows,
        "rows_tx": tx_rows,
    }


def main() -> int:
    import argparse

    ap = argparse.ArgumentParser()
    ap.add_argument("live_json")
    args = ap.parse_args()
    live = Path(args.live_json).resolve()
    out = analyze_live(live)
    tag = f"lo{out['lo']}"
    outp = OUT / "summaries" / f"phase2h_analysis_{tag}.json"
    # slim write without huge rows optional — keep rows
    outp.write_text(json.dumps(out, indent=2) + "\n")
    print(json.dumps({k: out[k] for k in out if k not in ("rows_idle", "rows_tx")}, indent=2))
    print("wrote", outp)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
