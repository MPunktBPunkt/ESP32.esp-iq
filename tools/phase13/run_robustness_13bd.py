#!/usr/bin/env python3
"""Phase 13B + 13D — controlled TX amplitude/CFO/timing/IQ characterization.

One parameter varied at a time. Uses energy retries for matrix rows (Track A
robustness), separate from 13C single-shot reliability stats.
"""
from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

from paths import EVIDENCE, ensure_paths

ensure_paths()
from nco_iq_loopback import NcoIqTx, SerialLabRx  # noqa: E402
from txcap import (  # noqa: E402
    CAP_HZ,
    CAP_N,
    CAP_RATE,
    capture_once,
    classify_capture,
    get_or_build_vector,
    load_vector,
)
from blind_decode import blind_decode_cap16  # noqa: E402


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def run_condition(
    tx,
    rx,
    out: Path,
    tv_cache: dict,
    *,
    run_id: str,
    amp: int,
    cfo_hz: float,
    delay_s: float,
    hold_ms: int,
    conjugate: bool,
    rx_mhz: int,
    reps: int = 3,
) -> dict:
    tv = get_or_build_vector(
        out, tv_cache, payload_key="P0", amp=amp, cfo_hz=cfo_hz, conjugate=conjugate
    )
    load_vector(tx, tv)
    trials = []
    for r in range(reps):
        cap = capture_once(
            tx, rx, hold_ms=hold_ms, delay_s=delay_s, retries=6, min_rms=0.05
        )
        dec = blind_decode_cap16(cap["payload"], CAP_HZ)
        err = classify_capture(cap["energy"], dec.aa_found, dec.crc_ok)
        trial = {
            "rep": r,
            "sha256": cap["sha256"],
            "rms": cap["energy"]["complex_rms"],
            "peak": cap["peaks"]["peak"],
            "aa": dec.aa_found,
            "pdu": bool(dec.payload_hex or dec.whitened_pdu_hex),
            "crc": dec.crc_ok,
            "payload_match": bool(dec.crc_ok and dec.payload_hex == tv.payload_hex),
            "cfo_est": None if dec.best_aa is None else dec.best_aa.cfo_est_hz,
            "sample_offset": None if dec.best_aa is None else dec.best_aa.sample_offset,
            "timing_error_samples": None if dec.best_aa is None else dec.best_aa.sample_offset,
            "confidence": None if dec.best_aa is None else dec.best_aa.confidence,
            "whitening_status": dec.whitening_status,
            "crcinit_status": dec.crcinit_status,
            "channel_index": dec.channel_index,
            "error_class": err,
            "n_attempts": len(cap["attempts"]),
            "note": dec.note,
        }
        (out / "captures" / f"{run_id}_r{r}.cap16").write_bytes(cap["payload"])
        (out / "captures" / f"{run_id}_r{r}.json").write_text(json.dumps(trial, indent=2) + "\n")
        trials.append(trial)
        print(
            f"  {run_id} r{r}: class={err} aa={trial['aa']} crc={trial['crc']} "
            f"match={trial['payload_match']} rms={trial['rms']:.3f}"
        )

    # Aggregate best-of / any-pass for matrix cell
    return {
        "run_id": run_id,
        "amp": amp,
        "cfo_hz": cfo_hz,
        "delay_s": delay_s,
        "conjugate_tx": conjugate,
        "rx_mhz": rx_mhz,
        "aa": any(t["aa"] for t in trials),
        "pdu": any(t["pdu"] for t in trials),
        "crc": any(t["crc"] for t in trials),
        "payload": any(t["payload_match"] for t in trials),
        "cfo_est_mean": float(
            sum(t["cfo_est"] for t in trials if t["cfo_est"] is not None)
            / max(1, sum(1 for t in trials if t["cfo_est"] is not None))
        )
        if any(t["cfo_est"] is not None for t in trials)
        else None,
        "rms_mean": float(sum(t["rms"] for t in trials) / len(trials)),
        "n_crc": sum(1 for t in trials if t["crc"]),
        "n_aa": sum(1 for t in trials if t["aa"]),
        "n_empty": sum(1 for t in trials if t["error_class"] == "empty_capture"),
        "trials": trials,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tx-port", default="/dev/ttyACM2")
    ap.add_argument("--rx-port", default="/dev/ttyACM0")
    ap.add_argument("--rx-mhz", type=int, default=2412)
    ap.add_argument("--hold-ms", type=int, default=600)
    ap.add_argument("--reps", type=int, default=3)
    ap.add_argument("--quick", action="store_true")
    ap.add_argument("--out", type=Path, default=None)
    args = ap.parse_args()

    stamp = utc_now()
    out = args.out or (EVIDENCE / "robustness" / f"matrix_{stamp}")
    for sub in ("captures", "tx_vectors", "summary"):
        (out / sub).mkdir(parents=True, exist_ok=True)

    reps = 1 if args.quick else args.reps
    conditions = [
        ("nominal", dict(amp=400, cfo_hz=0.0, delay_s=0.10, conjugate=False)),
        ("amp300", dict(amp=300, cfo_hz=0.0, delay_s=0.10, conjugate=False)),
        ("amp200", dict(amp=200, cfo_hz=0.0, delay_s=0.10, conjugate=False)),
        ("amp100", dict(amp=100, cfo_hz=0.0, delay_s=0.10, conjugate=False)),
        ("amp500", dict(amp=500, cfo_hz=0.0, delay_s=0.10, conjugate=False)),
        ("cfo_p5k", dict(amp=400, cfo_hz=5e3, delay_s=0.10, conjugate=False)),
        ("cfo_m5k", dict(amp=400, cfo_hz=-5e3, delay_s=0.10, conjugate=False)),
        ("cfo_p20k", dict(amp=400, cfo_hz=20e3, delay_s=0.10, conjugate=False)),
        ("cfo_m20k", dict(amp=400, cfo_hz=-20e3, delay_s=0.10, conjugate=False)),
        ("delay80", dict(amp=400, cfo_hz=0.0, delay_s=0.08, conjugate=False)),
        ("delay200", dict(amp=400, cfo_hz=0.0, delay_s=0.20, conjugate=False)),
        ("delay50", dict(amp=400, cfo_hz=0.0, delay_s=0.05, conjugate=False)),
        ("tx_conj", dict(amp=400, cfo_hz=0.0, delay_s=0.10, conjugate=True)),
    ]
    if args.quick:
        conditions = [c for c in conditions if c[0] in ("nominal", "amp200", "cfo_p5k", "delay200")]

    tx = NcoIqTx(args.tx_port)
    rx = SerialLabRx(args.rx_port, boot_timeout=60.0)
    tv_cache: dict = {}
    matrix = []
    try:
        print("TX", tx.info())
        print("RX", rx.cfg(CAP_N, CAP_RATE, args.rx_mhz))
        for name, kw in conditions:
            print(f"=== {name} ===")
            cell = run_condition(
                tx,
                rx,
                out,
                tv_cache,
                run_id=name,
                hold_ms=args.hold_ms,
                rx_mhz=args.rx_mhz,
                reps=reps,
                **kw,
            )
            matrix.append(cell)
        tx.stop()
    finally:
        try:
            tx.close()
        except Exception:
            pass
        try:
            rx.close()
        except Exception:
            pass

    # Compact markdown-like matrix rows
    table = []
    for c in matrix:
        table.append(
            {
                "condition": c["run_id"],
                "AA": c["aa"],
                "PDU": c["pdu"],
                "CRC": c["crc"],
                "Payload": c["payload"],
                "CFO_est": c["cfo_est_mean"],
                "RMS": c["rms_mean"],
                "n_crc": c["n_crc"],
                "n_aa": c["n_aa"],
            }
        )

    # Failure boundary: lowest amp with CRC in any trial, first amp without
    amp_rows = [c for c in matrix if c["run_id"].startswith("amp") or c["run_id"] == "nominal"]
    report = {
        "phase": "13B_13D",
        "started": stamp,
        "rx_mhz": args.rx_mhz,
        "attenuation_note": (
            "No calibrated RF attenuator / distance meter in this run. "
            "Amplitude axis is TX IQ10 digital amplitude only — not dBm."
        ),
        "matrix": table,
        "cells": matrix,
        "gate_13B": {
            "pass": any(c["run_id"] == "nominal" and c["crc"] for c in matrix)
            and any(not c["crc"] for c in matrix if c["run_id"] in ("amp100", "amp200", "tx_conj")),
            "note": "Nominal CRC + at least one stressed condition fails or is characterized",
        },
        "gate_13D": {
            "pass": any(c["crc"] for c in matrix if c["run_id"] in ("cfo_p5k", "cfo_m5k", "nominal"))
            and any(c["run_id"] == "tx_conj" for c in matrix),
            "note": "CFO/amp/timing/IQ-conjugate conditions exercised",
        },
    }
    (out / "summary" / "ROBUSTNESS.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(table, indent=2))
    print("Gates", report["gate_13B"], report["gate_13D"])
    print("Evidence:", out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
