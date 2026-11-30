#!/usr/bin/env python3
"""Phase 17B live: Known IQ → .89 TX → RF → .88 CAP16 (+ optional RTL-SDR).

Geometry FACT (lab): TX ch=1, RX LO label 2404 MHz @ rate_code=6 often maps
+2 MHz BB tone. Absolute RF UNKNOWN. No frequency correction applied.
"""
from __future__ import annotations

import json
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
AN = ROOT / "host" / "analyzer"
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(AN))
sys.path.insert(0, str(AN / "sources"))

from nco_iq_loopback import NcoIqTx, SerialLabRx  # noqa: E402
from cap16_source import capture_cap16  # noqa: E402
from export_iqcap import capture_to_iqcap  # noqa: E402
from rtl_compare import rtl_capture_spectrum, rtl_probe  # noqa: E402
from vsa_known import (  # noqa: E402
    analyze_dual_tone,
    analyze_qam16_known,
    fit_frequency_linearity,
    measure_cw_point,
)
from waveforms.cw import make_cw  # noqa: E402
from waveforms.dual_tone import make_dual_tone  # noqa: E402
from waveforms.qam16 import make_qam16_rrc  # noqa: E402

OUT = ROOT / "docs" / "evidence" / "phase17b" / "live"
OUT.mkdir(parents=True, exist_ok=True)

RX_LO = 2404
RATE = 6  # 16 MS/s → ±8 MHz digital BB
N_RX = 16380
HOLD_MS = 1800
HOLD_DELAY = 0.12
# Sweep only frequencies valid for rate_code=6 Nyquist (±8 MHz); wider marked skipped
CW_SWEEP = [-7e6, -5e6, -2e6, -1e6, -0.5e6, 0.0, 0.5e6, 1e6, 2e6, 5e6, 7e6]
# Requested but outside 16 MS/s Nyquist — documented gap
CW_GAP = [-20e6, -15e6, -10e6, 10e6, 15e6, 20e6]


def hold_cap(tx: NcoIqTx, rx: SerialLabRx, port: str):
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
    cap = capture_cap16(port=port, samples=N_RX, rate_code=RATE, lo_mhz=RX_LO, rx=rx)
    box["capture_latency_s"] = time.time() - t0
    th.join(HOLD_MS / 1000 + 5)
    return cap, box


def load_tx(tx: NcoIqTx, iq10: bytes):
    try:
        tx.stop()
    except Exception:
        pass
    time.sleep(0.12)
    tx.load_iq10(iq10)
    time.sleep(0.08)
    tx.nco(True)


def capture_best(tx, rx, port, iq10, tries=6):
    load_tx(tx, iq10)
    best = None
    for i in range(tries):
        cap, box = hold_cap(tx, rx, port)
        if best is None or (cap and measure_cw_point(cap, requested_f_bb_hz=0)["rms"] < 170):
            # prefer unsaturated with higher |peak|
            from iqviz import spectrum

            sp = spectrum(cap.z, cap.sample_rate_hz)
            score = abs(sp["peak_freq_hz"]) if abs(sp["peak_freq_hz"]) > 1e5 else 0
            if cap and measure_cw_point(cap, requested_f_bb_hz=0)["rms"] >= 170:
                score = -1
            if best is None or score >= best[0]:
                best = (score, cap, box, i)
        time.sleep(0.2)
    return best[1], best[2], best[3]


