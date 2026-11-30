#!/usr/bin/env python3
"""CW amplitude vs absolute TX RF carrier (Phase 17B follow-on).

Constant BB CW offset + constant amp_scale. Relative amplitude vs f_ref.
Does NOT re-normalize each point to 0 dB.

FACT constraints:
- Stock NCO-IQ-TX uses Wi-Fi ch 1..13 (2412..2472). FREQ <mhz> is experimental
  set_chanfreq override (may produce NO SIGNAL outside the Wi-Fi band).
- RX LO is Wi-Fi grid only (EspSdrCaptureAdapter).
- ±15 MHz BB edge is NOT the RF carrier limit.
"""
from __future__ import annotations

import json
import math
import subprocess
import sys
import threading
import time
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "host/analyzer"), str(ROOT / "host/analyzer/sources")]

from nco_iq_loopback import NcoIqTx, SerialLabRx  # noqa: E402
from cap16_source import capture_cap16  # noqa: E402
from vsa_known import measure_cw_point  # noqa: E402
from waveforms.cw import make_cw  # noqa: E402

OUT = ROOT / "docs/evidence/phase17b/cw-rf-response"
OUT.mkdir(parents=True, exist_ok=True)

RX_PORT, TX_PORT = "/dev/ttyACM0", "/dev/ttyACM2"
BB_HZ = 2.0e6
AMP_SCALE = 200.0
RATE = 6  # 16 MS/s; +2 MHz inside Nyquist ±8 and trust ±5
N_RX = 16380
HOLD_MS = 1800
HOLD_DELAY = 0.12
TRIES = 4
PPM = 27
F_REF_MHZ = 2412  # lab default CH1; relative 0 dB after scan if usable
SNR_MIN_DB = 8.0
PEAK_ERR_MAX_HZ = 1.0e6

# User request: 250 MHz steps absolute min..max of investigation window
COARSE_250 = [1800, 2050, 2300, 2500]
# Achievable Wi-Fi TX grid (FACT programmable carriers)
WIFI_GRID = list(range(2412, 2473, 5))  # ch1..13


def wifi_channel(mhz: int) -> int | None:
    if mhz == 2484:
        return 14
    if 2412 <= mhz <= 2472 and (mhz - 2412) % 5 == 0:
        return 1 + (mhz - 2412) // 5
    return None


def hold_cap(tx, rx, lo_mhz: int):
    box = {}

    def _h():
        try:
            box["reply"] = tx.hold(HOLD_MS)
        except Exception as e:
            box["err"] = str(e)

    th = threading.Thread(target=_h, daemon=True)
    th.start()
    time.sleep(HOLD_DELAY)
    t0 = time.time()
    try:
        cap = capture_cap16(port=RX_PORT, samples=N_RX, rate_code=RATE, lo_mhz=lo_mhz, rx=rx)
    except Exception as e:
        box["cap_err"] = str(e)
        cap = None
    box["capture_s"] = time.time() - t0
    th.join(HOLD_MS / 1000 + 5)
    return cap, box


def load_cw(tx):
    wf = make_cw(f_bb_hz=BB_HZ, n=8192, amp=0.5, amp_scale=AMP_SCALE)
    try:
        tx.stop()
    except Exception:
        pass
    time.sleep(0.08)
    tx.load_iq10(wf.iq10)
    time.sleep(0.06)
    tx.nco(True)
    return wf


def classify(m, peak_err) -> str:
    if m is None:
        return "NO_CAPTURE"
    if m.get("rms", 0) >= 170:
        return "RX_SATURATION"
    if abs(peak_err) > PEAK_ERR_MAX_HZ:
        return "FREQUENCY_ERROR"
    snr = m.get("snr_estimate_db")
    if snr is None or snr < SNR_MIN_DB:
        return "LOW_SNR"
    if not m.get("measurement_trust", True) and abs(BB_HZ) > 5e6:
        return "OUTSIDE_ANALYZER_TRUST"
    return "OK"


