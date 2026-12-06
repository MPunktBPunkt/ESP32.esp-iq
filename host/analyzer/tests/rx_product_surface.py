#!/usr/bin/env python3
"""Product RX command surface on one already-flashed esp-iq board.

Sends the existing IQ/RX aliases, checks the error replies, takes one
CAP16 at the evidenced 16380 / rate 6 / label 2412 setting, and scores
that window with the existing host POWER trigger. The threshold is the
host software default. It is not an A-2026-172 specification.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
import time
import zlib
from datetime import datetime, timezone
from pathlib import Path

import serial

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "host" / "analyzer"))

from iqviz import decode_cap16, spectrum  # noqa: E402
from capture import Capture, FrequencyField, Knowledge  # noqa: E402
from trigger.conditions import IqTrigger, PeakTrigger, PowerTrigger  # noqa: E402


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class Board:
    def __init__(self, port: str):
        self.ser = serial.Serial()
        self.ser.port = port
        self.ser.baudrate = 115200
        self.ser.timeout = 0.3
        self.ser.write_timeout = 5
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

    def close(self) -> None:
        self.ser.close()

    def wait_ready(self, timeout_s: float = 25.0) -> str:
        deadline = time.time() + timeout_s
        seen = []
        buf = b""
        while time.time() < deadline:
            chunk = self.ser.read(256)
            if not chunk:
                continue
            buf += chunk
            if b"SerialLab ready" in buf or b"[SYS] state=ready" in buf:
                text = buf.decode("utf-8", "replace")
                seen.append(text[-400:])
                time.sleep(0.4)
                return text[-400:]
        raise TimeoutError("boot line not seen: " + buf.decode("utf-8", "replace")[-400:])

    def command(self, line: str, timeout_s: float = 8.0) -> str:
        self.ser.reset_input_buffer()
        self.ser.write((line + "\n").encode())
        self.ser.flush()
        deadline = time.time() + timeout_s
        buf = b""
        while time.time() < deadline:
            chunk = self.ser.read(256)
            if chunk:
                buf += chunk
            while b"\n" in buf:
                raw, _, buf = buf.partition(b"\n")
                row = raw.decode("utf-8", "replace").strip()
                if row.startswith(("IQ", "OK", "ERR", "DATA", "WIFICH")):
                    return row
        raise TimeoutError(f"no reply to {line!r}: {buf[:200]!r}")

    def dump(self, timeout_s: float = 20.0) -> tuple[str, bytes]:
        self.ser.reset_input_buffer()
        self.ser.write(b"IQ DUMP\n")
        self.ser.flush()
        deadline = time.time() + timeout_s
        buf = b""
        while time.time() < deadline:
            chunk = self.ser.read(256)
            if not chunk:
                continue
            buf += chunk
            nl = buf.find(b"\n")
            if nl < 0:
                continue
            header = buf[:nl].decode("utf-8", "replace")
            if header.startswith("ERR"):
                return header, b""
            if not header.startswith("DATA "):
                buf = buf[nl + 1 :]
                continue
            parts = header.split()
            n = int(parts[1])
            need = n * 2
            payload = buf[nl + 1 :]
            while len(payload) < need and time.time() < deadline:
                payload += self.ser.read(need - len(payload))
            if len(payload) < need:
                raise TimeoutError(f"short DATA payload {len(payload)}/{need}")
            return header, payload[:need]
        raise TimeoutError("no DATA header")


def require(name: str, cond: bool, detail: str, failures: list) -> None:
    print(("PASS" if cond else "FAIL"), name, detail)
    if not cond:
        failures.append({"check": name, "detail": detail})


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("port")
    parser.add_argument("--usb-serial", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    failures: list = []
    board = Board(args.port)
    boot = board.wait_ready(40.0)
    report: dict = {
        "started": now_iso(),
        "port": args.port,
        "usb_serial": args.usb_serial,
        "boot_tail": boot,
        "fw_expected": "0.3.9",
    }
    try:
        help_line = board.command("RX HELP")
        report["help"] = help_line
        require("help", help_line.startswith("IQ HELP product"), help_line, failures)
        require("help_hides_lab", "PLLPROBE" not in help_line and "PLLTRACE" not in help_line, help_line, failures)

        unknown = board.command("PLLPROBE product 2412")
        report["lab_command"] = unknown
        require("lab_rejected", unknown.startswith("ERR unknown"), unknown, failures)

        bad_n = board.command("RX CONFIG 10 6 2412")
        bad_rate = board.command("RX CONFIG 4096 3 2412")
        bad_freq = board.command("RX CONFIG 4096 6 100")
        bad_trig = board.command("RX TRIGGER BAND")
        report["errors"] = {
            "bad_samples": bad_n,
            "bad_rate": bad_rate,
            "bad_freq": bad_freq,
            "trigger": bad_trig,
        }
        require("bad_samples", bad_n.startswith("ERR bad_samples"), bad_n, failures)
        require("bad_rate", bad_rate.startswith("ERR bad_rate"), bad_rate, failures)
        require("bad_freq", bad_freq.startswith("ERR bad_freq"), bad_freq, failures)
        require("bad_trigger", bad_trig.startswith("ERR trigger"), bad_trig, failures)

        cfg = board.command("RX CONFIG 16380 6 2412")
        report["config"] = cfg
        require(
            "config",
            cfg.startswith("OK ") and "n=16380" in cfg and "rate=6" in cfg and "freq_abs=UNKNOWN" in cfg,
            cfg,
            failures,
        )

        trig = board.command("RX TRIGGER POWER")
        report["trigger"] = trig
        require(
            "trigger",
            "mode=POWER" in trig and "threshold=40" in trig and "source=software_default" in trig and "eval=host" in trig,
            trig,
            failures,
        )

        status = board.command("RX STATUS")
        report["status"] = status
        require(
            "status",
            status.startswith("IQSTATUS ")
            and "enabled=1" in status
            and "cfg_n=16380" in status
            and "cfg_rate=6" in status
            and "fs_hz=16000000" in status
            and "freq_abs=UNKNOWN" in status
            and "trigger_mode=POWER" in status
            and "trigger_threshold=40" in status
            and "trigger_eval=host" in status
            and "hardware_pretrigger=NOT_PROVEN" in status,
            status,
            failures,
        )

        cap = board.command("RX CAPTURE", timeout_s=60.0)
        report["capture"] = cap
        require(
            "capture",
            cap.startswith("IQCAP ") and "n=16380" in cap and "rate=6" in cap and "err=ok" in cap and "valid=1" in cap,
            cap,
            failures,
        )
        header, payload = board.dump()
        report["dump_header"] = header
        parts = header.split()
        crc_txt = parts[2] if len(parts) > 2 else ""
        crc_calc = zlib.crc32(payload) & 0xFFFFFFFF
        crc_ok = crc_txt.lower() == f"{crc_calc:08x}" and len(payload) == 16380 * 2
        report["dump_crc_match"] = crc_ok
        report["dump_n"] = len(payload) // 2
        report["payload_sha256"] = hashlib.sha256(payload).hexdigest()
        require("crc", crc_ok, header, failures)

        _i, _q, z = decode_cap16(payload)
        rms = math.sqrt(sum(abs(x) ** 2 for x in z) / len(z))
        spec = spectrum(z, 16_000_000)
        host_cap = Capture(
            capture_id="rx-product",
            timestamp_utc=now_iso(),
            sample_rate_hz=16_000_000,
            sample_count=len(z),
            wire_payload=payload,
            i=_i,
            q=_q,
            z=z,
            center_frequency=FrequencyField(None, Knowledge.UNKNOWN, reference="freq_abs", note="label 2412"),
            source="serial_cap16",
            rate_code=6,
            lo_programmed_mhz=2412,
            payload_crc32=f"{crc_calc:08x}",
        )
        hits = PowerTrigger(threshold=40.0).evaluate(host_cap)
        report["host"] = {
            "rms": rms,
            "fft_peak_bb_hz": spec["peak_freq_hz"],
            "fft_size": spec["fft_size"],
            "power_threshold": 40,
            "power_threshold_source": "software_default",
            "power_hits": len(hits),
            "peak_engine": "host PeakTrigger min_rms default 15, not run as a specification",
            "iq_engine": "host IqTrigger default 60, not run as a specification",
            "freq_abs": "UNKNOWN",
        }
        # Touch the other two engines only to show they still construct.
        PeakTrigger()
        IqTrigger()
        require("host_fft", spec["fft_size"] > 0 and math.isfinite(rms), f"rms={rms:.3f}", failures)
    finally:
        board.close()

    report["ended"] = now_iso()
    report["pass"] = not failures
    report["failures"] = failures
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2) + "\n")
    print("wrote", out, "pass" if report["pass"] else "FAIL")
    return 0 if report["pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
