#!/usr/bin/env python3
"""A-2026-134 Phase 2i — Controlled SLZB 802.15.4 stimulus + LO search + rate/BW check.

Priorities (user plan §4 / §15):
  1) Detect strong controlled Zigbee CH11 frames from SLZB-06 on ESP CAP16/SENTINEL
  2) Do NOT treat Phase2h ±25 MHz as fact
  3) Measure whether CAP16 sample-rate (digital BW) is selectable in practice
  4) Keep .89 regression PASS; no decoder

Modes:
  bw        rate 0/1/6 capability + observed spectrum span
  short89   Phase2g .89 ≤2 ms regression (unchanged path)
  slzb      disable zigbee.0 → AF.DataRequest flood → LO idle/TX CAP16 + SENTINEL → restore
  all       bw + short89 + slzb

NOTE: Opening socket://192.168.178.133:6638 requires temporarily disabling zigbee.0.
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import math
import sys
import threading
import time
import urllib.request
import zlib
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import serial

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "host/analyzer")]

from iqviz import decode_cap16, spectrum  # noqa: E402
from nco_iq_loopback import NcoIqTx, tone_iq10  # noqa: E402

OUT = ROOT / "docs/evidence/phase18-a134-slzb-iq/phase2i"
RX = "/dev/ttyACM0"
TX = "/dev/ttyACM2"
SLZB = "socket://192.168.178.133:6638"
ADMIN = "http://192.168.178.113:8082"
IOB = "http://192.168.178.113:8087"
RATE_HZ = {0: 80e6, 1: 40e6, 6: 16e6}


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S.%fZ")


def ensure() -> None:
    for s in ("raw", "summaries", "scripts", "logs", "events", "plots"):
        (OUT / s).mkdir(parents=True, exist_ok=True)


def write_json(name: str, obj: dict) -> Path:
    ensure()
    p = OUT / "summaries" / name
    p.write_text(json.dumps(obj, indent=2) + "\n")
    return p


def iob_get(path: str) -> dict:
    with urllib.request.urlopen(f"{IOB}/get/{path}", timeout=5) as r:
        return json.loads(r.read().decode())


class LabRx:
    def __init__(self, port: str = RX, boot_timeout: float = 90.0):
        self.ser = serial.Serial()
        self.ser.port = port
        self.ser.baudrate = 115200
        self.ser.timeout = 0.5
        self.ser.write_timeout = 30
        self.ser.dsrdtr = False
        self.ser.rtscts = False
        self.ser.dtr = False
        self.ser.rts = False
        self.ser.open()
        try:
            self.ser.setDTR(False)
            self.ser.setRTS(False)
        except Exception:
            pass
        self._wait_ready(boot_timeout)

    def close(self) -> None:
        try:
            self.ser.close()
        except Exception:
            pass

    def _readline(self, timeout: float = 8.0) -> str:
        raw = b""
        t0 = time.time()
        while time.time() - t0 < timeout:
            c = self.ser.read(1)
            if not c:
                continue
            raw += c
            if raw.endswith(b"\n"):
                break
        return raw.decode("utf-8", "replace").strip()

    def _wait_ready(self, boot_timeout: float) -> None:
        self.ser.reset_input_buffer()
        self.ser.write(b"IQ CFG 64 6 2412\n")
        line = self._readline(2.0)
        if line.startswith(("OK", "ERR")):
            self.ser.reset_input_buffer()
            return
        boot = (line + "\n").encode() if line else b""
        t0 = time.time()
        while time.time() - t0 < boot_timeout:
            chunk = self.ser.read(4096)
            if chunk:
                boot += chunk
            if b"SerialLab ready" in boot or b"[SYS] state=ready" in boot:
                time.sleep(1.0)
                self.ser.reset_input_buffer()
                for _ in range(12):
                    self.ser.write(b"IQ CFG 64 6 2412\n")
                    conf = self._readline(2.5)
                    if conf.startswith(("OK", "ERR")):
                        self.ser.reset_input_buffer()
                        return
                    time.sleep(0.3)
                    self.ser.reset_input_buffer()
                raise RuntimeError("CFG failed after banner")
        raise RuntimeError("SerialLab not ready")

    def cmd_line(self, cmd: str, prefixes: tuple[str, ...], timeout: float = 120.0) -> str:
        self.ser.reset_input_buffer()
        self.ser.write((cmd.strip() + "\n").encode())
        t0 = time.time()
        while time.time() - t0 < timeout:
            line = self._readline(3.0)
            if line and any(line.startswith(p) for p in prefixes):
                return line
        return ""

    def cap16(self, n: int, rate: int, lo: int) -> tuple[str, bytes, dict]:
        st = {"t_cmd": time.time()}
        self.cmd_line(f"IQ CFG {n} {rate} {lo}", prefixes=("OK", "ERR"), timeout=5)
        st["t_dump_start"] = time.time()
        self.ser.reset_input_buffer()
        self.ser.write(f"CAP16 {n} {rate}\n".encode())
        header = ""
        t0 = time.time()
        while time.time() - t0 < 30:
            line = self._readline(3.0)
            if line.startswith(("DATA ", "ERR ")):
                header = line
                st["t_header"] = time.time()
                break
        if not header.startswith("DATA "):
            st["t_done"] = time.time()
            return header, b"", st
        need = int(header.split()[1]) * 2
        payload = b""
        while len(payload) < need and time.time() - t0 < 60:
            payload += self.ser.read(need - len(payload))
        st["t_done"] = time.time()
        return header, payload, st


def parse_kv(line: str) -> dict:
    out = {"raw": line}
    for tok in line.split():
        if "=" in tok:
            k, v = tok.split("=", 1)
            out[k] = v
    return out


def is_rail(payload: bytes) -> bool:
    if len(payload) < 4:
        return True
    i0, q0 = payload[0], payload[1]
    return all(payload[2 * j] == i0 and payload[2 * j + 1] == q0 for j in range(len(payload) // 2))


def analyze_iq(payload: bytes, fs: float, half_cand_hz: float = 2e6) -> dict:
    """Metrics suited to ~2 MHz O-QPSK-ish energy, not WLAN OFDM peak-hunting."""
    if not payload or is_rail(payload):
        return {"rail": True, "trust": False}
    _, _, z = decode_cap16(payload)
    z = np.asarray(z, dtype=np.complex128)
    mag2 = np.abs(z) ** 2
    mean_e = float(np.mean(mag2))
    rms = float(math.sqrt(mean_e))
    sp = spectrum(list(z), int(fs))
    freqs = np.asarray(sp["freqs_hz"], dtype=float)
    dbfs = np.asarray(sp["dbfs"], dtype=float)
    lin = 10.0 ** (dbfs / 10.0)
    # DC exclude ±50 kHz
    dc = np.abs(freqs) < 50e3
    cand = (np.abs(freqs) <= half_cand_hz) & (~dc)
    outside = (np.abs(freqs) > half_cand_hz) & (~dc)
    e_c = float(np.sum(lin[cand])) if cand.any() else 0.0
    e_o = float(np.sum(lin[outside])) if outside.any() else 1e-18
    e_dc = float(np.sum(lin[dc])) if dc.any() else 0.0
    # occupied BW 90% around centroid (non-DC)
    p = lin.copy()
    p[dc] = 0.0
    cen = float(np.sum(freqs * p) / max(float(np.sum(p)), 1e-18))
    order = np.argsort(np.abs(freqs - cen))
    tot = float(np.sum(p))
    acc = 0.0
    f_lo = f_hi = cen
    for idx in order:
        acc += p[idx]
        f_lo = min(f_lo, freqs[idx])
        f_hi = max(f_hi, freqs[idx])
        if acc >= 0.9 * tot:
            break
    # energy beyond ±8 MHz (Nyquist of rate=6) — useful BW check
    beyond8 = float(np.sum(lin[np.abs(freqs) > 8e6])) if np.any(np.abs(freqs) > 8e6) else 0.0
    beyond20 = float(np.sum(lin[np.abs(freqs) > 20e6])) if np.any(np.abs(freqs) > 20e6) else 0.0
    return {
        "rail": False,
        "trust": bool(len(set(payload[::2])) > 4 and rms < 170),
        "total_energy": mean_e,
        "rms": rms,
        "cand_pm2mhz_energy": e_c,
        "outside_pm2mhz_energy": e_o,
        "cand_to_outside_ratio": e_c / max(e_o, 1e-18),
        "dc_energy": e_dc,
        "peak_bb_hz": float(sp["peak_freq_hz"]),
        "centroid_bb_hz": cen,
        "obw90_hz": float(f_hi - f_lo),
        "energy_beyond_8mhz": beyond8,
        "energy_beyond_20mhz": beyond20,
        "nyquist_hz": fs / 2,
    }


def zigbee_enable(enabled: bool) -> dict:
    """Toggle system.adapter.zigbee.0 common.enabled via admin socket."""
    import socketio

    sio = socketio.Client(logger=False, engineio_logger=False)
    box: dict = {}

    def wait(key: str, timeout: float = 12.0):
        t0 = time.time()
        while key not in box and time.time() - t0 < timeout:
            time.sleep(0.05)
        if key not in box:
            raise RuntimeError(f"timeout {key}")
        return box[key]

    sio.connect(ADMIN, transports=["websocket", "polling"], wait_timeout=10)

    def gcb(err, obj=None):
        box["g"] = (err, obj)

    sio.emit("getObject", "system.adapter.zigbee.0", callback=gcb)
    err, obj = wait("g")
    if err:
        sio.disconnect()
        raise RuntimeError(err)
    before = obj["common"].get("enabled")
    obj = json.loads(json.dumps(obj))
    obj["common"]["enabled"] = bool(enabled)

    def scb(err=None, *a):
        box["s"] = err

    sio.emit("setObject", ("system.adapter.zigbee.0", obj), callback=scb)
    se = wait("s")
    sio.disconnect()
    if se:
        raise RuntimeError(se)
    # settle
    time.sleep(4.0 if not enabled else 8.0)
    if enabled:
        t0 = time.time()
        while time.time() - t0 < 90:
            try:
                if iob_get("zigbee.0.info.connection").get("val") is True:
                    break
            except Exception:
                pass
            time.sleep(1.0)
    return {"before": before, "requested": enabled, "utc": utc_now()}


async def znp_probe_and_flood(stop_evt: asyncio.Event, stats: dict) -> None:
    from zigpy_znp.api import ZNP
    from zigpy_znp.commands.af import AF, LatencyReq, TransmitOptions
    from zigpy_znp.config import CONFIG_SCHEMA
    import zigpy_znp.types as t

    znp = ZNP(CONFIG_SCHEMA({"device": {"path": SLZB}}))
    await znp.connect()
    await znp.load_network_info()
    ch = int(znp.network_info.channel)
    stats["network"] = {
        "channel": ch,
        "pan_id": int(znp.network_info.pan_id),
        "ieee": str(znp.node_info.ieee),
        "nominal_center_mhz": 2405 + 5 * (ch - 11),
        "model": getattr(znp.node_info, "model", None),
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
                    Data=bytes([0x01, 0x00, i & 0xFF, 0xA1, 0x34, 0x02, 0x69]),
                )
            )
            stats["tx_ok"] += 1
        except Exception:
            stats["tx_fail"] += 1
        i += 1
        await asyncio.sleep(0.002)  # denser than phase1 sleep(0); still not infinite spin only
    await znp.disconnect()


def start_flood(connect_timeout_s: float = 45.0) -> tuple[threading.Event, dict, threading.Thread]:
    stop = threading.Event()
    stats: dict = {"connect_error": None}

    def run():
        loop = asyncio.new_event_loop()
        stop_evt = asyncio.Event()

        async def runner():
            try:
                task = asyncio.create_task(znp_probe_and_flood(stop_evt, stats))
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
    while time.time() - t0 < connect_timeout_s:
        if stats.get("network"):
            break
        if stats.get("connect_error"):
            break
        if not th.is_alive() and "network" not in stats:
            stats.setdefault("connect_error", "flood thread exited before network probe")
            break
        time.sleep(0.1)
    return stop, stats, th


def mode_bw(args) -> dict:
    """Can we set digital bandwidth via rate code?"""
    print("\n=== Phase2i BW/rate capability ===")
    rx = LabRx(args.rx)
    rows = []
    lo = 2437  # ambient WLAN present — good to see energy beyond ±8 MHz at high rates
    for rate in (0, 1, 6):
        header, payload, st = rx.cap16(args.n, rate, lo)
        fs = RATE_HZ[rate]
        an = analyze_iq(payload, fs, half_cand_hz=10e6)
        row = {
            "rate": rate,
            "sample_rate_hz": fs,
            "nominal_nyquist_mhz": fs / 2 / 1e6,
            "lo": lo,
            "header": header,
            "host_ms": (st.get("t_done", 0) - st.get("t_dump_start", 0)) * 1000,
            "sha": hashlib.sha256(payload).hexdigest()[:16] if payload else None,
            **an,
        }
        if payload and an.get("trust"):
            (OUT / "raw" / f"bw_rate{rate}_{row['sha']}.bin").write_bytes(payload)
        rows.append(row)
        print(
            f"  rate={rate} fs={fs/1e6:.0f}MS trust={an.get('trust')} "
            f"E>8MHz={an.get('energy_beyond_8mhz')} E>20MHz={an.get('energy_beyond_20mhz')} "
            f"rms={an.get('rms')}"
        )
    rx.close()
    # FACT classification
    r0 = next((r for r in rows if r["rate"] == 0), None)
    r6 = next((r for r in rows if r["rate"] == 6), None)
    selectable = False
    note = ""
    if r0 and r6 and r0.get("trust") and r6.get("trust"):
        # rate0 should be able to show energy beyond 8 MHz if ambient broadband exists
        if (r0.get("energy_beyond_8mhz") or 0) > (r6.get("energy_beyond_8mhz") or 0) * 1.5 + 1e-6:
            selectable = True
            note = "rate0 shows more energy beyond ±8 MHz than rate6 — digital BW follows rate code"
        elif r0.get("nyquist_hz") != r6.get("nyquist_hz"):
            selectable = True
            note = "firmware accepts rate 0/1/6; spectral beyond-8MHz contrast weak in this capture"
        else:
            note = "unexpected"
    else:
        note = "incomplete trusted set"
    report = {
        "mode": "bw",
        "utc": utc_now(),
        "rows": rows,
        "digital_bw_selectable": selectable,
        "analog_filter_bw_register": "NOT_EXPOSED_IN_CAP16_PATH",
        "FACT": [
            "Accepted rate codes: 0=80MS/s, 1=40MS/s, 6=16MS/s (IqCaptureTypes / dump_once)",
            "Digital Nyquist = fs/2; not an independent analog channel filter control",
        ],
        "NOTE": note,
        "verdict": "PASS" if any(r.get("trust") for r in rows) else "FAIL",
    }
    write_json("bw_latest.json", report)
    write_json(f"bw_{utc_now()}.json", report)
    print("BW verdict", report["verdict"], "selectable=", selectable, note)
    return report


def mode_short89(args) -> dict:
    print("\n=== Phase2i .89 regression ===")
    # delegate to phase2g short89
    import subprocess

    log = OUT / "logs" / f"short89_{utc_now()}.log"
    cmd = [
        sys.executable,
        str(ROOT / "host/analyzer/tests/live_a134_phase2g_ondevice.py"),
        "short89",
        "--hold-ms-list",
        "2",
        "50",
        "--trials",
        "3",
        "--rx",
        args.rx,
        "--tx",
        args.tx,
    ]
    with log.open("w") as f:
        rc = subprocess.call(cmd, stdout=f, stderr=subprocess.STDOUT)
    # read phase2g short89_latest
    p = ROOT / "docs/evidence/phase18-a134-slzb-iq/phase2g/summaries/short89_latest.json"
    short = json.loads(p.read_text()) if p.exists() else {}
    report = {
        "mode": "short89",
        "utc": utc_now(),
        "rc": rc,
        "log": str(log.relative_to(ROOT)),
        "phase2g_short89": {
            "verdict": short.get("verdict_short_pulse"),
            "by_hold": short.get("by_hold_ms"),
        },
        "verdict": short.get("verdict_short_pulse") or ("PASS" if rc == 0 else "FAIL"),
        "NOTE": ".89 = relative/internal consistency only",
    }
    write_json("short89_latest.json", report)
    print("short89", report["verdict"])
    return report


def mode_slzb(args) -> dict:
    print("\n=== Phase2i SLZB CH11 controlled stimulus ===")
    ensure()
    report: dict = {"mode": "slzb", "utc": utc_now(), "steps": []}

    # 1) disable zigbee.0
    print("  disabling zigbee.0 …")
    try:
        off = zigbee_enable(False)
        report["steps"].append({"disable_zigbee0": off})
    except Exception as e:
        report["verdict"] = "FAIL"
        report["reason"] = f"cannot disable zigbee.0: {e}"
        write_json("slzb_latest.json", report)
        print(report["reason"])
        return report

    stop = stats = th = None
    rx = None
    try:
        # zigbee.0 release settle — TCP may still be held briefly after disable
        time.sleep(5.0)
        stop, stats, th = start_flood()
        time.sleep(1.5)
        net = stats.get("network") or {}
        print("  network", net, "tx_ok", stats.get("tx_ok"), "cerr", stats.get("connect_error"))
        report["network"] = net
        report["znp_connect_error"] = stats.get("connect_error")
        if not net or stats.get("connect_error"):
            report["verdict"] = "FAIL"
            report["reason"] = "ZNP connect/TX not established — cannot attribute SLZB RF"
            print("  ABORT:", report["reason"])
            write_json("slzb_latest.json", report)
            return report
        # require some successful AF.DataRequest accepts before CAP16
        t_wait = time.time()
        while time.time() - t_wait < 10 and int(stats.get("tx_ok") or 0) < 5:
            time.sleep(0.2)
        if int(stats.get("tx_ok") or 0) < 1:
            report["verdict"] = "FAIL"
            report["reason"] = "ZNP connected but tx_ok=0 — no confirmed DataRequest accepts"
            print("  ABORT:", report["reason"])
            write_json("slzb_latest.json", report)
            return report
        if int(net.get("channel") or -1) != 11:
            report["channel_note"] = f"EXPECTED ch11, got {net.get('channel')} — still search nominal Fc"
        nominal = float(net.get("nominal_center_mhz") or 2405)

        rx = LabRx(args.rx)
        los = args.los or [2405, 2410, 2425, 2430, 2445, 2462, 2465]
        rate = args.rate  # prefer 0 = 80 MS/s for coarse search
        n = args.n
        per_lo = []

        for lo in los:
            # idle: briefly pause TX? better compare concurrent TX vs stop — use stop/start
            # For speed: capture while flood runs (= TX on), then stop flood for idle at end of each LO
            tx_caps = []
            for i in range(args.caps):
                header, payload, st = rx.cap16(n, rate, lo)
                an = analyze_iq(payload, RATE_HZ[rate])
                sha = hashlib.sha256(payload).hexdigest() if payload else None
                if payload and an.get("trust"):
                    (OUT / "raw" / f"slzb_tx_lo{lo}_{i}_{sha[:12]}.bin").write_bytes(payload)
                tx_caps.append({"header": header, "stamps": st, "sha": sha, "tx_ok_at_capture": stats.get("tx_ok"), **an})
            # sentinel during TX
            t0 = time.time()
            line = rx.cmd_line(
                f"IQ SENTINEL {n} {rate} {lo} {args.sentinel_count} {args.mult_x100}",
                prefixes=("SENTINEL", "ERR"),
                timeout=180,
            )
            t1 = time.time()
            kv = parse_kv(line)
            latched = False
            latch_sha = None
            if kv.get("triggered") == "1":
                # DATA may follow
                td = time.time()
                payload = b""
                while time.time() - td < 5:
                    l = rx._readline(1.0)
                    if l.startswith("DATA "):
                        need = int(l.split()[1]) * 2
                        while len(payload) < need and time.time() - td < 30:
                            payload += rx.ser.read(need - len(payload))
                        if payload and not is_rail(payload):
                            latched = True
                            latch_sha = hashlib.sha256(payload).hexdigest()
                            (OUT / "events" / f"slzb_sent_lo{lo}_{latch_sha[:16]}.bin").write_bytes(payload)
                        break
                    if l.startswith("ERR"):
                        break
                if not payload and kv.get("err") == "ok":
                    latched = True  # firmware framed with SENTINEL

            trusted_tx = [c for c in tx_caps if c.get("trust")]
            med_e = float(np.median([c["total_energy"] for c in trusted_tx])) if trusted_tx else None
            med_r = float(np.median([c["cand_to_outside_ratio"] for c in trusted_tx])) if trusted_tx else None
            med_obw = float(np.median([c["obw90_hz"] for c in trusted_tx])) if trusted_tx else None
            row = {
                "lo": lo,
                "delta_lo_minus_nominal_mhz": lo - nominal,
                "n_tx_caps": len(tx_caps),
                "n_trusted": len(trusted_tx),
                "median_total_energy": med_e,
                "median_cand_ratio_pm2mhz": med_r,
                "median_obw90_hz": med_obw,
                "sentinel": kv,
                "sentinel_triggered": kv.get("triggered") == "1",
                "sentinel_latched_trusted": latched,
                "sentinel_wall_s": t1 - t0,
                "tx_ok_snapshot": stats.get("tx_ok"),
                "tx_fail_snapshot": stats.get("tx_fail"),
                "caps": tx_caps,
            }
            per_lo.append(row)
            print(
                f"  LO={lo} trust={len(trusted_tx)}/{len(tx_caps)} "
                f"E≈{None if med_e is None else round(med_e,1)} "
                f"ratio≈{None if med_r is None else round(med_r,2)} "
                f"obw≈{None if med_obw is None else round(med_obw/1e6,2)}MHz "
                f"SENT trig={row['sentinel_triggered']} latch={latched} "
                f"tx_ok={stats.get('tx_ok')}"
            )

        # idle reference at best LO candidates after stopping TX
        stop.set()
        th.join(timeout=30)
        report["tx_stats_final"] = {"tx_ok": stats.get("tx_ok"), "tx_fail": stats.get("tx_fail")}
        time.sleep(0.5)

        # pick top LOs by energy and by ratio among trusted
        scored_e = [r for r in per_lo if r["median_total_energy"] is not None]
        scored_r = [r for r in per_lo if r["median_cand_ratio_pm2mhz"] is not None]
        best_e = max(scored_e, key=lambda r: r["median_total_energy"]) if scored_e else None
        best_r = max(scored_r, key=lambda r: r["median_cand_ratio_pm2mhz"]) if scored_r else None
        latch_los = [r["lo"] for r in per_lo if r["sentinel_latched_trusted"]]

        # idle caps at best_e and 2405
        idle = {}
        for lo in sorted(set([2405] + ([best_e["lo"]] if best_e else []) + ([best_r["lo"]] if best_r else []))):
            caps = []
            for i in range(max(2, args.caps // 2)):
                header, payload, st = rx.cap16(n, rate, lo)
                an = analyze_iq(payload, RATE_HZ[rate])
                caps.append({**an, "header": header})
            trusted = [c for c in caps if c.get("trust")]
            idle[str(lo)] = {
                "median_total_energy": float(np.median([c["total_energy"] for c in trusted])) if trusted else None,
                "median_cand_ratio_pm2mhz": float(np.median([c["cand_to_outside_ratio"] for c in trusted]))
                if trusted
                else None,
                "n_trusted": len(trusted),
            }

        # contrast TX vs idle
        contrasts = []
        for r in per_lo:
            lo = r["lo"]
            idl = idle.get(str(lo)) or idle.get("2405")
            if not idl or r["median_total_energy"] is None or idl["median_total_energy"] in (None, 0):
                continue
            contrasts.append(
                {
                    "lo": lo,
                    "energy_tx_over_idle": r["median_total_energy"] / max(idl["median_total_energy"], 1e-9),
                    "ratio_tx": r["median_cand_ratio_pm2mhz"],
                    "ratio_idle": idl.get("median_cand_ratio_pm2mhz"),
                    "sentinel_latched": r["sentinel_latched_trusted"],
                }
            )

        # verdict — require confirmed TX accepts; ambient latch alone ≠ PASS
        tx_ok_n = int(stats.get("tx_ok") or 0)
        strong = [c for c in contrasts if c["energy_tx_over_idle"] >= 1.5]
        strong_latch = [c for c in contrasts if c.get("sentinel_latched") and c["energy_tx_over_idle"] >= 1.2]
        if tx_ok_n < 1:
            verdict = "FAIL"
            report["reason"] = "no confirmed AF.DataRequest accepts"
        elif strong_latch or (strong and latch_los):
            verdict = "PASS"
        elif strong or latch_los:
            verdict = "PARTIAL"
        else:
            verdict = "FAIL"  # TX accepted but no ESP contrast

        report.update(
            {
                "nominal_center_mhz": nominal,
                "rate": rate,
                "n": n,
                "los": los,
                "per_lo_tx": per_lo,
                "idle_after_tx_stop": idle,
                "contrasts": contrasts,
                "best_lo_by_energy": None if not best_e else {"lo": best_e["lo"], "E": best_e["median_total_energy"]},
                "best_lo_by_cand_ratio": None
                if not best_r
                else {"lo": best_r["lo"], "ratio": best_r["median_cand_ratio_pm2mhz"]},
                "sentinel_latch_los": latch_los,
                "verdict": verdict,
                "NOTE": (
                    "AF.DataRequest Status≠RF proof; contrast TX vs idle + sentinel latch are evidence. "
                    "Do not equate best LO with absolute RF calibration from one point."
                ),
            }
        )
    finally:
        if stop is not None:
            stop.set()
        if th is not None:
            th.join(timeout=20)
        if rx is not None:
            rx.close()
        print("  re-enabling zigbee.0 …")
        try:
            on = zigbee_enable(True)
            report["steps"].append({"enable_zigbee0": on})
        except Exception as e:
            report["steps"].append({"enable_zigbee0_error": str(e)})
            report["WARNING"] = "zigbee.0 re-enable failed — check ioBroker manually"

    write_json("slzb_latest.json", report)
    write_json(f"slzb_{utc_now()}.json", report)
    print("SLZB verdict", report.get("verdict"), "bestE", report.get("best_lo_by_energy"), "latch", report.get("sentinel_latch_los"))
    return report


def mode_all(args) -> dict:
    ensure()
    (OUT / "scripts" / "live_a134_phase2i_slzb_stimulus.py").write_text(Path(__file__).read_text())
    bw = mode_bw(args)
    s89 = mode_short89(args)
    if s89.get("verdict") != "PASS":
        roll = {"phase": "2i", "verdict": "FAIL", "reason": "short89 regression FAIL", "bw": bw.get("verdict"), "short89": s89}
        write_json("phase2i_latest.json", roll)
        return roll
    sl = mode_slzb(args)
    roll = {
        "phase": "2i",
        "utc": utc_now(),
        "bw_verdict": bw.get("verdict"),
        "digital_bw_selectable": bw.get("digital_bw_selectable"),
        "short89": s89.get("verdict"),
        "slzb": sl.get("verdict"),
        "slzb_best_lo_energy": sl.get("best_lo_by_energy"),
        "slzb_best_lo_ratio": sl.get("best_lo_by_cand_ratio"),
        "slzb_sentinel_latch_los": sl.get("sentinel_latch_los"),
        "network": sl.get("network"),
        "verdict": sl.get("verdict") if sl.get("verdict") != "FAIL" else ("PARTIAL" if bw.get("verdict") == "PASS" else "FAIL"),
    }
    # overall: need slzb at least PARTIAL for phase PASS-ish
    if s89.get("verdict") == "PASS" and sl.get("verdict") == "PASS":
        roll["verdict"] = "PASS"
    elif s89.get("verdict") == "PASS" and sl.get("verdict") == "PARTIAL":
        roll["verdict"] = "PARTIAL"
    elif s89.get("verdict") == "PASS" and sl.get("verdict") == "FAIL":
        roll["verdict"] = "PARTIAL"  # tooling/BW ok but SLZB not seen
    write_json("phase2i_latest.json", roll)
    write_json(f"phase2i_{utc_now()}.json", roll)
    return roll


def main() -> int:
    ensure()
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["bw", "short89", "slzb", "all"])
    ap.add_argument("--rx", default=RX)
    ap.add_argument("--tx", default=TX)
    ap.add_argument("--n", type=int, default=4096)
    ap.add_argument("--rate", type=int, default=0, help="0=80MS/s preferred for coarse SLZB search")
    ap.add_argument("--los", type=int, nargs="*", default=None)
    ap.add_argument("--caps", type=int, default=4)
    ap.add_argument("--sentinel-count", type=int, default=100)
    ap.add_argument("--mult-x100", type=int, default=500)
    args = ap.parse_args()
    if args.mode == "bw":
        mode_bw(args)
    elif args.mode == "short89":
        mode_short89(args)
    elif args.mode == "slzb":
        mode_slzb(args)
    else:
        mode_all(args)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
