#!/usr/bin/env python3
"""A-2026-134 Phase 2e — CAP16 raw-buffer forensics (no Zigbee presses).

Fingerprints raw CAP16 payloads BEFORE float/FFT interpretation.
Runs consecutive / reopen / optional RTS-reset matrices.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
import zlib
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import serial

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "host/analyzer")]

from iqviz import decode_cap16, int8  # noqa: E402

OUT = ROOT / "docs/evidence/phase18-a134-slzb-iq/phase2e"
RX_PORT = "/dev/ttyACM0"
SAT_RMS = 170.0
RATE_HZ = {0: 80e6, 1: 40e6, 6: 16e6}


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S.%fZ")


def ensure() -> None:
    for s in ("raw", "summaries", "scripts"):
        (OUT / s).mkdir(parents=True, exist_ok=True)


class Cap16ForensicRx:
    def __init__(self, port: str = RX_PORT, boot_timeout: float = 90.0, do_hw_reset: bool = False):
        self.port = port
        self.ser = serial.Serial()
        self.ser.port = port
        self.ser.baudrate = 115200
        self.ser.timeout = 0.5
        self.ser.write_timeout = 5
        self.ser.dsrdtr = False
        self.ser.rtscts = False
        self.ser.dtr = False
        self.ser.rts = False
        self.ser.open()
        if do_hw_reset:
            self.hw_reset_pulse()
        else:
            try:
                self.ser.setDTR(False)
                self.ser.setRTS(False)
            except Exception:
                pass
        self._wait_ready(boot_timeout)

    def hw_reset_pulse(self) -> None:
        """ESP32 auto-reset via RTS/DTR (classic USB-UART)."""
        try:
            self.ser.setDTR(False)
            self.ser.setRTS(True)
            time.sleep(0.1)
            self.ser.setRTS(False)
            self.ser.setDTR(False)
        except Exception:
            pass
        time.sleep(0.5)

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
                time.sleep(1.2)
                self.ser.reset_input_buffer()
                for _ in range(12):
                    self.ser.write(b"IQ CFG 64 6 2412\n")
                    conf = self._readline(2.5)
                    if conf.startswith("OK") or conf.startswith("ERR"):
                        self.ser.reset_input_buffer()
                        return
                    time.sleep(0.4)
                    self.ser.reset_input_buffer()
                raise RuntimeError(f"banner seen but CFG failed last={conf!r}")
        raise RuntimeError("IqSerialLab not ready")

    def status(self) -> str:
        self.ser.reset_input_buffer()
        self.ser.write(b"IQ STATUS\n")
        return self._readline(3.0)

    def cfg(self, n: int, rate: int, freq: int) -> str:
        self.ser.reset_input_buffer()
        self.ser.write(f"IQ CFG {n} {rate} {freq}\n".encode())
        t0 = time.time()
        while time.time() - t0 < 4:
            line = self._readline(1.5)
            if line.startswith("OK") or line.startswith("ERR"):
                return line
        return ""

    def cap16_raw(self, n: int, rate: int) -> tuple[str, bytes, dict]:
        """Return header, raw payload bytes, timing stamps. No float conversion yet.

        Phase2e post-fix firmware may reject sticky constant-rail dumps with ERR
        (IQ_ERR_INCOMPLETE). Callers must tolerate empty payload + ERR header.
        """
        t_cmd = time.time()
        self.ser.reset_input_buffer()
        self.ser.write(f"CAP16 {n} {rate}\n".encode())
        header = ""
        t0 = time.time()
        while time.time() - t0 < 45:
            line = self._readline(3.0)
            if line.startswith("DATA ") or line.startswith("ERR "):
                header = line
                break
        t_header = time.time()
        if header.startswith("ERR "):
            t_done = time.time()
            stamps = {
                "t_cmd": t_cmd,
                "t_header": t_header,
                "t_done": t_done,
                "duration_us_header": None,
                "n_header": 0,
                "crc_header": None,
                "crc_host_zlib": None,
                "crc_match": None,
                "payload_len": 0,
                "err": header,
            }
            return header, b"", stamps
        if not header.startswith("DATA "):
            raise RuntimeError(f"CAP16 fail: {header!r}")
        parts = header.split()
        n_hdr = int(parts[1])
        crc_hex = parts[2].lower()
        dur_us = int(parts[3]) if len(parts) > 3 else None
        nbytes = n_hdr * 2
        payload = b""
        t1 = time.time()
        while len(payload) < nbytes and time.time() - t1 < 60:
            payload += self.ser.read(nbytes - len(payload))
        t_done = time.time()
        host_crc = f"{zlib.crc32(payload) & 0xFFFFFFFF:08x}"
        stamps = {
            "t_cmd": t_cmd,
            "t_header": t_header,
            "t_done": t_done,
            "duration_us_header": dur_us,
            "n_header": n_hdr,
            "crc_header": crc_hex,
            "crc_host_zlib": host_crc,
            "crc_match": host_crc == crc_hex,
            "payload_len": len(payload),
            "err": None,
        }
        return header, payload, stamps


def fingerprint(seq: int, payload: bytes, header: str, stamps: dict, *, n: int, rate: int, lo: int, tag: str) -> dict:
    """Metrics from RAW bytes first; decode only for RMS/DC classification."""
    err = bool(header.startswith("ERR ")) or not payload
    if err:
        return {
            "seq": seq,
            "tag": tag,
            "host_wall_s": time.time(),
            "host_utc": utc_now(),
            "lo_mhz_configured": lo,
            "rate_code": rate,
            "n": n,
            "header": header,
            "stamps": stamps,
            "raw_payload_len": 0,
            "sha256": None,
            "crc32": None,
            "first_32_raw_hex": "",
            "last_32_raw_hex": "",
            "first_sample_i8": {"I": None, "Q_bb": None},
            "last_sample_i8": {"I": None, "Q_bb": None},
            "raw_unique_I_bytes": 0,
            "raw_unique_Q_bytes": 0,
            "rms": None,
            "dc_abs": None,
            "peak_env": None,
            "iq_real_mean": None,
            "iq_imag_mean": None,
            "iq_real_min": None,
            "iq_real_max": None,
            "iq_imag_min": None,
            "iq_imag_max": None,
            "clip_frac_mag_ge_120": None,
            "saturated": False,
            "flat_dc": False,
            "spectrum_trust": False,
            "transport_ok": False,
            "firmware_rejected_constant": "incomplete" in header.lower() or "ERR" in header,
            "NOTE_decode": "ERR/empty payload — no RMS decode (post-fix reject path)",
        }

    sha = hashlib.sha256(payload).hexdigest()
    crc32 = zlib.crc32(payload) & 0xFFFFFFFF
    first32 = payload[:32].hex()
    last32 = payload[-32:].hex() if len(payload) >= 32 else payload.hex()
    # raw int8 view without complex
    i0 = int8(payload[0])
    q0 = -int8(payload[1]) if len(payload) > 1 else None
    iN = int8(payload[-2]) if len(payload) >= 2 else None
    qN = -int8(payload[-1]) if len(payload) >= 1 else None

    # decode for trust metrics (AFTER fingerprint fields)
    _, _, z = decode_cap16(payload)
    z = np.asarray(z, dtype=np.complex128)
    mag = np.abs(z)
    rms = float(np.sqrt(np.mean(np.real(z) ** 2 + np.imag(z) ** 2))) if len(z) else 0.0
    dc = float(np.abs(np.mean(z))) if len(z) else 0.0
    peak = float(np.max(mag)) if len(z) else 0.0
    re = np.real(z)
    im = np.imag(z)
    flat_dc = bool(peak > 0 and abs(rms - dc) / max(peak, 1e-9) < 0.02 and float(np.std(mag)) < 1.0)
    saturated = rms >= SAT_RMS
    # constant-rail detector on raw bytes
    uniq = len(set(payload[::2])) if payload else 0
    uniq_q = len(set(payload[1::2])) if len(payload) > 1 else 0
    constant_rail = uniq == 1 and uniq_q == 1 and len(payload) >= 4

    return {
        "seq": seq,
        "tag": tag,
        "host_wall_s": time.time(),
        "host_utc": utc_now(),
        "lo_mhz_configured": lo,
        "rate_code": rate,
        "n": n,
        "header": header,
        "stamps": stamps,
        "raw_payload_len": len(payload),
        "sha256": sha,
        "crc32": f"{crc32:08x}",
        "first_32_raw_hex": first32,
        "last_32_raw_hex": last32,
        "first_sample_i8": {"I": i0, "Q_bb": q0},
        "last_sample_i8": {"I": iN, "Q_bb": qN},
        "raw_unique_I_bytes": uniq,
        "raw_unique_Q_bytes": uniq_q,
        "rms": rms,
        "dc_abs": dc,
        "peak_env": peak,
        "iq_real_mean": float(np.mean(re)) if len(z) else None,
        "iq_imag_mean": float(np.mean(im)) if len(z) else None,
        "iq_real_min": float(np.min(re)) if len(z) else None,
        "iq_real_max": float(np.max(re)) if len(z) else None,
        "iq_imag_min": float(np.min(im)) if len(z) else None,
        "iq_imag_max": float(np.max(im)) if len(z) else None,
        "clip_frac_mag_ge_120": float(np.mean(mag >= 120)) if len(z) else None,
        "saturated": saturated,
        "flat_dc": flat_dc,
        "constant_rail": constant_rail,
        "spectrum_trust": (not saturated) and (not flat_dc) and (not constant_rail) and uniq > 1,
        "transport_ok": bool(stamps.get("crc_match")),
        "firmware_rejected_constant": False,
        "NOTE_decode": "RMS/DC/trust computed after raw fingerprint; wire = CAP16 I / −Q int8",
    }


def pair_compare(a: dict, b: dict) -> dict:
    sha_a, sha_b = a.get("sha256"), b.get("sha256")
    both_have = bool(sha_a) and bool(sha_b)
    rms_a = a.get("rms")
    rms_b = b.get("rms")
    rms_diff = None
    if rms_a is not None and rms_b is not None:
        rms_diff = abs(rms_a - rms_b)
    return {
        "seq_a": a["seq"],
        "seq_b": b["seq"],
        "sha256_equal": bool(both_have and sha_a == sha_b),
        "crc32_equal": bool(both_have and a.get("crc32") == b.get("crc32")),
        "both_err": (not a.get("sha256")) and (not b.get("sha256")),
        "rms_a": rms_a,
        "rms_b": rms_b,
        "rms_diff": rms_diff,
        "mean_i_diff": abs((a["iq_real_mean"] or 0) - (b["iq_real_mean"] or 0)),
        "mean_q_diff": abs((a["iq_imag_mean"] or 0) - (b["iq_imag_mean"] or 0)),
        "both_flat_dc": a["flat_dc"] and b["flat_dc"],
        "both_sat": a["saturated"] and b["saturated"],
    }


def run_burst(rx: Cap16ForensicRx, *, n: int, rate: int, lo: int, count: int, tag: str, settle_s: float = 0.0) -> list[dict]:
    rows = []
    cfg = rx.cfg(n, rate, lo)
    status0 = rx.status()
    for i in range(count):
        if settle_s > 0 and i > 0:
            time.sleep(settle_s)
        header, payload, stamps = rx.cap16_raw(n, rate)
        fp = fingerprint(i, payload, header, stamps, n=n, rate=rate, lo=lo, tag=tag)
        fp["cfg_reply"] = cfg
        fp["iq_status_before_burst"] = status0 if i == 0 else None
        sha_tag = (fp["sha256"] or "ERR")[:16]
        raw_path = OUT / "raw" / f"{tag}_{i:02d}_{sha_tag}.bin"
        raw_path.write_bytes(payload)
        fp["raw_path"] = str(raw_path.relative_to(ROOT))
        meta_path = raw_path.with_suffix(".json")
        meta_path.write_text(json.dumps(fp, indent=2) + "\n")
        rows.append(fp)
        if fp.get("sha256"):
            print(
                f"  [{tag} {i}] sha={fp['sha256'][:12]}… crc={fp['crc32']} rms={fp['rms']:.1f} "
                f"sat={fp['saturated']} flat={fp['flat_dc']} trust={fp['spectrum_trust']} "
                f"uniqI={fp['raw_unique_I_bytes']} I0={fp['first_sample_i8']}"
            )
        else:
            print(f"  [{tag} {i}] ERR header={header!r} (firmware rejected / no payload)")
    return rows


def classify_replay(rows: list[dict]) -> dict:
    pairs = [pair_compare(rows[i], rows[i + 1]) for i in range(len(rows) - 1)]
    exact = sum(1 for p in pairs if p["sha256_equal"])
    n_err = sum(1 for r in rows if not r.get("sha256"))
    n_ok = sum(1 for r in rows if r.get("sha256"))
    n_const = sum(1 for r in rows if r.get("constant_rail"))
    shas = [r["sha256"] for r in rows if r.get("sha256")]
    case = "C_GENUINELY_DIFFERENT"
    if n_ok == 0 and n_err == len(rows) and rows:
        case = "E_ALL_FIRMWARE_REJECTED"
    elif exact == len(pairs) and pairs and n_ok == len(rows):
        case = "A_EXACT_REPLAY"
    elif exact > 0:
        case = "A_PARTIAL_EXACT_REPLAY"
    elif pairs and all((p["both_sat"] or (p["rms_diff"] is not None and p["rms_diff"] < 1e-6)) for p in pairs) and not any(
        p["sha256_equal"] for p in pairs
    ):
        case = "B_SIMILAR_RMS_BYTE_DIFFERENT"
    return {
        "case": case,
        "n_pairs": len(pairs),
        "n_exact_sha_pairs": exact,
        "pairs": pairs,
        "n_trust": sum(1 for r in rows if r["spectrum_trust"]),
        "n_sat": sum(1 for r in rows if r["saturated"]),
        "n_flat": sum(1 for r in rows if r["flat_dc"]),
        "n_err": n_err,
        "n_ok_payload": n_ok,
        "n_constant_rail_published": n_const,
        "unique_sha": len(set(shas)),
        "sticky_sat_sha_19d396": sum(1 for s in shas if s.startswith("19d396bc65ffecf8")),
    }


def matrix_A(n: int, rate: int, lo: int) -> dict:
    print("\n=== MATRIX A continuous open CAP16×5 ===")
    rx = Cap16ForensicRx(do_hw_reset=False)
    try:
        rows = run_burst(rx, n=n, rate=rate, lo=lo, count=5, tag="A_cont")
    finally:
        rx.close()
    return {"matrix": "A_continuous", "replay": classify_replay(rows), "rows": rows}


def matrix_B(n: int, rate: int, lo: int) -> dict:
    print("\n=== MATRIX B reopen ===")
    rx = Cap16ForensicRx(do_hw_reset=False)
    try:
        first = run_burst(rx, n=n, rate=rate, lo=lo, count=1, tag="B_pre")
    finally:
        rx.close()
    time.sleep(1.0)
    rx2 = Cap16ForensicRx(do_hw_reset=False)
    try:
        rows = run_burst(rx2, n=n, rate=rate, lo=lo, count=5, tag="B_post")
    finally:
        rx2.close()
    cross = None
    if first and rows:
        cross = {
            "pre_sha": first[0]["sha256"],
            "post0_sha": rows[0]["sha256"],
            "pre_equals_post0": first[0]["sha256"] == rows[0]["sha256"],
        }
    return {
        "matrix": "B_reopen",
        "pre": first,
        "post_replay": classify_replay(rows),
        "post_rows": rows,
        "cross_pre_post0": cross,
    }


def matrix_C(n: int, rate: int, lo: int) -> dict:
    print("\n=== MATRIX C ESP RTS reset ===")
    rx = Cap16ForensicRx(do_hw_reset=True)
    try:
        rows = run_burst(rx, n=n, rate=rate, lo=lo, count=5, tag="C_reset")
    finally:
        rx.close()
    return {"matrix": "C_esp_reset", "replay": classify_replay(rows), "rows": rows}


def matrix_D(n: int, rate: int, lo: int) -> dict:
    print("\n=== MATRIX D reset + reopen ===")
    rx = Cap16ForensicRx(do_hw_reset=True)
    try:
        first = run_burst(rx, n=n, rate=rate, lo=lo, count=1, tag="D_pre")
    finally:
        rx.close()
    time.sleep(1.0)
    rx2 = Cap16ForensicRx(do_hw_reset=False)
    try:
        rows = run_burst(rx2, n=n, rate=rate, lo=lo, count=5, tag="D_post")
    finally:
        rx2.close()
    return {
        "matrix": "D_reset_reopen",
        "pre": first,
        "post_replay": classify_replay(rows),
        "post_rows": rows,
    }


def matrix_E_settle(n: int, rate: int, lo: int, settle_s: float = 3.0) -> dict:
    """Hypothesis test: WiFi cycle after each CAP16 needs settle time."""
    print(f"\n=== MATRIX E continuous with settle {settle_s}s ===")
    rx = Cap16ForensicRx(do_hw_reset=False)
    try:
        rows = run_burst(rx, n=n, rate=rate, lo=lo, count=5, tag="E_settle", settle_s=settle_s)
    finally:
        rx.close()
    return {"matrix": "E_settle", "settle_s": settle_s, "replay": classify_replay(rows), "rows": rows}


def matrix_F_wifi_lo_vs_oob(n: int, rate: int) -> dict:
    """Compare WiFi-channel LO 2412 vs OOB labels 2405/2475 (firmware clamps OOB→2412)."""
    print("\n=== MATRIX F LO 2412 vs 2405 vs 2475 ===")
    out = {}
    for lo, tag in ((2412, "F_2412"), (2405, "F_2405"), (2475, "F_2475")):
        rx = Cap16ForensicRx(do_hw_reset=False)
        try:
            rows = run_burst(rx, n=n, rate=rate, lo=lo, count=3, tag=tag, settle_s=2.0)
        finally:
            rx.close()
        out[tag] = {"lo": lo, "replay": classify_replay(rows), "rows": rows}
        time.sleep(1.0)
    return {"matrix": "F_lo_compare", "runs": out}


def compact_row(r: dict) -> dict:
    keys = (
        "seq",
        "sha256",
        "crc32",
        "rms",
        "saturated",
        "flat_dc",
        "spectrum_trust",
        "raw_unique_I_bytes",
        "iq_real_mean",
        "iq_imag_mean",
        "transport_ok",
        "firmware_rejected_constant",
        "constant_rail",
        "header",
    )
    return {k: r.get(k) for k in keys}


def regression_pass_fail(report: dict) -> dict:
    """Post-fix gates: no unexplained sticky sat SHA; no constant-rail published as DATA."""
    A = report.get("A", {})
    replay = A.get("replay", {})
    sticky = int(replay.get("sticky_sat_sha_19d396") or 0)
    n_const = int(replay.get("n_constant_rail_published") or 0)
    n_exact = int(replay.get("n_exact_sha_pairs") or 0)
    n_trust = int(replay.get("n_trust") or 0)
    n_err = int(replay.get("n_err") or 0)
    n_ok = int(replay.get("n_ok_payload") or 0)
    gates = {
        "no_sticky_sat_sha_19d396": sticky == 0,
        "no_constant_rail_published_as_DATA": n_const == 0,
        "no_exact_byte_replay_pairs": n_exact == 0,
        "at_least_one_trusted_or_explicit_reject": (n_trust > 0) or (n_err > 0 and n_ok == 0) or (n_trust > 0 and n_ok > 0),
        "A_case": replay.get("case"),
        "n_trust": n_trust,
        "n_err": n_err,
        "n_ok_payload": n_ok,
        "sticky_count": sticky,
        "constant_rail_count": n_const,
        "exact_sha_pairs": n_exact,
    }
    # PASS if sticky/replay eliminated AND (trusted samples OR honest rejects without publishing rails)
    gates["PASS"] = (
        gates["no_sticky_sat_sha_19d396"]
        and gates["no_constant_rail_published_as_DATA"]
        and gates["no_exact_byte_replay_pairs"]
        and (n_trust >= 2 or (n_err >= 1 and n_const == 0 and sticky == 0))
    )
    return gates


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=2048)
    ap.add_argument("--rate", type=int, default=6)
    ap.add_argument("--lo", type=int, default=2412, help="prefer WiFi channel freq (prepare_rx)")
    ap.add_argument("--skip-reset", action="store_true")
    ap.add_argument(
        "--regression",
        action="store_true",
        help="Post-fix: A continuous + B reopen + E settle only (no RTS matrix C/D/F)",
    )
    ap.add_argument("--tag-prefix", default="", help="prefix raw tags e.g. postfix_")
    args = ap.parse_args()
    ensure()

    def _tag(base: str) -> str:
        return f"{args.tag_prefix}{base}" if args.tag_prefix else base

    report = {
        "phase": "2e-cap16-forensics",
        "mode": "regression" if args.regression else "full_matrix",
        "started_utc": utc_now(),
        "config": {"n": args.n, "rate": args.rate, "lo_default": args.lo, "port": RX_PORT},
        "implementation_notes_FACT": [
            "EspSdrCaptureAdapter dump @0x3fcd0000; SRAM_OWNER 0x600c101c; DUMP_CTRL 0x60033d5c; DUMP_LANE 0x60033d90 (A-121 + source)",
            "After each capture: esp_wifi_disconnect/stop/start/set_channel/connect (source)",
            "Phase2e fix: reject packed constant-rail IQ after up to 4 dump retries → IQ_ERR_INCOMPLETE",
            "Phase2e fix: wait_sta_assoc(2500) before dump; try set_chanfreq for 2400..2484 without silent clamp",
            "IQ DUMP resends last payload; CAP16 always calls capture() anew",
        ],
    }

    print("\n=== MATRIX A continuous open CAP16×5 ===")
    rx = Cap16ForensicRx(do_hw_reset=False)
    try:
        A_rows = run_burst(rx, n=args.n, rate=args.rate, lo=args.lo, count=5, tag=_tag("A_cont"))
    finally:
        rx.close()
    A = {"matrix": "A_continuous", "replay": classify_replay(A_rows), "rows": A_rows}
    report["A"] = {k: v for k, v in A.items() if k != "rows"}
    report["A"]["rows_compact"] = [compact_row(r) for r in A_rows]

    B = matrix_B(args.n, args.rate, args.lo)
    # retag not applied inside matrix_B — acceptable for regression evidence
    report["B"] = {
        "matrix": B["matrix"],
        "cross_pre_post0": B["cross_pre_post0"],
        "post_replay": B["post_replay"],
        "pre_sha": B["pre"][0]["sha256"] if B["pre"] else None,
        "post_compact": [compact_row(r) for r in B["post_rows"]],
    }

    if not args.regression and not args.skip_reset:
        C = matrix_C(args.n, args.rate, args.lo)
        report["C"] = {
            "matrix": C["matrix"],
            "replay": C["replay"],
            "rows_compact": [compact_row(r) for r in C["rows"]],
        }
        D = matrix_D(args.n, args.rate, args.lo)
        report["D"] = {
            "matrix": D["matrix"],
            "post_replay": D["post_replay"],
            "pre_sha": D["pre"][0]["sha256"] if D["pre"] else None,
            "post_compact": [compact_row(r) for r in D["post_rows"]],
        }

    E = matrix_E_settle(args.n, args.rate, args.lo, settle_s=3.0)
    report["E"] = {
        "matrix": E["matrix"],
        "settle_s": E["settle_s"],
        "replay": E["replay"],
        "rows_compact": [compact_row(r) for r in E["rows"]],
    }

    if not args.regression:
        F = matrix_F_wifi_lo_vs_oob(args.n, args.rate)
        report["F"] = {
            "matrix": F["matrix"],
            "runs": {
                k: {
                    "lo": v["lo"],
                    "replay": v["replay"],
                    "rows_compact": [compact_row(r) for r in v["rows"]],
                }
                for k, v in F["runs"].items()
            },
        }

    a_case = A["replay"]["case"]
    report["Q_answers_draft"] = {
        "Q1_byte_identical_sat": a_case,
        "Q1_unique_sha_in_A": A["replay"]["unique_sha"],
        "Q2_reopen_cross": B.get("cross_pre_post0"),
        "Q2_post_case": B["post_replay"]["case"],
        "Q3_reset_case": (report.get("C") or {}).get("replay", {}).get("case"),
        "Q5_stale_reuse": a_case.startswith("A_"),
        "E_settle_trust": E["replay"]["n_trust"],
        "E_settle_sat": E["replay"]["n_sat"],
        "A_n_err": A["replay"].get("n_err"),
        "A_n_trust": A["replay"].get("n_trust"),
        "A_sticky_19d396": A["replay"].get("sticky_sat_sha_19d396"),
    }
    report["regression_gates"] = regression_pass_fail(report)

    path = OUT / "summaries" / f"forensics_{utc_now()}.json"
    path.write_text(json.dumps(report, indent=2) + "\n")
    latest = OUT / "summaries" / "forensics_latest.json"
    latest.write_text(json.dumps(report, indent=2) + "\n")
    print(f"\nWrote {path}")
    print(json.dumps(report["Q_answers_draft"], indent=2))
    print("regression_gates:", json.dumps(report["regression_gates"], indent=2))
    return 0 if report["regression_gates"]["PASS"] or not args.regression else 2


if __name__ == "__main__":
    raise SystemExit(main())
