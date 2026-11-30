#!/usr/bin/env python3
"""Dense ambient hunt at one ADV LO (Phase-6 style), blind decode only."""
from __future__ import annotations

import argparse
import hashlib
import json
import time
from datetime import datetime, timezone
from pathlib import Path

from paths import EVIDENCE, ensure_paths

ensure_paths()
from nco_iq_loopback import NcoIqTx, SerialLabRx  # noqa: E402
from txcap import CAP_HZ, CAP_N, CAP_RATE  # noqa: E402
from blind_decode import blind_decode_cap16, peak_rms  # noqa: E402
from demod_rf import gfsk_energy_stats  # noqa: E402


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rx-port", default="/dev/ttyACM0")
    ap.add_argument("--tx-port", default="/dev/ttyACM2")
    ap.add_argument("--mhz", type=int, default=2402)
    ap.add_argument("--n", type=int, default=300)
    ap.add_argument("--out", type=Path, default=None)
    args = ap.parse_args()

    stamp = utc_now()
    out = args.out or (EVIDENCE / "ambient" / f"dense_{args.mhz}_{stamp}")
    (out / "captures").mkdir(parents=True, exist_ok=True)
    (out / "summary").mkdir(parents=True, exist_ok=True)

    try:
        tx = NcoIqTx(args.tx_port)
        print("TX STOP", tx.stop())
        tx.close()
    except Exception as e:
        print("TX stop:", e)

    rx = SerialLabRx(args.rx_port, boot_timeout=60.0)
    rows = []
    aa_hits = []
    crc_hits = []
    try:
        print("CFG", rx.cfg(CAP_N, CAP_RATE, args.mhz))
        time.sleep(0.3)
        for i in range(args.n):
            header, payload = rx.cap16(CAP_N, CAP_RATE)
            energy = gfsk_energy_stats(payload, CAP_HZ)
            peaks = peak_rms(payload)
            dec = blind_decode_cap16(payload, CAP_HZ)
            row = {
                "i": i,
                "sha256": hashlib.sha256(payload).hexdigest(),
                "rms": energy["complex_rms"],
                "peak": peaks["peak"],
                "aa": dec.aa_found,
                "crc_ok": dec.crc_ok,
                "w": dec.whitening_status,
                "c": dec.crcinit_status,
                "ch": dec.channel_index,
                "payload": dec.payload_hex,
                "note": dec.note,
            }
            rows.append(row)
            if dec.aa_found or dec.crc_ok or energy["complex_rms"] >= 0.05:
                tag = f"D{i:03d}"
                (out / "captures" / f"{tag}.cap16").write_bytes(payload)
                (out / "captures" / f"{tag}.json").write_text(json.dumps(row, indent=2) + "\n")
            if dec.aa_found:
                aa_hits.append(i)
                print(f"  AA hit i={i} rms={row['rms']:.3f} crc={dec.crc_ok} {dec.note}")
            if dec.crc_ok:
                crc_hits.append(i)
            if i % 50 == 0:
                print(f"  progress i={i} aa={len(aa_hits)} crc={len(crc_hits)} rms={row['rms']:.3f}")
    finally:
        rx.close()

    report = {
        "phase": "13E_dense",
        "started": stamp,
        "mhz": args.mhz,
        "n": args.n,
        "n_aa": len(aa_hits),
        "n_crc": len(crc_hits),
        "aa_hits": aa_hits,
        "crc_hits": crc_hits,
        "n_energetic": sum(1 for r in rows if r["rms"] >= 0.05),
        "rows_compact": rows,
    }
    (out / "summary" / "DENSE.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps({k: report[k] for k in ("n", "n_aa", "n_crc", "n_energetic")}, indent=2))
    print("Evidence:", out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
