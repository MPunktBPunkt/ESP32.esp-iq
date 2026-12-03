#!/usr/bin/env python3
"""A-2026-134 Phase 2G — dimensioned SLZB duty test (payload 100 B, ≥200 TX dumps).

Runs SLZB flood concurrently with CAP16 captures on current FW aperture
(N=4096 @ rate6 → 256 µs). All new dumps use CAP16 RAW format contract.

  python3 host/analyzer/tests/live_a134_phase2g_duty.py --dry-run
  python3 host/analyzer/tests/live_a134_phase2g_duty.py --rx /dev/ttyACM0 --tx-dumps 200
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "host/analyzer")]

from cap16_raw_format import write_raw_pair  # noqa: E402

OUT = ROOT / "docs/evidence/phase18-a134-slzb-iq/phase2g-duty"
SLZB_DEFAULT = "socket://192.168.178.133:6638"
PAYLOAD = bytes([0xA1, 0x34]) + bytes([0x5A]) * 98  # 100 B


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S.%fZ")


def capture_cap16(ser, n: int, rate: int, lo: int, timeout: float = 8.0) -> tuple[bytes, str]:
    ser.reset_input_buffer()
    ser.write(f"IQ CFG {n} {rate} {lo}\n".encode())
    time.sleep(0.05)
    ser.reset_input_buffer()
    ser.write(f"CAP16 {n} {rate}\n".encode())
    ser.flush()
    t0 = time.time()
    buf = b""
    header = None
    while time.time() - t0 < timeout:
        chunk = ser.read(4096)
        if chunk:
            buf += chunk
            if header is None and b"\n" in buf:
                line, rest = buf.split(b"\n", 1)
                header = line.decode("utf-8", "replace").strip()
                if header.startswith("ERR"):
                    raise RuntimeError(header)
                if not header.startswith("DATA "):
                    buf = rest
                    header = None
                    continue
                samples = int(header.split()[1])
                need = samples * 2
                payload = rest
                while len(payload) < need and time.time() - t0 < timeout:
                    payload += ser.read(need - len(payload))
                if len(payload) < need:
                    raise TimeoutError(f"short payload {len(payload)}/{need}")
                return payload[:need], header
        else:
            time.sleep(0.01)
    raise TimeoutError("CAP16 timeout")


async def znp_flood(path: str, stop_evt: asyncio.Event, stats: dict, payload: bytes) -> None:
    from zigpy_znp.api import ZNP
    from zigpy_znp.commands.af import AF, LatencyReq, TransmitOptions
    from zigpy_znp.config import CONFIG_SCHEMA
    import zigpy_znp.types as t

    znp = ZNP(CONFIG_SCHEMA({"device": {"path": path}}))
    await znp.connect()
    await znp.load_network_info()
    ch = int(znp.network_info.channel)
    stats["network"] = {
        "channel": ch,
        "pan_id": int(znp.network_info.pan_id),
        "nominal_center_mhz": 2405 + 5 * (ch - 11),
    }
    try:
        await znp.request(
            AF.Register.Req(
                Endpoint=1,
                ProfileId=0x0104,
                DeviceId=0x0000,
                DeviceVersion=0,
                LatencyReq=LatencyReq.NoLatencyReqs,
                InputClusters=[],
                OutputClusters=[0x0006],
            )
        )
    except Exception as e:
        stats["register_note"] = str(e)
    stats["tx_ok"] = 0
    stats["tx_fail"] = 0
    i = 0
    while not stop_evt.is_set():
        try:
            await znp.request(
                AF.DataRequest.Req(
                    DstAddr=t.NWK(0xFFFF),
                    DstEndpoint=0xFF,
                    SrcEndpoint=1,
                    ClusterId=t.ClusterId(0x0006),
                    TSN=i & 0xFF,
                    Options=TransmitOptions.NONE,
                    Radius=3,
                    Data=payload,
                )
            )
            stats["tx_ok"] += 1
        except Exception:
            stats["tx_fail"] += 1
        i += 1
        await asyncio.sleep(0.002)
    await znp.disconnect()


def start_flood(slzb: str) -> tuple[threading.Event, dict, threading.Thread]:
    stop = threading.Event()
    stats: dict = {}

    def run():
        loop = asyncio.new_event_loop()
        stop_evt = asyncio.Event()

        async def runner():
            try:
                task = asyncio.create_task(znp_flood(slzb, stop_evt, stats, PAYLOAD))
                while not stop.is_set():
                    await asyncio.sleep(0.05)
                stop_evt.set()
                await task
            except Exception as e:
                stats["connect_error"] = f"{type(e).__name__}: {e}"

        loop.run_until_complete(runner())
        loop.close()

    th = threading.Thread(target=run, daemon=True)
    th.start()
    t0 = time.time()
    while time.time() - t0 < 45:
        if stats.get("network") or stats.get("connect_error"):
            break
        time.sleep(0.1)
    return stop, stats, th


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rx", default="/dev/ttyACM0")
    ap.add_argument("--slzb", default=SLZB_DEFAULT)
    ap.add_argument("--lo", type=int, default=2405)
    ap.add_argument("--n", type=int, default=4096)
    ap.add_argument("--rate", type=int, default=6)
    ap.add_argument("--tx-dumps", type=int, default=200)
    ap.add_argument("--idle-dumps", type=int, default=50)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "raw").mkdir(exist_ok=True)
    (OUT / "summaries").mkdir(exist_ok=True)
    fs = {0: 80e6, 1: 40e6, 6: 16e6}[args.rate]
    plan = {
        "phase": "2G",
        "payload_bytes": len(PAYLOAD),
        "tx_dumps_target": args.tx_dumps,
        "idle_dumps_target": args.idle_dumps,
        "n": args.n,
        "rate": args.rate,
        "aperture_s": args.n / fs,
        "lo": args.lo,
        "format_contract": "docs/CAP16-RAW-FORMAT.md",
    }
    (OUT / "summaries" / "phase2g_plan.json").write_text(json.dumps(plan, indent=2) + "\n")
    if args.dry_run:
        print(json.dumps({"dry_run": True, **plan}, indent=2))
        return 0

    import serial

    ser = serial.Serial(args.rx, 921600, timeout=0.2)
    time.sleep(0.2)

    rows = []
    # IDLE baseline (no flood)
    for i in range(args.idle_dumps):
        payload, header = capture_cap16(ser, args.n, args.rate, args.lo)
        sha = hashlib.sha256(payload).hexdigest()
        ts = utc_now()
        name = f"P2G_IDLE_LO{args.lo}_RATE{args.rate}_n{args.n}_{ts}_{sha[:12]}.bin"
        meta = write_raw_pair(
            OUT / "raw" / name,
            payload,
            {"capture_type": "IDLE", "phase": "2G", "lo_mhz": args.lo, "header": header, "seq": i},
            sample_count=args.n,
            rate_code=args.rate,
            device="esp32s3-88",
            device_port=args.rx,
        )
        rows.append({"kind": "IDLE", "file": name, "sha256": sha, "format_ok": meta["format_check"]["ok"], "rail": meta["format_check"]["rail"]})
        print(f"IDLE {i+1}/{args.idle_dumps} ok={meta['format_check']['ok']}")

    stop, stats, th = start_flood(args.slzb)
    if stats.get("connect_error") or not stats.get("network"):
        print(json.dumps({"error": "slzb_flood_failed", "stats": stats}, indent=2))
        stop.set()
        th.join(timeout=5)
        return 2

    t_flood0 = time.time()
    time.sleep(0.5)  # let accepts start
    for i in range(args.tx_dumps):
        payload, header = capture_cap16(ser, args.n, args.rate, args.lo)
        sha = hashlib.sha256(payload).hexdigest()
        ts = utc_now()
        name = f"P2G_TX_LO{args.lo}_RATE{args.rate}_n{args.n}_{ts}_{sha[:12]}.bin"
        meta = write_raw_pair(
            OUT / "raw" / name,
            payload,
            {
                "capture_type": "TX",
                "phase": "2G",
                "lo_mhz": args.lo,
                "header": header,
                "seq": i,
                "tx_ok_so_far": stats.get("tx_ok"),
                "payload_len": len(PAYLOAD),
            },
            sample_count=args.n,
            rate_code=args.rate,
            device="esp32s3-88",
            device_port=args.rx,
        )
        rows.append({"kind": "TX", "file": name, "sha256": sha, "format_ok": meta["format_check"]["ok"], "rail": meta["format_check"]["rail"]})
        print(f"TX {i+1}/{args.tx_dumps} ok={meta['format_check']['ok']} tx_ok={stats.get('tx_ok')}")

    stop.set()
    th.join(timeout=30)
    flood_s = time.time() - t_flood0
    accepts_per_s = (stats.get("tx_ok") or 0) / max(flood_s, 1e-9)
    summary = {
        "utc": utc_now(),
        "plan": plan,
        "flood": {**stats, "elapsed_s": flood_s, "accepts_per_s": accepts_per_s, "payload_bytes": len(PAYLOAD)},
        "captures": rows,
        "rail_frac": sum(1 for r in rows if r["rail"]) / max(len(rows), 1),
        "format_ok_frac": sum(1 for r in rows if r["format_ok"]) / max(len(rows), 1),
    }
    (OUT / "summaries" / "phase2g_latest.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps({"wrote": str(OUT / "summaries" / "phase2g_latest.json"), "flood": summary["flood"]}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
