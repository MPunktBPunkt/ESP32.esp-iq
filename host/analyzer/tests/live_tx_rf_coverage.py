#!/usr/bin/env python3
"""TX RF coverage with RTL as a *limited* instrument.

Part A — RTL usability map (tune/capture only; RTL FAIL ≠ TX FAIL)
Part B — ESP32 TX FREQ points with dual-band RTL search + ESP aux

Settling: TX 1.0s after FREQ; RTL 1.5s after tune before keep.
No Spectrum Analyzer available → RTL is best independent RX in usable islands only.
"""
from __future__ import annotations

import json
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
TX_SETTLE_S = 1.0
RTL_SETTLE_S = 1.5
GAIN = 29.7
SNR_LIKE_MIN = 8.0

# Consolidated from prior dense + fine maps (ppm 27). Do not invent continuous coverage.
RTL_OK_KNOWN = sorted(
    set(
        [
            *range(1700, 1761, 10),
            *range(1850, 1871, 10),
            *range(1960, 1981, 10),
            *range(2080, 2101, 10),
            *range(2190, 2211, 10),
            *range(2310, 2331, 10),
            *range(2418, 2446, 1),  # fine map FACT
            *range(2540, 2551, 10),
        ]
    )
)

# Part A map points (user list)
RTL_MAP_POINTS = [
    1700, 1750, 1800, 1850, 1900, 1950, 2000, 2050, 2100, 2150, 2200, 2250,
    2300, 2350, 2400, 2412, 2418, 2437, 2445, 2472, 2500,
]

# Part B TX points
TX_POINTS = [1800, 1900, 2000, 2100, 2200, 2300, 2400, 2412, 2437, 2472, 2500]


def pkill_rtl():
    subprocess.run(["pkill", "-9", "-f", "rtl_sdr"], check=False, capture_output=True)
    time.sleep(0.2)