def measure_point(tx, rx, rf_mhz: int, *, series: str) -> dict:
    t_point0 = time.time()
    ch = wifi_channel(rf_mhz)
    # RX LO: same Wi-Fi channel if possible, else 2412 (adapter clamp)
    if ch and ch <= 13:
        lo_mhz = rf_mhz
    elif rf_mhz == 2484:
        lo_mhz = 2484
    else:
        lo_mhz = 2412

    tx_prog = {"method": None, "reply": None, "ok": False}
    try:
        tx.stop()
    except Exception:
        pass
    time.sleep(0.05)
    if ch and 1 <= ch <= 13 and (rf_mhz - 2412) % 5 == 0 and 2412 <= rf_mhz <= 2472:
        # Prefer FREQ so set_chanfreq gets exact MHz + channel coherent
        rep = tx.cmd(f"FREQ {rf_mhz}", prefixes=("OK", "ERR"))
        tx_prog = {"method": "FREQ", "reply": rep, "ok": rep.startswith("OK"), "channel": ch}
    else:
        rep = tx.cmd(f"FREQ {rf_mhz}", prefixes=("OK", "ERR"))
        tx_prog = {
            "method": "FREQ_EXPERIMENTAL",
            "reply": rep,
            "ok": rep.startswith("OK"),
            "channel": ch,
            "note": "Outside Wi-Fi grid or nonstandard; RX LO may not match TX RF",
        }

    if not tx_prog["ok"]:
        return {
            "series": series,
            "tx_rf_mhz": rf_mhz,
            "bb_offset_mhz": BB_HZ / 1e6,
            "expected_peak_mhz": BB_HZ / 1e6,
            "status": "TX_FAILURE",
            "tx_program": tx_prog,
            "rx_lo_mhz_label": lo_mhz,
            "elapsed_s": time.time() - t_point0,
        }

    load_cw(tx)
    best = None
    attempts = []
    for i in range(TRIES):
        cap, box = hold_cap(tx, rx, lo_mhz)
        if not cap or not cap.z:
            attempts.append({"attempt": i + 1, "status": "NO_CAPTURE", "hold": box})
            continue
        try:
            m = measure_cw_point(cap, requested_f_bb_hz=BB_HZ)
        except Exception as e:
            attempts.append({"attempt": i + 1, "status": "NO_PEAK", "error": str(e), "hold": box})
            continue
        obs = m.get("observed_peak_frequency_hz")
        err = (obs - BB_HZ) if obs is not None else None
        st = classify(m, err if err is not None else 1e9)
        row = {
            "attempt": i + 1,
            "status": st,
            "measured_peak_mhz": (obs / 1e6) if obs is not None else None,
            "frequency_error_khz": (err / 1e3) if err is not None else None,
            "peak_level_dbfs": m.get("peak_level_dbfs"),
            "rms": m.get("rms"),
            "noise_floor_dbfs": m.get("noise_floor_dbfs"),
            "snr_estimate_db": m.get("snr_estimate_db"),
            "measurement_trust": m.get("measurement_trust"),
            "capture_id": cap.capture_id,
            "hold": box,
        }
        attempts.append(row)
        score = -1e9
        if st == "OK":
            score = float(m.get("snr_estimate_db") or 0)
        elif st == "FREQUENCY_ERROR" and m.get("rms", 0) < 170:
            score = float(m.get("snr_estimate_db") or 0) - 50
        if best is None or score > best[0]:
            best = (score, row, m, cap)
        if st == "OK":
            break
        time.sleep(0.12)

    if best is None:
        return {
            "series": series,
            "tx_rf_mhz": rf_mhz,
            "bb_offset_mhz": BB_HZ / 1e6,
            "expected_peak_mhz": BB_HZ / 1e6,
            "status": "NO_CAPTURE",
            "tx_program": tx_prog,
            "rx_lo_mhz_label": lo_mhz,
            "attempts": attempts,
            "elapsed_s": time.time() - t_point0,
        }

    _, row, m, cap = best
    # Amplitude metric: peak_level_dbfs is relative within capture (0 at peak).
    # Use RMS in dBfs-ish: 20*log10(rms/ref_fs). CAP16 int16 peak ~2047; use
    # spectrum SNR and a stable proxy: 20*log10(rms) as relative power proxy
    # (same scale across points; NOT dBm).
    rms = float(m.get("rms") or 0)
    amp_db = 20.0 * math.log10(max(rms, 1e-12))
    # Also keep peak SNR as quality
    out = {
        "series": series,
        "tx_rf_mhz": rf_mhz,
        "bb_offset_mhz": BB_HZ / 1e6,
        "expected_peak_mhz": BB_HZ / 1e6,
        "measured_peak_mhz": row.get("measured_peak_mhz"),
        "frequency_error_khz": row.get("frequency_error_khz"),
        "peak_level_dbfs": row.get("peak_level_dbfs"),
        "amplitude_db_proxy": amp_db,
        "rms": rms,
        "noise_floor_dbfs": row.get("noise_floor_dbfs"),
        "snr_estimate_db": row.get("snr_estimate_db"),
        "trust": row.get("measurement_trust"),
        "status": row.get("status"),
        "capture_id": row.get("capture_id"),
        "tx_program": tx_prog,
        "rx_lo_mhz_label": lo_mhz,
        "attempts": attempts,
        "elapsed_s": time.time() - t_point0,
        "note": "amplitude_db_proxy = 20*log10(rms); relative only; NOT dBm",
    }
    return out


