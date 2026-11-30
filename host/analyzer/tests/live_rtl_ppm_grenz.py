#!/usr/bin/env python3
"""PPM-corrected ESP↔RTL CW compare, then TX BB Grenzfrequenz sweep @ rate0.

RTL R820T on this stick: PLL fails below ~2418 MHz (offset-tune). TX CH6
(2437) so RTL can share the RF window. Absolute RF still UNKNOWN.
"""
from __future__ import annotations

import json
import subprocess
import sys
import threading
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "host/analyzer"), str(ROOT / "host/analyzer/sources")]

from nco_iq_loopback import NcoIqTx, SerialLabRx  # noqa: E402
from cap16_source import capture_cap16  # noqa: E402
from vsa_known import fit_frequency_linearity, measure_cw_point  # noqa: E402
from waveforms.cw import make_cw  # noqa: E402

EV = ROOT / "docs/evidence/phase17b/rtl"
EV.mkdir(parents=True, exist_ok=True)

PPM = 27
RX_PORT, TX_PORT = "/dev/ttyACM0", "/dev/ttyACM2"
TX_CH = 1
RX_LO = 2404  # lab FACT geometry; abs RF UNKNOWN
RATE6, RATE0 = 6, 0
N_RX = 16380
HOLD_MS = 2000
HOLD_DELAY = 0.12
# R820T on this stick: PLL fails below ~2418 MHz → +2 MHz@ch1 not visible to RTL.
# Compare tone at +12 MHz BB so programmed RF≈2424 lands in PLL-safe window.
COMPARE_BB = 12e6
RTL_FC = 2424e6
RTL_N_BYTES = 262144  # 131072 IQ pairs, u8


def hold_cap(tx, rx, port, rate, lo):
    box = {}

    def _h():
        try:
            box["reply"] = tx.hold(HOLD_MS)
        except Exception as e:
            box["err"] = str(e)

    th = threading.Thread(target=_h, daemon=True)
    th.start()
    time.sleep(HOLD_DELAY)
    try:
        cap = capture_cap16(port=port, samples=N_RX, rate_code=rate, lo_mhz=lo, rx=rx)
    except Exception as e:
        box["cap_err"] = str(e)
        cap = None
    th.join(HOLD_MS / 1000 + 5)
    return cap, box


def load_tx(tx, iq10):
    try:
        tx.stop()
    except Exception:
        pass
    time.sleep(0.1)
    tx.load_iq10(iq10)
    time.sleep(0.08)
    tx.nco(True)


def rtl_sdr_capture(center_hz, n_bytes=RTL_N_BYTES, fs=2.048e6, gain=29.7, ppm=PPM, out_bin=None):
    """Capture fixed byte count via pipe — this stick's rtl_sdr -n ignores stop with zerocopy."""
    out_bin = Path(out_bin or EV / "rtl_tmp_u8.bin")
    logp = out_bin.with_suffix(".log")
    if out_bin.exists():
        out_bin.unlink()
    cmd = (
        f"rtl_sdr -f {int(center_hz)} -s {int(fs)} -g {gain} -p {int(ppm)} - "
        f"2>{logp} | head -c {int(n_bytes)} > {out_bin}"
    )
    try:
        subprocess.run(["bash", "-c", cmd], timeout=20, check=False)
    except subprocess.TimeoutExpired:
        logp.write_text((logp.read_text(errors="replace") if logp.exists() else "") + "\nTIMEOUT\n")
    finally:
        subprocess.run(["pkill", "-9", "-f", "rtl_sdr"], check=False, capture_output=True)
        time.sleep(0.15)
    err = logp.read_text(errors="replace") if logp.exists() else ""
    nbytes = out_bin.stat().st_size if out_bin.exists() else 0
    ok = nbytes >= n_bytes * 0.9
    pll_fail = "Failed to set center" in err or "No valid PLL" in err
    n = nbytes // 2
    res = {
        "ok": bool(ok and not pll_fail),
        "pll_fail": pll_fail,
        "center_hz": center_hz,
        "ppm": ppm,
        "fs": fs,
        "n": n,
        "bytes": nbytes,
        "stderr_tail": err[-500:],
        "path": str(out_bin),
        "capture_method": "pipe_head_c",
    }
    if not res["ok"] or n < 1024:
        res["ok"] = False
        return res
    u8 = np.fromfile(out_bin, dtype=np.uint8).astype(np.float64)
    iq = (u8 - 127.5).reshape(-1, 2)
    c = iq[:, 0] + 1j * iq[:, 1]
    rms = float(np.sqrt(np.mean(np.abs(c) ** 2)))
    N = len(c)
    win = np.hanning(N)
    X = np.fft.fftshift(np.fft.fft(c * win))
    f = np.fft.fftshift(np.fft.fftfreq(N, 1 / fs))
    pwr = np.abs(X) ** 2
    pwr /= pwr.max() or 1.0
    dbfs = 10 * np.log10(pwr + 1e-18)
    pk = int(np.argmax(dbfs))
    dc_i = int(np.argmin(np.abs(f)))
    order = np.argsort(dbfs)[::-1]
    peaks = []
    for i in order[:40]:
        ff = float(f[i])
        if abs(ff) < fs / N * 3:
            continue
        if peaks and any(abs(ff - q["freq_bb_hz"]) < 5e3 for q in peaks):
            continue
        peaks.append({"freq_bb_hz": ff, "dbfs_rel": float(dbfs[i])})
        if len(peaks) >= 5:
            break
    res.update(
        {
            "rms": rms,
            "peak_bb_hz": float(f[pk]),
            "peak_dbfs_rel": float(dbfs[pk]),
            "dc_dbfs_rel": float(dbfs[dc_i]),
            "peaks": peaks,
            "antenna": "LIMITED",
            "calibrated_reference": False,
            "absolute_rf_hz": "UNKNOWN",
        }
    )
    return res


