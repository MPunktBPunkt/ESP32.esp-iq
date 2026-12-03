#!/usr/bin/env python3
"""A-2026-134 Phase 2G-STIMULUS-CONFIRM — MAC-level TX via AF.DataConfirm.

No CAP16 campaign, no 3B. Proves (or fails to prove) whether CC2652/ZNP
completes MAC TX for broadcast, and probes sleepy unicast + RX path.

Example:
  .venv-lab/bin/python host/analyzer/tests/live_a134_phase2g_confirm.py \\
      --bcast-n 40 --ucast-n 40 --ucast-timeout 90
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

from live_a134_phase2g_duty import PAYLOAD  # noqa: E402
from live_a134_phase2i_slzb_stimulus import zigbee_enable, iob_get  # noqa: E402

OUT = ROOT / "docs/evidence/phase18-a134-slzb-iq/phase2g-duty"
SLZB = "socket://192.168.178.133:6638"
METRICS = "http://192.168.178.133/metrics"
WSDCGQ_NWK = 0x6DE4
WSDCGQ_IEEE = "0x00158d0005447a81"


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S.%fZ")


def smlight_clients() -> int | None:
    try:
        with urllib.request.urlopen(METRICS, timeout=3) as r:
            text = r.read().decode()
        for line in text.splitlines():
            if line.startswith("smlight_socket_clients"):
                return int(float(line.split()[-1]))
    except Exception:
        return None
    return None


def wait_socket_free(timeout_s: float = 60.0, settle_s: float = 12.0) -> dict:
    t0 = time.time()
    last = None
    while time.time() - t0 < timeout_s:
        last = smlight_clients()
        if last == 0:
            time.sleep(settle_s)
            last2 = smlight_clients()
            return {
                "clients": last2,
                "wait_s": time.time() - t0,
                "settle_s": settle_s,
                "ok": last2 == 0,
            }
        time.sleep(0.5)
    return {"clients": last, "wait_s": time.time() - t0, "ok": False}


async def run_confirm_suite(
    *,
    bcast_n: int,
    bcast_sleep: float,
    bcast_timeout: float,
    ucast_n: int,
    ucast_sleep: float,
    ucast_timeout: float,
    tx_power_value: int,
    dst_short: int,
    dst_endpoint: int,
) -> dict:
    from zigpy_znp.api import ZNP
    from zigpy_znp.commands.af import AF, LatencyReq, TransmitOptions
    from zigpy_znp.commands.sys import SYS
    from zigpy_znp.commands.zdo import ZDO
    from zigpy_znp.config import CONFIG_SCHEMA
    import zigpy_znp.types as t

    out: dict = {
        "utc_start": utc_now(),
        "tx_power_req_value": tx_power_value,
        "tx_power_absolute_dbm": "UNKNOWN",
        "broadcast": [],
        "unicast": [],
        "incoming_af": [],
        "incoming_zdo": [],
        "areq_other": [],
        "znp_version": None,
    }

    znp = ZNP(CONFIG_SCHEMA({"device": {"path": SLZB}}))
    await znp.connect()
    await znp.load_network_info()
    out["network"] = {
        "channel": int(znp.network_info.channel),
        "pan_id": int(znp.network_info.pan_id),
        "ieee": str(znp.node_info.ieee),
        "model": str(getattr(znp.node_info, "model", None)),
        "nominal_center_mhz": 2405 + 5 * (int(znp.network_info.channel) - 11),
    }
    try:
        ver = await znp.request(SYS.Version.Req())
        out["znp_version"] = {
            "TransportRev": int(getattr(ver, "TransportRev", -1)),
            "ProductId": int(getattr(ver, "ProductId", -1)),
            "MajorRel": int(getattr(ver, "MajorRel", -1)),
            "MinorRel": int(getattr(ver, "MinorRel", -1)),
            "MaintRel": int(getattr(ver, "MaintRel", -1)),
            "CodeRevision": int(getattr(ver, "CodeRevision", -1))
            if hasattr(ver, "CodeRevision")
            else None,
            "raw": repr(ver),
        }
    except Exception as e:
        out["znp_version_error"] = f"{type(e).__name__}: {e}"

    try:
        rsp = await znp.request(SYS.SetTxPower.Req(TXPower=tx_power_value))
        out["tx_power_rsp_StatusOrPower"] = int(rsp.StatusOrPower)
    except Exception as e:
        out["tx_power_error"] = f"{type(e).__name__}: {e}"

    try:
        await znp.request(
            AF.Register.Req(
                Endpoint=1,
                ProfileId=0x0104,
                DeviceId=0x0000,
                DeviceVersion=0,
                LatencyReq=LatencyReq.NoLatencyReqs,
                InputClusters=[],
                OutputClusters=[0x0006, 0x0402, 0x0403, 0x0405],
            )
        )
    except Exception as e:
        out["register_note"] = str(e)

    # Catch-all AREQ observers for RX proof + unexpected confirms
    def on_af_incoming(msg):
        try:
            out["incoming_af"].append(
                {
                    "ts": utc_now(),
                    "SrcAddr": f"0x{int(msg.SrcAddr):04X}",
                    "ClusterId": int(msg.ClusterId),
                    "SrcEndpoint": int(msg.SrcEndpoint),
                    "DstEndpoint": int(msg.DstEndpoint),
                    "Len": len(bytes(msg.Data)) if getattr(msg, "Data", None) is not None else None,
                }
            )
        except Exception as e:
            out["incoming_af"].append({"ts": utc_now(), "error": str(e), "repr": repr(msg)})

    def on_zdo(msg):
        out["incoming_zdo"].append({"ts": utc_now(), "type": type(msg).__name__, "repr": repr(msg)[:300]})

    af_listener = znp.callback_for_response(AF.DataConfirm.Callback(partial=True), lambda m: None)
    # replace with real incoming listeners
    znp.remove_listener(af_listener)
    incoming_listener = znp.callback_for_response(
        AF.IncomingMsg.Callback(partial=True), on_af_incoming
    )
    # ZDO device announce / leave etc.
    zdo_listeners = []
    for cb_cls in (
        getattr(ZDO, "MsgCbIncoming", None),
        getattr(ZDO, "TCDeviceInd", None),
        getattr(ZDO, "EndDeviceAnnceInd", None),
    ):
        if cb_cls is None:
            continue
        try:
            zdo_listeners.append(znp.callback_for_response(cb_cls.Callback(partial=True), on_zdo))
        except Exception:
            pass

    async def one_tx(*, dst: int, ep: int, tsn: int, timeout: float, label: str) -> dict:
        t_sreq0 = time.monotonic()
        row: dict = {
            "label": label,
            "dst": f"0x{dst:04X}",
            "ep": ep,
            "tsn": tsn,
            "timeout_s": timeout,
        }
        req = AF.DataRequest.Req(
            DstAddr=t.NWK(dst & 0xFFFF),
            DstEndpoint=ep,
            SrcEndpoint=1,
            ClusterId=t.ClusterId(0x0006),
            TSN=tsn & 0xFF,
            Options=TransmitOptions.NONE,
            Radius=3,
            Data=PAYLOAD,
        )
        try:
            # Prefer matched TSN confirm; fall back handled by timeout
            conf = await znp.request_callback_rsp(
                request=req,
                callback=AF.DataConfirm.Callback(partial=True),
                timeout=timeout,
            )
            t1 = time.monotonic()
            # SREQ succeeded if we got here (request_callback_rsp awaits SRSP then AREQ)
            row["sreq_ok"] = True
            row["confirm_ok"] = int(conf.Status) == 0
            row["confirm_status"] = int(conf.Status)
            row["confirm_tsn"] = int(conf.TSN)
            row["confirm_endpoint"] = int(conf.Endpoint)
            row["latency_sreq_to_confirm_ms"] = round((t1 - t_sreq0) * 1000.0, 2)
            row["confirm_repr"] = repr(conf)
        except TimeoutError:
            row["sreq_ok"] = "UNKNOWN_AFTER_TIMEOUT"
            row["confirm_ok"] = False
            row["confirm_status"] = "TIMEOUT"
            row["latency_sreq_to_confirm_ms"] = round((time.monotonic() - t_sreq0) * 1000.0, 2)
            # Probe whether SREQ alone works without waiting confirm
            try:
                sreq = await znp.request(
                    AF.DataRequest.Req(
                        DstAddr=t.NWK(dst & 0xFFFF),
                        DstEndpoint=ep,
                        SrcEndpoint=1,
                        ClusterId=t.ClusterId(0x0006),
                        TSN=(tsn + 1) & 0xFF,
                        Options=TransmitOptions.NONE,
                        Radius=3,
                        Data=PAYLOAD,
                    )
                )
                row["sreq_retry_status"] = int(sreq.Status)
                row["sreq_ok"] = int(sreq.Status) == 0
            except Exception as e:
                row["sreq_retry_error"] = f"{type(e).__name__}: {e}"
                row["sreq_ok"] = False
        except Exception as e:
            row["sreq_ok"] = False
            row["error"] = f"{type(e).__name__}: {e}"
            row["latency_sreq_to_confirm_ms"] = round((time.monotonic() - t_sreq0) * 1000.0, 2)
        return row

    # --- TEST 1 broadcast ---
    print(f"=== BROADCAST DataConfirm n={bcast_n} timeout={bcast_timeout}s ===", flush=True)
    for i in range(bcast_n):
        row = await one_tx(
            dst=0xFFFF,
            ep=0xFF,
            tsn=i,
            timeout=bcast_timeout,
            label="broadcast",
        )
        out["broadcast"].append(row)
        print(
            f"BCAST {i+1}/{bcast_n} sreq={row.get('sreq_ok')} conf={row.get('confirm_status')} "
            f"lat_ms={row.get('latency_sreq_to_confirm_ms')}",
            flush=True,
        )
        await asyncio.sleep(bcast_sleep)

    # --- TEST 2 unicast long window ---
    print(
        f"=== UNICAST DataConfirm n={ucast_n} dst=0x{dst_short:04X} timeout={ucast_timeout}s ===\n"
        f"*** Operator: wake WSDCGQ now (hand/heat) if possible ***",
        flush=True,
    )
    for i in range(ucast_n):
        row = await one_tx(
            dst=dst_short,
            ep=dst_endpoint,
            tsn=100 + i,
            timeout=ucast_timeout,
            label="unicast",
        )
        out["unicast"].append(row)
        print(
            f"UCAST {i+1}/{ucast_n} sreq={row.get('sreq_ok')} conf={row.get('confirm_status')} "
            f"lat_ms={row.get('latency_sreq_to_confirm_ms')}",
            flush=True,
        )
        # If first few already succeed, can continue; if all timeout at 90s this is very long.
        # For FAIL-fast when clearly no confirms: after 3 consecutive timeouts at full window, stop.
        await asyncio.sleep(ucast_sleep)

    for lis in [incoming_listener, *zdo_listeners]:
        try:
            znp.remove_listener(lis)
        except Exception:
            pass
    await znp.disconnect()
    out["utc_end"] = utc_now()
    return out


def summarize(raw: dict) -> dict:
    MAC_NO_ACK = 233  # zigpy_znp.types.Status.MAC_NO_ACK

    def stats(rows: list[dict]) -> dict:
        n = len(rows)
        conf_ok = sum(1 for r in rows if r.get("confirm_ok") is True)
        conf_to = sum(1 for r in rows if r.get("confirm_status") == "TIMEOUT")
        mac_no_ack = sum(1 for r in rows if r.get("confirm_status") == MAC_NO_ACK)
        sreq_ok = sum(1 for r in rows if r.get("sreq_ok") is True)
        lats = [r["latency_sreq_to_confirm_ms"] for r in rows if r.get("confirm_ok") is True]
        lats_nack = [
            r["latency_sreq_to_confirm_ms"]
            for r in rows
            if r.get("confirm_status") == MAC_NO_ACK
        ]
        return {
            "n": n,
            "sreq_ok": sreq_ok,
            "confirm_ok": conf_ok,
            "confirm_timeout": conf_to,
            "confirm_MAC_NO_ACK": mac_no_ack,
            "confirm_ok_frac": (conf_ok / n) if n else 0.0,
            "latency_ms_ok": {
                "n": len(lats),
                "min": min(lats) if lats else None,
                "max": max(lats) if lats else None,
                "mean": (sum(lats) / len(lats)) if lats else None,
            },
            "latency_ms_MAC_NO_ACK": {
                "n": len(lats_nack),
                "min": min(lats_nack) if lats_nack else None,
                "max": max(lats_nack) if lats_nack else None,
                "mean": (sum(lats_nack) / len(lats_nack)) if lats_nack else None,
            },
        }

    b = stats(raw.get("broadcast") or [])
    u = stats(raw.get("unicast") or [])
    if b["n"] >= 40 and b["confirm_ok_frac"] >= 0.95:
        bcast_verdict = "PROVEN"
    elif b["confirm_ok"] > 0:
        bcast_verdict = "PARTIAL"
    else:
        bcast_verdict = "NOT_PROVEN"

    if u["confirm_ok"] > 0:
        ucast_verdict = "OBSERVED"
    else:
        ucast_verdict = "NOT_OBSERVED"

    mac_tx = "PROVEN" if (u["confirm_MAC_NO_ACK"] + b["confirm_ok"] + u["confirm_ok"]) > 0 else "NOT_PROVEN"

    rx_af = raw.get("incoming_af") or []
    rx_verdict = "PROVEN" if rx_af else "NOT_OBSERVED"

    return {
        "broadcast_stats": b,
        "unicast_stats": u,
        "BROADCAST_MAC_TX": bcast_verdict,
        "MAC_TX_ATTEMPT": mac_tx,
        "UNICAST_DELIVERY": ucast_verdict,
        "SLZB_RX_ZNP": rx_verdict,
        "STIMULUS_PHANTOM": "REJECTED" if mac_tx == "PROVEN" else "UNKNOWN",
        "incoming_af_count": len(rx_af),
        "tx_power_rsp_StatusOrPower": raw.get("tx_power_rsp_StatusOrPower"),
        "tx_power_absolute_dbm": "UNKNOWN",
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bcast-n", type=int, default=40)
    ap.add_argument("--bcast-sleep", type=float, default=0.01)
    ap.add_argument("--bcast-timeout", type=float, default=3.0)
    ap.add_argument("--ucast-n", type=int, default=40)
    ap.add_argument("--ucast-sleep", type=float, default=0.05)
    ap.add_argument("--ucast-timeout", type=float, default=90.0)
    ap.add_argument("--dst-short", default="0x6DE4")
    ap.add_argument("--dst-endpoint", type=lambda x: int(x, 0), default=1)
    ap.add_argument("--tx-power-value", type=int, default=5)
    ap.add_argument("--skip-toggle", action="store_true")
    ap.add_argument("--ucast-max-consecutive-timeouts", type=int, default=3,
                    help="stop unicast early after N full-window timeouts (0=never)")
    args = ap.parse_args()

    (OUT / "summaries").mkdir(parents=True, exist_ok=True)
    (OUT / "logs").mkdir(parents=True, exist_ok=True)

    report: dict = {
        "phase": "2G-STIMULUS-CONFIRM",
        "audit_id": "A-2026-134",
        "utc": utc_now(),
        "pre": {},
        "toggle": {},
        "raw": None,
        "summary": None,
        "post": {},
    }
    report["pre"] = {
        "zigbee_connection": iob_get("zigbee.0.info.connection").get("val"),
        "wsdcgq_available": iob_get("zigbee.0.00158d0005447a81.available").get("val"),
        "wsdcgq_lqi": iob_get("zigbee.0.00158d0005447a81.link_quality").get("val"),
        "smlight_socket_clients": smlight_clients(),
        "dst_short": args.dst_short,
        "wsdcgq_ieee": WSDCGQ_IEEE,
    }
    print("pre", json.dumps(report["pre"]), flush=True)

    try:
        if not args.skip_toggle:
            print("disabling zigbee.0 …", flush=True)
            report["toggle"]["disable"] = zigbee_enable(False)
            freed = wait_socket_free(timeout_s=60, settle_s=12)
            report["toggle"]["socket_free"] = freed
            print("socket_free", freed, flush=True)
            if not freed.get("ok"):
                raise RuntimeError(f"smlight_socket_clients not 0: {freed}")

        # Patch unicast early-stop into coroutine via nested wrapper
        async def suite():
            raw = await run_confirm_suite(
                bcast_n=args.bcast_n,
                bcast_sleep=args.bcast_sleep,
                bcast_timeout=args.bcast_timeout,
                ucast_n=0,  # run unicast separately with early stop
                ucast_sleep=args.ucast_sleep,
                ucast_timeout=args.ucast_timeout,
                tx_power_value=args.tx_power_value,
                dst_short=int(args.dst_short, 0),
                dst_endpoint=args.dst_endpoint,
            )
            # Re-open path: run_confirm_suite always does both; instead inline unicast below
            return raw

        # Simpler: call full suite but with early-stop logic inside by monkeypatching ucast loop
        # Rewrite: call internal with ucast handled here — modify run to support stop.
        # For clarity, invoke a single asyncio main that includes early stop.
        async def full():
            from zigpy_znp.api import ZNP
            from zigpy_znp.commands.af import AF, LatencyReq, TransmitOptions
            from zigpy_znp.commands.sys import SYS
            from zigpy_znp.commands.zdo import ZDO
            from zigpy_znp.config import CONFIG_SCHEMA
            import zigpy_znp.types as t

            out: dict = {
                "utc_start": utc_now(),
                "tx_power_req_value": args.tx_power_value,
                "tx_power_absolute_dbm": "UNKNOWN",
                "broadcast": [],
                "unicast": [],
                "incoming_af": [],
                "incoming_zdo": [],
            }
            znp = ZNP(CONFIG_SCHEMA({"device": {"path": SLZB}}))
            await znp.connect()
            await znp.load_network_info()
            out["network"] = {
                "channel": int(znp.network_info.channel),
                "pan_id": int(znp.network_info.pan_id),
                "ieee": str(znp.node_info.ieee),
                "model": str(getattr(znp.node_info, "model", None)),
                "nominal_center_mhz": 2405 + 5 * (int(znp.network_info.channel) - 11),
            }
            try:
                ver = await znp.request(SYS.Version.Req())
                out["znp_version"] = {
                    "MajorRel": int(ver.MajorRel),
                    "MinorRel": int(ver.MinorRel),
                    "MaintRel": int(ver.MaintRel),
                    "ProductId": int(ver.ProductId),
                    "TransportRev": int(ver.TransportRev),
                    "raw": repr(ver),
                }
            except Exception as e:
                out["znp_version_error"] = f"{type(e).__name__}: {e}"
            try:
                rsp = await znp.request(SYS.SetTxPower.Req(TXPower=args.tx_power_value))
                out["tx_power_rsp_StatusOrPower"] = int(rsp.StatusOrPower)
            except Exception as e:
                out["tx_power_error"] = f"{type(e).__name__}: {e}"
            try:
                await znp.request(
                    AF.Register.Req(
                        Endpoint=1,
                        ProfileId=0x0104,
                        DeviceId=0,
                        DeviceVersion=0,
                        LatencyReq=LatencyReq.NoLatencyReqs,
                        InputClusters=[],
                        OutputClusters=[0x0006, 0x0402, 0x0403, 0x0405],
                    )
                )
            except Exception as e:
                out["register_note"] = str(e)

            def on_af(msg):
                try:
                    out["incoming_af"].append(
                        {
                            "ts": utc_now(),
                            "SrcAddr": f"0x{int(msg.SrcAddr):04X}",
                            "ClusterId": int(msg.ClusterId),
                            "SrcEndpoint": int(msg.SrcEndpoint),
                            "DstEndpoint": int(msg.DstEndpoint),
                            "Len": len(bytes(msg.Data)) if getattr(msg, "Data", None) is not None else None,
                        }
                    )
                    print("AF.IncomingMsg", out["incoming_af"][-1], flush=True)
                except Exception as e:
                    out["incoming_af"].append({"error": str(e)})

            lis_af = znp.callback_for_response(AF.IncomingMsg.Callback(partial=True), on_af)
            lis_zdo = []
            for name in ("EndDeviceAnnceInd", "TCDeviceInd", "MsgCbIncoming"):
                cls = getattr(ZDO, name, None)
                if cls is None:
                    continue
                try:
                    lis_zdo.append(
                        znp.callback_for_response(
                            cls.Callback(partial=True),
                            lambda m: out["incoming_zdo"].append({"ts": utc_now(), "repr": repr(m)[:300]}),
                        )
                    )
                except Exception:
                    pass

            async def one(dst, ep, tsn, timeout, label):
                t0 = time.monotonic()
                row = {"label": label, "dst": f"0x{dst:04X}", "ep": ep, "tsn": tsn, "timeout_s": timeout}
                req = AF.DataRequest.Req(
                    DstAddr=t.NWK(dst & 0xFFFF),
                    DstEndpoint=ep,
                    SrcEndpoint=1,
                    ClusterId=t.ClusterId(0x0006),
                    TSN=tsn & 0xFF,
                    Options=TransmitOptions.NONE,
                    Radius=3,
                    Data=PAYLOAD,
                )
                try:
                    # Separate SREQ timing from confirm: use request_callback_rsp
                    conf = await znp.request_callback_rsp(
                        request=req,
                        callback=AF.DataConfirm.Callback(partial=True),
                        timeout=timeout,
                    )
                    row["sreq_ok"] = True
                    row["confirm_ok"] = int(conf.Status) == 0
                    row["confirm_status"] = int(conf.Status)
                    row["confirm_tsn"] = int(conf.TSN)
                    row["confirm_endpoint"] = int(conf.Endpoint)
                    row["latency_sreq_to_confirm_ms"] = round((time.monotonic() - t0) * 1000.0, 2)
                except TimeoutError:
                    row["confirm_ok"] = False
                    row["confirm_status"] = "TIMEOUT"
                    row["latency_sreq_to_confirm_ms"] = round((time.monotonic() - t0) * 1000.0, 2)
                    # Did SREQ succeed? Use a quick non-confirm request to verify stack still accepts.
                    try:
                        sreq = await asyncio.wait_for(
                            znp.request(
                                AF.DataRequest.Req(
                                    DstAddr=t.NWK(dst & 0xFFFF),
                                    DstEndpoint=ep,
                                    SrcEndpoint=1,
                                    ClusterId=t.ClusterId(0x0006),
                                    TSN=(tsn + 50) & 0xFF,
                                    Options=TransmitOptions.NONE,
                                    Radius=3,
                                    Data=PAYLOAD,
                                )
                            ),
                            timeout=2.0,
                        )
                        row["sreq_ok"] = int(sreq.Status) == 0
                        row["sreq_probe_status"] = int(sreq.Status)
                    except Exception as e:
                        row["sreq_ok"] = False
                        row["sreq_probe_error"] = f"{type(e).__name__}: {e}"
                except Exception as e:
                    # Maybe SRSP failed
                    row["sreq_ok"] = False
                    row["confirm_ok"] = False
                    row["error"] = f"{type(e).__name__}: {e}"
                    row["latency_sreq_to_confirm_ms"] = round((time.monotonic() - t0) * 1000.0, 2)
                return row

            print(f"=== BROADCAST n={args.bcast_n} ===", flush=True)
            for i in range(args.bcast_n):
                row = await one(0xFFFF, 0xFF, i, args.bcast_timeout, "broadcast")
                out["broadcast"].append(row)
                print(
                    f"BCAST {i+1}/{args.bcast_n} sreq={row.get('sreq_ok')} "
                    f"conf={row.get('confirm_status')} lat_ms={row.get('latency_sreq_to_confirm_ms')}",
                    flush=True,
                )
                await asyncio.sleep(args.bcast_sleep)

            dst = int(args.dst_short, 0)
            print(
                f"=== UNICAST n={args.ucast_n} dst=0x{dst:04X} timeout={args.ucast_timeout}s ===\n"
                f"*** Wake WSDCGQ physically now if possible ***",
                flush=True,
            )
            consec_to = 0
            for i in range(args.ucast_n):
                row = await one(dst, args.dst_endpoint, 100 + i, args.ucast_timeout, "unicast")
                out["unicast"].append(row)
                print(
                    f"UCAST {i+1}/{args.ucast_n} sreq={row.get('sreq_ok')} "
                    f"conf={row.get('confirm_status')} lat_ms={row.get('latency_sreq_to_confirm_ms')}",
                    flush=True,
                )
                if row.get("confirm_status") == "TIMEOUT":
                    consec_to += 1
                else:
                    consec_to = 0
                if args.ucast_max_consecutive_timeouts and consec_to >= args.ucast_max_consecutive_timeouts:
                    out["unicast_early_stop"] = {
                        "reason": f"{consec_to} consecutive full-window timeouts",
                        "completed": i + 1,
                    }
                    print("unicast early stop", out["unicast_early_stop"], flush=True)
                    break
                await asyncio.sleep(args.ucast_sleep)

            # Idle listen a bit for RX frames (sensor polls)
            print("=== idle RX listen 15s ===", flush=True)
            await asyncio.sleep(15.0)

            for lis in [lis_af, *lis_zdo]:
                try:
                    znp.remove_listener(lis)
                except Exception:
                    pass
            await znp.disconnect()
            out["utc_end"] = utc_now()
            return out

        report["raw"] = asyncio.run(full())
        report["summary"] = summarize(report["raw"])
        print("summary", json.dumps(report["summary"], indent=2), flush=True)
    except Exception as e:
        report["error"] = f"{type(e).__name__}: {e}"
        print("ERROR", report["error"], flush=True)
    finally:
        if not args.skip_toggle:
            try:
                print("re-enabling zigbee.0 …", flush=True)
                report["toggle"]["enable"] = zigbee_enable(True)
                # wait connection
                t0 = time.time()
                conn = None
                while time.time() - t0 < 90:
                    try:
                        conn = iob_get("zigbee.0.info.connection").get("val")
                        if conn is True:
                            break
                    except Exception:
                        pass
                    time.sleep(1)
                try:
                    avail = iob_get("zigbee.0.00158d0005447a81.available").get("val")
                    lqi = iob_get("zigbee.0.00158d0005447a81.link_quality").get("val")
                except Exception:
                    avail, lqi = None, None
                report["post"] = {
                    "zigbee_connection": conn,
                    "wsdcgq_available": avail,
                    "wsdcgq_lqi": lqi,
                    "smlight_socket_clients": smlight_clients(),
                    "restore_ok": conn is True,
                }
                print("post", json.dumps(report["post"]), flush=True)
            except Exception as e:
                report["WARNING"] = f"zigbee restore failed: {e}"
                print("WARNING", report["WARNING"], flush=True)

    outp = OUT / "summaries" / "phase2g_confirm_latest.json"
    outp.write_text(json.dumps(report, indent=2) + "\n")
    print("wrote", outp, flush=True)
    # exit code: 0 if broadcast PROVEN else 2
    summ = report.get("summary") or {}
    return 0 if summ.get("BROADCAST_MAC_TX") == "PROVEN" else 2


if __name__ == "__main__":
    raise SystemExit(main())
