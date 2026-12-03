#!/usr/bin/env python3
"""A-2026-135 live follow-up on the product RX.

1. PLLPROBE product 2405, product 2437, offset 2405.
2. If a NCO-IQ-TX answers INFO: FREQ 2412 plus a +500 kHz IQ tone, then
   PLLCAP both tune paths at 2405 (rate 6, N=4096).
3. ROM disassembly is required only when the product-path SDM word disagrees
   with eSpDR lo_plan.h. This script records that decision; it does not
   disassemble.

The TX tone is a differential stimulus. It is not an absolute hertz standard:
both radios call the same ROM class.
"""
from __future__ import annotations

import argparse
import json
import math
import struct
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import serial

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tools"))
from nco_iq_loopback import NcoIqTx, tone_iq10  # noqa: E402

# eSpDR lo_plan.h at f279bf8, step 30 MHz, normal mode.
# W = round(f_Hz * 65536 / step) - 32*65536
PLAN_W = {
    2405: 0x302AAB,
    2412: 0x306666,
    2437: 0x313BBC,
    2462: 0x321111,
}

RATE_HZ = {0: 80_000_000, 1: 40_000_000, 6: 16_000_000}


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class LabRx:
    def __init__(self, port: str):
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
        if line.startswith(("IQSTATUS", "STATUS", "OK", "ERR")):
            self.ser.reset_input_buffer()
            return
        boot = (line + "\n").encode() if line else b""
        t0 = time.time()
        while time.time() - t0 < 40:
            chunk = self.ser.read(4096)
            if chunk:
                boot += chunk
            if b"SerialLab ready" in boot or b"[SYS] state=ready" in boot:
                time.sleep(0.8)
                self.ser.reset_input_buffer()
                self.ser.write(b"IQ STATUS\n")
                conf = self._readline(2.5)
                if conf.startswith(("IQSTATUS", "STATUS", "OK", "ERR")):
                    return
        raise RuntimeError(f"SerialLab not ready on {self.ser.port}")

    def cmd_line(self, cmd: str, prefixes: tuple[str, ...], timeout: float = 20.0) -> str:
        self.ser.reset_input_buffer()
        self.ser.write((cmd.strip() + "\n").encode())
        t0 = time.time()
        while time.time() - t0 < timeout:
            line = self._readline(3.0)
            if line and any(line.startswith(p) for p in prefixes):
                return line
        return ""

    def pllcap(self, path: str, n: int, rate: int, mhz: int) -> tuple[str, bytes]:
        self.ser.reset_input_buffer()
        self.ser.write(f"PLLCAP {path} {n} {rate} {mhz}\n".encode())
        header = ""
        t0 = time.time()
        while time.time() - t0 < 30:
            line = self._readline(3.0)
            if line.startswith(("DATA ", "ERR ")):
                header = line
                break
        if not header.startswith("DATA "):
            return header, b""
        need = int(header.split()[1]) * 2
        payload = b""
        while len(payload) < need and time.time() - t0 < 60:
            payload += self.ser.read(need - len(payload))
        return header, payload


def parse_kv(line: str) -> dict:
    out = {"raw": line}
    for tok in line.split():
        if "=" in tok:
            k, v = tok.split("=", 1)
            out[k] = v
    return out


def word(text: str | None) -> int | None:
    if text is None:
        return None
    try:
        return int(text, 16)
    except ValueError:
        return None


def peak_hz(payload: bytes, fs: int) -> dict:
    if len(payload) < 4 or len(payload) % 2:
        return {"error": "short_payload", "nbytes": len(payload)}
    raw = np.frombuffer(payload, dtype=np.uint8).astype(np.int16)
    raw = np.where(raw >= 128, raw - 256, raw).astype(np.float64)
    i = raw[0::2]
    q = -raw[1::2]
    z = i + 1j * q
    z = z - np.mean(z)
    n = z.size
    win = np.hanning(n)
    spec = np.fft.fftshift(np.fft.fft(z * win))
    mag = np.abs(spec)
    freqs = np.fft.fftshift(np.fft.fftfreq(n, d=1.0 / fs))
    # Ignore a ±2 bin DC neighborhood already removed by the mean.
    k = int(np.argmax(mag))
    return {
        "n": int(n),
        "fs_hz": fs,
        "bin_hz": fs / n,
        "peak_hz": float(freqs[k]),
        "peak_db": float(20.0 * math.log10(mag[k] + 1e-12) - 20.0 * math.log10(np.max(mag) + 1e-12)),
        "rms": float(np.sqrt(np.mean(i * i + q * q))),
    }