def safe_measure(cap, req):
    if not cap or not cap.z or len(cap.z) < 64:
        return None
    try:
        return measure_cw_point(cap, requested_f_bb_hz=req)
    except Exception as e:
        return {"error": str(e), "requested_bb_hz": req}


def main() -> int:
    print("open RX/TX…")
    rx = SerialLabRx(RX_PORT, boot_timeout=60)
    tx = NcoIqTx(TX_PORT)
    print("TX CH", tx.cmd(f"CH {TX_CH}", prefixes=("OK", "ERR", "NCO-IQ-TX")))
    print("TX INFO", tx.info())
    tx.nco(True)

    rtl_chk = rtl_sdr_capture(RTL_FC, n_bytes=65536, out_bin=EV / "rtl_probe_fc.bin")
    print(f"RTL FC={RTL_FC/1e6:.1f} ok={rtl_chk['ok']} pll_fail={rtl_chk['pll_fail']} bytes={rtl_chk.get('bytes')}")
    if not rtl_chk["ok"]:
        (EV / "COMPARE-ESP-RTL-ppm.json").write_text(
            json.dumps({"ok": False, "ppm": PPM, "error": "rtl_probe_fail", "rtl": rtl_chk}, indent=2) + "\n"
        )
        return 2

    try:
        tx.stop()
    except Exception:
        pass
    time.sleep(0.3)
    # rate0: ±40 MHz Nyquist covers COMPARE_BB=+12 MHz
    esp_off = capture_cap16(port=RX_PORT, samples=N_RX, rate_code=RATE0, lo_mhz=RX_LO, rx=rx)
    m_off = safe_measure(esp_off, 0) or {"error": "empty"}
    rtl_off = rtl_sdr_capture(RTL_FC, out_bin=EV / "cw_off_rtl_ppm.bin")

    wf = make_cw(f_bb_hz=COMPARE_BB, n=8192, amp=0.5, amp_scale=200)
    load_tx(tx, wf.iq10)
    best = None
    for attempt in range(1, 8):
        cap, box = hold_cap(tx, rx, RX_PORT, RATE0, RX_LO)
        m = safe_measure(cap, COMPARE_BB)
        box2: dict = {}

        def _h():
            try:
                box2["reply"] = tx.hold(HOLD_MS)
            except Exception as e:
                box2["err"] = str(e)

        th = threading.Thread(target=_h, daemon=True)
        th.start()
        time.sleep(HOLD_DELAY)
        rtl_on = rtl_sdr_capture(RTL_FC, out_bin=EV / "cw_on_rtl_ppm.bin")
        th.join(HOLD_MS / 1000 + 5)
        score = 0.0
        if (
            m
            and m.get("rms", 999) < 170
            and abs(m.get("observed_peak_frequency_hz", 0) - COMPARE_BB) < 2.5e6
        ):
            score = 100 - abs(m["observed_peak_frequency_hz"] - COMPARE_BB) / 1e4
        print(
            f" attempt {attempt}: esp_peak={None if not m else m.get('observed_peak_frequency_hz')} "
            f"rms={None if not m else m.get('rms')} rtl_peak={rtl_on.get('peak_bb_hz')} "
            f"rtl_ok={rtl_on.get('ok')} bytes={rtl_on.get('bytes')} dc_rel={rtl_on.get('dc_dbfs_rel')}"
        )
        if best is None or score > best[0]:
            best = (score, m, box, rtl_on, attempt, box2)
        if score > 50 and rtl_on.get("ok"):
            break
        time.sleep(0.15)

    m_on, box_on, rtl_on, att, box2 = best[1], best[2], best[3], best[4], best[5]
    esp_near = bool(
        m_on
        and abs(m_on.get("observed_peak_frequency_hz", 0) - COMPARE_BB) < 1.5e6
        and m_on.get("rms", 999) < 170
    )
    rtl_presence = bool(
        rtl_on.get("ok")
        and (
            abs(rtl_on.get("peak_bb_hz", 0)) > 5e3
            or (rtl_on.get("rms", 0) > (rtl_off.get("rms", 0) or 0) * 1.1)
        )
    )
    compare = {
        "phase": "17B-rtl-compare-ppm",
        "ppm": {"suggested": PPM, "applied": PPM, "source": "rtl_test -p ~90s cumulative"},
        "geometry": {
            "tx": f".89 NCO CW +{COMPARE_BB/1e6:.0f} MHz BB ch={TX_CH} fs=40e6",
            "esp_rx_lo_mhz_label": RX_LO,
            "esp_rate_code": RATE0,
            "rtl_center_hz_programmed": RTL_FC,
            "rtl_pll_note": (
                "Stick PLL dead below ~2418 MHz; +2 MHz@ch1 not RTL-visible. "
                f"Compare uses +{COMPARE_BB/1e6:.0f} MHz BB + RTL@{RTL_FC/1e6:.0f} MHz."
            ),
            "absolute_rf": "UNKNOWN",
        },
        "limits": {"rtl_calibrated": False, "rtl_antenna": "LIMITED", "abs_dbm": False},
        "tx_off": {"esp": m_off, "rtl": {k: rtl_off[k] for k in rtl_off if k != "stderr_tail"}},
        "tx_on": {
            "attempt": att,
            "hold": box_on,
            "hold_rtl_window": box2,
            "esp": m_on,
            "rtl": {k: rtl_on[k] for k in rtl_on if k != "stderr_tail"},
            "rtl_stderr_tail": rtl_on.get("stderr_tail"),
            "comparison": {
                "same_rf_event_window": True,
                "requested_bb_mhz": COMPARE_BB / 1e6,
                "esp_peak_bb_mhz": (m_on or {}).get("observed_peak_frequency_hz", 0) / 1e6 if m_on else None,
                "rtl_peak_bb_mhz": rtl_on.get("peak_bb_hz", 0) / 1e6 if rtl_on.get("ok") else None,
                "rtl_center_label_mhz": RTL_FC / 1e6,
                "rtl_presence_qualitative": rtl_presence,
                "interpretation": "Qualitative only; PPM applied to RTL. No abs RF/dBm claims.",
            },
        },
        "gates": {
            "rtl_open_ok": True,
            "esp_unsaturated": bool(m_on and m_on.get("rms", 999) < 170),
            "esp_near_requested": esp_near,
            "rtl_capture_ok": bool(rtl_on.get("ok")),
            "rtl_presence_qualitative": rtl_presence,
        },
    }
    compare["ok"] = all(
        [
            compare["gates"]["rtl_open_ok"],
            compare["gates"]["esp_unsaturated"],
            compare["gates"]["esp_near_requested"],
            compare["gates"]["rtl_capture_ok"],
        ]
    )
    (EV / "COMPARE-ESP-RTL-ppm.json").write_text(json.dumps(compare, indent=2) + "\n")
    print("COMPARE ok=", compare["ok"], "gates=", compare["gates"])

    # Always run Grenzfrequenz sweep (user request if compare works — also useful if partial)
    print("\nTX Grenzfrequenz sweep rate0…")
    # TX DAC fs=40e6 → digital Nyquist ±20; rate0 RX ±40 so we can see aliases past ±20
    SWEEP = [
        -35e6,
        -30e6,
        -25e6,
        -20e6,
        -15e6,
        -10e6,
        -7e6,
        -5e6,
        -2e6,
        0.0,
        2e6,
        5e6,
        7e6,
        10e6,
        15e6,
        20e6,
        25e6,
        30e6,
        35e6,
    ]
    points = []
    for f in SWEEP:
        wf = make_cw(f_bb_hz=float(f), n=8192, amp=0.5, amp_scale=200)
        load_tx(tx, wf.iq10)
        best_m = None
        best_box = None
        for _ in range(3):
            cap, box = hold_cap(tx, rx, RX_PORT, RATE0, RX_LO)
            m = safe_measure(cap, float(f))
            if not m or "error" in m:
                continue
            if best_m is None or (
                m["rms"] < 170
                and abs(m.get("frequency_error_hz", 1e9)) < abs(best_m.get("frequency_error_hz", 1e9))
            ):
                best_m, best_box = m, box
            if m["rms"] < 170 and abs(m.get("frequency_error_hz", 1e9)) < 1e6:
                break
            time.sleep(0.1)
        if best_m is None:
            points.append({"requested_bb_hz": f, "ok": False, "error": "no_cap"})
            print(f"  {f/1e6:+.1f} MHz FAIL no_cap")
            continue
        obs = best_m.get("observed_peak_frequency_hz")
        err = best_m.get("frequency_error_hz")
        sat = best_m.get("rms", 0) >= 170
        detectable = (not sat) and obs is not None and (abs(err) < 2.0e6 if abs(f) >= 0.5e6 else True)
        row = {
            "requested_bb_hz": f,
            "observed_peak_bb_hz": obs,
            "frequency_error_hz": err,
            "rms": best_m.get("rms"),
            "snr_estimate_db": best_m.get("snr_estimate_db"),
            "measurement_trust": best_m.get("measurement_trust"),
            "saturated": sat,
            "detectable": detectable,
            "hold": best_box,
        }
        points.append(row)
        print(
            f"  {f/1e6:+6.1f} → obs={(obs/1e6) if obs is not None else float('nan'):+.3f} "
            f"err={(err/1e3) if err is not None else float('nan'):+.0f}k "
            f"rms={best_m.get('rms'):.1f} det={detectable} sat={sat}"
        )

    try:
        tx.stop()
    except Exception:
        pass
    # restore CH1 for lab default
    try:
        tx.cmd("CH 1", prefixes=("OK", "ERR", "NCO-IQ-TX"))
    except Exception:
        pass

    pos = [p for p in points if p.get("requested_bb_hz", 0) > 0 and p.get("detectable")]
    neg = [p for p in points if p.get("requested_bb_hz", 0) < 0 and p.get("detectable")]
    edge_pos = max((p["requested_bb_hz"] for p in pos), default=None)
    edge_neg = min((p["requested_bb_hz"] for p in neg), default=None)

    lin_in = []
    for p in points:
        if not p.get("detectable"):
            continue
        if p.get("observed_peak_bb_hz") is None:
            continue
        if abs(p["requested_bb_hz"]) > 7e6:
            continue
        lin_in.append(
            {
                "requested_frequency_hz": p["requested_bb_hz"],
                "observed_peak_frequency_hz": p["observed_peak_bb_hz"],
                "frequency_error_hz": p["frequency_error_hz"],
                "rms": p["rms"],
            }
        )
    try:
        lin = fit_frequency_linearity(lin_in) if len(lin_in) >= 3 else None
    except Exception as e:
        lin = {"status": "ERROR", "error": str(e), "n": len(lin_in)}

    # First drop: |f| where detectable flips false after having been true
    def first_drop(sign: int):
        ordered = sorted(
            [p for p in points if (p.get("requested_bb_hz") or 0) * sign > 0],
            key=lambda p: abs(p["requested_bb_hz"]),
        )
        saw = False
        for p in ordered:
            if p.get("detectable"):
                saw = True
            elif saw:
                return p["requested_bb_hz"]
        return None

    gren = {
        "phase": "17B-tx-grenzfrequenzen",
        "rx": {"port": RX_PORT, "lo_mhz_label": RX_LO, "rate_code": RATE0, "nyquist_bb_mhz": 40, "n": N_RX},
        "tx": {
            "port": TX_PORT,
            "ch": TX_CH,
            "dac_fs": 40e6,
            "dac_nyquist_bb_mhz": 20,
            "note": "NCO CW amp_scale=200; beyond ±20 MHz expected alias/collapse",
        },
        "ppm_rtl_note": f"Compare used ppm={PPM} @ RTL {RTL_FC/1e6:.0f} MHz; sweep is ESP CAP16 relative BB",
        "absolute_rf": "UNKNOWN",
        "points": points,
        "edges": {
            "outermost_detectable_neg_bb_hz": edge_neg,
            "outermost_detectable_pos_bb_hz": edge_pos,
            "first_drop_neg_bb_hz": first_drop(-1),
            "first_drop_pos_bb_hz": first_drop(1),
            "interpretation": (
                "Detectable = unsaturated CAP16 peak within 2 MHz of requested BB at rate0. "
                "TX DAC Nyquist ±20 MHz @ 40 MS/s. Trusted analysis still ±5 MHz (A-127). "
                "Not absolute RF cutoff."
            ),
        },
        "linearity_interior_pm7mhz": lin,
        "compare_ok": compare["ok"],
    }
    (EV / "TX-GRENZFREQUENZEN.json").write_text(json.dumps(gren, indent=2) + "\n")
    print("\nEDGES:", edge_neg, edge_pos, "drops", first_drop(-1), first_drop(1))
    print("wrote", EV / "COMPARE-ESP-RTL-ppm.json", EV / "TX-GRENZFREQUENZEN.json")
    return 0 if compare["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