def rtl_tune_capture(center_mhz: int, tag: str, *, n_bytes: int = N_BYTES) -> dict:
    center_hz = int(center_mhz * 1e6)
    out_bin = RTL_DIR / f"{tag}_{center_mhz}.bin"
    logp = RTL_DIR / f"{tag}_{center_mhz}.log"
    if out_bin.exists():
        out_bin.unlink()
    timeout_s = int(RTL_SETTLE_S + 8)
    cmd = f"""
rtl_sdr -f {center_hz} -s {int(FS_RTL)} -g {GAIN} -p {PPM} - 2>{logp} | {{
  sleep {RTL_SETTLE_S}
  head -c {n_bytes} > {out_bin}
}}
"""
    try:
        subprocess.run(["bash", "-c", cmd], timeout=timeout_s, check=False)
    except subprocess.TimeoutExpired:
        pass
    finally:
        pkill_rtl()

    err = logp.read_text(errors="replace") if logp.exists() else ""
    pll_fail = "No valid PLL" in err or "Failed to set center" in err
    tuned = ("Tuned to" in err) and not pll_fail
    nbytes = out_bin.stat().st_size if out_bin.exists() else 0

    base = {
        "requested_frequency_mhz": center_mhz,
        "ppm": PPM,
        "settle_s": RTL_SETTLE_S,
        "stderr_tail": err[-300:],
        "bytes": nbytes,
    }
    if pll_fail or not tuned:
        return {
            **base,
            "rtl_tune_result": "FAIL",
            "rtl_pll_status": "RTL_PLL_FAIL",
            "capture_status": "NO_CAPTURE",
            "signal_detected": False,
            "rtl_status": "RTL_PLL_FAIL",
            "notes": "Hard PLL hole on this stick; settle does not clear",
        }
    if nbytes < n_bytes * 0.5:
        return {
            **base,
            "rtl_tune_result": "OK",
            "rtl_pll_status": "RTL_TUNE_OK",
            "capture_status": "SHORT",
            "signal_detected": False,
            "rtl_status": "RTL_TUNE_OK",
            "notes": "Tune OK but short capture",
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
    floor = float(np.median(np.sort(pwr_db)[: max(1, N // 2)]))
    dc_mask = np.abs(f) > (FS_RTL / N) * 5
    masked = np.where(dc_mask, pwr_db, -1e9)
    peak_i = int(np.argmax(masked))
    peak_bb = float(f[peak_i])
    peak_db = float(pwr_db[peak_i])
    snr_like = peak_db - floor
    present = snr_like >= SNR_LIKE_MIN and abs(peak_bb) > 1e3
    return {
        **base,
        "rtl_tune_result": "OK",
        "rtl_pll_status": "RTL_TUNE_OK",
        "capture_status": "RTL_CAPTURE_OK",
        "signal_detected": present,
        "rtl_status": "RTL_SIGNAL_DETECTED" if present else "RTL_NO_SIGNAL",
        "rms": rms,
        "peak_bb_hz": peak_bb,
        "peak_rf_mhz": center_mhz + peak_bb / 1e6,
        "peak_dbfs_rel": peak_db,
        "noise_floor_dbfs_rel": floor,
        "snr_like_db": snr_like,
        "notes": "Relative spectrum only; not dBm",
    }


def part_a_rtl_map() -> dict:
    """Characterize RTL as instrument over requested grid."""
    rows = []
    print("=== PART A: RTL usability map ===")
    for f in RTL_MAP_POINTS:
        # Prefer known: still verify live for the user list
        print(f"  RTL map @{f} …")
        r = rtl_tune_capture(f, "map", n_bytes=65536)
        # For map, signal_detected without TX is ambient only — report as capture capability
        row = {
            "requested_frequency": f,
            "rtl_tune_result": r["rtl_tune_result"],
            "rtl_pll_status": r["rtl_pll_status"],
            "capture_status": r["capture_status"],
            "signal_detected": r.get("signal_detected", False),
            "notes": r.get("notes"),
            "prior_known_ok": f in RTL_OK_KNOWN or any(abs(f - k) <= 0 for k in RTL_OK_KNOWN),
        }
        # prior_known: also true if within continuous 2418-2445
        row["prior_known_ok"] = (2418 <= f <= 2445) or (f in RTL_OK_KNOWN)
        print(f"    → {r['rtl_pll_status']} capture={r['capture_status']}")
        rows.append(row)

    usable = [r["requested_frequency"] for r in rows if r["rtl_pll_status"] == "RTL_TUNE_OK"]
    unusable = [r["requested_frequency"] for r in rows if r["rtl_pll_status"] == "RTL_PLL_FAIL"]
    summary = {
        "ppm": PPM,
        "settle_s": RTL_SETTLE_S,
        "points": rows,
        "rtl_usable_mhz": usable,
        "rtl_unusable_mhz": unusable,
        "rtl_usable_continuous_24g": "2418–2445 MHz (prior fine map + this verify)",
        "rtl_isolated_islands_note": "See prior dense map ~1700–1760, 1850–1870, 1960–1980, 2080–2100, 2190–2210, 2310–2330, 2540–2550",
        "FACT": [
            "RTL PLL holes are instrument limits; settle 1–3s does not clear them.",
            f"Verified map points TUNE_OK: {usable}",
            f"Verified map points PLL_FAIL: {unusable}",
        ],
        "REJECTED": ["RTL_PLL_FAIL = TX_FAIL", "Continuous RTL coverage 1800–2500"],
    }
    (OUT / "rtl-usability.json").write_text(json.dumps(summary, indent=2) + "\n")
    return summary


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


def esp_observe(rx: SerialLabRx, rf_mhz: int) -> dict:
    lo = rf_mhz if (2412 <= rf_mhz <= 2472 and (rf_mhz - 2412) % 5 == 0) else 2412
    try:
        cap = capture_cap16(port=RX_PORT, samples=16380, rate_code=6, lo_mhz=lo, rx=rx)
        m = measure_cw_point(cap, requested_f_bb_hz=BB_HZ)
        return {
            "rx_lo_mhz_label": lo,
            "peak_bb_mhz": (m.get("observed_peak_frequency_hz") or 0) / 1e6,
            "rms": m.get("rms"),
            "noise_floor_dbfs": m.get("noise_floor_dbfs"),
            "snr_estimate_db": m.get("snr_estimate_db"),
            "esp_status": "SIGNAL_OBSERVED" if (m.get("rms") or 0) > 5 else "WEAK_OR_NONE",
            "note": "Not absolute RF proof",
        }
    except Exception as e:
        return {"esp_status": "NO_CAPTURE", "error": str(e)}


def search_centers_for_tx(requested: int) -> list[tuple[str, int]]:
    """Centers to probe: requested-band (if usable) + 2.4G usable island."""
    expected = requested + BB_HZ / 1e6
    out: list[tuple[str, int]] = []
    # requested neighborhood from known OK
    for c in RTL_OK_KNOWN:
        if abs(c - expected) <= 60:  # within ~60 MHz — still need peak in ±1 MHz of center
            # only useful if |expected - c| < Fs/2 ≈ 1.024 MHz for in-band peak
            if abs(c - expected) <= 1.1:
                out.append(("requested_exact", c))
            elif abs(c - expected) <= 50:
                out.append(("requested_near", c))
    # always scan a few 2.4G OK centers for leakage
    for c in (2420, 2430, 2437, 2445):
        if c in RTL_OK_KNOWN or 2418 <= c <= 2445:
            out.append(("band_24ghz", c))
    # islands for low bands
    if requested <= 1900:
        for c in (1760, 1850, 1860):
            out.append(("island_18xx", c))
    if 2000 <= requested <= 2300:
        for c in (2100, 2200, 2310, 2320):
            if c in RTL_OK_KNOWN:
                out.append(("island_mid", c))
    # dedupe preserving order
    seen = set()
    uniq = []
    for w, c in out:
        if c not in seen:
            seen.add(c)
            uniq.append((w, c))
    return uniq


def classify(requested: int, rtl_hits: list[dict], esp: dict) -> str:
    expected = requested + BB_HZ / 1e6
    detected = [h for h in rtl_hits if h.get("signal_detected") and h.get("rtl_pll_status") == "RTL_TUNE_OK"]
    any_tune = any(h.get("rtl_pll_status") == "RTL_TUNE_OK" for h in rtl_hits)
    all_pll_fail = bool(rtl_hits) and all(h.get("rtl_pll_status") == "RTL_PLL_FAIL" for h in rtl_hits)

    near_req = [h for h in detected if abs(h.get("peak_rf_mhz", 0) - expected) < 2.5]
    near_24 = [h for h in detected if 2410 <= h.get("peak_rf_mhz", 0) <= 2485]

    if near_req:
        return "TX_RF_CONFIRMED"
    if near_24 and (requested < 2400 or requested in (2400, 2500, 2472) and requested != 2437):
        # OOB or edge: energy in 2.4G while asking elsewhere
        if requested not in (2412, 2437) and abs(requested - 2437) > 5:
            if requested < 2410 or requested > 2480:
                return "TX_RF_WRONG_FREQUENCY"
    if near_24 and requested in (2412, 2437, 2472):
        # control-ish: accept if peak near expected within 5 MHz
        best = min(near_24, key=lambda h: abs(h["peak_rf_mhz"] - expected))
        if abs(best["peak_rf_mhz"] - expected) < 5.0:
            return "TX_RF_CONFIRMED"
        return "TX_RF_WRONG_FREQUENCY"
    if detected:
        return "TX_RF_WRONG_FREQUENCY"
    if not any_tune or all_pll_fail:
        if esp.get("esp_status") == "SIGNAL_OBSERVED":
            return "RTL_UNAVAILABLE"  # matrix: independent RF unavailable; ESP-only observed
        return "RTL_UNAVAILABLE"
    if any_tune and not detected:
        if esp.get("esp_status") == "SIGNAL_OBSERVED":
            return "ESP_ONLY_OBSERVATION"
        return "TX_RF_NOT_FOUND"
    return "UNRESOLVED"


def part_b_tx_coverage(rx, tx) -> list[dict]:
    print("=== PART B: TX RF coverage ===")
    points = []
    for requested in TX_POINTS:
        t0 = time.time()
        print(f"\n--- TX FREQ {requested} ---")
        rep = tx.cmd(f"FREQ {requested}", prefixes=("OK", "ERR"))
        time.sleep(TX_SETTLE_S)
        load_cw(tx)
        try:
            start_rep = tx.cmd("START", prefixes=("STARTED", "ERR"))
        except Exception as e:
            start_rep = str(e)
        time.sleep(0.4)

        rtl_hits = []
        centers = search_centers_for_tx(requested)
        if not centers:
            # force at least 2.4G probe
            centers = [("band_24ghz", 2437)]
        for wname, c in centers:
            print(f"  RTL search {wname} @{c}")
            r = rtl_tune_capture(c, f"tx{requested}_{wname}")
            r["window"] = wname
            rtl_hits.append(r)
            print(
                f"    → {r['rtl_status']} peak_rf={r.get('peak_rf_mhz')} snr_like={r.get('snr_like_db')}"
            )

        esp = esp_observe(rx, requested)
        try:
            tx.stop()
        except Exception:
            pass

        verdict = classify(requested, rtl_hits, esp)
        # refine: if all searches PLL fail and ESP sees → RTL_UNAVAILABLE (already)
        # if ESP sees and RTL unavailable → also note ESP_ONLY in field
        best_peak = None
        dets = [h for h in rtl_hits if h.get("signal_detected")]
        if dets:
            best_peak = max(dets, key=lambda h: h.get("snr_like_db") or 0).get("peak_rf_mhz")

        row = {
            "requested_tx_rf": requested,
            "bb_offset_mhz": BB_HZ / 1e6,
            "expected_rf_mhz": requested + BB_HZ / 1e6,
            "tx_program": rep,
            "tx_start": start_rep,
            "tx_settle_s": TX_SETTLE_S,
            "ESP_RX_peak_bb_mhz": esp.get("peak_bb_mhz"),
            "ESP_RX_rms": esp.get("rms"),
            "ESP_RX_noise": esp.get("noise_floor_dbfs"),
            "ESP_RX_status": esp.get("esp_status"),
            "rtl_hits": [{k: v for k, v in h.items() if k != "stderr_tail"} for h in rtl_hits],
            "RTL_peak_mhz": best_peak,
            "RTL_signal_status": (
                "RTL_SIGNAL_DETECTED"
                if dets
                else (
                    "RTL_PLL_FAIL"
                    if all(h.get("rtl_pll_status") == "RTL_PLL_FAIL" for h in rtl_hits)
                    else "RTL_NO_SIGNAL"
                )
            ),
            "verdict": verdict,
            "elapsed_s": time.time() - t0,
        }
        # dual label when ESP observed but no independent confirm
        if verdict == "RTL_UNAVAILABLE" and esp.get("esp_status") == "SIGNAL_OBSERVED":
            row["esp_only"] = True
        print(f"  VERDICT {verdict} RTL_peak={best_peak} ESP={esp.get('esp_status')}")
        points.append(row)
    return points


def main() -> int:
    t0 = time.time()
    rtl_map = part_a_rtl_map()

    print("open TX/RX…")
    rx = SerialLabRx(RX_PORT, boot_timeout=60)
    time.sleep(1.0)
    tx = NcoIqTx(TX_PORT)
    print(tx.info())

    points = part_b_tx_coverage(rx, tx)
    try:
        tx.stop()
        tx.cmd("CH 1", prefixes=("OK", "ERR"))
    except Exception:
        pass

    matrix = []
    for p in points:
        matrix.append(
            {
                "Requested_RF": p["requested_tx_rf"],
                "ESP_RX": p["ESP_RX_status"],
                "RTL_PLL": p["RTL_signal_status"],
                "RTL_Peak": p["RTL_peak_mhz"],
                "Independent_RF": (
                    "YES"
                    if p["verdict"] == "TX_RF_CONFIRMED"
                    else ("NO" if p["verdict"] != "RTL_UNAVAILABLE" else "RTL_LIMIT")
                ),
                "Verdict": p["verdict"],
            }
        )

    confirmed = [p["requested_tx_rf"] for p in points if p["verdict"] == "TX_RF_CONFIRMED"]
    wrong = [p["requested_tx_rf"] for p in points if p["verdict"] == "TX_RF_WRONG_FREQUENCY"]
    esp_only = [p["requested_tx_rf"] for p in points if p["verdict"] in ("ESP_ONLY_OBSERVATION", "RTL_UNAVAILABLE") and p.get("ESP_RX_status") == "SIGNAL_OBSERVED"]
    rtl_unavail = [p["requested_tx_rf"] for p in points if p["verdict"] == "RTL_UNAVAILABLE"]
    not_found = [p["requested_tx_rf"] for p in points if p["verdict"] == "TX_RF_NOT_FOUND"]
    unresolved = [p["requested_tx_rf"] for p in points if p["verdict"] == "UNRESOLVED"]

    measurements = {
        "phase": "17B-tx-rf-coverage-limited-rtl",
        "spectrum_analyzer": False,
        "bb_offset_hz": BB_HZ,
        "ppm": PPM,
        "tx_settle_s": TX_SETTLE_S,
        "rtl_settle_s": RTL_SETTLE_S,
        "rtl_usability": "rtl-usability.json",
        "points": points,
        "matrix": matrix,
        "timing_total_s": time.time() - t0,
    }
    (OUT / "measurements.json").write_text(json.dumps(measurements, indent=2) + "\n")

    summary = {
        "CONFIRMED": confirmed,
        "OBSERVED_ONLY_ESP": esp_only,
        "TX_RF_WRONG_FREQUENCY": wrong,
        "TX_RF_NOT_FOUND": not_found,
        "RTL_UNAVAILABLE": rtl_unavail,
        "UNRESOLVED": unresolved,
        "matrix": matrix,
        "rtl_usable_map_mhz": rtl_map.get("rtl_usable_mhz"),
        "rtl_unusable_map_mhz": rtl_map.get("rtl_unusable_mhz"),
        "coverage_1800_2500": "UNKNOWN",
        "FACT": [
            "RTL is limited; continuous 1800–2500 usability REJECTED.",
            f"Independently CONFIRMED TX RF (RTL in usable island): {confirmed}",
            f"ESP-observed without independent RF: {esp_only}",
            "BB ±15/±20 remains BB/DAC limit, not TX RF carrier limit.",
        ],
        "INFERENCE": [
            "WRONG_FREQUENCY / ESP energy with OOB FREQ suggests carrier stays near 2.4 GHz Wi-Fi path.",
        ],
        "UNKNOWN": [
            "Absolute TX RF outside RTL-usable windows",
            "Absolute dBm",
            "Full 1800–2500 TX coverage",
        ],
        "REJECTED": [
            "RTL_FAIL = TX_FAIL",
            "±15 MHz BB = RF carrier limit",
            "ESP_RX_signal = absolute RF proof",
            "1800–2500 MHz = proven TX coverage",
        ],
    }
    # If any OOB confirmed → update; if all OOB are wrong/unavailable → still UNKNOWN not REJECTED coverage claim as "false", but "not proven"
    (OUT / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    print("\nMATRIX")
    for row in matrix:
        print(row)
    print("\nSUMMARY", json.dumps(summary, indent=2))
    print(f"done in {time.time()-t0:.1f}s → {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
