#!/usr/bin/env python3
"""A-2026-134 Phase 2G — dimensioned SLZB duty test (payload 100 B, ≥200 TX dumps).

Uses LabRx open pattern from phase2i (115200, no DTR reset). All dumps go through
cap16_raw_format.write_raw_pair (format + format_check required).

Example:
  .venv-lab/bin/python host/analyzer/tests/live_a134_phase2g_duty.py \\
      --rx /dev/ttyACM0 --lo 2403 --n 16380 --tx-dumps 200 --idle-dumps 100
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
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "host/analyzer"), str(ROOT / "host/analyzer/tests")]

from cap16_raw_format import write_raw_pair  # noqa: E402
from live_a134_phase2i_slzb_stimulus import LabRx  # noqa: E402

OUT = ROOT / "docs/evidence/phase18-a134-slzb-iq/phase2g-duty"
SLZB_DEFAULT = "socket://192.168.178.133:6638"
PAYLOAD = bytes([0xA1, 0x34]) + bytes([0x5A]) * 98  # 100 B
GEOMETRY = {
    "class": "PHYSICALLY_NEARFIELD",
    "operator_confirmed": True,
    "note": ".88/.89 directly adjacent to SLZB-06 (Phase 2F addendum geometry)",
}


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S.%fZ")


async def znp_flood(
    path: str,
    stop_evt: asyncio.Event,
    stats: dict,
    payload: bytes,
    *,
    tx_power_dbm: int,
    sleep_s: float,
    dst_short: int | None = None,
    dst_endpoint: int = 0xFF,
    wait_data_confirm: bool = False,
    data_confirm_timeout_s: float = 2.0,
) -> None:
    """AF.DataRequest flood.

    Default destination 0xFFFF is NWK broadcast (no MAC-ACK expected).
    ``tx_ok`` counts SREQ Status=SUCCESS accepts only — NOT MAC-ACK / NOT RF proof.
    Optional ``dst_short`` selects unicast; optional DataConfirm capture is separate.
    """
    from zigpy_znp.api import ZNP
    from zigpy_znp.commands.af import AF, LatencyReq, TransmitOptions
    from zigpy_znp.commands.sys import SYS
    from zigpy_znp.config import CONFIG_SCHEMA
    import zigpy_znp.types as t

    znp = ZNP(CONFIG_SCHEMA({"device": {"path": path}}))
    await znp.connect()
    await znp.load_network_info()
    ch = int(znp.network_info.channel)
    dst = 0xFFFF if dst_short is None else (int(dst_short) & 0xFFFF)
    ep = 0xFF if dst_short is None else int(dst_endpoint)
    mode = "broadcast" if dst_short is None else "unicast"
    stats["network"] = {
        "channel": ch,
        "pan_id": int(znp.network_info.pan_id),
        "nominal_center_mhz": 2405 + 5 * (ch - 11),
        "ieee": str(znp.node_info.ieee),
    }
    stats["stimulus"] = {
        "mode": mode,
        "dst_short": f"0x{dst:04X}",
        "dst_endpoint": ep,
        "options": "TransmitOptions.NONE",
        "tx_ok_meaning": "AF.DataRequest SREQ Status=SUCCESS (stack accepted)",
        "tx_ok_proves_mac_ack": False,
        "tx_ok_proves_rf": False,
        "broadcast_mac_ack": "NOT_APPLICABLE" if mode == "broadcast" else "EXPECTED_IF_PEER_RX",
    }
    try:
        # zigpy_znp documents TXPower as requested dBm; StatusOrPower is ambiguous
        # (Z-Stack 3.30+: status; older: applied power). Do not equate rsp with RF dBm.
        rsp = await znp.request(SYS.SetTxPower.Req(TXPower=tx_power_dbm))
        stats["tx_power_req_value"] = tx_power_dbm
        stats["tx_power_req_label"] = "SYS.SetTxPower.Req(TXPower=…) — API units documented as dBm"
        stats["tx_power_rsp_StatusOrPower"] = int(rsp.StatusOrPower)
        stats["tx_power_absolute_dbm"] = "UNKNOWN"
    except Exception as e:
        stats["tx_power_error"] = f"{type(e).__name__}: {e}"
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
    stats["data_confirm_ok"] = 0
    stats["data_confirm_fail"] = 0
    stats["data_confirm_timeout"] = 0
    stats["data_confirm_statuses"] = []
    stats["request_sleep_s"] = sleep_s
    stats["payload_bytes"] = len(payload)
    i = 0
    t0 = time.time()
    while not stop_evt.is_set():
        tsn = i & 0xFF
        try:
            confirm_fut = None
            if wait_data_confirm:
                confirm_fut = znp.wait_for_response(
                    AF.DataConfirm.Callback(partial=True, TSN=tsn)
                )
            await znp.request(
                AF.DataRequest.Req(
                    DstAddr=t.NWK(dst),
                    DstEndpoint=ep,
                    SrcEndpoint=1,
                    ClusterId=t.ClusterId(0x0006),
                    TSN=tsn,
                    Options=TransmitOptions.NONE,
                    Radius=3,
                    Data=payload,
                )
            )
            stats["tx_ok"] += 1
            if confirm_fut is not None:
                try:
                    conf = await asyncio.wait_for(confirm_fut, timeout=data_confirm_timeout_s)
                    st = int(conf.Status)
                    stats["data_confirm_statuses"].append({"tsn": tsn, "status": st})
                    if st == 0:
                        stats["data_confirm_ok"] += 1
                    else:
                        stats["data_confirm_fail"] += 1
                except Exception:
                    stats["data_confirm_timeout"] += 1
                    confirm_fut.cancel()
        except Exception:
            stats["tx_fail"] += 1
        i += 1
        stats["elapsed_s"] = time.time() - t0
        await asyncio.sleep(sleep_s)
    stats["elapsed_s"] = time.time() - t0
    await znp.disconnect()


def start_flood(
    slzb: str,
    tx_power_dbm: int,
    sleep_s: float,
    *,
    dst_short: int | None = None,
    dst_endpoint: int = 0xFF,
    wait_data_confirm: bool = False,
) -> tuple[threading.Event, dict, threading.Thread]:
    stop = threading.Event()
    stats: dict = {}

    def run():
        loop = asyncio.new_event_loop()
        stop_evt = asyncio.Event()

        async def runner():
            try:
                task = asyncio.create_task(
                    znp_flood(
                        slzb,
                        stop_evt,
                        stats,
                        PAYLOAD,
                        tx_power_dbm=tx_power_dbm,
                        sleep_s=sleep_s,
                        dst_short=dst_short,
                        dst_endpoint=dst_endpoint,
                        wait_data_confirm=wait_data_confirm,
                    )
                )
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


def save_dump(rx: LabRx, *, kind: str, lo: int, n: int, rate: int, seq: int, extra: dict) -> dict:
    header, payload, stamps = rx.cap16(n, rate, lo)
    if not header.startswith("DATA ") or len(payload) != n * 2:
        raise RuntimeError(f"bad capture {kind}#{seq}: {header!r} len={len(payload)}")
    sha = hashlib.sha256(payload).hexdigest()
    ts = utc_now()
    name = f"P2G_{kind}_LO{lo}_RATE{rate}_n{n}_{ts}_{sha[:12]}.bin"
    meta = write_raw_pair(
        OUT / "raw" / name,
        payload,
        {
            "capture_type": kind,
            "phase": "2G",
            "audit_id": "A-2026-134",
            "lo_mhz": lo,
            "header": header,
            "seq": seq,
            "timestamp": ts,
            "source": "serial_cap16",
            "device": "esp32s3-88",
            "geometry": GEOMETRY,
            "stamps": stamps,
            **extra,
        },
        sample_count=n,
        rate_code=rate,
        device="esp32s3-88",
        device_port=rx.ser.port,
    )
    if not meta["format_check"]["ok"]:
        raise RuntimeError(f"format_check failed: {meta['format_check']}")
    return {
        "kind": kind,
        "file": name,
        "sha256": sha,
        "format_ok": True,
        "rail": meta["format_check"]["rail"],
        "clip_frac": meta["format_check"].get("clip_frac"),
        "header": header,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rx", default="/dev/ttyACM0")
    ap.add_argument("--slzb", default=SLZB_DEFAULT)
    ap.add_argument("--lo", type=int, required=False, default=2403)
    ap.add_argument("--n", type=int, default=16380)
    ap.add_argument("--rate", type=int, default=6)
    ap.add_argument("--tx-dumps", type=int, default=200)
    ap.add_argument("--idle-dumps", type=int, default=100)
    ap.add_argument(
        "--tx-power-dbm",
        type=int,
        default=5,
        help="SYS.SetTxPower TXPower request value (API documents dBm; absolute RF dBm remains UNKNOWN until proven)",
    )
    ap.add_argument("--flood-sleep", type=float, default=0.01, help="seconds between AF.DataRequest")
    ap.add_argument(
        "--dst-short",
        default=None,
        help="Unicast NWK short address (e.g. 0x6DE4). Default: broadcast 0xFFFF",
    )
    ap.add_argument("--dst-endpoint", type=lambda x: int(x, 0), default=1, help="Unicast DstEndpoint (ignored for broadcast)")
    ap.add_argument(
        "--wait-data-confirm",
        action="store_true",
        help="Also wait for AF.DataConfirm per request (useful for unicast verification)",
    )
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    dst_short = None if args.dst_short in (None, "", "broadcast", "0xFFFF", "0xffff") else int(args.dst_short, 0)

    if args.n > 16380:
        print(json.dumps({"error": "N>16380 not supported on CAP16 DUMP_CTRL path"}))
        return 2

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
        "tx_power_req_value": args.tx_power_dbm,
        "tx_power_absolute_dbm": "UNKNOWN",
        "flood_sleep_s": args.flood_sleep,
        "dst_short": None if dst_short is None else f"0x{dst_short:04X}",
        "dst_mode": "broadcast" if dst_short is None else "unicast",
        "wait_data_confirm": bool(args.wait_data_confirm),
        "geometry": GEOMETRY,
        "format_contract": "docs/CAP16-RAW-FORMAT.md",
        "order": "IDLE first (no flood), then concurrent flood + TX dumps",
        "stimulus_note": "tx_ok = AF.DataRequest SREQ accept only; broadcast has no MAC-ACK",
    }
    tag = f"lo{args.lo}"
    (OUT / "summaries" / f"phase2g_plan_{tag}.json").write_text(json.dumps(plan, indent=2) + "\n")
    if args.dry_run:
        print(json.dumps({"dry_run": True, **plan}, indent=2))
        return 0

    rx = LabRx(args.rx, boot_timeout=90)
    rows = []
    try:
        print(f"=== IDLE LO{args.lo} n={args.n} ===")
        for i in range(args.idle_dumps):
            row = save_dump(rx, kind="IDLE", lo=args.lo, n=args.n, rate=args.rate, seq=i, extra={})
            rows.append(row)
            print(f"IDLE {i+1}/{args.idle_dumps} rail={row['rail']} {row['file'][:48]}")

        stop, stats, th = start_flood(
            args.slzb,
            args.tx_power_dbm,
            args.flood_sleep,
            dst_short=dst_short,
            dst_endpoint=args.dst_endpoint,
            wait_data_confirm=bool(args.wait_data_confirm),
        )
        if stats.get("connect_error") or not stats.get("network"):
            print(json.dumps({"error": "slzb_flood_failed", "stats": stats}, indent=2))
            stop.set()
            th.join(timeout=5)
            return 2

        print(
            "flood network",
            stats.get("network"),
            "stimulus",
            stats.get("stimulus"),
            "tx_power_StatusOrPower",
            stats.get("tx_power_rsp_StatusOrPower"),
        )
        time.sleep(0.5)
        t_flood0 = time.time()
        print(f"=== TX LO{args.lo} concurrent flood ===")
        for i in range(args.tx_dumps):
            row = save_dump(
                rx,
                kind="TX",
                lo=args.lo,
                n=args.n,
                rate=args.rate,
                seq=i,
                extra={
                    "tx_ok_so_far": stats.get("tx_ok"),
                    "tx_fail_so_far": stats.get("tx_fail"),
                    "payload_len": len(PAYLOAD),
                    "flood_sleep_s": args.flood_sleep,
                },
            )
            rows.append(row)
            print(
                f"TX {i+1}/{args.tx_dumps} rail={row['rail']} "
                f"tx_ok={stats.get('tx_ok')} fail={stats.get('tx_fail')}"
            )

        stop.set()
        th.join(timeout=60)
        flood_s = time.time() - t_flood0
        accepts = stats.get("tx_ok") or 0
        accepts_per_s = accepts / max(flood_s, 1e-9)
        # Zigbee O-QPSK airtime INFERENCE only (not measured on-air)
        # rough: 100 B payload + headers ~120 B → ~3.8 ms @ 250 kb/s PHY; unknown CSMA
        airtime_ms_hyp = 1.2  # lower bound prior addendum
        airtime_ms_hyp2 = 3.2
        est_duty_lo = (accepts_per_s * airtime_ms_hyp / 1000.0)
        est_duty_hi = (accepts_per_s * airtime_ms_hyp2 / 1000.0)
        summary = {
            "utc": utc_now(),
            "plan": plan,
            "flood": {
                **stats,
                "capture_window_s": flood_s,
                "accepts_per_s": accepts_per_s,
                "estimated_duty_fraction": {
                    "class": "INFERENCE",
                    "low": est_duty_lo,
                    "high": est_duty_hi,
                    "note": "tx_ok≠on-air frames; airtime 1.2–3.2 ms/frame from prior addendum hypothesis",
                },
            },
            "captures": rows,
            "rail_frac": sum(1 for r in rows if r["rail"]) / max(len(rows), 1),
            "format_ok_frac": sum(1 for r in rows if r["format_ok"]) / max(len(rows), 1),
            "geometry": GEOMETRY,
        }
        outp = OUT / "summaries" / f"phase2g_latest_lo{args.lo}.json"
        outp.write_text(json.dumps(summary, indent=2) + "\n")
        (OUT / "summaries" / "phase2g_latest.json").write_text(json.dumps(summary, indent=2) + "\n")
        print(json.dumps({"wrote": str(outp), "flood": summary["flood"]}, indent=2))
        return 0
    finally:
        rx.close()


if __name__ == "__main__":
    raise SystemExit(main())