def rtl_spot(tx, rf_mhz: int) -> dict:
    """Optional qualitative RTL check; PLL floor ~2418; ppm 27."""
    if rf_mhz < 2420:
        return {"ok": False, "skipped": True, "reason": "RTL_PLL_FLOOR", "rf_mhz": rf_mhz}
    center = int(rf_mhz + BB_HZ / 1e6) * 1_000_000  # expect tone near RF+BB if abs maps
    # Safer: center on programmed RF label
    center = rf_mhz * 1_000_000
    out_bin = OUT / f"rtl_{rf_mhz}.bin"
    logp = OUT / f"rtl_{rf_mhz}.log"
    n_bytes = 262144
    if out_bin.exists():
        out_bin.unlink()
    # Continuous START during capture
    try:
        tx.cmd("START", prefixes=("STARTED", "ERR"))
    except Exception as e:
        return {"ok": False, "error": f"tx_start:{e}", "rf_mhz": rf_mhz}
    time.sleep(0.15)
    cmd = (
        f"rtl_sdr -f {center} -s 2048000 -g 29.7 -p {PPM} - "
        f"2>{logp} | head -c {n_bytes} > {out_bin}"
    )
    try:
        subprocess.run(["bash", "-c", cmd], timeout=20, check=False)
    except subprocess.TimeoutExpired:
        pass
    finally:
        subprocess.run(["pkill", "-9", "-f", "rtl_sdr"], check=False, capture_output=True)
        try:
            tx.stop()
        except Exception:
            pass
    err = logp.read_text(errors="replace") if logp.exists() else ""
    pll_fail = "No valid PLL" in err or "Failed to set center" in err
    nbytes = out_bin.stat().st_size if out_bin.exists() else 0
    if pll_fail or nbytes < n_bytes * 0.5:
        return {"ok": False, "pll_fail": pll_fail, "bytes": nbytes, "stderr_tail": err[-300:], "rf_mhz": rf_mhz, "center_hz": center, "ppm": PPM}
    u8 = np.fromfile(out_bin, dtype=np.uint8).astype(np.float64)
    iq = (u8 - 127.5).reshape(-1, 2)
    c = iq[:, 0] + 1j * iq[:, 1]
    rms = float(np.sqrt(np.mean(np.abs(c) ** 2)))
    return {
        "ok": True,
        "rf_mhz": rf_mhz,
        "center_hz": center,
        "ppm": PPM,
        "rms": rms,
        "bytes": nbytes,
        "antenna": "LIMITED",
        "calibrated": False,
        "note": "Qualitative only; not dBm",
    }


