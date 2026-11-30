#!/usr/bin/env python3
"""Controlled RF trigger matrix: .89 NCO tone → .88 CAP16 → TriggerEngine.

Geometry (FACT, this lab):
- Reuse one SerialLabRx for the session (fresh open misses HOLD).
- TX iq_tx ch=1 + 2 MHz BB tone observed at RX LO 2404 MHz, rate_code=6.
- Individual HOLD/CAP attempts are intermittent; retries until spectral tone seen.
"""
from __future__ import annotations

import json
import math
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
AN = ROOT / "host" / "analyzer"
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(AN))
sys.path.insert(0, str(AN / "sources"))
sys.path.insert(0, str(AN / "trigger"))

from iqviz import spectrum  # noqa: E402
from nco_iq_loopback import NcoIqTx, SerialLabRx, tone_iq10  # noqa: E402
from cap16_source import capture_cap16  # noqa: E402
from trigger.conditions import BandTrigger, PeakTrigger, PowerTrigger  # noqa: E402
from trigger.engine import PrePostConfig, TriggerEngine  # noqa: E402
from trigger.forensics import export_event_iqcap  # noqa: E402

OUT = ROOT / "docs" / "evidence" / "phase16" / "live"
OUT.mkdir(parents=True, exist_ok=True)

RX_LO_MHZ = 2404
RATE_CODE = 6
SAMPLES = 8192
HOLD_MS = 1800
HOLD_DELAY_S = 0.12
TONE_HZ = 2e6
TONE_TOL_HZ = 0.5e6


def _rms(z) -> float:
    return math.sqrt(sum(abs(x) ** 2 for x in z) / max(len(z), 1))


def _tone_score(cap) -> dict:
    sp = spectrum(cap.z, cap.sample_rate_hz)
    peak_f = float(sp["peak_freq_hz"])
    freqs = sp["freqs_hz"]
    dbfs = sp["dbfs"]
    i2 = min(range(len(freqs)), key=lambda i: abs(freqs[i] - TONE_HZ))
    return {
        "rms": _rms(cap.z),
        "peak_freq_hz": peak_f,
        "dbfs_at_2mhz": float(dbfs[i2]),
        "tone_ok": abs(peak_f - TONE_HZ) <= TONE_TOL_HZ and _rms(cap.z) < 170.0,
        "saturated": _rms(cap.z) >= 170.0,
    }


def hold_cap(
    tx: NcoIqTx,
    rx: SerialLabRx,
    rx_port: str,
    *,
    lo_mhz: int = RX_LO_MHZ,
    delay_s: float = HOLD_DELAY_S,
):
    box: dict = {"err": None, "lo_mhz": lo_mhz, "delay_s": delay_s}

    def _h():
        try:
            box["reply"] = tx.hold(HOLD_MS)
        except Exception as e:
            box["err"] = str(e)

    th = threading.Thread(target=_h, daemon=True)
    th.start()
    time.sleep(delay_s)
    t0 = time.time()
    cap = capture_cap16(
        port=rx_port,
        samples=SAMPLES,
        rate_code=RATE_CODE,
        lo_mhz=lo_mhz,
        rx=rx,
    )
    box["capture_latency_s"] = time.time() - t0
    th.join(timeout=HOLD_MS / 1000 + 5)
    return cap, box


def capture_with_retries(
    tx: NcoIqTx,
    rx: SerialLabRx,
    rx_port: str,
    *,
    want: str = "tone",
    max_tries: int = 12,
):
    """want: 'tone' | 'saturated' | 'any'."""
    attempts = []
    delays = [0.08, 0.10, 0.12, 0.15, 0.18, 0.22, 0.10, 0.14, 0.16, 0.20, 0.25, 0.12]
    best = None
    for i in range(max_tries):
        dly = delays[i % len(delays)]
        lo = RX_LO_MHZ if want != "saturated" else (2412 if i % 2 == 0 else RX_LO_MHZ)
        cap, box = hold_cap(tx, rx, rx_port, lo_mhz=lo, delay_s=dly)
        score = _tone_score(cap)
        attempts.append({**score, "try": i, "lo": lo, "delay": dly, "hold": box.get("reply")})
        if want == "tone" and score["tone_ok"]:
            return cap, box, attempts
        if want == "saturated" and score["saturated"]:
            return cap, box, attempts
        # keep highest |energy near 2 MHz| non-sat as fallback for tone
        if best is None:
            best = (cap, box, score)
        elif want == "tone" and (not score["saturated"]) and score["dbfs_at_2mhz"] > best[2]["dbfs_at_2mhz"]:
            best = (cap, box, score)
        elif want == "saturated" and score["rms"] > best[2]["rms"]:
            best = (cap, box, score)
        time.sleep(0.25)
    cap, box, _ = best
    return cap, box, attempts


