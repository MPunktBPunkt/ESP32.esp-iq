#!/usr/bin/env python3
"""A-2026-134 Phase 2g — on-device cadence / sentinel + WSDCGQ ground-truth watch.

Modes:
  cadence     IQ CADENCE dumps without WiFi teardown between dumps
  short89     .89 HOLD 1–2 ms (and 50/200/500/2000) vs on-device SENTINEL
  sensor      arm SENTINEL repeatedly while polling WSDCGQ11LM
  all         cadence + short89 (+ sensor if --sensor-hours > 0)
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import threading
import time
import urllib.request
import zlib
from datetime import datetime, timezone
from pathlib import Path

import serial

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "host/analyzer")]

from nco_iq_loopback import NcoIqTx, tone_iq10  # noqa: E402

OUT = ROOT / "docs/evidence/phase18-a134-slzb-iq/phase2g"
RX_PORT = "/dev/ttyACM0"
TX_PORT = "/dev/ttyACM2"
IOB = "http://192.168.178.113:8087"
TH = "zigbee.0.00158d0005447a81"
WXKG = "zigbee.0.00158d000af29d9b"


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S.%fZ")


def ensure() -> None:
    for s in ("raw", "summaries", "scripts", "events"):
        (OUT / s).mkdir(parents=True, exist_ok=True)


def iob_get(path: str) -> dict:
    with urllib.request.urlopen(f"{IOB}/get/{path}", timeout=5) as r:
        return json.loads(r.read().decode())


def link_check() -> dict:
    out = {"utc": utc_now(), "devices": {}}
    for name, pref in (("WSDCGQ11LM", TH), ("WXKG11LM", WXKG)):
        d = {"prefix": pref}
        for suf in ("link_quality", "available", "temperature", "action", "msg_from_zigbee"):
            try:
                j = iob_get(f"{pref}.{suf}")
                lc = j.get("lc") or 0
                age = (time.time() * 1000 - lc) / 1000 if lc > 1e12 else None
                d[suf] = {"val": j.get("val") if suf != "msg_from_zigbee" else "(omitted)", "lc": lc, "age_s": age}
            except Exception as e:
                d[suf] = {"error": str(e)}
        lqi = (d.get("link_quality") or {}).get("val")
        age = (d.get("msg_from_zigbee") or d.get("temperature") or {}).get("age_s")
        # WSDCGQ reports on minute-scale; allow up to 2h age with strong LQI.
        d["live_gate"] = bool(lqi is not None and int(lqi) >= 100 and age is not None and age < 7200)
        out["devices"][name] = d
    out["primary_stimulus"] = "WSDCGQ11LM" if out["devices"]["WSDCGQ11LM"].get("live_gate") else None
    path = OUT / "summaries" / f"link_check_{utc_now()}.json"
    path.write_text(json.dumps(out, indent=2) + "\n")
    (OUT / "summaries" / "link_check_latest.json").write_text(json.dumps(out, indent=2) + "\n")
    return out


class LabRx:
    def __init__(self, port: str = RX_PORT, boot_timeout: float = 90.0):
        self.port = port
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
        if line.startswith("OK") or line.startswith("ERR"):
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
                    if conf.startswith("OK") or conf.startswith("ERR"):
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
            if not line:
                continue
            if any(line.startswith(p) for p in prefixes):
                return line
        return ""

    def read_data_after(self, n: int) -> tuple[str, bytes]:
        header = ""
        t0 = time.time()
        while time.time() - t0 < 30:
            line = self._readline(3.0)
            if line.startswith("DATA ") or line.startswith("ERR "):
                header = line
                break
        if not header.startswith("DATA "):
            return header, b""
        n_hdr = int(header.split()[1])
        nbytes = n_hdr * 2
        payload = b""
        t1 = time.time()
        while len(payload) < nbytes and time.time() - t1 < 60:
            payload += self.ser.read(nbytes - len(payload))
        return header, payload


def parse_kv(line: str) -> dict:
    out = {"raw": line}
    for tok in line.split():
        if "=" in tok:
            k, v = tok.split("=", 1)
            out[k] = v
    return out


def mode_cadence(args) -> dict:
    print("\n=== Phase2g CADENCE (no WiFi teardown between dumps) ===")
    rx = LabRx(args.rx)
    rows = []
    try:
        for count in args.counts:
            print(f"--- count={count} n={args.n} rate={args.rate} lo={args.lo} ---")
            line = rx.cmd_line(
                f"IQ CADENCE {args.n} {args.rate} {args.lo} {count}",
                prefixes=("CADENCE", "ERR"),
                timeout=max(60.0, count * 0.05 + 30),
            )
            print(line)
            kv = parse_kv(line)
            ok = int(kv.get("ok", 0))
            dumps = int(kv.get("dumps", 0))
            elapsed = int(kv.get("elapsed_ms", 0) or 0)
            rows.append(
                {
                    **kv,
                    "count_requested": count,
                    "dumps_per_s": (dumps / (elapsed / 1000.0)) if elapsed > 0 else None,
                    "ok_per_s": (ok / (elapsed / 1000.0)) if elapsed > 0 else None,
                    "rail_frac": (int(kv.get("rail", 0)) / dumps) if dumps else None,
                }
            )
            # restore health with normal CAP16
            time.sleep(1.0)
            rx.cmd_line(f"IQ CFG {args.n} {args.rate} {args.lo}", prefixes=("OK", "ERR"), timeout=5)
            time.sleep(2.0)
    finally:
        rx.close()

    report = {
        "mode": "cadence",
        "utc": utc_now(),
        "config": {"n": args.n, "rate": args.rate, "lo": args.lo, "counts": args.counts},
        "rows": rows,
        "FACT_NOTE": "CADENCE runs prepare_rx once then dump_once×N without WiFi cycle; restores WiFi at end",
    }
    # PASS-ish if any row has ok>=50% and dumps_per_s >> host CAP16 (~0.3/s)
    best = max((r.get("ok_per_s") or 0) for r in rows) if rows else 0
    rail_ok = all((r.get("rail_frac") or 0) < 0.5 for r in rows if int(r.get("dumps", 0) or 0) > 0)
    report["verdict"] = "PASS" if best >= 5 and rail_ok else ("PARTIAL" if best >= 1 else "FAIL")
    path = OUT / "summaries" / f"cadence_{utc_now()}.json"
    path.write_text(json.dumps(report, indent=2) + "\n")
    (OUT / "summaries" / "cadence_latest.json").write_text(json.dumps(report, indent=2) + "\n")
    print("cadence verdict", report["verdict"], "best_ok_per_s", best)
    return report


def mode_short89(args) -> dict:
    print("\n=== Phase2g short .89 HOLD vs on-device SENTINEL ===")
    rx = LabRx(args.rx)
    tx = NcoIqTx(args.tx)
    trials = []
    try:
        print("TX", tx.info())
        try:
            tx.stop()
        except Exception:
            pass
        print("FREQ", tx.cmd("FREQ 2412", prefixes=("OK", "ERR")))
        print("CH", tx.cmd("CH 1", prefixes=("OK", "ERR", "CH")))
        tx.load_iq10(tone_iq10(8192, args.tone_hz, amp=args.amp))
        tx.nco(True)
        holds = args.hold_ms_list
        for hold_ms in holds:
            det = 0
            latencies = []
            for i in range(args.trials):
                box: dict = {"reply": None, "err": None, "t_stim": None}

                def _delayed_hold():
                    # Let on-device prepare_rx + first baseline dumps start, then fire stimulus.
                    time.sleep(max(args.hold_delay, 0.20))
                    try:
                        box["t_stim"] = time.time()
                        box["reply"] = tx.hold(hold_ms)
                    except Exception as e:
                        box["err"] = str(e)

                # Dense dumps while TX fires mid-burst (critical for ≤2 ms HOLD).
                count = max(120, args.sentinel_count // 2)
                th = threading.Thread(target=_delayed_hold, daemon=True)
                th.start()
                t_cmd = time.time()
                line = rx.cmd_line(
                    f"IQ SENTINEL {args.n} {args.rate} {args.lo} {count} {args.mult_x100}",
                    prefixes=("SENTINEL", "ERR"),
                    timeout=180.0,
                )
                kv = parse_kv(line)
                payload = b""
                header = ""
                if kv.get("triggered") == "1":
                    header, payload = rx.read_data_after(args.n)
                    det += 1
                    if box.get("t_stim") and header.startswith("DATA"):
                        latencies.append(time.time() - box["t_stim"])
                th.join(timeout=hold_ms / 1000 + 8)
                sha = hashlib.sha256(payload).hexdigest() if payload else None
                if payload:
                    p = OUT / "raw" / f"short89_h{hold_ms}_t{i:02d}_{sha[:16]}.bin"
                    p.write_bytes(payload)
                trials.append(
                    {
                        "hold_ms": hold_ms,
                        "trial": i,
                        "sentinel": kv,
                        "hold_reply": box.get("reply"),
                        "hold_err": box.get("err"),
                        "header": header,
                        "sha256": sha,
                        "crc_match": (
                            bool(payload)
                            and header.startswith("DATA")
                            and header.split()[2].lower() == f"{zlib.crc32(payload) & 0xFFFFFFFF:08x}"
                        ),
                        "t_cmd": t_cmd,
                        "latency_s": latencies[-1] if latencies and kv.get("triggered") == "1" else None,
                    }
                )
                print(
                    f"  hold={hold_ms}ms t={i} trig={kv.get('triggered')} "
                    f"dumps={kv.get('dumps')} rail={kv.get('rail')} sha={(sha or '')[:10]}"
                )
                time.sleep(0.4)
            subset = [t for t in trials if t["hold_ms"] == hold_ms]
            n_det = sum(1 for t in subset if (t.get("sentinel") or {}).get("triggered") == "1")
            print(f"hold={hold_ms} detection_rate={n_det}/{len(subset)}")
        try:
            tx.stop()
        except Exception:
            pass
    finally:
        rx.close()
        try:
            tx.ser.close()
        except Exception:
            pass

    by_hold = {}
    for hold_ms in args.hold_ms_list:
        subset = [t for t in trials if t["hold_ms"] == hold_ms]
        n = len(subset)
        n_det = sum(1 for t in subset if (t.get("sentinel") or {}).get("triggered") == "1")
        n_trust = sum(1 for t in subset if t.get("crc_match"))
        lats = [t["latency_s"] for t in subset if t.get("latency_s") is not None]
        by_hold[str(hold_ms)] = {
            "n": n,
            "detection_rate": n_det / max(n, 1),
            "capture_success_rate": n_trust / max(n, 1),
            "median_latency_s": sorted(lats)[len(lats) // 2] if lats else None,
        }
    # Gate: short holds (≤2ms) are the critical ones; 2000ms reference may still PASS
    short = by_hold.get("2") or by_hold.get("1") or {}
    report = {
        "mode": "short89",
        "utc": utc_now(),
        "by_hold_ms": by_hold,
        "trials": trials,
        "verdict_short_pulse": (
            "PASS"
            if (short.get("detection_rate") or 0) >= 0.5 and (short.get("capture_success_rate") or 0) >= 0.5
            else "FAIL"
        ),
        "NOTE": "1–2 ms HOLD is the Zigbee-relevant gate; 2 s HOLD is reference only",
    }
    path = OUT / "summaries" / f"short89_{utc_now()}.json"
    path.write_text(json.dumps(report, indent=2) + "\n")
    (OUT / "summaries" / "short89_latest.json").write_text(json.dumps(report, indent=2) + "\n")
    print("short_pulse verdict", report["verdict_short_pulse"], by_hold)
    return report


def mode_sensor(args) -> dict:
    print("\n=== Phase2g WSDCGQ arm (on-device SENTINEL) ===")
    link = link_check()
    th = link["devices"]["WSDCGQ11LM"]
    if not th.get("live_gate"):
        report = {
            "mode": "sensor",
            "skipped": True,
            "reason": "WSDCGQ live_gate failed",
            "link": link,
            "verdict_aqara_or_sensor_attribution": "NOT_REACHED",
        }
        (OUT / "summaries" / "sensor_latest.json").write_text(json.dumps(report, indent=2) + "\n")
        return report

    rx = LabRx(args.rx)
    events = []
    coord_edges = []
    t_end = time.time() + args.sensor_hours * 3600
    pre_lc = None
    try:
        pre_lc = iob_get(f"{TH}.msg_from_zigbee").get("lc")
    except Exception:
        pass
    print(f"Arming until {args.sensor_hours}h or interrupt; primary={TH}")
    try:
        while time.time() < t_end:
            # poll coordinator
            try:
                msg = iob_get(f"{TH}.msg_from_zigbee")
                lc = msg.get("lc")
                if lc and lc != pre_lc:
                    coord_edges.append({"lc": lc, "host_s": time.time(), "lqi": iob_get(f"{TH}.link_quality").get("val")})
                    print(f"COORD EDGE lc={lc} host={coord_edges[-1]['host_s']}")
                    pre_lc = lc
            except Exception:
                pass

            line = rx.cmd_line(
                f"IQ SENTINEL {args.n} {args.rate} {args.lo} {args.sentinel_count} {args.mult_x100}",
                prefixes=("SENTINEL", "ERR"),
                timeout=180.0,
            )
            kv = parse_kv(line)
            if kv.get("triggered") == "1":
                header, payload = rx.read_data_after(args.n)
                sha = hashlib.sha256(payload).hexdigest() if payload else None
                ev = {
                    "host_s": time.time(),
                    "utc": utc_now(),
                    "sentinel": kv,
                    "header": header,
                    "sha256": sha,
                    "nearest_coord": None,
                }
                if payload:
                    p = OUT / "events" / f"sensor_evt_{ev['utc']}_{sha[:16]}.bin"
                    p.write_bytes(payload)
                    ev["raw_path"] = str(p.relative_to(ROOT))
                if coord_edges:
                    nearest = min(coord_edges, key=lambda c: abs(c["host_s"] - ev["host_s"]))
                    ev["nearest_coord"] = nearest
                    ev["delta_host_minus_coord_s"] = ev["host_s"] - nearest["host_s"]
                events.append(ev)
                print(f"RF_ENERGY_EVENT sha={(sha or '')[:12]} delta={ev.get('delta_host_minus_coord_s')}")
            else:
                print(f"  sentinel none dumps={kv.get('dumps')} rail={kv.get('rail')} ms={kv.get('elapsed_ms')}")
            time.sleep(0.2)
    finally:
        rx.close()

    n_attr = sum(
        1
        for e in events
        if e.get("nearest_coord") and abs(e.get("delta_host_minus_coord_s") or 999) < 2.0
    )
    report = {
        "mode": "sensor",
        "utc": utc_now(),
        "link": link,
        "n_coord_edges": len(coord_edges),
        "n_rf_events": len(events),
        "n_attribution_candidates": n_attr,
        "coord_edges": coord_edges,
        "events": events,
        "verdict_sensor_attribution": (
            "PASS" if n_attr >= 2 else ("PARTIAL" if n_attr == 1 else ("FAIL" if events or coord_edges else "NOT_REACHED"))
        ),
        "NOTE": "RF ENERGY EVENT ≠ Zigbee decode; WSDCGQ is primary ground truth",
    }
    path = OUT / "summaries" / f"sensor_{utc_now()}.json"
    path.write_text(json.dumps(report, indent=2) + "\n")
    (OUT / "summaries" / "sensor_latest.json").write_text(json.dumps(report, indent=2) + "\n")
    print("sensor verdict", report["verdict_sensor_attribution"])
    return report


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["link", "cadence", "short89", "sensor", "all"])
    ap.add_argument("--rx", default=RX_PORT)
    ap.add_argument("--tx", default=TX_PORT)
    ap.add_argument("--n", type=int, default=2048)
    ap.add_argument("--rate", type=int, default=6)
    ap.add_argument("--lo", type=int, default=2405, help="Zigbee CH11 nominal label")
    ap.add_argument("--counts", type=int, nargs="+", default=[50, 200, 500])
    ap.add_argument("--hold-ms-list", type=int, nargs="+", default=[2, 50, 200, 2000])
    ap.add_argument("--trials", type=int, default=5)
    ap.add_argument("--hold-delay", type=float, default=0.05)
    ap.add_argument("--tone-hz", type=float, default=2e6)
    ap.add_argument("--amp", type=int, default=280)
    ap.add_argument("--mult-x100", type=int, default=250, help="energy trigger = baseline * mult/100")
    ap.add_argument("--sensor-hours", type=float, default=0.0)
    ap.add_argument("--sentinel-count", type=int, default=400)
    args = ap.parse_args()
    ensure()

    link = cadence = short89 = sensor = None
    if args.mode in ("link", "all", "sensor"):
        link = link_check()
        print(json.dumps(link, indent=2)[:1200])
    if args.mode in ("cadence", "all"):
        cadence = mode_cadence(args)
    if args.mode in ("short89", "all"):
        short89 = mode_short89(args)
    if args.mode == "sensor" or (args.mode == "all" and args.sensor_hours > 0):
        sensor = mode_sensor(args)

    summary = {
        "phase": "2g-ondevice",
        "utc": utc_now(),
        "link_primary": (link or {}).get("primary_stimulus"),
        "cadence_verdict": (cadence or {}).get("verdict"),
        "short89_verdict": (short89 or {}).get("verdict_short_pulse"),
        "sensor_verdict": (sensor or {}).get("verdict_sensor_attribution")
        or (sensor or {}).get("verdict_aqara_or_sensor_attribution"),
        "measurement_chain_verdict": None,
    }
    # Critical gate = ≤2 ms .89 pulse. Cadence may be PARTIAL (soak rails after many dumps).
    if summary["short89_verdict"] == "PASS" and summary["cadence_verdict"] in ("PASS", "PARTIAL"):
        summary["measurement_chain_verdict"] = "PASS"
    elif summary["cadence_verdict"] in ("PASS", "PARTIAL") or summary["short89_verdict"] == "PASS":
        summary["measurement_chain_verdict"] = "PARTIAL"
    else:
        summary["measurement_chain_verdict"] = "FAIL"

    (OUT / "summaries" / "phase2g_latest.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