def plot_results(points: list[dict], f_ref: int, ref_amp: float | None):
    ok = [p for p in points if p.get("status") == "OK" and p.get("amplitude_db_proxy") is not None]
    xs = [p["tx_rf_mhz"] for p in ok]
    if ref_amp is None:
        rel = [0.0 for _ in ok]
    else:
        rel = [p["amplitude_db_proxy"] - ref_amp for p in ok]

    fig, ax = plt.subplots(figsize=(8, 4.2))
    ax.plot(xs, rel, "o-", color="#1a5f7a", lw=1.5, ms=5)
    ax.axhline(0, color="#888", lw=0.8)
    ax.set_xlabel("TX RF carrier label [MHz]")
    ax.set_ylabel(f"Relative CW amplitude [dB] vs {f_ref} MHz")
    ax.set_title("CW amplitude response (ESP32 TX→RF→ESP32 RX) — NOT dBm")
    ax.grid(True, alpha=0.3)
    fig.tight_layout()
    fig.savefig(OUT / "plot-amplitude.png", dpi=120)
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(8, 4.2))
    ferr = [p.get("frequency_error_khz") for p in ok]
    ax.plot(xs, ferr, "s-", color="#c44900", lw=1.5, ms=5)
    ax.axhline(0, color="#888", lw=0.8)
    ax.set_xlabel("TX RF carrier label [MHz]")
    ax.set_ylabel("BB peak error [kHz]")
    ax.set_title("Frequency error (measured − expected +2 MHz BB)")
    ax.grid(True, alpha=0.3)
    fig.tight_layout()
    fig.savefig(OUT / "plot-frequency-error.png", dpi=120)
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(8, 4.2))
    snr = [p.get("snr_estimate_db") for p in ok]
    rms = [p.get("rms") for p in ok]
    ax.plot(xs, snr, "o-", label="SNR est. [dB]", color="#2d6a4f")
    ax2 = ax.twinx()
    ax2.plot(xs, rms, "^-", label="RMS", color="#7b2cbf", alpha=0.7)
    ax.set_xlabel("TX RF carrier label [MHz]")
    ax.set_ylabel("SNR estimate [dB]")
    ax2.set_ylabel("RMS (counts)")
    ax.set_title("Measurement quality")
    ax.grid(True, alpha=0.3)
    h1, l1 = ax.get_legend_handles_labels()
    h2, l2 = ax2.get_legend_handles_labels()
    ax.legend(h1 + h2, l1 + l2, loc="best", fontsize=8)
    fig.tight_layout()
    fig.savefig(OUT / "plot-quality.png", dpi=120)
    plt.close(fig)


