#!/usr/bin/env python3
"""A-2026-134 Phase 2G stimulus audit — small WSDCGQ unicast verification.

Does NOT run a 200-dump Phase-2G campaign. Disables zigbee.0 briefly, sends a
modest number of AF.DataRequest unicasts, logs SREQ + AF.DataConfirm, optionally
takes a few CAP16 apertures under a new evidence directory.

Example:
  .venv-lab/bin/python host/analyzer/tests/live_a134_phase2g_unicast_verify.py \\
      --dst-short 0x6DE4 --requests 40 --cap16-dumps 4
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "host/analyzer"), str(ROOT / "host/analyzer/tests")]

from cap16_raw_format import write_raw_pair  # noqa: E402
from live_a134_phase2g_duty import PAYLOAD, GEOMETRY  # noqa: E402
from live_a134_phase2i_slzb_stimulus import LabRx, zigbee_enable  # noqa: E402

OUT = ROOT / "docs/evidence/phase18-a134-slzb-iq/phase2g-stimulus-audit"
SLZB_DEFAULT = "socket://192.168.178.133:6638"
IOB = "http://192.168.178.113:8087"
WSDCGQ_IEEE = "0x00158d0005447a81"


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S.%fZ")


def iob_get(path: str) -> dict:
    with urllib.request.urlopen(f"{IOB}/get/{path}", timeout=5) as r:
        return json.loads(r.read().decode())


async def run_unicast(
    slzb: str,
    *,
    dst_short: int,
    dst_endpoint: int,
    n_req: int,
    sleep_s: float,
    tx_power_value: int,
    confirm_timeout_s: float,
) -> dict:
    from zigpy_znp.api import ZNP
    from zigpy_znp.commands.af import AF, LatencyReq, TransmitOptions
    from zigpy_znp.commands.sys import SYS
    from zigpy_znp.config import CONFIG_SCHEMA
    import zigpy_znp.types as t

    stats: dict = {
        "dst_short": f"0x{dst_short:04X}",
        "dst_endpoint": dst_endpoint,
        "requests": n_req,
        "tx_ok": 0,
        "tx_fail": 0,
        "data_confirm_ok": 0,
        "data_confirm_fail": 0,
        "data_confirm_timeout": 0,
        "data_confirm_statuses": [],
        "sreq_statuses": [],
        "tx_power_req_value": tx_power_value,
        "tx_power_absolute_dbm": "UNKNOWN",
    }
    znp = ZNP(CONFIG_SCHEMA({"device": {"path": slzb}}))
    await znp.connect()
    await znp.load_network_info()
    stats["network"] = {
        "channel": int(znp.network_info.channel),
        "pan_id": int(znp.network_info.pan_id),
        "ieee": str(znp.node_info.ieee),
        "nominal_center_mhz": 2405 + 5 * (int(znp.network_info.channel) - 11),
    }
    try:
        rsp = await znp.request(SYS.SetTxPower.Req(TXPower=tx_power_value))
        stats["tx_power_rsp_StatusOrPower"] = int(rsp.StatusOrPower)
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

    t0 = time.time()
    for i in range(n_req):
        tsn = i & 0xFF
        confirm_fut = znp.wait_for_response(AF.DataConfirm.Callback(partial=True, TSN=tsn))
        try:
            sreq = await znp.request(
                AF.DataRequest.Req(
                    DstAddr=t.NWK(dst_short & 0xFFFF),
                    DstEndpoint=dst_endpoint,
                    SrcEndpoint=1,
                    ClusterId=t.ClusterId(0x0006),
                    TSN=tsn,
                    Options=TransmitOptions.NONE,
                    Radius=3,
                    Data=PAYLOAD,
                )
            )
            st = int(getattr(sreq, "Status", 0))
            stats["sreq_statuses"].append({"tsn": tsn, "status": st})
            if st == 0:
                stats["tx_ok"] += 1
            else:
                stats["tx_fail"] += 1
        except Exception as e:
            stats["tx_fail"] += 1
            stats["sreq_statuses"].append({"tsn": tsn, "error": f"{type(e).__name__}: {e}"})
            confirm_fut.cancel()
            await asyncio.sleep(sleep_s)
            continue
        try:
            conf = await asyncio.wait_for(confirm_fut, timeout=confirm_timeout_s)
            cst = int(conf.Status)
            stats["data_confirm_statuses"].append({"tsn": tsn, "status": cst})
            if cst == 0:
                stats["data_confirm_ok"] += 1
            else:
                stats["data_confirm_fail"] += 1
        except Exception:
            stats["data_confirm_timeout"] += 1
            confirm_fut.cancel()
        await asyncio.sleep(sleep_s)
    stats["elapsed_s"] = time.time() - t0
    await znp.disconnect()
    return stats


def maybe_cap16(rx_port: str, n_dumps: int, lo: int, n: int, rate: int, flood_note: dict) -> list[dict]:
    if n_dumps <= 0:
        return []
    rx = LabRx(rx_port, boot_timeout=90)
    rows = []
    try:
        for i in range(n_dumps):
            header, payload, stamps = rx.cap16(n, rate, lo)
            if not header.startswith("DATA ") or len(payload) != n * 2:
                raise RuntimeError(f"bad CAP16: {header!r}")
            ts = utc_now()
            name = f"P2G_UCAST_LO{lo}_RATE{rate}_n{n}_{ts}.bin"
            meta = write_raw_pair(
                OUT / "raw" / name,
                payload,
                {
                    "capture_type": "TX_UNICAST_VERIFY",
                    "phase": "2G-stimulus-audit",
                    "audit_id": "A-2026-134",
                    "lo_mhz": lo,
                    "header": header,
                    "seq": i,
                    "timestamp": ts,
                    "source": "serial_cap16",
                    "device": "esp32s3-88",
                    "geometry": GEOMETRY,
                    "stamps": stamps,
                    "stimulus": flood_note,
                },
                sample_count=n,
                rate_code=rate,
                device="esp32s3-88",
                device_port=rx.ser.port,
            )
            if not meta["format_check"]["ok"]:
                raise RuntimeError(f"format_check failed: {meta['format_check']}")
            rows.append({"file": name, "format_ok": True, "rail": meta["format_check"]["rail"]})
            print(f"CAP16 {i+1}/{n_dumps} {name} rail={meta['format_check']['rail']}")
    finally:
        rx.close()
    return rows


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--slzb", default=SLZB_DEFAULT)
    ap.add_argument("--dst-short", required=True, help="e.g. 0x6DE4")
    ap.add_argument("--dst-endpoint", type=lambda x: int(x, 0), default=1)
    ap.add_argument("--requests", type=int, default=40)
    ap.add_argument("--sleep", type=float, default=0.05)
    ap.add_argument("--tx-power-value", type=int, default=5)
    ap.add_argument("--confirm-timeout", type=float, default=2.0)
    ap.add_argument("--rx", default="/dev/ttyACM0")
    ap.add_argument("--cap16-dumps", type=int, default=0, help="optional small CAP16 count; 0=skip")
    ap.add_argument("--lo", type=int, default=2403)
    ap.add_argument("--n", type=int, default=16380)
    ap.add_argument("--rate", type=int, default=6)
    ap.add_argument("--skip-zigbee-toggle", action="store_true")
    args = ap.parse_args()

    dst = int(args.dst_short, 0)
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "raw").mkdir(exist_ok=True)
    (OUT / "summaries").mkdir(exist_ok=True)
    (OUT / "logs").mkdir(exist_ok=True)

    pre = {
        "utc": utc_now(),
        "wsdcgq_ieee": WSDCGQ_IEEE,
        "dst_short": f"0x{dst:04X}",
        "zigbee_connection": iob_get("zigbee.0.info.connection").get("val"),
        "wsdcgq_available": iob_get("zigbee.0.00158d0005447a81.available").get("val"),
        "wsdcgq_lqi": iob_get("zigbee.0.00158d0005447a81.link_quality").get("val"),
    }
    print("pre", json.dumps(pre))

    toggle = None
    report: dict = {"pre": pre, "unicast": None, "cap16": [], "verdict": {}}
    try:
        if not args.skip_zigbee_toggle:
            print("disabling zigbee.0 …")
            toggle = {"disable": zigbee_enable(False)}
            time.sleep(2.0)
        stats = asyncio.run(
            run_unicast(
                args.slzb,
                dst_short=dst,
                dst_endpoint=args.dst_endpoint,
                n_req=args.requests,
                sleep_s=args.sleep,
                tx_power_value=args.tx_power_value,
                confirm_timeout_s=args.confirm_timeout,
            )
        )
        report["unicast"] = stats
        print("unicast", json.dumps({k: stats[k] for k in stats if k not in ("data_confirm_statuses", "sreq_statuses")}, indent=2))

        # Only spend CAP16 if SREQ path looks alive; DataConfirm may still fail for sleepy ED.
        if args.cap16_dumps > 0 and stats.get("tx_ok", 0) > 0:
            # CAP16 while still holding ZNP exclusive — but run_unicast already disconnected.
            # Re-open a short concurrent flood is out of scope; capture ambient/post-stimulus only if requested.
            # For true concurrent apertures we'd need overlapping flood; keep optional dumps as
            # format-gated samples tagged unicast-verify (NOT claimed as RF proof).
            report["cap16"] = maybe_cap16(
                args.rx,
                args.cap16_dumps,
                args.lo,
                args.n,
                args.rate,
                {
                    "note": "CAP16 after unicast burst (not overlapping); not RF proof",
                    "dst_short": stats.get("dst_short"),
                    "tx_ok": stats.get("tx_ok"),
                    "data_confirm_ok": stats.get("data_confirm_ok"),
                },
            )
        elif args.cap16_dumps > 0:
            report["cap16_skipped"] = "tx_ok=0 — no CAP16 investment"
    except Exception as e:
        report["error"] = f"{type(e).__name__}: {e}"
        print("ERROR", report["error"])
    finally:
        if not args.skip_zigbee_toggle:
            try:
                print("re-enabling zigbee.0 …")
                en = zigbee_enable(True)
                if toggle is None:
                    toggle = {}
                toggle["enable"] = en
            except Exception as e:
                report["WARNING"] = f"zigbee.0 re-enable failed: {e}"
        report["toggle"] = toggle

    uc = report.get("unicast") or {}
    dc_ok = int(uc.get("data_confirm_ok") or 0)
    tx_ok = int(uc.get("tx_ok") or 0)
    if report.get("error"):
        verdict = "NOT_VERIFIED"
        ack = "UNKNOWN"
    elif dc_ok > 0:
        verdict = "PASS"
        ack = "PASS"  # DataConfirm SUCCESS — stack-level delivery confirm (MAC path succeeded)
    elif tx_ok > 0 and dc_ok == 0:
        verdict = "NOT_VERIFIED"
        ack = "FAIL"  # SREQ accepted but no DataConfirm SUCCESS (sleepy ED / no MAC delivery proof)
    else:
        verdict = "NOT_VERIFIED"
        ack = "FAIL"
    report["verdict"] = {
        "UNICAST_STIMULUS": verdict,
        "UNICAST_ACK_EVIDENCE": ack,
        "note": (
            "DataConfirm SUCCESS is stronger than SREQ tx_ok, but still not absolute RF spectrum proof. "
            "Broadcast Phase-2G tx_ok remains non-ACK."
        ),
    }
    outp = OUT / "summaries" / "unicast_verify_latest.json"
    outp.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps({"wrote": str(outp), "verdict": report["verdict"]}, indent=2))
    return 0 if verdict == "PASS" else 2


if __name__ == "__main__":
    raise SystemExit(main())
