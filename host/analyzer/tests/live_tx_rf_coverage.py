#!/usr/bin/env python3
"""Independent RTL verification of ESP32-S3 TX RF carrier coverage.

Asks: when FREQ=<mhz> is programmed, where does RF energy actually appear?
ESP .88 is auxiliary only — absolute RF confirmation requires RTL peak.

Settling:
- TX: delay after FREQ before START (PLL/PHY settle)
- RTL: discard settle window after tune before capturing IQ
"""
from __future__ import annotations

import json
import math
import subprocess
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "host/analyzer"), str(ROOT / "host/analyzer/sources")]

from nco_iq_loopback import NcoIqTx, SerialLabRx  # noqa: E402
from cap16_source import capture_cap16  # noqa: E402
from vsa_known import measure_cw_point  # noqa: E402
from waveforms.cw import make_cw  # noqa: E402

OUT = ROOT / "docs/evidence/phase17b/tx-rf-coverage"
RTL_DIR = OUT / "rtl"
OUT.mkdir(parents=True, exist_ok=True)
RTL_DIR.mkdir(parents=True, exist_ok=True)

RX_PORT, TX_PORT = "/dev/ttyACM0", "/dev/ttyACM2"
BB_HZ = 2.0e6
AMP_SCALE = 200.0
PPM = 27
FS_RTL = 2.048e6
N_BYTES = 262144
TX_SETTLE_S = 1.0  # after FREQ / before START
RTL_SETTLE_S = 1.5  # after tune before keep samples
GAIN = 29.7

# Pre-mapped PLL-OK islands on this stick @ ppm 27 (10 MHz dense scan)
RTL_OK = [
    *range(1700, 1761, 10),
    *range(1850, 1871, 10),
    *range(1960, 1981, 10),
    *range(2080, 2101, 10),
    *range(2190, 2211, 10),
    *range(2310, 2331, 10),
    *range(2420, 2441, 10),
    *range(2540, 2551, 10),
]

COARSE = [1800, 1900, 2000, 2100, 2200, 2300, 2400, 2412, 2437, 2472, 2500]
CONTROLS = {2412, 2437, 2472}


def nearest_ok(mhz: float, pool=RTL_OK) -> int | None:
    if not pool:
        return None
    return min(pool, key=lambda x: abs(x - mhz))


def ok_in_window(lo_mhz: float, hi_mhz: float) -> list[int]:
    return [f for f in RTL_OK if lo_mhz <= f <= hi_mhz]