def classify_probe(row: dict) -> dict:
    req = int(row.get("req") or 0)
    w = word(row.get("w_h1"))
    expected = PLAN_W.get(req)
    parked = PLAN_W.get(2412)
    note = ""
    match = None
    if w is None:
        note = "no word"
    elif row.get("path") == "offset" and int(row.get("offset") or 0) == 1:
        # Offset may live outside the SDM word. Equality with the 2412 word is not a formula miss.
        if w == expected:
            match = "offset_word_equals_requested_plan"
            note = "offset path wrote the requested-frequency word"
        elif w == parked:
            match = "offset_word_equals_2412_plan"
            note = "offset path left the 2412 word; the kHz offset may sit outside W"
        else:
            match = "offset_word_other"
            note = "offset path word matches neither the requested plan nor the 2412 plan"
    else:
        match = "product_matches_plan" if w == expected else "product_disagrees_plan"
        note = "product path compared to lo_plan.h for the requested MHz"
    return {
        "w_h1": None if w is None else f"{w:06x}",
        "plan_w": None if expected is None else f"{expected:06x}",
        "match": match,
        "note": note,
        "bit4": row.get("bit4"),
        "r62_12_h1": row.get("r62_12_h1"),
        "r62_7_h1": row.get("r62_7_h1"),
        "r67_4_h0": row.get("r67_4_h0"),
        "r67_5_h0": row.get("r67_5_h0"),
        "r67_4_h1": row.get("r67_4_h1"),
        "r67_5_h1": row.get("r67_5_h1"),
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rx", default="/dev/ttyACM0")
    ap.add_argument("--tx", default="")
    ap.add_argument("--out", default=str(ROOT / "docs/evidence/phase18-a134-slzb-iq/pll-probe"))
    ap.add_argument("--skip-cw", action="store_true")
    args = ap.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    report: dict = {
        "audit": "A-2026-135",
        "started": now_iso(),
        "rx_port": args.rx,
        "tx_port": args.tx or None,
        "plan_source": "eSpDR lo_plan.h @ f279bf8, step 30 MHz",
        "probes": [],
        "cw": {"status": "NOT_RUN"},
        "rom_disassembly": "NOT_DECIDED",
        "absolute_rf": "UNKNOWN",
    }

    rx = LabRx(args.rx)
    try:
        report["status"] = rx.cmd_line("IQ STATUS", ("IQSTATUS", "ERR"), timeout=8)
        report["wifich"] = rx.cmd_line("WIFICH", ("WIFICH", "ERR"), timeout=8)
        for path, mhz in (("product", 2405), ("product", 2437), ("offset", 2405)):
            line = rx.cmd_line(f"PLLPROBE {path} {mhz}", ("PLLPROBE", "ERR"), timeout=20)
            row = parse_kv(line)
            row["classify"] = classify_probe(row)
            report["probes"].append(row)
            print(line)
    finally:
        rx.close()

    product_bad = [
        p for p in report["probes"]
        if p.get("path") == "product" and p.get("classify", {}).get("match") != "product_matches_plan"
    ]
    if not report["probes"] or any(str(p.get("raw", "")).startswith("ERR") for p in report["probes"]):
        report["rom_disassembly"] = "NOT_DECIDED"
    elif product_bad:
        report["rom_disassembly"] = "REQUIRED"
        report["rom_disassembly_reason"] = "product-path W disagrees with lo_plan.h"
    else:
        report["rom_disassembly"] = "NOT_TAKEN"
        report["rom_disassembly_reason"] = "product-path W at 2405 and 2437 matches lo_plan.h"

    if args.tx and not args.skip_cw:
        try:
            tx = NcoIqTx(args.tx)
        except Exception as exc:
            report["cw"] = {"status": "NOT_RUN", "reason": f"tx_open_failed: {exc}"}
            tx = None
        if tx is not None:
            rx = LabRx(args.rx)
            try:
                info = tx.info()
                freq = tx.cmd("FREQ 2412", prefixes=("OK", "ERR"))
                nco = tx.cmd("NCO 1", prefixes=("OK", "ERR"))
                tone = tone_iq10(1024, 500_000, amp=400)
                loaded = tx.load_iq10(tone)
                started = tx.cmd("START", prefixes=("STARTED", "ERR"), timeout=8)
                time.sleep(0.3)
                caps = []
                for path in ("product", "offset"):
                    header, payload = rx.pllcap(path, 4096, 6, 2405)
                    blob = out / f"pllcap_{path}_2405.bin"
                    if payload:
                        blob.write_bytes(payload)
                    caps.append({
                        "path": path,
                        "header": header,
                        "nbytes": len(payload),
                        "file": str(blob.relative_to(ROOT)) if payload else None,
                        "spectrum": peak_hz(payload, RATE_HZ[6]) if payload else {},
                    })
                    print(path, header, caps[-1]["spectrum"])
                tx.stop()
                report["cw"] = {
                    "status": "RUN",
                    "stimulus": "TX FREQ 2412 + IQ tone +500 kHz, NCO clear, amp 400, n 1024",
                    "expectation": {
                        "rx_lo_2405_peak_hz": 7_500_000,
                        "rx_lo_still_2412_peak_hz": 500_000,
                        "note": "differential only; TX absolute Hz is the same ROM class",
                    },
                    "info": info,
                    "freq": freq,
                    "nco": nco,
                    "load": loaded,
                    "start": started,
                    "captures": caps,
                }
            except Exception as exc:
                report["cw"] = {"status": "NOT_RUN", "reason": str(exc)}
            finally:
                try:
                    tx.stop()
                except Exception:
                    pass
                tx.close()
                rx.close()

    report["ended"] = now_iso()
    (out / "pll-probe.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps({
        "rom_disassembly": report["rom_disassembly"],
        "cw": report["cw"].get("status"),
        "probes": [
            {"path": p.get("path"), "req": p.get("req"), "w_h1": p.get("w_h1"),
             "match": p.get("classify", {}).get("match")}
            for p in report["probes"]
        ],
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