def main() -> int:
    t0 = time.time()
    print("boot RX/TX…")
    rx = SerialLabRx(RX_PORT, boot_timeout=60)
    time.sleep(1.5)  # TX after flash
    tx = NcoIqTx(TX_PORT)
    print("TX", tx.info())

    points: list[dict] = []
    # 1) Coarse 250 MHz investigation window
    for f in COARSE_250:
        print(f"\n=== COARSE {f} MHz ===")
        p = measure_point(tx, rx, f, series="coarse_250mhz")
        print(
            f"  status={p.get('status')} peak={p.get('measured_peak_mhz')} "
            f"amp={p.get('amplitude_db_proxy')} snr={p.get('snr_estimate_db')} "
            f"t={p.get('elapsed_s'):.1f}s"
        )
        points.append(p)

    # 2) Full Wi-Fi grid (real programmable carriers)
    for f in WIFI_GRID:
        print(f"\n=== WIFI {f} MHz ===")
        p = measure_point(tx, rx, f, series="wifi_grid_5mhz")
        print(
            f"  status={p.get('status')} peak={p.get('measured_peak_mhz')} "
            f"amp={p.get('amplitude_db_proxy')} snr={p.get('snr_estimate_db')} "
            f"t={p.get('elapsed_s'):.1f}s"
        )
        points.append(p)

    # Reference amplitude from f_ref if OK, else best SNR OK wifi point
    ref = next((p for p in points if p.get("tx_rf_mhz") == F_REF_MHZ and p.get("status") == "OK"), None)
    if ref is None:
        oks = [p for p in points if p.get("status") == "OK"]
        ref = max(oks, key=lambda p: p.get("snr_estimate_db") or -1e9) if oks else None
    f_ref = int(ref["tx_rf_mhz"]) if ref else F_REF_MHZ
    ref_amp = float(ref["amplitude_db_proxy"]) if ref else None

    for p in points:
        if p.get("amplitude_db_proxy") is not None and ref_amp is not None and p.get("status") == "OK":
            p["relative_amplitude_db"] = p["amplitude_db_proxy"] - ref_amp
        else:
            p["relative_amplitude_db"] = None  # never force 0 on failure

    # Optional RTL on selected in-band points
    rtl_points = []
    for f in (2422, 2437, 2452, 2472):
        print(f"\n=== RTL spot {f} ===")
        # retune TX
        tx.cmd(f"FREQ {f}", prefixes=("OK", "ERR"))
        load_cw(tx)
        r = rtl_spot(tx, f)
        print(" ", r)
        rtl_points.append(r)

    try:
        tx.stop()
        tx.cmd("CH 1", prefixes=("OK", "ERR"))
    except Exception:
        pass

    plot_results(points, f_ref, ref_amp)

    elapsed = time.time() - t0
    ok_pts = [p for p in points if p.get("status") == "OK"]
    mean_pt = float(np.mean([p["elapsed_s"] for p in points if p.get("elapsed_s")])) if points else None

    measurements = {
        "phase": "17B-cw-rf-amplitude-response",
        "bb_offset_hz": BB_HZ,
        "amp_scale": AMP_SCALE,
        "rate_code": RATE,
        "hold_ms": HOLD_MS,
        "f_ref_mhz": f_ref,
        "amplitude_metric": "20*log10(rms) relative to f_ref; NOT dBm",
        "coarse_250_mhz": COARSE_250,
        "wifi_grid_mhz": WIFI_GRID,
        "points": points,
        "rtl_optional": rtl_points,
        "timing": {
            "total_elapsed_s": elapsed,
            "mean_point_elapsed_s": mean_pt,
            "n_points": len(points),
        },
    }
    (OUT / "measurements.json").write_text(json.dumps(measurements, indent=2) + "\n")

    # Summary interpretation
    wifi_ok = [p for p in ok_pts if p.get("series") == "wifi_grid_5mhz"]
    coarse_ok = [p for p in ok_pts if p.get("series") == "coarse_250mhz"]
    rel_curve = [
        {"tx_rf_mhz": p["tx_rf_mhz"], "relative_amplitude_db": p.get("relative_amplitude_db"), "status": p["status"]}
        for p in points
        if p.get("series") == "wifi_grid_5mhz"
    ]
    summary = {
        "ok": len(wifi_ok) >= 3,
        "f_ref_mhz": f_ref,
        "wifi_ok_count": len(wifi_ok),
        "wifi_ok_mhz": [p["tx_rf_mhz"] for p in wifi_ok],
        "coarse_250_ok_mhz": [p["tx_rf_mhz"] for p in coarse_ok],
        "relative_curve_wifi": rel_curve,
        "mean_point_s": mean_pt,
        "total_s": elapsed,
        "FACT": [
            "TX UART FREQ/CH now retunes set_chanfreq on next HOLD (firmware fix).",
            "Programmable Wi-Fi carriers measured: 2412..2472 step 5 MHz.",
            "BB CW offset fixed at +2 MHz; amp_scale fixed; relative amp = 20*log10(rms)-ref.",
            f"Reference f_ref={f_ref} MHz.",
            "Coarse 1800/2050/2300/2500 attempted via experimental FREQ.",
        ],
        "INFERENCE": [
            "In-band relative amplitude curve reflects TX→RF→RX path response on Wi-Fi grid labels.",
            "Out-of-band FREQ points without OK status indicate no usable energy in RX observation band.",
        ],
        "UNKNOWN": [
            "Absolute RF Hz of set_chanfreq vs label",
            "Absolute dBm / calibrated frequency response",
            "Whether ROM set_chanfreq can generate true 1800/2050/2300 MHz radiation",
        ],
        "REJECTED": [
            "Interpreting ±15 MHz BB edge as absolute RF carrier limit",
            "Calling relative_amplitude_db a dBm frequency response",
            "Claiming 1800–2500 MHz calibrated RX range",
        ],
        "HYPOTHESIS": [
            "Failures outside 2412–2472 are expected: RX LO clamped to Wi-Fi grid; PHY tone prep is Wi-Fi-channel-based.",
        ],
    }
    (OUT / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    print("\nSUMMARY", json.dumps(summary, indent=2))
    print(f"wrote {OUT} total={elapsed:.1f}s mean_point={mean_pt:.1f}s")
    return 0 if summary["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