def rtl_capture(center_mhz: int, tag: str) -> dict:
    """Tune RTL with settle; return spectrum peak. PLL fail → RTL_UNAVAILABLE."""
    center_hz = int(center_mhz * 1e6)
    out_bin = RTL_DIR / f"{tag}_{center_mhz}.bin"
    logp = RTL_DIR / f"{tag}_{center_mhz}.log"
    if out_bin.exists():
        out_bin.unlink()
    # Stream with settle: sleep then head -c; rtl keeps running until pipe closes
    # Total wall ≈ settle + capture (~0.13s) + margin
    timeout_s = int(RTL_SETTLE_S + 8)
    cmd = f"""
rtl_sdr -f {center_hz} -s {int(FS_RTL)} -g {GAIN} -p {PPM} - 2>{logp} | {{
  sleep {RTL_SETTLE_S}
  head -c {N_BYTES} > {out_bin}
}}
"""
    try:
        subprocess.run(["bash", "-c", cmd], timeout=timeout_s, check=False)
    except subprocess.TimeoutExpired:
        pass
    finally:
        subprocess.run(["pkill", "-9", "-f", "rtl_sdr"], check=False, capture_output=True)
        time.sleep(0.2)

    err = logp.read_text(errors="replace") if logp.exists() else ""
    pll_fail = "No valid PLL" in err or "Failed to set center" in err
    tuned = "Tuned to" in err and not pll_fail
    nbytes = out_bin.stat().st_size if out_bin.exists() else 0

    if pll_fail or not tuned:
        return {
            "ok": False,
            "status": "RTL_UNAVAILABLE",
            "center_mhz": center_mhz,
            "ppm": PPM,
            "settle_s": RTL_SETTLE_S,
            "pll_fail": pll_fail,
            "stderr_tail": err[-400:],
            "bytes": nbytes,
        }
    if nbytes < N_BYTES * 0.5:
        return {
            "ok": False,
            "status": "RTL_UNAVAILABLE",
            "center_mhz": center_mhz,
            "ppm": PPM,
            "settle_s": RTL_SETTLE_S,
            "reason": "short_capture",
            "bytes": nbytes,
            "stderr_tail": err[-400:],
        }

    u8 = np.fromfile(out_bin, dtype=np.uint8).astype(np.float64)
    iq = (u8 - 127.5).reshape(-1, 2)
    c = iq[:, 0] + 1j * iq[:, 1]
    rms = float(np.sqrt(np.mean(np.abs(c) ** 2)))
    N = len(c)
    win = np.hanning(N)
    X = np.fft.fftshift(np.fft.fft(c * win))
    f = np.fft.fftshift(np.fft.fftfreq(N, 1 / FS_RTL))
    pwr = np.abs(X) ** 2
    pwr_db = 10 * np.log10(pwr / (pwr.max() or 1) + 1e-18)
    # noise floor: median of lower 50% bins
    floor = float(np.median(np.sort(pwr_db)[: max(1, N // 2)]))
    # best non-DC peak
    dc_mask = np.abs(f) > (FS_RTL / N) * 5
    if not np.any(dc_mask):
        peak_i = int(np.argmax(pwr_db))
    else:
        masked = np.where(dc_mask, pwr_db, -1e9)
        peak_i = int(np.argmax(masked))
    peak_bb = float(f[peak_i])
    peak_db = float(pwr_db[peak_i])
    peak_rf_mhz = center_mhz + peak_bb / 1e6
    snr_like = peak_db - floor
    present = snr_like >= 8.0 and abs(peak_bb) > 1e3
    return {
        "ok": True,
        "status": "RTL_OK",
        "center_mhz": center_mhz,
        "ppm": PPM,
        "settle_s": RTL_SETTLE_S,
        "rms": rms,
        "peak_bb_hz": peak_bb,
        "peak_rf_mhz": peak_rf_mhz,
        "peak_dbfs_rel": peak_db,
        "noise_floor_dbfs_rel": floor,
        "snr_like_db": snr_like,
        "peak_present": present,
        "bytes": nbytes,
        "antenna": "LIMITED",
        "calibrated": False,
    }


def load_cw(tx: NcoIqTx):
    wf = make_cw(f_bb_hz=BB_HZ, n=8192, amp=0.5, amp_scale=AMP_SCALE)
    try:
        tx.stop()
    except Exception:
        pass
    time.sleep(0.08)
    tx.load_iq10(wf.iq10)
    time.sleep(0.05)
    tx.nco(True)
    return wf


def esp_aux(rx: SerialLabRx, rf_mhz: int) -> dict:
    """Auxiliary .88 observation — not absolute RF proof."""
    lo = rf_mhz if (2412 <= rf_mhz <= 2472 and (rf_mhz - 2412) % 5 == 0) else 2412
    if rf_mhz == 2484:
        lo = 2484
    try:
        cap = capture_cap16(port=RX_PORT, samples=16380, rate_code=6, lo_mhz=lo, rx=rx)
        m = measure_cw_point(cap, requested_f_bb_hz=BB_HZ)
        return {
            "rx_lo_mhz_label": lo,
            "peak_bb_mhz": (m.get("observed_peak_frequency_hz") or 0) / 1e6,
            "rms": m.get("rms"),
            "snr_estimate_db": m.get("snr_estimate_db"),
            "status": "RX_ONLY_EVIDENCE",
            "note": "Not independent absolute RF proof",
        }
    except Exception as e:
        return {"status": "NO_CAPTURE", "error": str(e), "rx_lo_mhz_label": lo}


def classify_point(requested: int, searches: list[dict], esp: dict) -> dict:
    """Decide TX_RF_* vs RTL_UNAVAILABLE etc."""
    expected = requested + BB_HZ / 1e6
    usable = [s for s in searches if s.get("ok") and s.get("peak_present")]
    rtl_tried = searches
    all_unavail = all(s.get("status") == "RTL_UNAVAILABLE" for s in rtl_tried) and not usable

    # peaks near expected RF (±3 MHz tolerance for label/ppm/BB)
    near_req = [s for s in usable if abs(s["peak_rf_mhz"] - expected) < 3.0]
    # peaks in classic 2.4 Wi-Fi observation band (2410–2480)
    near_24 = [s for s in usable if 2410 <= s["peak_rf_mhz"] <= 2485]

    if near_req:
        best = min(near_req, key=lambda s: abs(s["peak_rf_mhz"] - expected))
        return {
            "interpretation": "TX_RF_CONFIRMED",
            "rtl_peak_mhz": best["peak_rf_mhz"],
            "evidence": "independent_rtl",
            "detail": f"RTL peak {best['peak_rf_mhz']:.3f} near expected {expected:.3f}",
        }
    if near_24 and requested in CONTROLS:
        # control might be confirmed via nearby center (e.g. 2412 via 2420)
        best = min(near_24, key=lambda s: abs(s["peak_rf_mhz"] - expected))
        if abs(best["peak_rf_mhz"] - expected) < 5.0:
            return {
                "interpretation": "TX_RF_CONFIRMED",
                "rtl_peak_mhz": best["peak_rf_mhz"],
                "evidence": "independent_rtl",
                "detail": f"Control: RTL peak {best['peak_rf_mhz']:.3f} (expected {expected:.3f})",
            }
    if near_24 and (
        requested < 2400 or (abs(requested - 2412) > 20 and requested not in CONTROLS)
    ):
        # OOB / off-grid request but energy in 2.4 GHz
        best = max(near_24, key=lambda s: s.get("snr_like_db") or 0)
        return {
            "interpretation": "TX_RF_WRONG_FREQUENCY",
            "rtl_peak_mhz": best["peak_rf_mhz"],
            "evidence": "independent_rtl",
            "detail": f"Requested {requested} but RTL peak in 2.4G at {best['peak_rf_mhz']:.3f}",
        }
    if usable:
        best = max(usable, key=lambda s: s.get("snr_like_db") or 0)
        return {
            "interpretation": "TX_RF_WRONG_FREQUENCY",
            "rtl_peak_mhz": best["peak_rf_mhz"],
            "evidence": "independent_rtl",
            "detail": f"Unexpected peak at {best['peak_rf_mhz']:.3f}",
        }
    if all_unavail:
        # fall back note from ESP
        return {
            "interpretation": "RTL_UNAVAILABLE",
            "rtl_peak_mhz": None,
            "esp_aux": esp,
            "detail": "No RTL-OK tune centers covered search; ESP aux only",
        }
    # RTL could tune but no peak
    if any(s.get("ok") for s in rtl_tried):
        return {
            "interpretation": "TX_RF_NOT_FOUND",
            "rtl_peak_mhz": None,
            "esp_aux": esp,
            "detail": "RTL tuned OK windows; no peak above threshold",
        }
    return {
        "interpretation": "UNRESOLVED",
        "rtl_peak_mhz": None,
        "esp_aux": esp,
        "detail": "Insufficient evidence",
    }


def search_windows_for(requested: int) -> list[tuple[str, list[int]]]:
    """Return named lists of RTL centers to probe."""
    expected = requested + BB_HZ / 1e6
    windows = []
    # Primary: around requested RF
    lo, hi = requested - 100, requested + 100
    primary = ok_in_window(lo, hi)
    if not primary:
        # nearest single OK as proxy search (wide IF)
        n = nearest_ok(expected)
        primary = [n] if n and abs(n - expected) < 80 else []
    windows.append(("requested_band", primary))

    # Secondary: always check 2.4 GHz island
    band24 = ok_in_window(2415, 2445)  # known OK 2420-2440
    windows.append(("band_24ghz", band24))

    # For mid bands also check other islands if primary empty
    if requested <= 2000:
        windows.append(("island_1850", ok_in_window(1845, 1875)))
        windows.append(("island_1700", ok_in_window(1695, 1765)))
    if 2000 < requested < 2400:
        windows.append(("island_2100", ok_in_window(2075, 2215)))
        windows.append(("island_2310", ok_in_window(2305, 2335)))

    return windows


def measure_rf_point(tx, rx, requested: int, *, series: str) -> dict:
    t0 = time.time()
    expected = requested + BB_HZ / 1e6
    # Program TX
    rep = tx.cmd(f"FREQ {requested}", prefixes=("OK", "ERR"))
    tx_ok = rep.startswith("OK")
    time.sleep(TX_SETTLE_S)
    load_cw(tx)
    try:
        start_rep = tx.cmd("START", prefixes=("STARTED", "ERR"))
    except Exception as e:
        start_rep = f"ERR {e}"
    time.sleep(0.3)  # RF on settle

    searches = []
    for wname, centers in search_windows_for(requested):
        for c in centers:
            tag = f"{series}_{requested}_{wname}"
            print(f"  RTL search {wname} @{c} MHz (TX FREQ={requested}, settle TX={TX_SETTLE_S}s RTL={RTL_SETTLE_S}s)")
            r = rtl_capture(c, tag)
            r["window"] = wname
            searches.append(r)
            print(
                f"    → {r.get('status')} present={r.get('peak_present')} "
                f"peak_rf={r.get('peak_rf_mhz')} snr_like={r.get('snr_like_db')}"
            )

    esp = esp_aux(rx, requested)
    try:
        tx.stop()
    except Exception:
        pass

    decision = classify_point(requested, searches, esp)
    return {
        "series": series,
        "requested_rf_mhz": requested,
        "bb_offset_mhz": BB_HZ / 1e6,
        "expected_rf_mhz": expected,
        "tx_program": {"reply": rep, "ok": tx_ok, "start": start_rep},
        "tx_settle_s": TX_SETTLE_S,
        "rtl_settle_s": RTL_SETTLE_S,
        "rtl_searches": [
            {k: v for k, v in s.items() if k != "stderr_tail"} | {"stderr_tail": s.get("stderr_tail", "")[-200:]}
            for s in searches
        ],
        "esp_aux": esp,
        "interpretation": decision["interpretation"],
        "rtl_peak_mhz": decision.get("rtl_peak_mhz"),
        "decision_detail": decision.get("detail"),
        "elapsed_s": time.time() - t0,
        "role": "CONTROL" if requested in CONTROLS else "PROBE",
    }


def fine_edge(tx, rx, center: int, span: int = 12, step: int = 2) -> list[dict]:
    """Fine sweep around transition."""
    pts = []
    for f in range(center - span, center + span + 1, step):
        if f < 1700 or f > 2550:
            continue
        print(f"\n=== FINE {f} ===")
        pts.append(measure_rf_point(tx, rx, f, series="fine_edge"))
    return pts


def main() -> int:
    t_all = time.time()
    print("open devices…")
    rx = SerialLabRx(RX_PORT, boot_timeout=60)
    time.sleep(1.0)
    tx = NcoIqTx(TX_PORT)
    print("TX", tx.info())
    print(f"Settling: TX={TX_SETTLE_S}s after FREQ, RTL={RTL_SETTLE_S}s after tune")
    print(f"RTL_OK centers ({len(RTL_OK)}): {RTL_OK}")

    points = []

    # 1) Controls first
    for f in (2412, 2437, 2472):
        print(f"\n=== CONTROL {f} ===")
        points.append(measure_rf_point(tx, rx, f, series="control"))

    # 2) Coarse coverage
    for f in COARSE:
        if f in CONTROLS:
            continue  # already done
        print(f"\n=== COARSE {f} ===")
        points.append(measure_rf_point(tx, rx, f, series="coarse"))

    # 3) Fine edge: around lower Wi-Fi edge 2412 and upper 2472 if useful
    # Infer transition from coarse results
    confirmed = [p["requested_rf_mhz"] for p in points if p["interpretation"] == "TX_RF_CONFIRMED"]
    wrong = [p["requested_rf_mhz"] for p in points if p["interpretation"] == "TX_RF_WRONG_FREQUENCY"]
    print("\nConfirmed so far:", confirmed)
    print("Wrong-freq so far:", wrong)

    # Fine edge only near Wi-Fi lower boundary (2400→2412) and upper (2472)
    # Keep span modest — each point is multi-center RTL with settle.
    points.extend(fine_edge(tx, rx, 2406, span=8, step=2))
    points.extend(fine_edge(tx, rx, 2472, span=8, step=4))

    try:
        tx.stop()
        tx.cmd("CH 1", prefixes=("OK", "ERR"))
    except Exception:
        pass

    # Matrix summary
    matrix = []
    by_req = {}
    for p in points:
        # keep first series priority: control/coarse over fine duplicates? keep all but matrix unique prefers control/coarse
        r = p["requested_rf_mhz"]
        if r not in by_req or p["series"] in ("control", "coarse"):
            if r not in by_req or by_req[r]["series"] == "fine_edge":
                by_req[r] = p

    for f in sorted(by_req):
        p = by_req[f]
        matrix.append(
            {
                "requested_rf": f,
                "rtl_peak": p.get("rtl_peak_mhz"),
                "peak_present": p.get("rtl_peak_mhz") is not None,
                "esp_rx_peak_bb": (p.get("esp_aux") or {}).get("peak_bb_mhz"),
                "interpretation": p["interpretation"],
                "series": p["series"],
            }
        )

    confirmed_all = sorted({p["requested_rf_mhz"] for p in points if p["interpretation"] == "TX_RF_CONFIRMED"})
    not_found = sorted({p["requested_rf_mhz"] for p in points if p["interpretation"] == "TX_RF_NOT_FOUND"})
    wrong_all = sorted({p["requested_rf_mhz"] for p in points if p["interpretation"] == "TX_RF_WRONG_FREQUENCY"})
    rtl_unavail = sorted({p["requested_rf_mhz"] for p in points if p["interpretation"] == "RTL_UNAVAILABLE"})

    first_c = min(confirmed_all) if confirmed_all else None
    last_c = max(confirmed_all) if confirmed_all else None

    measurements = {
        "phase": "17B-tx-rf-coverage",
        "bb_offset_hz": BB_HZ,
        "ppm": PPM,
        "tx_settle_s": TX_SETTLE_S,
        "rtl_settle_s": RTL_SETTLE_S,
        "rtl_ok_centers_mhz": RTL_OK,
        "points": points,
        "matrix": matrix,
        "timing_total_s": time.time() - t_all,
    }
    (OUT / "measurements.json").write_text(json.dumps(measurements, indent=2) + "\n")

    coverage_1800_2500 = "UNKNOWN"
    if any(f <= 2000 and f in confirmed_all for f in confirmed_all):
        coverage_1800_2500 = "PARTIALLY_CONFIRMED"
    if all(f in confirmed_all for f in (1800, 1900, 2000, 2100, 2200, 2300, 2400, 2500)):
        coverage_1800_2500 = "CONFIRMED"
    # If OOB all wrong-frequency → REJECTED as coverage claim
    oob = [1800, 1900, 2000, 2100, 2200, 2300, 2400, 2500]
    oob_pts = [by_req[f] for f in oob if f in by_req]
    if oob_pts and all(p["interpretation"] == "TX_RF_WRONG_FREQUENCY" for p in oob_pts):
        coverage_1800_2500 = "REJECTED_AS_REAL_COVERAGE"
    elif oob_pts and all(p["interpretation"] in ("TX_RF_NOT_FOUND", "RTL_UNAVAILABLE", "TX_RF_WRONG_FREQUENCY", "UNRESOLVED") for p in oob_pts) and not any(
        p["interpretation"] == "TX_RF_CONFIRMED" for p in oob_pts
    ):
        coverage_1800_2500 = "UNKNOWN"

    summary = {
        "tested_rf_mhz": sorted(by_req.keys()),
        "confirmed_tx_rf_mhz": confirmed_all,
        "not_found_mhz": not_found,
        "wrong_frequency_mhz": wrong_all,
        "rtl_unavailable_mhz": rtl_unavail,
        "first_confirmed_mhz": first_c,
        "last_confirmed_mhz": last_c,
        "coverage_1800_2500": coverage_1800_2500,
        "matrix": matrix,
        "FACT": [
            f"TX settle {TX_SETTLE_S}s, RTL settle {RTL_SETTLE_S}s used before peak detection.",
            f"RTL ppm={PPM}; PLL-OK islands documented in rtl_ok_centers_mhz.",
            f"Independently confirmed TX RF (RTL): {confirmed_all}",
            f"Wrong-frequency (energy elsewhere, typically 2.4G): {wrong_all}",
            "ESP .88 peaks are RX_ONLY_EVIDENCE, not absolute RF proof.",
            "set_chanfreq(tune_mhz) is called with FREQ override; esp_phy_wifi_tx_tone still uses Wi-Fi channel index.",
        ],
        "INFERENCE": [
            "If OOB FREQ yields 2.4 GHz RTL peaks, carrier programming likely does not leave Wi-Fi RF band as labeled.",
        ],
        "UNKNOWN": [
            "Full TX RF coverage outside RTL-observable/PLL-OK windows",
            "Absolute dBm",
            "Whether ROM set_chanfreq accepts but ignores out-of-band MHz",
        ],
        "REJECTED": [
            "±15 MHz BB = complete TX RF range",
            "FREQ=1800 ⇒ TX radiates at 1800 without independent proof",
            "ESP .88 detection alone = absolute RF confirmation",
            "RTL PLL fail = TX fail",
        ],
        "HYPOTHESIS": [
            "esp_phy_wifi_tx_tone(channel) may dominate carrier vs set_chanfreq override for OOB FREQ.",
        ],
    }
    (OUT / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    print("\nSUMMARY", json.dumps(summary, indent=2))
    print(f"wrote {OUT} total={time.time()-t_all:.1f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
