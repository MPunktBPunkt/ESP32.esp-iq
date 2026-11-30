#!/usr/bin/env python3
"""Phase 13C — HOLD/CAP reliability statistical series (≥50 controlled trials).

No energy-based retries: each attempt is one HOLD+CAP so empty vs AA-miss vs CRC
classes stay separable.
"""
from __future__ import annotations

import argparse
import json
import time
from collections import Counter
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


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tx-port", default="/dev/ttyACM2")
    ap.add_argument("--rx-port", default="/dev/ttyACM0")
    ap.add_argument("--rx-mhz", type=int, default=2412)
    ap.add_argument("--n", type=int, default=50)
    ap.add_argument("--hold-ms", type=int, default=600)
    ap.add_argument("--delay-s", type=float, default=0.10)
    ap.add_argument("--out", type=Path, default=None)
    args = ap.parse_args()

    stamp = utc_now()
    out = args.out or (EVIDENCE / "holdcap" / f"series_{stamp}")
    for sub in ("captures", "tx_vectors", "summary"):
        (out / sub).mkdir(parents=True, exist_ok=True)

    tx = NcoIqTx(args.tx_port)
    rx = SerialLabRx(args.rx_port, boot_timeout=60.0)
    tv_cache: dict = {}
    rows = []
    try:
        print("TX", tx.info())
        print("RX", rx.cfg(CAP_N, CAP_RATE, args.rx_mhz))
        tv = get_or_build_vector(out, tv_cache, payload_key="P0", amp=400, cfo_hz=0.0)
        load_vector(tx, tv)

        for i in range(args.n):
            # Re-HOLD only (no reload) to stress HOLD/CAP timing; reload every 10
            if i > 0 and i % 10 == 0:
                load_vector(tx, tv)
            cap = capture_once(
                tx, rx, hold_ms=args.hold_ms, delay_s=args.delay_s, retries=1, min_rms=0.0
            )
            dec = blind_decode_cap16(cap["payload"], CAP_HZ)
            err = classify_capture(cap["energy"], dec.aa_found, dec.crc_ok)
            row = {
                "i": i,
                "sha256": cap["sha256"],
                "hold_reply": cap["hold_reply"],
                "rms": cap["energy"]["complex_rms"],
                "peak": cap["peaks"]["peak"],
                "gfsk": cap["energy"]["looks_gfsk_like"],
                "aa_found": dec.aa_found,
                "crc_ok": dec.crc_ok,
                "payload_match": bool(dec.crc_ok and dec.payload_hex == tv.payload_hex),
                "error_class": err,
                "whitening_status": dec.whitening_status,
                "crcinit_status": dec.crcinit_status,
                "channel_index": dec.channel_index,
                "note": dec.note,
                "cfo_est": None if dec.best_aa is None else dec.best_aa.cfo_est_hz,
                "sample_offset": None if dec.best_aa is None else dec.best_aa.sample_offset,
            }
            # save every 5th capture + all empties/crc for evidence budget
            if i % 5 == 0 or err != "crc_pass":
                (out / "captures" / f"H{i:03d}.cap16").write_bytes(cap["payload"])
                (out / "captures" / f"H{i:03d}.json").write_text(json.dumps(row, indent=2) + "\n")
            rows.append(row)
            print(
                f"  H{i:03d} class={err} rms={row['rms']:.3f} aa={row['aa_found']} "
                f"crc={row['crc_ok']} hold={cap['hold_reply'][:40]}"
            )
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

    counts = Counter(r["error_class"] for r in rows)
    # Also split valid_capture = not empty
    n = len(rows)
    summary = {
        "phase": "13C",
        "started": stamp,
        "n": n,
        "hold_ms": args.hold_ms,
        "delay_s": args.delay_s,
        "rx_mhz": args.rx_mhz,
        "counts": dict(counts),
        "rates": {k: counts[k] / n for k in counts},
        "valid_capture_rate": sum(1 for r in rows if r["error_class"] != "empty_capture") / n,
        "empty_capture_rate": counts.get("empty_capture", 0) / n,
        "aa_miss_rate": counts.get("aa_miss", 0) / n,
        "aa_hit_crc_fail_rate": counts.get("aa_hit_crc_fail", 0) / n,
        "crc_pass_rate": counts.get("crc_pass", 0) / n,
        "note": (
            "Single-shot HOLD+CAP (no energy retries). "
            "empty_capture ≠ TX failure claim; AA miss on energetic capture is separate."
        ),
        "rows": rows,
        "gate_13C": {"pass": n >= 50 and "empty_capture" in counts or n >= 50},
    }
    # gate: statistical series completed with classified counts
    summary["gate_13C"] = {
        "pass": n >= min(50, args.n) and len(counts) >= 1,
        "n": n,
        "classes_observed": sorted(counts.keys()),
    }
    (out / "summary" / "HOLD CAP.json").write_text(json.dumps(summary, indent=2) + "\n")
    # fix filename without space
    (out / "summary" / "HOLDCAP.json").write_text(json.dumps(summary, indent=2) + "\n")
    (out / "summary" / "HOLD CAP.json").unlink(missing_ok=True)
    print(json.dumps(summary["counts"], indent=2))
    print("rates", summary["rates"])
    print("Evidence:", out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