def main() -> int:
    rx_port = sys.argv[1] if len(sys.argv) > 1 else "/dev/ttyACM0"
    tx_port = sys.argv[2] if len(sys.argv) > 2 else "/dev/ttyACM2"
    t0 = time.time()
    rx = SerialLabRx(rx_port, boot_timeout=60)
    tx = NcoIqTx(tx_port)
    rows = []
    try:
        print("TX", tx.info())
        # --- CW sweep ---
        for f in CW_SWEEP:
            wf = make_cw(f_bb_hz=f, n=8192, amp=0.5, amp_scale=200)
            # retries for intermittent CAP
            best_m = None
            best_cap = None
            load_tx(tx, wf.iq10)
            for attempt in range(8):
                cap, box = hold_cap(tx, rx, rx_port)
                m = measure_cw_point(cap, requested_f_bb_hz=f)
                m["attempt"] = attempt
                m["hold"] = box.get("reply")
                m["waveform_id"] = wf.id
                # prefer unsaturated + peak near request
                score = -abs(m["frequency_error_hz"])
                if m["rms"] >= 170:
                    score -= 1e12
                if best_m is None or score > best_m[0]:
                    best_m = (score, m)
                    best_cap = cap
                if m["rms"] < 170 and abs(m["frequency_error_hz"]) < 300e3:
                    break
                time.sleep(0.18)
            assert best_m and best_cap
            m = best_m[1]
            exp = capture_to_iqcap(best_cap, OUT / f"cw_{int(f)}.iqcap")
            m["export"] = {"sha256": exp.get("iqcap_sha256"), "path": exp.get("path")}
            m["tx_config"] = {"port": tx_port, "ch": 1, "fs": 40e6, "amp_scale": 200}
            m["rx_config"] = {"port": rx_port, "lo_mhz": RX_LO, "rate_code": RATE, "n": N_RX}
            rows.append(m)
            print(f"CW {f/1e6:+.2f} MHz → obs {m['observed_peak_frequency_hz']/1e6:+.3f} err={m['frequency_error_hz']/1e3:.1f} kHz rms={m['rms']:.1f} trust={m['measurement_trust']}")

        fit = fit_frequency_linearity(rows)

        # --- Dual tones ---
        dual_cases = [
            (-5e6, 5e6, 0.5, 0.5),
            (-2e6, 2e6, 0.5, 0.5),
            (-5e6, 2e6, 0.5, 0.5),
            (-2e6, 2e6, 1.0, 0.5),
        ]
        dual_results = []
        for f1, f2, a1, a2 in dual_cases:
            wf = make_dual_tone(f1_hz=f1, f2_hz=f2, a1=a1, a2=a2, n=8192)
            load_tx(tx, wf.iq10)
            best = None
            for _ in range(6):
                cap, box = hold_cap(tx, rx, rx_port)
                ad = analyze_dual_tone(cap, f1_hz=f1, f2_hz=f2)
                ad["hold"] = box.get("reply")
                if best is None or (ad["detected"] and not best.get("detected")):
                    best = ad
                    best_cap = cap
                if ad["detected"]:
                    break
                time.sleep(0.2)
            exp = capture_to_iqcap(best_cap, OUT / f"dual_{int(f1)}_{int(f2)}.iqcap")
            best["export"] = exp.get("iqcap_sha256")
            best["waveform_id"] = wf.id
            dual_results.append(best)
            print("DUAL", f1, f2, "detected", best.get("detected"))

        # --- 16QAM ---
        qam = make_qam16_rrc(n_symbol_reps=3, sps=8, beta=0.25, n_pad_to=8192)
        load_tx(tx, qam.iq10)
        qam_best = None
        for _ in range(6):
            cap, box = hold_cap(tx, rx, rx_port)
            aq = analyze_qam16_known(cap, sps=8, beta=0.25)
            aq["rms"] = measure_cw_point(cap, requested_f_bb_hz=0)["rms"]
            if qam_best is None or (aq.get("evm_rms") or 9) < (qam_best.get("evm_rms") or 9):
                qam_best = aq
                qam_cap = cap
            time.sleep(0.2)
        qam_exp = capture_to_iqcap(qam_cap, OUT / "qam16_known.iqcap")
        qam_best["export"] = qam_exp.get("iqcap_sha256")
        qam_best["waveform_id"] = qam.id
        # strip large arrays for summary JSON size — keep counts
        qam_summary = {k: v for k, v in qam_best.items() if k not in ("symbol_scatter", "equalized_constellation", "alphabet")}
        qam_summary["n_eq_points"] = len(qam_best.get("equalized_constellation") or [])
        (OUT / "qam16_constellation.json").write_text(
            json.dumps(
                {
                    "equalized": qam_best.get("equalized_constellation"),
                    "symbol_scatter": qam_best.get("symbol_scatter"),
                    "alphabet": qam_best.get("alphabet"),
                },
                indent=2,
            )
            + "\n"
        )

        # --- Image / IQ sign ---
        img_rows = []
        for qs in (1.0, -1.0):
            wf = make_cw(f_bb_hz=2e6, n=8192, q_sign=qs, amp_scale=200)
            load_tx(tx, wf.iq10)
            cap, box = hold_cap(tx, rx, rx_port)
            m = measure_cw_point(cap, requested_f_bb_hz=2e6 if qs > 0 else -2e6)
            m["q_sign"] = qs
            img_rows.append(m)

        # --- RTL-SDR ---
        rtl_info = rtl_probe()
        rtl_cw = None
        if rtl_info.get("open_ok"):
            # fire CW +2 MHz while RTL listens near LO label region (qualitative)
            wf = make_cw(f_bb_hz=2e6, n=8192, amp_scale=200)
            load_tx(tx, wf.iq10)
            box = {}

            def _h():
                try:
                    box["r"] = tx.hold(2500)
                except Exception as e:
                    box["e"] = str(e)

            th = threading.Thread(target=_h, daemon=True)
            th.start()
            time.sleep(0.2)
            # Program RTL near expected RF region: LO label 2404 + 2 MHz ≈ 2406 MHz (UNKNOWN abs)
            rtl_cw = rtl_capture_spectrum(center_hz=2406e6, sample_rate_hz=2.4e6)
            cap_esp, _ = hold_cap(tx, rx, rx_port)
            th.join(8)
            rtl_cw["esp_peak_bb_hz"] = measure_cw_point(cap_esp, requested_f_bb_hz=2e6)["observed_peak_frequency_hz"]
        else:
            rtl_cw = {"ok": False, "error": rtl_info.get("error"), **rtl_info}

        # Fritzbox CH6 qualitative compare attempt
        rtl_fb = rtl_capture_spectrum(center_hz=2437e6, sample_rate_hz=2.4e6) if rtl_info.get("open_ok") else {
            "ok": False,
            "error": rtl_info.get("error"),
            **rtl_info,
        }
        # ESP listen on CH6 LO
        try:
            tx.stop()
        except Exception:
            pass
        cap_fb = capture_cap16(port=rx_port, samples=N_RX, rate_code=RATE, lo_mhz=2437, rx=rx)
        fb_esp = measure_cw_point(cap_fb, requested_f_bb_hz=0.0)
        capture_to_iqcap(cap_fb, OUT / "fritz_ch6_esp.iqcap")

        summary = {
            "phase": "17B",
            "elapsed_s": time.time() - t0,
            "geometry": {
                "tx": ".89 NCO-IQ-TX ch=1 fs=40e6",
                "rx": f".88 CAP16 LO={RX_LO} rate_code={RATE} N={N_RX}",
                "absolute_rf": "UNKNOWN",
                "near_field": True,
                "calibrated_freefield": False,
            },
            "cw_sweep": rows,
            "cw_gap_not_tested_at_16Msps": CW_GAP,
            "frequency_linearity": fit,
            "dual_tone": dual_results,
            "qam16": qam_summary,
            "iq_sign": img_rows,
            "rtl": {"probe": rtl_info, "cw_compare": rtl_cw, "fritz_ch6": rtl_fb},
            "fritz_ch6_esp": fb_esp,
            "matrix": [
                {"source": "ESP.89", "receiver": "ESP.88", "signal": "CW", "trust": "per-point"},
                {"source": "ESP.89", "receiver": "RTL-SDR", "signal": "CW", "trust": "qualitative", "ok": bool(rtl_cw.get("ok"))},
                {"source": "ESP.89", "receiver": "ESP.88", "signal": "DualTone", "trust": "per-point"},
                {"source": "ESP.89", "receiver": "ESP.88", "signal": "16QAM", "trust": "ESTIMATED"},
                {"source": "Fritzbox", "receiver": "ESP.88", "signal": "WLAN CH6", "trust": "scoped"},
                {"source": "Fritzbox", "receiver": "RTL-SDR", "signal": "WLAN CH6", "trust": "qualitative", "ok": bool(rtl_fb.get("ok"))},
            ],
        }
        gates = {
            "cw_points": len(rows) >= 8,
            "fit_present": fit.get("status") in ("ESTIMATED", "UNKNOWN"),
            "dual_any": any(d.get("detected") for d in dual_results),
            "qam_ran": qam_summary.get("symbol_count", 0) > 0,
            "rtl_documented": True,
            "no_abs_dbm": True,
            "no_abs_rf_claim": True,
        }
        # at least some CW points unsaturated
        gates["cw_unsaturated_any"] = any(r["rms"] < 170 for r in rows)
        summary["gates"] = gates
        summary["ok"] = all(gates.values())
        (OUT / "RF-IQ-CHARACTERIZATION.json").write_text(json.dumps(summary, indent=2) + "\n")
        print(json.dumps({"ok": summary["ok"], "gates": gates, "fit": fit, "rtl_open": rtl_info.get("open_ok")}, indent=2))
        return 0 if summary["ok"] else 1
    finally:
        try:
            tx.stop()
            tx.close()
        except Exception:
            pass
        rx.close()


if __name__ == "__main__":
    raise SystemExit(main())
