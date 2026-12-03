#!/usr/bin/env python3
"""Product-path register baseline after IQ CFG + CAP16.

There is no FREQ command on the RX. The existing path is
IQ CFG <n> <rate> <mhz> then CAP16. This script does not change that
sequence and does not call PLLPROBE or set_rf_freq_offset.

FREQ 2405 is included because the parser accepts it. The note that the
product path maps 2405 onto the 2412 channel is prior evidence, stored
beside the raw row, not derived from this run.
"""
from __future__ import annotations

import argparse
import json
import time
from datetime import datetime, timezone
from pathlib import Path

import serial

ROOT = Path(__file__).resolve().parents[3]
FREQS = (2412, 2437, 2462, 2405)


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class LabRx:
    def __init__(self, port: str):
        self.ser = serial.Serial()
        self.ser.port = port
        self.ser.baudrate = 115200
        self.ser.timeout = 0.4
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
        self._wait_ready()

    def close(self) -> None:
        try:
            self.ser.close()
        except Exception:
            pass

    def _readline(self, timeout: float) -> str:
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

    def _wait_ready(self) -> None:
        self.ser.reset_input_buffer()
        self.ser.write(b"IQ STATUS\n")
        line = self._readline(2.0)
        if line.startswith(("IQSTATUS", "ERR")):
            return
        boot = (line + "\n").encode() if line else b""
        t0 = time.time()
        while time.time() - t0 < 45:
            chunk = self.ser.read(4096)
            if chunk:
                boot += chunk
            if b"SerialLab ready" in boot or b"[SYS] state=ready" in boot:
                time.sleep(0.8)
                self.ser.reset_input_buffer()
                self.ser.write(b"IQ STATUS\n")
                conf = self._readline(2.5)
                if conf.startswith(("IQSTATUS", "ERR")):
                    return
        raise RuntimeError(f"SerialLab not ready on {self.ser.port}")

    def cmd_line(self, cmd: str, prefixes: tuple[str, ...], timeout: float = 8.0) -> str:
        self.ser.reset_input_buffer()
        self.ser.write((cmd.strip() + "\n").encode())
        t0 = time.time()
        while time.time() - t0 < timeout:
            line = self._readline(2.0)
            if line and any(line.startswith(p) for p in prefixes):
                return line
        return ""

    def cap16(self, n: int, rate: int, mhz: int) -> dict:
        cfg = self.cmd_line(f"IQ CFG {n} {rate} {mhz}", ("OK", "ERR"), timeout=5)
        self.ser.reset_input_buffer()
        self.ser.write(f"CAP16 {n} {rate}\n".encode())
        lines: list[str] = []
        header = ""
        t0 = time.time()
        while time.time() - t0 < 40:
            line = self._readline(3.0)
            if not line:
                continue
            if line.startswith("RFBASE "):
                lines.append(line)
            elif line.startswith(("DATA ", "ERR ")):
                header = line
                break
        payload = b""
        if header.startswith("DATA "):
            need = int(header.split()[1]) * 2
            while len(payload) < need and time.time() - t0 < 60:
                payload += self.ser.read(need - len(payload))
        return {"cfg": cfg, "rfbase": lines, "header": header, "nbytes": len(payload)}


def parse_kv(line: str) -> dict:
    out = {}
    for tok in line.split():
        if "=" in tok:
            k, v = tok.split("=", 1)
            out[k] = v
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rx", default="/dev/ttyACM0")
    ap.add_argument("--n", type=int, default=4096)
    ap.add_argument("--rate", type=int, default=6)
    ap.add_argument("--out", default=str(ROOT / "docs/evidence/phase18-a134-slzb-iq/freq-baseline"))
    args = ap.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    report = {
        "started": now_iso(),
        "rx_port": args.rx,
        "n": args.n,
        "rate_code": args.rate,
        "path": "IQ CFG then CAP16. Product prepare_rx calls set_chanfreq only.",
        "prior_2405_note": (
            "Prior evidence: set_chanfreq(2405, 0) wrote W=306666, the 2412 word. "
            "This run records the new raw row and does not restate that as a new conclusion."
        ),
        "rows": [],
    }
    rx = LabRx(args.rx)
    try:
        report["status"] = rx.cmd_line("IQ STATUS", ("IQSTATUS", "ERR"))
        for mhz in FREQS:
            wifich = rx.cmd_line("WIFICH", ("WIFICH", "ERR"), timeout=5)
            cap = rx.cap16(args.n, args.rate, mhz)
            rf = cap["rfbase"][-1] if cap["rfbase"] else ""
            kv = parse_kv(rf)
            ok_rf = rf.startswith("RFBASE ") and "W" in kv
            ok_cap = cap["header"].startswith("DATA ") and cap["nbytes"] == args.n * 2
            row = {
                "requested_freq_mhz": mhz,
                "wifich": wifich,
                "cfg": cap["cfg"],
                "rfbase_raw": rf,
                "rfbase": kv,
                "cap16_header": cap["header"],
                "cap16_nbytes": cap["nbytes"],
                "result": "PASS" if ok_rf and ok_cap else "FAIL",
            }
            report["rows"].append(row)
            print(row["result"], mhz, rf or cap["header"])
    finally:
        rx.close()

    report["ended"] = now_iso()
    report["matrix"] = {str(r["requested_freq_mhz"]): r["result"] for r in report["rows"]}
    (out / "freq-baseline.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report["matrix"], indent=2))
    return 0 if report["rows"] and all(r["result"] == "PASS" for r in report["rows"]) else 1


if __name__ == "__main__":
    raise SystemExit(main())
