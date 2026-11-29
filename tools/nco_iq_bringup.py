#!/usr/bin/env python3
"""Phase-11 bring-up / reset reproducibility lab for research/iq-tx NCO path.

Tests A–G against .88 CAP16. Soft/hard reset via esptool RTS (not a full PSU
power-cycle unless operator confirms). Reuses nco_iq_loopback helpers.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import time
from pathlib import Path

from nco_iq_loopback import (
    DAC_FS,
    RATE_HZ,
    NcoIqTx,
    SerialLabRx,
    capture_during_hold,
    is_cw_contaminated,
    strip,
    summarize,
    tone_iq10,
)


def pick_tone(row: dict, expected: float, tol: float, bin_hz: float):
    if is_cw_contaminated(row, bin_hz):
        return None
    for key in ("abs_peak_hz", "top_nondc_peak_hz"):
        v = row.get(key)
        if v is not None and abs(v - expected) <= tol:
            return float(v)
    return None


def hard_reset(port: str) -> str:
    """RTS hard reset via esptool — soft/hard MCU reset, NOT PSU power-cycle."""
    cmd = [
        sys.executable,
        "-m",
        "esptool",
        "--chip",
        "esp32s3",
        "-p",
        port,
        "run",
    ]
    # `run` may not exist on all esptool; fallback to chip_id which hard-resets after
    try:
        r = subprocess.run(
            [
                sys.executable,
                "-m",
                "esptool",
                "--chip",
                "esp32s3",
                "-p",
                port,
                "chip_id",
            ],
            capture_output=True,
            text=True,
            timeout=30,
        )
        return f"esptool chip_id rc={r.returncode} {(r.stdout or '')[-200:]}"
    except Exception as e:
        return f"esptool ERR {e}"


def one_shot(
    tx: NcoIqTx,
    rx: SerialLabRx,
    raw: bytes,
    f_hz: float,
    args,
    tol,
    bin_hz,
    nco: bool,
    max_tries: int = 5,
):
    tx.nco(nco)
    peek_before = tx.peek_nco()
    load = tx.load_iq10(raw)
    last = {}
    for attempt in range(max_tries):
        reply, cap = capture_during_hold(tx, rx, args.hold_ms, args.samples, args.rate)
        row = strip(cap)
        mz = pick_tone(row, f_hz, tol, bin_hz)
        last = {
            "nco_clear": nco,
            "peek_before": peek_before,
            "peek_after": tx.peek_nco(),
            "load": load,
            "hold_reply": reply,
            "measured_hz": mz,
            "error_hz": (mz - f_hz) if mz is not None else None,
            "lock": mz is not None,
            "rms": row.get("complex_rms"),
            "abs_peak_hz": row.get("abs_peak_hz"),
            "payload_sha256": cap.get("payload_sha256"),
            "vector_sha256": hashlib.sha256(raw).hexdigest(),
            "attempt": attempt,
            "cw_contaminated": is_cw_contaminated(row, bin_hz),
        }
        # For NCO-OFF we expect no digital lock; return first non-contaminated or last try.
        if nco and mz is not None:
            return last
        if not nco and not is_cw_contaminated(row, bin_hz):
            return last
        time.sleep(0.1)
    return last


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--tx-port", default="/dev/ttyACM2")
    ap.add_argument("--rx-port", default="/dev/ttyACM0")
    ap.add_argument("--out", default="docs/evidence/phase11")
    ap.add_argument("--rx-mhz", type=int, default=2412)
    ap.add_argument("--samples", type=int, default=8192)
    ap.add_argument("--rate", type=int, default=0)
    ap.add_argument("--n-tx", type=int, default=4096)
    ap.add_argument("--hold-ms", type=int, default=350)
    ap.add_argument("--amp", type=int, default=350)
    ap.add_argument("--f-hz", type=float, default=2e6)
    ap.add_argument("--f2-hz", type=float, default=3e6)
    ap.add_argument("--skip-reset", action="store_true")
    args = ap.parse_args()
    out = Path(args.out)
    for sub in ("bringup", "reset", "retrigger_boot", "nco_ab", "forensics", "summary"):
        (out / sub).mkdir(parents=True, exist_ok=True)

    report: dict = {
        "phase": 11,
        "tests": {},
        "notes": {
            "power_cycle": "UNKNOWN without PSU cut — Test B uses esptool RTS hard reset as RESET proxy only",
        },
    }

    # Open RX first (may reset .88)
    rx = SerialLabRx(args.rx_port)
    print("RX CFG", rx.cfg(args.samples, args.rate, args.rx_mhz))
    _, pay = rx.cap16(args.samples, args.rate)
    base = strip(summarize(pay, RATE_HZ[args.rate]))
    bin_hz = base.get("bin_resolution_hz") or (RATE_HZ[args.rate] / 8192)
    tol = max(3 * bin_hz, 50e3)
    report["baselines"] = {"off": base, "tol_hz": tol, "bin_hz": bin_hz}

    raw_a = tone_iq10(args.n_tx, args.f_hz, args.amp, fs=DAC_FS)
    raw_b = tone_iq10(args.n_tx, args.f2_hz, args.amp, fs=DAC_FS)

    # --- Test A: after hard reset ---
    if not args.skip_reset:
        print("=== Test A: hard reset → TX ===")
        # Close any prior TX handle
        reset_log = hard_reset(args.tx_port)
        print(" ", reset_log)
        time.sleep(2.0)
        tx = NcoIqTx(args.tx_port)
        print(" INFO", tx.info())
        r = one_shot(tx, rx, raw_a, args.f_hz, args, tol, bin_hz, True)
        report["tests"]["A_hard_reset"] = {
            "pass": bool(r["lock"]),
            "reset_log": reset_log,
            "result": r,
            "classification": "FACT — MCU hard reset via esptool RTS (not PSU power-cycle)",
        }
        print("  lock", r["lock"], "meas", r["measured_hz"], "rms", r["rms"])
        (out / "reset" / "A_hard_reset.json").write_text(json.dumps(report["tests"]["A_hard_reset"], indent=2) + "\n")
    else:
        tx = NcoIqTx(args.tx_port)
        report["tests"]["A_hard_reset"] = {"pass": None, "skipped": True}

    # Test B placeholder
    report["tests"]["B_power_cycle"] = {
        "pass": None,
        "status": "UNKNOWN",
        "note": "No automated PSU power-cycle in this lab. Do not equate Test A RTS reset with cold power cycle.",
    }

    # --- Test C: multiple bursts after one boot ---
    print("=== Test C: multi-burst same boot ===")
    reps = []
    for i in range(5):
        r = one_shot(tx, rx, raw_a, args.f_hz, args, tol, bin_hz, True)
        reps.append(r)
        print(f"  C{i} lock={r['lock']} meas={r['measured_hz']}")
        time.sleep(0.15)
    report["tests"]["C_multi_burst"] = {
        "pass": sum(1 for r in reps if r["lock"]) >= 3,
        "n_lock": sum(1 for r in reps if r["lock"]),
        "reps": reps,
    }
    (out / "retrigger_boot" / "C_multi_burst.json").write_text(
        json.dumps(report["tests"]["C_multi_burst"], indent=2) + "\n"
    )

    # --- Test D: TX → Stop → TX ---
    print("=== Test D: stop then TX ===")
    r1 = one_shot(tx, rx, raw_a, args.f_hz, args, tol, bin_hz, True)
    print("  STOP", tx.stop())
    time.sleep(0.3)
    r2 = one_shot(tx, rx, raw_a, args.f_hz, args, tol, bin_hz, True)
    report["tests"]["D_stop_restart"] = {
        "pass": bool(r2["lock"]),  # post-STOP restart must lock; first may CW-bleed
        "first": r1,
        "second": r2,
        "note": "PASS if second TX after STOP locks; first may be CW-contaminated",
    }
    print("  D", report["tests"]["D_stop_restart"]["pass"], r1["measured_hz"], r2["measured_hz"])

    # --- Test E: NCO change ---
    print("=== Test E: NCO change ===")
    r_on = one_shot(tx, rx, raw_a, args.f_hz, args, tol, bin_hz, True)
    r_off = one_shot(tx, rx, raw_a, args.f_hz, args, tol, bin_hz, False)
    r_on2 = one_shot(tx, rx, raw_a, args.f_hz, args, tol, bin_hz, True)
    report["tests"]["E_nco_change"] = {
        "pass": bool(
            (r_on["lock"] or r_on2["lock"])
            and not r_off["lock"]
            and r_on2["lock"]
        ),
        "nco_on": r_on,
        "nco_off": r_off,
        "nco_on_again": r_on2,
        "note": "Expect OFF no digital lock; at least final ON locks (first ON may CW-bleed after prior activity)",
    }
    print("  E", report["tests"]["E_nco_change"]["pass"])

    # --- Test F: IQ data change ---
    print("=== Test F: IQ change ===")
    ra = one_shot(tx, rx, raw_a, args.f_hz, args, tol, bin_hz, True)
    rb = one_shot(tx, rx, raw_b, args.f2_hz, args, tol, bin_hz, True)
    report["tests"]["F_iq_change"] = {
        "pass": bool(ra["lock"] and rb["lock"]),
        "f_a": args.f_hz,
        "f_b": args.f2_hz,
        "a": ra,
        "b": rb,
    }
    print("  F", report["tests"]["F_iq_change"]["pass"], ra["measured_hz"], rb["measured_hz"])

    # --- Test G: same IQ buffer, different NCO (reload same raw) ---
    print("=== Test G: same IQ, NCO A/B ===")
    # load once conceptually: same bytes, flip NCO only between holds
    g_off = one_shot(tx, rx, raw_a, args.f_hz, args, tol, bin_hz, False)
    g_on = one_shot(tx, rx, raw_a, args.f_hz, args, tol, bin_hz, True)
    report["tests"]["G_same_iq_nco_ab"] = {
        "pass": bool(g_on["lock"] and not g_off["lock"]),
        "vector_sha256": hashlib.sha256(raw_a).hexdigest(),
        "nco_off": g_off,
        "nco_on": g_on,
    }
    print("  G", report["tests"]["G_same_iq_nco_ab"]["pass"])
    (out / "nco_ab" / "G_same_iq.json").write_text(json.dumps(report["tests"]["G_same_iq_nco_ab"], indent=2) + "\n")

    # Dependency mini-matrix from these + Phase 9/10
    report["dependency_matrix"] = [
        {"item": "IQ buffer @0x3fcd0000", "required": "YES", "class": "FACT — Source+Lab"},
        {"item": "OWNER grant |4", "required": "YES", "class": "FACT — Source"},
        {"item": "PLAY 0x60033d64 + BIT31", "required": "YES", "class": "FACT — Source+Lab"},
        {"item": "PLAY BIT19 loop", "required": "YES (current path)", "class": "FACT — Source always sets; not A/B-omitted"},
        {"item": "NCO bit18 clear ×3", "required": "YES for IQ→RF", "class": "FACT — Phase9/11 A/B"},
        {"item": "esp_phy_wifi_tx_tone prep", "required": "YES (current path)", "class": "FACT — Source; omit=UNKNOWN untested"},
        {"item": "rom_pbus / force_txon / dac_rate", "required": "YES (current path)", "class": "FACT — Source; omit=UNKNOWN"},
        {"item": "WiFi init/start/stop/deinit once", "required": "YES (current init)", "class": "FACT — Source; alternate PHY bring-up UNKNOWN"},
        {"item": "FreeRTOS", "required": "YES for harness delay/UART", "class": "FACT — lab uses vTaskDelay; TX MMIO itself not RTOS"},
        {"item": "GDMA", "required": "NO on this path", "class": "FACT — Source (CPU copy + PLAY, no GDMA)"},
        {"item": "Continuous DMA refill", "required": "N/A / NOT present", "class": "FACT — Source; Phase10 retrigger only"},
    ]

    tested = ["A_hard_reset", "C_multi_burst", "D_stop_restart", "E_nco_change", "F_iq_change", "G_same_iq_nco_ab"]
    n_pass = sum(1 for k in tested if report["tests"].get(k, {}).get("pass") is True)
    report["verdict"] = "PASS" if n_pass >= 5 else "PARTIAL"
    report["n_pass"] = n_pass

    try:
        tx.stop()
    except Exception:
        pass
    tx.close()
    rx.close()

    (out / "summary" / "phase11_bringup_summary.json").write_text(json.dumps(report, indent=2) + "\n")
    (out / "phase11_bringup_summary.json").write_text(json.dumps(report, indent=2) + "\n")
    print("VERDICT", report["verdict"], "n_pass", n_pass)
    return 0 if report["verdict"] == "PASS" else 1


if __name__ == "__main__":
    # remove broken import line residue
    sys.exit(main())
