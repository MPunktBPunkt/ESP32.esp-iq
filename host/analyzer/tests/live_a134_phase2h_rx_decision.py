#!/usr/bin/env python3
"""A-2026-134 Phase 2H — correlate SLZB unicast MAC_TX window with CAP16 on .88.

No 3B, N=16380 only, format-gated RAWs under phase2h-rx-decision/.
DataConfirm is NOT treated as exact RF timestamp.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
import threading
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "host/analyzer"), str(ROOT / "host/analyzer/tests")]

from cap16_raw_format import write_raw_pair, aperture_s  # noqa: E402
from live_a134_phase2g_duty import PAYLOAD, GEOMETRY  # noqa: E402
from live_a134_phase2i_slzb_stimulus import LabRx, zigbee_enable, iob_get  # noqa: E402

OUT = ROOT / "docs/evidence/phase18-a134-slzb-iq/phase2h-rx-decision"
SLZB = "socket://192.168.178.133:6638"
METRICS = "http://192.168.178.133/metrics"
WSDCGQ = 0x6DE4
MAC_NO_ACK = 233


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S.%fZ")


def smlight_clients() -> int | None:
    try:
        text = urllib.request.urlopen(METRICS, timeout=3).read().decode()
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
            return {"clients": last2, "wait_s": time.time() - t0, "ok": last2 == 0}
        time.sleep(0.5)
    return {"clients": last, "wait_s": time.time() - t0, "ok": False}


def save_cap(
    rx: LabRx,
    *,
    kind: str,
    lo: int,
    n: int,
    rate: int,
    seq: int,
    extra: dict,
) -> dict:
    wall_cmd = time.time()
    header, payload, stamps = rx.cap16(n, rate, lo)
    wall_done = time.time()
    if not header.startswith("DATA ") or len(payload) != n * 2:
        raise RuntimeError(f"bad CAP16 {kind}#{seq}: {header!r} len={len(payload)}")
    ts = utc_now()
    name = f"P2H_{kind}_LO{lo}_RATE{rate}_n{n}_{ts}.bin"
    ap = aperture_s(n, rate)
    t_est0 = float(stamps.get("t_dump_start") or wall_cmd)
    meta_extra = {
        "capture_type": kind,
        "phase": "2H-rx-decision",
        "audit_id": "A-2026-134",
        "lo_mhz": lo,
        "header": header,
        "seq": seq,
        "timestamp": ts,
        "source": "serial_cap16",
        "device": "esp32s3-88",
        "geometry": GEOMETRY,
        "stamps": stamps,
        "timing": {
            "t_cmd_wall": wall_cmd,
            "t_done_wall": wall_done,
            "t_CAP16_est_start": t_est0,
            "t_CAP16_est_end": t_est0 + ap,
            "aperture_s": ap,
            "EXACT_RF_TIMESTAMP": "UNKNOWN",
            "note": "est aperture uses host t_dump_start; device delay UNKNOWN",
        },
        **extra,
    }
    meta = write_raw_pair(
        OUT / "raw" / name,
        payload,
        meta_extra,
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
        "seq": seq,
        "lo": lo,
        "format_ok": True,
        "rail": meta["format_check"]["rail"],
        "timing": meta_extra["timing"],
        "stamps": stamps,
        "sha256": meta.get("raw_sha256"),
    }


class CapLoop:
    """Background dense CAP16 capture."""

    def __init__(self, rx: LabRx, *, lo: int, n: int, rate: int, kind: str = "TX"):
        self.rx = rx
        self.lo = lo
        self.n = n
        self.rate = rate
        self.kind = kind
        self.stop = threading.Event()
        self.rows: list[dict] = []
        self.err: str | None = None
        self._th: threading.Thread | None = None

    def start(self) -> None:
        self._th = threading.Thread(target=self._run, daemon=True)
        self._th.start()

    def _run(self) -> None:
        seq = 0
        try:
            while not self.stop.is_set():
                row = save_cap(
                    self.rx,
                    kind=self.kind,
                    lo=self.lo,
                    n=self.n,
                    rate=self.rate,
                    seq=seq,
                    extra={"capture_mode": "dense_loop"},
                )
                self.rows.append(row)
                print(
                    f"CAP {self.kind} {seq+1} lo={self.lo} "
                    f"t0={row['timing']['t_CAP16_est_start']:.3f}",
                    flush=True,
                )
                seq += 1
        except Exception as e:
            self.err = f"{type(e).__name__}: {e}"
            print("CAP loop error", self.err, flush=True)

    def join(self, timeout: float | None = None) -> None:
        self.stop.set()
        if self._th:
            self._th.join(timeout=timeout)


async def unicast_series(
    *,
    n_req: int,
    dst: int,
    ep: int,
    tx_power: int,
    confirm_timeout: float,
) -> dict:
    from zigpy_znp.api import ZNP
    from zigpy_znp.commands.af import AF, LatencyReq, TransmitOptions
    from zigpy_znp.commands.sys import SYS
    from zigpy_znp.config import CONFIG_SCHEMA
    import zigpy_znp.types as t

    out: dict = {
        "requests": [],
        "tx_power_req_value": tx_power,
        "tx_power_absolute_dbm": "UNKNOWN",
        "dst": f"0x{dst:04X}",
    }
    znp = ZNP(CONFIG_SCHEMA({"device": {"path": SLZB}}))
    await znp.connect()
    await znp.load_network_info()
    out["network"] = {
        "channel": int(znp.network_info.channel),
        "pan_id": int(znp.network_info.pan_id),
        "ieee": str(znp.node_info.ieee),
        "nominal_center_mhz": 2405 + 5 * (int(znp.network_info.channel) - 11),
    }
    try:
        rsp = await znp.request(SYS.SetTxPower.Req(TXPower=tx_power))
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
                OutputClusters=[0x0006],
            )
        )
    except Exception as e:
        out["register_note"] = str(e)

    for i in range(n_req):
        t_request = time.time()
        row: dict = {
            "seq": i,
            "t_request": t_request,
            "dst": f"0x{dst:04X}",
            "ep": ep,
        }
        req = AF.DataRequest.Req(
            DstAddr=t.NWK(dst & 0xFFFF),
            DstEndpoint=ep,
            SrcEndpoint=1,
            ClusterId=t.ClusterId(0x0006),
            TSN=i & 0xFF,
            Options=TransmitOptions.NONE,
            Radius=3,
            Data=PAYLOAD,
        )
        try:
            conf = await znp.request_callback_rsp(
                request=req,
                callback=AF.DataConfirm.Callback(partial=True),
                timeout=confirm_timeout,
            )
            t_dc = time.time()
            st = int(conf.Status)
            row.update(
                {
                    "sreq_ok": True,
                    "t_SREQ_note": "SRSP accepted inside request_callback_rsp (exact t_SREQ UNKNOWN)",
                    "t_DataConfirm": t_dc,
                    "DataConfirm_status": st,
                    "DataConfirm_name": "MAC_NO_ACK" if st == MAC_NO_ACK else str(st),
                    "MAC_TX_window": [t_request, t_dc],
                    "MAC_TX_ATTEMPT_WINDOW": "PROVEN",
                    "EXACT_RF_TIMESTAMP": "UNKNOWN",
                    "latency_s": t_dc - t_request,
                }
            )
        except Exception as e:
            row.update(
                {
                    "sreq_ok": "UNKNOWN",
                    "t_DataConfirm": None,
                    "DataConfirm_status": "TIMEOUT_OR_ERR",
                    "error": f"{type(e).__name__}: {e}",
                    "MAC_TX_ATTEMPT_WINDOW": "NOT_PROVEN",
                    "EXACT_RF_TIMESTAMP": "UNKNOWN",
                }
            )
        out["requests"].append(row)
        print(
            f"UCAST {i+1}/{n_req} status={row.get('DataConfirm_status')} "
            f"lat={row.get('latency_s')}",
            flush=True,
        )
        await asyncio.sleep(0.05)

    await znp.disconnect()
    return out


def run_lo(
    *,
    lo: int,
    idle_n: int,
    ucast_n: int,
    n: int,
    rate: int,
    rx_port: str,
    confirm_timeout: float,
    skip_toggle: bool,
) -> dict:
    report: dict = {
        "lo": lo,
        "utc": utc_now(),
        "idle": [],
        "tx_caps": [],
        "unicast": None,
        "toggle": {},
        "control_89": "NOT_RUN",
    }
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "raw").mkdir(exist_ok=True)
    (OUT / "summaries").mkdir(exist_ok=True)
    (OUT / "logs").mkdir(exist_ok=True)

    if not skip_toggle:
        print("disabling zigbee.0 …", flush=True)
        report["toggle"]["disable"] = zigbee_enable(False)
        freed = wait_socket_free()
        report["toggle"]["socket_free"] = freed
        if not freed.get("ok"):
            raise RuntimeError(f"socket not free: {freed}")

    rx = LabRx(rx_port, boot_timeout=90)
    try:
        print(f"=== IDLE LO{lo} n={idle_n} ===", flush=True)
        for i in range(idle_n):
            row = save_cap(rx, kind="IDLE", lo=lo, n=n, rate=rate, seq=i, extra={})
            report["idle"].append(row)
            print(f"IDLE {i+1}/{idle_n} rail={row['rail']}", flush=True)

        print(f"=== TX dense CAP + unicast LO{lo} n_ucast={ucast_n} ===", flush=True)
        loop = CapLoop(rx, lo=lo, n=n, rate=rate, kind="TX")
        loop.start()
        time.sleep(0.3)
        try:
            uni = asyncio.run(
                unicast_series(
                    n_req=ucast_n,
                    dst=WSDCGQ,
                    ep=1,
                    tx_power=5,
                    confirm_timeout=confirm_timeout,
                )
            )
            report["unicast"] = uni
        finally:
            loop.stop.set()
            loop.join(timeout=120)
            report["tx_caps"] = loop.rows
            if loop.err:
                report["cap_loop_error"] = loop.err
    finally:
        rx.close()
        if not skip_toggle:
            print("re-enabling zigbee.0 …", flush=True)
            report["toggle"]["enable"] = zigbee_enable(True)
            t0 = time.time()
            conn = False
            while time.time() - t0 < 90:
                try:
                    if iob_get("zigbee.0.info.connection").get("val") is True:
                        conn = True
                        break
                except Exception:
                    pass
                time.sleep(1)
            report["post"] = {
                "zigbee_connection": conn,
                "smlight_socket_clients": smlight_clients(),
                "wsdcgq_available": iob_get("zigbee.0.00158d0005447a81.available").get("val"),
            }
            print("post", report["post"], flush=True)
    return report


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rx", default="/dev/ttyACM0")
    ap.add_argument("--lo", type=int, default=2403)
    ap.add_argument("--n", type=int, default=16380)
    ap.add_argument("--rate", type=int, default=6)
    ap.add_argument("--idle-n", type=int, default=30)
    ap.add_argument("--ucast-n", type=int, default=15)
    ap.add_argument("--confirm-timeout", type=float, default=20.0)
    ap.add_argument("--skip-toggle", action="store_true")
    ap.add_argument("--tag", default="")
    args = ap.parse_args()
    if args.n > 16380:
        print(json.dumps({"error": "N>16380 forbidden"}))
        return 2
    rep = run_lo(
        lo=args.lo,
        idle_n=args.idle_n,
        ucast_n=args.ucast_n,
        n=args.n,
        rate=args.rate,
        rx_port=args.rx,
        confirm_timeout=args.confirm_timeout,
        skip_toggle=args.skip_toggle,
    )
    tag = args.tag or f"lo{args.lo}"
    outp = OUT / "summaries" / f"phase2h_live_{tag}.json"
    outp.write_text(json.dumps(rep, indent=2) + "\n")
    print("wrote", outp, flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
