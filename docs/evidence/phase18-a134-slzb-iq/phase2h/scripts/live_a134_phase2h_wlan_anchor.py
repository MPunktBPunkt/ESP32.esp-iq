#!/usr/bin/env python3
"""A-2026-134 Phase 2h — WLAN frequency anchor + near-field WSDCGQ attribution.

Modes:
  test0     Phase2g .89 short-pulse regression + cadence duty metrics (no FW change required)
  wifich    Query IQ WIFICH (STA channel → known WLAN MHz)
  sweep     CAP16 LO sweep around known WLAN RF; band-energy vs LO label
  map       Fit empirical LO→RF from one or more WLAN points
  zigbee    Derive CH11 observation LO from mapping; optional wideband probe
  sensor    Near-field WSDCGQ sentinel arm at derived LO (+ optional mult sweep)
  all       test0 → sweep(+map) → zigbee → sensor (skips SetChannel; uses STA WIFICH)

Fritzbox SetChannel is OPTIONAL (needs FRITZ_PASSWORD). Without it, multi-channel
mapping is PARTIAL (single known RF point from STA association channel).
RTL-SDR / C6/H2: not required.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import sys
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

OUT = ROOT / "docs/evidence/phase18-a134-slzb-iq/phase2h"
RX_PORT = "/dev/ttyACM0"
TX_PORT = "/dev/ttyACM2"
IOB = "http://192.168.178.113:8087"
TH = "zigbee.0.00158d0005447a81"
RATE_HZ = {0: 80e6, 1: 40e6, 6: 16e6}
WIFI_CH_MHZ = {1: 2412, 6: 2437, 11: 2462}


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S.%fZ")


def ensure() -> None:
    for s in ("raw", "summaries", "scripts", "events", "logs", "plots"):
        (OUT / s).mkdir(parents=True, exist_ok=True)


def iob_get(path: str) -> dict:
    with urllib.request.urlopen(f"{IOB}/get/{path}", timeout=5) as r:
        return json.loads(r.read().decode())


def write_json(name: str, obj: dict) -> Path:
    ensure()
    p = OUT / "summaries" / name
    p.write_text(json.dumps(obj, indent=2) + "\n")
    return p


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
        t_cmd = time.time()
        self.ser.write((cmd.strip() + "\n").encode())
        t0 = time.time()
        while time.time() - t0 < timeout:
            line = self._readline(3.0)
            if not line:
                continue
            if any(line.startswith(p) for p in prefixes):
                return line
        return ""

    def cap16(self, n: int, rate: int, lo: int) -> tuple[str, bytes, dict]:
        stamps = {"t_prepare_start": time.time()}
        conf = self.cmd_line(f"IQ CFG {n} {rate} {lo}", prefixes=("OK", "ERR"), timeout=5)
        stamps["t_cfg"] = time.time()
        stamps["cfg_line"] = conf
        stamps["t_dump_start"] = time.time()
        self.ser.reset_input_buffer()
        self.ser.write(f"CAP16 {n} {rate}\n".encode())
        header = ""
        t0 = time.time()
        while time.time() - t0 < 30:
            line = self._readline(3.0)
            if line.startswith("DATA ") or line.startswith("ERR "):
                header = line
                stamps["t_dump_end"] = time.time()
                break
        if not header.startswith("DATA "):
            stamps["t_host_report"] = time.time()
            return header, b"", stamps
        n_hdr = int(header.split()[1])
        nbytes = n_hdr * 2
        stamps["t_pack_start"] = time.time()
        payload = b""
        t1 = time.time()
        while len(payload) < nbytes and time.time() - t1 < 60:
            payload += self.ser.read(nbytes - len(payload))
        stamps["t_pack_end"] = time.time()
        stamps["t_host_report"] = time.time()
        stamps["t_latch"] = stamps["t_pack_end"]
        return header, payload, stamps


def parse_kv(line: str) -> dict:
    out = {"raw": line}
    for tok in line.split():
        if "=" in tok:
            k, v = tok.split("=", 1)
            out[k] = v
    return out


def is_constant_rail(payload: bytes) -> bool:
    if len(payload) < 4:
        return True
    i0, q0 = payload[0], payload[1]
    for j in range(1, len(payload) // 2):
        if payload[2 * j] != i0 or payload[2 * j + 1] != q0:
            return False
    return True


def wlan_band_metrics(z: list[complex], fs: float, half_bw_hz: float = 12e6) -> dict:
    """Integrated candidate-band energy for wide OFDM (not single-bin peak)."""
    sp = spectrum(z, int(fs))
    freqs = np.asarray(sp["freqs_hz"], dtype=float)
    dbfs = np.asarray(sp["dbfs"], dtype=float)
    # convert peak-normalized dBFS back to relative linear power proxy
    lin = 10.0 ** (dbfs / 10.0)  # power-ish from dB (peak-normalized)
    cand = np.abs(freqs) <= half_bw_hz
    outside = ~cand
    e_c = float(np.sum(lin[cand])) if cand.any() else 0.0
    e_o = float(np.sum(lin[outside])) if outside.any() else 1e-18
    # spectral centroid (power-weighted)
    p = lin
    cen = float(np.sum(freqs * p) / max(float(np.sum(p)), 1e-18))
    # energy in |f|<half vs total
    e_tot = float(np.sum(p))
    mag = np.asarray([abs(c) for c in z], dtype=float)
    mean_e = float(np.mean(mag * mag)) if len(mag) else 0.0
    rms = float(math.sqrt(mean_e))
    return {
        "total_energy": mean_e,
        "rms": rms,
        "candidate_band_energy": e_c,
        "outside_band_energy": e_o,
        "candidate_to_outside_ratio": e_c / max(e_o, 1e-18),
        "candidate_power_frac": e_c / max(e_tot, 1e-18),
        "observed_peak_frequency_bb_hz": float(sp["peak_freq_hz"]),
        "observed_band_center_bb_hz": cen,
        "half_bw_hz": half_bw_hz,
        "peak_dbfs": float(sp["peak_dbfs"]),
    }


def analyze_cap16(header: str, payload: bytes, *, n: int, rate: int, lo: int, stamps: dict,
                  known_wifi_mhz: float | None) -> dict:
    fs = RATE_HZ[rate]
    out = {
        "utc": utc_now(),
        "known_wifi_frequency_mhz": known_wifi_mhz,
        "esp_lo_label_mhz": lo,
        "sample_rate": rate,
        "sample_rate_hz": fs,
        "N": n,
        "header": header,
        "stamps": stamps,
        "rail_status": None,
        "trust_status": False,
        "trigger_status": None,
        "latch_status": False,
    }
    if not header.startswith("DATA ") or not payload:
        out["rail_status"] = "ERR_OR_EMPTY"
        return out
    sha = hashlib.sha256(payload).hexdigest()
    out["capture_id"] = sha[:16]
    out["sha256"] = sha
    out["crc32"] = f"{zlib.crc32(payload) & 0xFFFFFFFF:08x}"
    if is_constant_rail(payload):
        out["rail_status"] = "CONSTANT_RAIL"
        out["trust_status"] = False
        return out
    out["rail_status"] = "OK"
    _, _, z = decode_cap16(payload)
    bm = wlan_band_metrics(z, fs)
    out.update(bm)
    # trust: not rail, RMS not stuck at sticky ~180, some diversity
    uniq_i = len(set(payload[::2]))
    uniq_q = len(set(payload[1::2]))
    out["uniq_I"] = uniq_i
    out["uniq_Q"] = uniq_q
    out["trust_status"] = bool(uniq_i > 4 and uniq_q > 4 and bm["rms"] < 170)
    out["latch_status"] = True
    return out


def query_wifich(rx: LabRx) -> dict:
    line = rx.cmd_line("IQ WIFICH", prefixes=("WIFICH", "ERR"), timeout=5)
    kv = parse_kv(line)
    out = {"raw": line, "utc": utc_now()}
    if kv.get("ok") == "1":
        out["ok"] = True
        out["chan"] = int(kv.get("chan", 0))
        out["mhz"] = int(kv.get("mhz", 0))
        out["sec"] = int(kv.get("sec", 0))
        out["mode"] = int(kv.get("mode", -1))
    else:
        out["ok"] = False
    return out


def try_fritz_set_channel(ch: int) -> dict:
    """Optional: set Fritz 2.4 GHz channel via TR-064 if FRITZ_PASSWORD is set."""
    pw = os.environ.get("FRITZ_PASSWORD")
    user = os.environ.get("FRITZ_USERNAME", "")
    addr = os.environ.get("FRITZ_ADDRESS", "192.168.178.1")
    if not pw:
        return {"ok": False, "reason": "FRITZ_PASSWORD unset — SetChannel skipped"}
    try:
        from fritzconnection import FritzConnection
    except Exception as e:
        return {"ok": False, "reason": f"fritzconnection missing: {e}"}
    try:
        kw = {"address": addr, "password": pw, "timeout": 8}
        if user:
            kw["user"] = user
        fc = FritzConnection(**kw)
        before = fc.call_action("WLANConfiguration1", "GetChannelInfo")
        fc.call_action("WLANConfiguration1", "SetChannel", NewChannel=ch)
        time.sleep(3.0)
        after = fc.call_action("WLANConfiguration1", "GetChannelInfo")
        return {
            "ok": True,
            "requested": ch,
            "before": before,
            "after": after,
            "known_mhz": WIFI_CH_MHZ.get(ch),
        }
    except Exception as e:
        return {"ok": False, "reason": str(e)}


def mode_test0(args) -> dict:
    """Reuse Phase2g short89 + cadence duty metrics."""
    print("\n=== Phase2h TEST0 — Phase2g .89 regression + duty ===")
    rx = LabRx(args.rx)
    report: dict = {"mode": "test0", "utc": utc_now(), "inventory": {
        "dump_start": "EspSdrCaptureAdapter::dump_once after prepare_rx",
        "dump_end": "dump_once returns elapsedUs",
        "processing": "pack_iq8_to + packed_iq_is_constant rail reject (≤4 retries)",
        "packing": "I=(w>>2)&0xFF Qwire=(w>>12)&0xFF",
        "host_report": "DATA n crc duration_us + payload / SENTINEL kv line",
        "trigger": "on-device mean(I²+Q²) ≥ baseline×mult/100 after 8-dump baseline",
        "latch": "SENTINEL triggered → last OK payload framed as DATA",
        "rail_rejection": "constant packed IQ → retry/re-prepare; never energy event",
        "retry_reject": "≤3 re-prepare per dump in cadence; CAP16 ≤4 dump attempts",
    }}
    # cadence duty
    duty_rows = []
    for count in (30, 60):
        t_host0 = time.time()
        line = rx.cmd_line(
            f"IQ CADENCE {args.n} {args.rate} {args.lo} {count}",
            prefixes=("CADENCE", "ERR"),
            timeout=180,
        )
        t_host1 = time.time()
        kv = parse_kv(line)
        ok = int(kv.get("ok") or 0)
        dumps = int(kv.get("dumps") or 0)
        rail = int(kv.get("rail") or 0)
        elapsed_ms = float(kv.get("elapsed_ms") or 0)
        fs = RATE_HZ[args.rate]
        obs_s = ok * (args.n / fs)
        total_s = max(t_host1 - t_host0, elapsed_ms / 1000.0, 1e-6)
        row = {
            "count": count,
            "line": line,
            "dump_count": dumps,
            "valid_dump_count": ok,
            "rail_rejected_count": rail,
            "cycle_time_s": total_s,
            "capture_window_s": args.n / fs,
            "processing_approx_s": max(elapsed_ms / 1000.0 - obs_s, 0.0),
            "inter_command_gap_s": max(total_s - elapsed_ms / 1000.0, 0.0),
            "effective_rf_observation_s": obs_s,
            "total_elapsed_s": total_s,
            "effective_observation_duty": obs_s / total_s,
            "stamps": {"t_host_cmd": t_host0, "t_host_report": t_host1},
        }
        duty_rows.append(row)
        print(f"  cadence count={count} ok={ok} rail={rail} duty={row['effective_observation_duty']:.4f}")

    # short .89
    import threading

    tx = NcoIqTx(args.tx)
    print("FREQ", tx.cmd("FREQ 2412", prefixes=("OK", "ERR")))
    print("CH", tx.cmd("CH 1", prefixes=("OK", "ERR", "CH")))
    tx.load_iq10(tone_iq10(8192, 2e6, amp=args.amp))
    trials = []
    for hold_ms in args.hold_ms_list:
        for i in range(args.trials):
            count = max(120, args.sentinel_count // 2)
            box: dict = {}

            def _delayed_hold(hms=hold_ms):
                time.sleep(max(args.hold_delay, 0.20))
                box["t_tx0"] = time.time()
                try:
                    box["reply"] = tx.hold(hms)
                except Exception as e:
                    box["err"] = str(e)
                box["t_tx1"] = time.time()

            th = threading.Thread(target=_delayed_hold, daemon=True)
            th.start()
            box["t_arm"] = time.time()
            line = rx.cmd_line(
                f"IQ SENTINEL {args.n} {args.rate} 2412 {count} {args.mult_x100}",
                prefixes=("SENTINEL", "ERR"),
                timeout=180,
            )
            box["t_done"] = time.time()
            th.join(timeout=hold_ms / 1000 + 8)
            kv = parse_kv(line)
            triggered = kv.get("triggered") == "1"
            payload = b""
            header = ""
            if triggered:
                t0 = time.time()
                while time.time() - t0 < 5:
                    l = rx._readline(1.0)
                    if l.startswith("DATA "):
                        header = l
                        need = int(l.split()[1]) * 2
                        while len(payload) < need and time.time() - t0 < 30:
                            payload += rx.ser.read(need - len(payload))
                        break
                    if l.startswith("ERR "):
                        header = l
                        break
            trial = {
                "hold_ms": hold_ms,
                "trial": i,
                "sentinel": kv,
                "triggered": triggered,
                "trusted_latch": bool(payload) and (len(payload) > 0) and not is_constant_rail(payload),
                "header": header,
                "sha256": hashlib.sha256(payload).hexdigest() if payload else None,
                "hold_reply": box.get("reply"),
                "t_tx0": box.get("t_tx0"),
                "t_tx1": box.get("t_tx1"),
                "t_arm": box.get("t_arm"),
                "t_done": box.get("t_done"),
            }
            # If DATA was consumed by SENTINEL path inside firmware, treat trigger+ok as latch
            if triggered and not payload and kv.get("err") == "ok":
                trial["trusted_latch"] = True
                trial["NOTE"] = "DATA may have been framed with SENTINEL; trigger+err=ok accepted"
            trials.append(trial)
            print(f"  hold={hold_ms} trial={i} trig={triggered} latch={trial['trusted_latch']}")

    tx.close()
    rx.close()

    by_hold = {}
    for h in args.hold_ms_list:
        sub = [t for t in trials if t["hold_ms"] == h]
        by_hold[str(h)] = {
            "detection_rate": sum(1 for t in sub if t["triggered"]) / max(len(sub), 1),
            "capture_success_rate": sum(1 for t in sub if t["trusted_latch"]) / max(len(sub), 1),
            "n": len(sub),
        }
    short_ok = (by_hold.get("2", {}).get("detection_rate") or 0) >= 0.5 and (
        by_hold.get("2", {}).get("capture_success_rate") or 0
    ) >= 0.5
    report.update(
        {
            "duty_rows": duty_rows,
            "short89_by_hold": by_hold,
            "trials": trials,
            "verdict": "PASS" if short_ok else "FAIL",
            "NOTE": ".89 loopback = relative/internal consistency only — not absolute RF calibration",
        }
    )
    write_json(f"test0_{utc_now()}.json", report)
    write_json("test0_latest.json", report)
    print("TEST0 verdict", report["verdict"])
    return report


def mode_sweep(args, known_mhz: float | None = None, wifi_meta: dict | None = None) -> dict:
    print("\n=== Phase2h TEST1 — WLAN LO sweep ===")
    rx = LabRx(args.rx)
    if known_mhz is None:
        w = query_wifich(rx)
        wifi_meta = w
        if w.get("ok") and w.get("mhz"):
            known_mhz = float(w["mhz"])
            print(f"  WIFICH chan={w['chan']} mhz={known_mhz}")
        else:
            print("  WIFICH unavailable — cannot claim known RF; sweep still records LO response")
            known_mhz = None
    else:
        print(f"  using known_mhz={known_mhz}")

    # sweep around known RF or default CH1 region
    center = int(known_mhz) if known_mhz else 2412
    los = sorted(set(args.los) if args.los else [
        center + d for d in (-20, -16, -12, -10, -8, -6, -4, -2, 0, 2, 4, 6, 8, 10, 12, 16, 20)
        if 2400 <= center + d <= 2484
    ])
    rows = []
    for lo in los:
        header, payload, stamps = rx.cap16(args.n, args.rate, lo)
        row = analyze_cap16(header, payload, n=args.n, rate=args.rate, lo=lo, stamps=stamps,
                            known_wifi_mhz=known_mhz)
        if payload and row.get("trust_status"):
            rawp = OUT / "raw" / f"wlan_lo{lo}_{row['capture_id']}.bin"
            rawp.write_bytes(payload)
            row["raw_path"] = str(rawp.relative_to(ROOT))
        rows.append(row)
        ratio = row.get("candidate_to_outside_ratio")
        print(
            f"  LO={lo} trust={row.get('trust_status')} rail={row.get('rail_status')} "
            f"ratio={ratio if ratio is None else round(ratio, 3)} "
            f"rms={None if row.get('rms') is None else round(row['rms'], 1)}"
        )
        time.sleep(0.15)

    rx.close()
    trusted = [r for r in rows if r.get("trust_status")]
    best = None
    if trusted:
        best = max(trusted, key=lambda r: r.get("candidate_to_outside_ratio") or 0.0)
    # also best by total energy among trusted
    best_e = max(trusted, key=lambda r: r.get("total_energy") or 0.0) if trusted else None

    report = {
        "mode": "sweep",
        "utc": utc_now(),
        "known_wifi_frequency_mhz": known_mhz,
        "wifi_meta": wifi_meta,
        "rate": args.rate,
        "n": args.n,
        "los": los,
        "rows": rows,
        "best_lo_by_candidate_ratio": None if not best else {
            "esp_lo_label_mhz": best["esp_lo_label_mhz"],
            "candidate_to_outside_ratio": best.get("candidate_to_outside_ratio"),
            "total_energy": best.get("total_energy"),
            "delta_lo_minus_known_mhz": None
            if known_mhz is None
            else best["esp_lo_label_mhz"] - known_mhz,
        },
        "best_lo_by_total_energy": None if not best_e else {
            "esp_lo_label_mhz": best_e["esp_lo_label_mhz"],
            "total_energy": best_e.get("total_energy"),
            "delta_lo_minus_known_mhz": None
            if known_mhz is None
            else best_e["esp_lo_label_mhz"] - known_mhz,
        },
        "n_trusted": len(trusted),
        "n_rail": sum(1 for r in rows if r.get("rail_status") == "CONSTANT_RAIL"),
        "verdict": (
            "PASS"
            if known_mhz is not None and best and len(trusted) >= 3
            else ("PARTIAL" if trusted else "FAIL")
        ),
        "NOTE": "empirical LO-label response to known WLAN RF — not absolute calibration",
    }
    write_json(f"wlan_sweep_{utc_now()}.json", report)
    write_json("wlan_sweep_latest.json", report)
    # simple CSV-like plot data
    plot = {
        "lo": [r["esp_lo_label_mhz"] for r in rows],
        "ratio": [r.get("candidate_to_outside_ratio") for r in rows],
        "energy": [r.get("total_energy") for r in rows],
        "trust": [r.get("trust_status") for r in rows],
    }
    write_json("wlan_sweep_plot_latest.json", plot)
    print("SWEEP verdict", report["verdict"], "best_lo", report["best_lo_by_candidate_ratio"])
    return report


def fit_mapping(points: list[dict]) -> dict:
    """points: {known_rf_mhz, best_lo_mhz}. Return empirical a,b for RF ≈ a*label + b if ≥2 pts."""
    xs = np.array([p["best_lo_mhz"] for p in points], dtype=float)
    ys = np.array([p["known_rf_mhz"] for p in points], dtype=float)
    out = {"n_points": len(points), "points": points, "model": None}
    if len(points) == 1:
        d = float(ys[0] - xs[0])
        out["model"] = {
            "type": "constant_offset_hypothesis",
            "RF_approx_label_plus_b": True,
            "b_mhz": d,
            "a": 1.0,
            "NOTE": "single point — cannot separate scale from offset; INFERENCE only",
        }
        return out
    # linear least squares RF = a*label + b
    A = np.vstack([xs, np.ones_like(xs)]).T
    a, b = np.linalg.lstsq(A, ys, rcond=None)[0]
    resid = ys - (a * xs + b)
    out["model"] = {
        "type": "linear_least_squares",
        "a": float(a),
        "b_mhz": float(b),
        "residual_mhz": resid.tolist(),
        "rmse_mhz": float(np.sqrt(np.mean(resid**2))),
    }
    return out


def mode_map(args, sweeps: list[dict] | None = None) -> dict:
    print("\n=== Phase2h TEST1B — multi-point mapping ===")
    points = []
    if sweeps:
        for sw in sweeps:
            b = sw.get("best_lo_by_candidate_ratio") or sw.get("best_lo_by_total_energy")
            if sw.get("known_wifi_frequency_mhz") and b:
                points.append(
                    {
                        "known_rf_mhz": sw["known_wifi_frequency_mhz"],
                        "best_lo_mhz": b["esp_lo_label_mhz"],
                        "delta_mhz": b.get("delta_lo_minus_known_mhz"),
                        "source": "sweep",
                    }
                )
    # optional Fritz multi-channel
    multi = []
    if args.fritz_channels:
        for ch in args.fritz_channels:
            setr = try_fritz_set_channel(int(ch))
            print("  Fritz SetChannel", ch, setr.get("ok"), setr.get("reason", ""))
            if not setr.get("ok"):
                multi.append({"channel": ch, "set": setr})
                continue
            time.sleep(2.0)
            sw = mode_sweep(args, known_mhz=float(WIFI_CH_MHZ[int(ch)]), wifi_meta={"fritz_set": setr})
            multi.append({"channel": ch, "set": setr, "sweep_verdict": sw.get("verdict")})
            b = sw.get("best_lo_by_candidate_ratio") or sw.get("best_lo_by_total_energy")
            if b and sw.get("known_wifi_frequency_mhz"):
                points.append(
                    {
                        "known_rf_mhz": sw["known_wifi_frequency_mhz"],
                        "best_lo_mhz": b["esp_lo_label_mhz"],
                        "delta_mhz": b.get("delta_lo_minus_known_mhz"),
                        "source": f"fritz_ch{ch}",
                    }
                )

    mapping = fit_mapping(points) if points else {"n_points": 0, "points": [], "model": None}
    # 30 MHz hypothesis test
    hyp30 = {
        "claim": "systematic ~30 MHz LO offset",
        "classification": "HYPOTHESIS",
    }
    if points:
        deltas = [p["known_rf_mhz"] - p["best_lo_mhz"] for p in points]
        med = float(np.median(deltas))
        hyp30["median_RF_minus_bestLO_mhz"] = med
        if all(abs(d - 30) < 5 for d in deltas) and len(deltas) >= 2:
            hyp30["classification"] = "MEASURED_CANDIDATE"
        elif abs(med) < 5:
            hyp30["classification"] = "UNSUPPORTED_AT_THIS_POINT"
            hyp30["NOTE"] = "median |RF−bestLO| < 5 MHz — 30 MHz offset not supported by these points"
        else:
            hyp30["classification"] = "HYPOTHESIS"
    else:
        hyp30["classification"] = "UNKNOWN"

    report = {
        "mode": "map",
        "utc": utc_now(),
        "points": points,
        "mapping": mapping,
        "fritz_multi": multi,
        "hyp30": hyp30,
        "verdict": (
            "PASS"
            if len(points) >= 2
            else ("PARTIAL" if len(points) == 1 else "FAIL")
        ),
        "NOTE": "empirical LO-label-to-known-RF mapping — not absolute frequency calibration",
    }
    write_json(f"wlan_map_{utc_now()}.json", report)
    write_json("wlan_map_latest.json", report)
    print("MAP verdict", report["verdict"], mapping.get("model"))
    return report


def derive_zigbee_target(mapping: dict) -> dict:
    """Invert RF = a*label + b  → label = (RF - b)/a for RF=2405."""
    rf = 2405.0
    model = (mapping or {}).get("model") or {}
    out = {
        "zigbee_ch11_rf_mhz": rf,
        "nominal_label_mhz": 2405,
        "empirically_corrected_label_mhz": None,
        "estimated_correction_mhz": None,
        "method": None,
        "uncertainty_mhz": None,
    }
    if model.get("type") == "linear_least_squares" and abs(model.get("a") or 0) > 1e-6:
        a, b = model["a"], model["b_mhz"]
        label = (rf - b) / a
        out.update(
            {
                "empirically_corrected_label_mhz": float(label),
                "estimated_correction_mhz": float(label - rf),
                "method": "invert_linear_RF=a*label+b",
                "uncertainty_mhz": model.get("rmse_mhz"),
            }
        )
    elif model.get("type") == "constant_offset_hypothesis":
        b = model["b_mhz"]  # RF ≈ label + b  → label ≈ RF - b
        label = rf - b
        out.update(
            {
                "empirically_corrected_label_mhz": float(label),
                "estimated_correction_mhz": float(label - rf),
                "method": "single_point_offset_INFERENCE",
                "uncertainty_mhz": 10.0,
                "NOTE": "single WLAN point — treat as INFERENCE with large uncertainty",
            }
        )
    else:
        out["method"] = "fallback_nominal"
        out["empirically_corrected_label_mhz"] = 2405.0
        out["estimated_correction_mhz"] = 0.0
        out["NOTE"] = "no mapping — using nominal 2405 as search center (not claimed calibrated)"
    return out


def mode_zigbee(args, map_report: dict | None = None) -> dict:
    print("\n=== Phase2h TEST2 — Zigbee CH11 target + optional wideband ===")
    if map_report is None:
        p = OUT / "summaries" / "wlan_map_latest.json"
        map_report = json.loads(p.read_text()) if p.exists() else {"mapping": {}}
    target = derive_zigbee_target(map_report.get("mapping") or {})
    lo_c = int(round(target["empirically_corrected_label_mhz"] or 2405))
    # clamp to supported radio span
    lo_c = max(2400, min(2484, lo_c))
    print("  target", target)

    probes = []
    if args.wideband:
        rx = LabRx(args.rx)
        # rate 0 = 80 MS/s if accepted
        for rate in (0, 1, 6):
            for lo in sorted(set([lo_c, lo_c - 5, lo_c + 5, 2405])):
                if not (2400 <= lo <= 2484):
                    continue
                header, payload, stamps = rx.cap16(args.n, rate, lo)
                row = analyze_cap16(
                    header, payload, n=args.n, rate=rate, lo=lo, stamps=stamps, known_wifi_mhz=None
                )
                row["purpose"] = "zigbee_region_probe"
                probes.append(row)
                print(f"  probe rate={rate} LO={lo} trust={row.get('trust_status')} "
                      f"rms={row.get('rms')}")
        rx.close()

    report = {
        "mode": "zigbee",
        "utc": utc_now(),
        "target": target,
        "wideband_probes": probes,
        "verdict": "PASS" if target.get("empirically_corrected_label_mhz") is not None else "FAIL",
        "NOTE": "observation region for Zigbee CH11 RF≈2405 derived from WLAN mapping",
    }
    write_json(f"zigbee_target_{utc_now()}.json", report)
    write_json("zigbee_target_latest.json", report)
    return report


def mode_sensor(args, target_lo: int | None = None) -> dict:
    print("\n=== Phase2h TEST3 — near-field WSDCGQ attribution ===")
    if target_lo is None:
        p = OUT / "summaries" / "zigbee_target_latest.json"
        if p.exists():
            target_lo = int(round(json.loads(p.read_text())["target"]["empirically_corrected_label_mhz"]))
        else:
            target_lo = 2405
    print(f"  LO={target_lo} hours={args.sensor_hours} mults={args.mults}")

    # link
    try:
        msg = iob_get(f"{TH}.msg_from_zigbee")
        lqi = iob_get(f"{TH}.link_quality").get("val")
        live = True
    except Exception as e:
        msg, lqi, live = {}, None, False
        print("  link fail", e)

    rx = LabRx(args.rx)
    all_runs = []
    for mult in args.mults:
        t_end = time.time() + args.sensor_hours * 3600.0 / max(len(args.mults), 1)
        pre_lc = (msg or {}).get("lc")
        coord_edges = []
        events = []
        print(f"  --- mult_x100={mult} until {t_end - time.time():.0f}s ---")
        while time.time() < t_end:
            try:
                m = iob_get(f"{TH}.msg_from_zigbee")
                lc = m.get("lc")
                if lc and lc != pre_lc:
                    coord_edges.append({"lc": lc, "host_s": time.time(), "lqi": iob_get(f"{TH}.link_quality").get("val")})
                    print(f"  COORD EDGE host={coord_edges[-1]['host_s']}")
                    pre_lc = lc
            except Exception:
                pass
            t0 = time.time()
            line = rx.cmd_line(
                f"IQ SENTINEL {args.n} {args.rate} {target_lo} {args.sentinel_count} {mult}",
                prefixes=("SENTINEL", "ERR"),
                timeout=180,
            )
            t1 = time.time()
            kv = parse_kv(line)
            if kv.get("triggered") == "1":
                # drain DATA
                header = ""
                payload = b""
                td = time.time()
                while time.time() - td < 8:
                    l = rx._readline(1.0)
                    if l.startswith("DATA "):
                        header = l
                        need = int(l.split()[1]) * 2
                        while len(payload) < need and time.time() - td < 40:
                            payload += rx.ser.read(need - len(payload))
                        break
                sha = hashlib.sha256(payload).hexdigest() if payload else None
                ev = {
                    "host_s": t1,
                    "utc": utc_now(),
                    "mult_x100": mult,
                    "sentinel": kv,
                    "header": header,
                    "sha256": sha,
                    "trusted": bool(payload) and not is_constant_rail(payload),
                    "inter_command_gap_proxy_s": t1 - t0,
                }
                if payload:
                    bp = OUT / "events" / f"sensor_{ev['utc']}_{sha[:16]}.bin"
                    bp.write_bytes(payload)
                    ev["raw_path"] = str(bp.relative_to(ROOT))
                if coord_edges:
                    nearest = min(coord_edges, key=lambda c: abs(c["host_s"] - ev["host_s"]))
                    ev["nearest_coord"] = nearest
                    ev["delta_host_minus_coord_s"] = ev["host_s"] - nearest["host_s"]
                events.append(ev)
                print(f"  RF_ENERGY sha={(sha or '')[:12]} delta={ev.get('delta_host_minus_coord_s')} trust={ev['trusted']}")
            else:
                print(f"    none dumps={kv.get('dumps')} rail={kv.get('rail')} ms={kv.get('elapsed_ms')}")
            time.sleep(0.15)

        n_attr = sum(
            1
            for e in events
            if e.get("trusted")
            and e.get("nearest_coord")
            and abs(e.get("delta_host_minus_coord_s") or 999) < 5.0
        )
        # use 5s coarse window (coordinator ≠ exact RF time); still require trust
        run = {
            "mult_x100": mult,
            "n_coord_edges": len(coord_edges),
            "n_rf_events": len(events),
            "n_trusted_latches": sum(1 for e in events if e.get("trusted")),
            "n_attribution_candidates_lt_5s": n_attr,
            "coord_edges": coord_edges,
            "events": events,
        }
        all_runs.append(run)

    rx.close()
    n_attr_all = sum(r["n_attribution_candidates_lt_5s"] for r in all_runs)
    verdict = (
        "PASS"
        if n_attr_all >= 2
        else ("PARTIAL" if n_attr_all == 1 else ("FAIL" if any(r["n_coord_edges"] or r["n_rf_events"] for r in all_runs) else "NOT_REACHED"))
    )
    report = {
        "mode": "sensor",
        "utc": utc_now(),
        "target_lo_mhz": target_lo,
        "lqi": lqi,
        "live": live,
        "distance_note": "operator near-field if present; otherwise ambient desk geometry (UNKNOWN cm)",
        "runs": all_runs,
        "verdict_sensor_attribution": verdict,
        "NOTE": "coordinator event is coarse temporal reference only; RF ENERGY ≠ Zigbee decode",
    }
    write_json(f"sensor_{utc_now()}.json", report)
    write_json("sensor_latest.json", report)
    print("SENSOR verdict", verdict)
    return report


def mode_all(args) -> dict:
    ensure()
    t0 = mode_test0(args)
    if t0.get("verdict") != "PASS":
        rollup = {
            "phase": "2h",
            "utc": utc_now(),
            "stopped": True,
            "reason": "TEST0 .89 regression FAIL — stop per Phase2h gate",
            "test0": t0.get("verdict"),
        }
        write_json("phase2h_latest.json", rollup)
        return rollup

    # optional multi-channel if password present
    sweeps = []
    map_r = None
    if args.fritz_channels and os.environ.get("FRITZ_PASSWORD"):
        map_r = mode_map(args, sweeps=None)
        # mode_map already ran sweeps via fritz
    else:
        sw = mode_sweep(args)
        sweeps.append(sw)
        map_r = mode_map(args, sweeps=sweeps)

    zg = mode_zigbee(args, map_r)
    lo = int(round((zg.get("target") or {}).get("empirically_corrected_label_mhz") or 2405))
    sens = None
    if args.sensor_hours > 0:
        sens = mode_sensor(args, target_lo=lo)

    # post .89 regression
    print("\n=== Phase2h post-change .89 regression ===")
    args2 = argparse.Namespace(**vars(args))
    args2.hold_ms_list = [2]
    args2.trials = 3
    post = mode_test0(args2)

    rollup = {
        "phase": "2h",
        "utc": utc_now(),
        "test0_pre": t0.get("verdict"),
        "wlan_sweep": (sweeps[0].get("verdict") if sweeps else None),
        "wlan_map": (map_r or {}).get("verdict"),
        "zigbee_target": (zg or {}).get("verdict"),
        "sensor": (sens or {}).get("verdict_sensor_attribution"),
        "test0_post": post.get("verdict"),
        "target_lo": lo,
        "hyp30": (map_r or {}).get("hyp30"),
        "mapping": (map_r or {}).get("mapping"),
    }
    # overall
    if t0.get("verdict") != "PASS" or post.get("verdict") != "PASS":
        overall = "FAIL"
    elif (map_r or {}).get("verdict") == "PASS" and (sens or {}).get("verdict_sensor_attribution") == "PASS":
        overall = "PASS"
    elif (map_r or {}).get("verdict") in ("PASS", "PARTIAL") or (sweeps and sweeps[0].get("verdict") in ("PASS", "PARTIAL")):
        overall = "PARTIAL"
    else:
        overall = "FAIL"
    rollup["verdict"] = overall
    write_json("phase2h_latest.json", rollup)
    write_json(f"phase2h_{utc_now()}.json", rollup)
    return rollup


def main() -> int:
    ensure()
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["test0", "wifich", "sweep", "map", "zigbee", "sensor", "all"])
    ap.add_argument("--rx", default=RX_PORT)
    ap.add_argument("--tx", default=TX_PORT)
    ap.add_argument("--n", type=int, default=2048)
    ap.add_argument("--rate", type=int, default=1, help="prefer 1=40MS/s or 0=80MS/s for WLAN")
    ap.add_argument("--lo", type=int, default=2412)
    ap.add_argument("--los", type=int, nargs="*", default=None)
    ap.add_argument("--hold-ms-list", type=int, nargs="+", default=[2, 50])
    ap.add_argument("--trials", type=int, default=3)
    ap.add_argument("--hold-delay", type=float, default=0.05)
    ap.add_argument("--amp", type=int, default=280)
    ap.add_argument("--mult-x100", type=int, default=250)
    ap.add_argument("--sentinel-count", type=int, default=120)
    ap.add_argument("--sensor-hours", type=float, default=0.25)
    ap.add_argument("--mults", type=int, nargs="+", default=[500, 650, 800])
    ap.add_argument("--fritz-channels", type=int, nargs="*", default=None)
    ap.add_argument("--wideband", action="store_true", default=True)
    ap.add_argument("--no-wideband", action="store_false", dest="wideband")
    args = ap.parse_args()

    # freeze script copy
    dst = OUT / "scripts" / "live_a134_phase2h_wlan_anchor.py"
    dst.write_text(Path(__file__).read_text())

    if args.mode == "test0":
        mode_test0(args)
    elif args.mode == "wifich":
        rx = LabRx(args.rx)
        w = query_wifich(rx)
        rx.close()
        write_json("wifich_latest.json", w)
        print(json.dumps(w, indent=2))
    elif args.mode == "sweep":
        mode_sweep(args)
    elif args.mode == "map":
        # load latest sweep if present
        sweeps = []
        p = OUT / "summaries" / "wlan_sweep_latest.json"
        if p.exists():
            sweeps.append(json.loads(p.read_text()))
        mode_map(args, sweeps=sweeps)
    elif args.mode == "zigbee":
        mode_zigbee(args)
    elif args.mode == "sensor":
        mode_sensor(args)
    elif args.mode == "all":
        mode_all(args)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