def main() -> int:
    rx_port = sys.argv[1] if len(sys.argv) > 1 else "/dev/ttyACM0"
    txp = sys.argv[2] if len(sys.argv) > 2 else "/dev/ttyACM2"
    rows = []
    t0_all = time.time()
    rx = SerialLabRx(rx_port, boot_timeout=60)
    tx = NcoIqTx(txp)
    try:
        print("TX", tx.info())
        try:
            tx.stop()
        except Exception:
            pass
        time.sleep(0.25)

        # --- TX OFF ---
        cap_off = capture_cap16(
            port=rx_port, samples=SAMPLES, rate_code=RATE_CODE, lo_mhz=RX_LO_MHZ, rx=rx
        )
        off_score = _tone_score(cap_off)
        # Adaptive power threshold: above quiet floor (relative), not absolute dBm
        pwr_thr = max(20.0, off_score["rms"] * 2.5)
        eng = TriggerEngine()
        eng.configure(PowerTrigger(threshold=pwr_thr), PrePostConfig(0.25, 0.75, 1024))
        eng.arm()
        ev_off_pwr = eng.process_capture(cap_off, clear_events=True)
        eng.configure(
            BandTrigger(1e6, 3e6, threshold_dbfs=-12, min_band_fraction=0.10),
            PrePostConfig(0.25, 0.75, 1024),
        )
        eng.arm()
        ev_off_band = eng.process_capture(cap_off, clear_events=True)
        rows.append(
            {
                "case": "TX_OFF",
                "n_events_power": len(ev_off_pwr),
                "n_events_band": len(ev_off_band),
                "rms": off_score["rms"],
                "peak_freq_hz": off_score["peak_freq_hz"],
                "power_threshold": pwr_thr,
            }
        )

        # --- TX ON nominal ---
        iq = tone_iq10(8192, TONE_HZ, amp=200)
        tx.load_iq10(iq)
        tx.nco(True)
        cap_on, box, attempts_on = capture_with_retries(tx, rx, rx_port, want="tone", max_tries=12)
        on_score = _tone_score(cap_on)
        eng.configure(PowerTrigger(threshold=pwr_thr), PrePostConfig(0.25, 0.75, 1024))
        eng.arm()
        t1 = time.time()
        ev_on = eng.process_capture(cap_on, clear_events=True)
        process_s = time.time() - t1
        eng.configure(
            PeakTrigger(min_rms=8.0, band_start_bb_hz=1e6, band_stop_bb_hz=3e6),
            PrePostConfig(0.25, 0.75, 1024),
        )
        eng.arm()
        ev_peak = eng.process_capture(cap_on, clear_events=True)
        rows.append(
            {
                "case": "TX_ON_2MHz_amp200",
                "n_events": len(ev_on),
                "n_events_peak": len(ev_peak),
                "hold": {k: box.get(k) for k in ("reply", "err", "capture_latency_s", "lo_mhz")},
                "score": on_score,
                "attempts": len(attempts_on),
                "attempts_tone_ok": sum(1 for a in attempts_on if a.get("tone_ok")),
                "trigger_sample": None if not ev_on else ev_on[0].trigger_sample,
                "trust": None if not ev_on else ev_on[0].trust,
                "process_s": process_s,
            }
        )

        # --- Band ok / wrong ---
        eng.configure(
            BandTrigger(1e6, 3e6, threshold_dbfs=-12, min_band_fraction=0.08),
            PrePostConfig(0.25, 0.75, 1024),
        )
        eng.arm()
        ev_band = eng.process_capture(cap_on, clear_events=True)
        eng.configure(
            BandTrigger(10e6, 15e6, threshold_dbfs=-12, min_band_fraction=0.08),
            PrePostConfig(0.25, 0.75, 1024),
        )
        eng.arm()
        ev_wrong = eng.process_capture(cap_on, clear_events=True)
        rows.append({"case": "BAND_ok", "n_events": len(ev_band)})
        rows.append({"case": "BAND_wrong", "n_events": len(ev_wrong)})

        # --- Low amplitude (best-effort; may still produce band energy) ---
        try:
            tx.stop()
        except Exception:
            pass
        time.sleep(0.15)
        tx.load_iq10(tone_iq10(8192, TONE_HZ, amp=40))
        tx.nco(True)
        cap_lo, box_lo, att_lo = capture_with_retries(tx, rx, rx_port, want="tone", max_tries=8)
        eng.configure(
            BandTrigger(1e6, 3e6, threshold_dbfs=-18, min_band_fraction=0.05),
            PrePostConfig(0.25, 0.75, 1024),
        )
        eng.arm()
        ev_lo = eng.process_capture(cap_lo, clear_events=True)
        rows.append(
            {
                "case": "TX_low_amp40",
                "n_events": len(ev_lo),
                "score": _tone_score(cap_lo),
                "attempts": len(att_lo),
                "hold": box_lo.get("reply"),
            }
        )

        # --- Saturated forensic preserve ---
        try:
            tx.stop()
        except Exception:
            pass
        time.sleep(0.15)
        tx.load_iq10(tone_iq10(8192, TONE_HZ, amp=400))
        tx.nco(True)
        cap_sat, box_sat, att_sat = capture_with_retries(
            tx, rx, rx_port, want="saturated", max_tries=10
        )
        eng.configure(PowerTrigger(threshold=50.0), PrePostConfig(0.25, 0.75, 1024))
        eng.arm()
        ev_sat = eng.process_capture(cap_sat, clear_events=True)
        rows.append(
            {
                "case": "SATURATED",
                "n_events": len(ev_sat),
                "score": _tone_score(cap_sat),
                "attempts": len(att_sat),
                "spectrum_trust": None
                if not ev_sat
                else ev_sat[0].trust.get("spectrum_trust"),
                "event_type": None if not ev_sat else ev_sat[0].event_type,
                "hold": box_sat.get("reply"),
            }
        )

        export_info = None
        t_exp0 = time.time()
        if ev_on:
            export_info = export_event_iqcap(cap_on, ev_on[0], OUT / "controlled_event.iqcap")
            export_info["export_s"] = time.time() - t_exp0
        elif ev_band:
            export_info = export_event_iqcap(cap_on, ev_band[0], OUT / "controlled_event.iqcap")
            export_info["export_s"] = time.time() - t_exp0

        gates = {
            "tx_off_quiet_band": rows[0]["n_events_band"] == 0,
            "tx_on_tone_seen": bool(rows[1]["score"]["tone_ok"]),
            "tx_on_power_or_peak": rows[1]["n_events"] >= 1 or rows[1]["n_events_peak"] >= 1,
            "peak_or_band": rows[1]["n_events_peak"] >= 1 or rows[2]["n_events"] >= 1,
            "band_ok": rows[2]["n_events"] >= 1,
            "band_wrong": rows[3]["n_events"] == 0,
            "saturated_preserved_untrusted": (
                rows[5]["n_events"] >= 1 and rows[5]["spectrum_trust"] is False
            ),
        }
        summary = {
            "phase": 16,
            "geometry": {
                "rx_lo_mhz": RX_LO_MHZ,
                "rate_code": RATE_CODE,
                "samples": SAMPLES,
                "tx_tone_bb_hz": TONE_HZ,
                "tx_amp_nominal": 200,
                "power_threshold_adaptive": pwr_thr,
            },
            "elapsed_s": time.time() - t0_all,
            "rows": rows,
            "export": export_info,
            "gates": gates,
        }
        summary["ok"] = all(gates.values())
        (OUT / "CONTROLLED-RF-TRIGGER.json").write_text(json.dumps(summary, indent=2) + "\n")
        print(json.dumps(summary, indent=2))
        return 0 if summary["ok"] else 1
    finally:
        try:
            tx.stop()
            tx.close()
        except Exception:
            pass
        try:
            rx.close()
        except Exception:
            pass


if __name__ == "__main__":
    raise SystemExit(main())
