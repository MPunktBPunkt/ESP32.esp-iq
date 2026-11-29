#!/usr/bin/env python3
"""Minimal IQTX TCP receiver / remote CAP16 host tool."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from iqtx_proto import cmd_cap_and_fetch, cmd_last, cmd_ping, frame_to_iqcap


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--host", default="192.168.178.88")
    ap.add_argument("--port", type=int, default=8745)
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("ping")

    p = sub.add_parser("last", help="fetch last CAP16 via IQTX")
    p.add_argument("--out", required=True, help="output .iqcap path")
    p.add_argument("--raw", help="optional raw CAP16 path")

    p = sub.add_parser("cap", help="CAP then reconnect LAST")
    p.add_argument("--out", required=True)
    p.add_argument("--samples", type=int, default=4096)
    p.add_argument("--rate", type=int, default=0)
    p.add_argument("--freq-mhz", type=int, default=2442)
    p.add_argument("--raw", help="optional raw CAP16 path")

    args = ap.parse_args()
    if args.cmd == "ping":
        print(cmd_ping(args.host, args.port))
        return 0
    if args.cmd == "last":
        fr = cmd_last(args.host, args.port)
    elif args.cmd == "cap":
        fr = cmd_cap_and_fetch(args.host, args.port, args.samples, args.rate, args.freq_mhz)
    else:
        return 2

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    header = frame_to_iqcap(fr, out, {"host": args.host, "port": args.port})
    if getattr(args, "raw", None):
        Path(args.raw).write_bytes(fr.payload)
    summary = {
        "ok": True,
        "capture_id": fr.capture_id,
        "samples": fr.sample_count,
        "payload_crc32": f"{fr.payload_crc32:08x}",
        "payload_sha256": fr.payload_sha256,
        "iqcap": str(out),
        "header": header,
    }
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as e:  # noqa: BLE001
        print(json.dumps({"ok": False, "error": str(e)}), file=sys.stderr)
        raise SystemExit(1)
