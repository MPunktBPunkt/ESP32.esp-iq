#!/usr/bin/env python3
"""Minimal CAP16 host receiver for ESP32.esp-iq (no FFT/GUI).

Speaks the esp-sdr DATA framing over UART (default /dev/ttyACM0 @ 115200):
  CAP16 <n> <rate>   →  DATA <n> <crc32-hex> <us>\\n + n*2 bytes

Validates CRC (zlib), sample count, and writes raw payload + JSON meta.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
import zlib
from pathlib import Path

RATE_HZ = {0: 80_000_000, 1: 40_000_000, 6: 16_000_000}


def open_serial(port: str, baud: int):
    import serial  # pyserial

    ser = serial.Serial(port, baud, timeout=0.2)
    ser.reset_input_buffer()
    return ser


def read_line(ser, timeout: float = 8.0) -> str:
    raw = b""
    t0 = time.time()
    while time.time() - t0 < timeout:
        chunk = ser.read(1)
        if not chunk:
            continue
        raw += chunk
        if raw.endswith(b"\n"):
            break
    return raw.decode(errors="replace").strip()


def drain_until_data(ser, timeout: float = 12.0) -> str:
    """Skip DiagLog noise until a DATA or ERR line."""
    t0 = time.time()
    while time.time() - t0 < timeout:
        line = read_line(ser, timeout=2.0)
        if not line:
            continue
        if line.startswith("DATA ") or line.startswith("ERR "):
            return line
        # ignore hub/IQ log lines
    return ""


def cap16(ser, n: int, rate: int, out_raw: Path) -> dict:
    ser.reset_input_buffer()
    ser.write(f"CAP16 {n} {rate}\n".encode())
    header = drain_until_data(ser)
    if not header.startswith("DATA "):
        return {"ok": False, "header": header, "error": "no_data_header"}
    parts = header.split()
    if len(parts) < 4:
        return {"ok": False, "header": header, "error": "bad_header"}
    samples = int(parts[1])
    crc_hex = parts[2].lower()
    cap_us = int(parts[3])
    nbytes = samples * 2
    payload = b""
    t0 = time.time()
    while len(payload) < nbytes and time.time() - t0 < 30.0:
        payload += ser.read(nbytes - len(payload))
    crc_calc = zlib.crc32(payload) & 0xFFFFFFFF
    crc_ok = f"{crc_calc:08x}" == crc_hex
    out_raw.write_bytes(payload)
    return {
        "ok": crc_ok and len(payload) == nbytes and samples == n,
        "header": header,
        "samples": samples,
        "expected_samples": n,
        "rate_code": rate,
        "sample_rate_hz": RATE_HZ.get(rate),
        "crc_hex": crc_hex,
        "crc_calc": f"{crc_calc:08x}",
        "crc_ok": crc_ok,
        "cap_us": cap_us,
        "nbytes": nbytes,
        "got": len(payload),
        "sha256": hashlib.sha256(payload).hexdigest(),
        "wire_format": "cap16_i_negq_int8",
        "raw": str(out_raw),
    }


def cmd_meta(ser) -> str:
    ser.reset_input_buffer()
    ser.write(b"IQ STATUS\n")
    time.sleep(0.3)
    # collect a few lines
    lines = []
    t0 = time.time()
    while time.time() - t0 < 2.0:
        line = read_line(ser, timeout=0.5)
        if line:
            lines.append(line)
            if line.startswith("IQSTATUS"):
                break
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--port", default="/dev/ttyACM0")
    ap.add_argument("--baud", type=int, default=115200)
    ap.add_argument("--n", type=int, default=4096)
    ap.add_argument("--rate", type=int, default=0)
    ap.add_argument("--freq", type=int, default=2442, help="sent via IQ CFG before CAP16")
    ap.add_argument("--out", type=Path, default=Path("docs/evidence/phase2"))
    ap.add_argument("--tag", default="cap16")
    ap.add_argument("--repeat", type=int, default=1)
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)

    ser = open_serial(args.port, args.baud)
    time.sleep(0.2)
    status = cmd_meta(ser)
    print(status, file=sys.stderr)

    # configure freq (samples/rate also set by CAP16)
    ser.write(f"IQ CFG {args.n} {args.rate} {args.freq}\n".encode())
    time.sleep(0.2)
    _ = drain_until_data(ser, timeout=1.0)  # may get OK or nothing useful

    results = []
    for i in range(args.repeat):
        raw_path = args.out / f"{args.tag}_{i}_n{args.n}_rate{args.rate}_f{args.freq}.raw"
        r = cap16(ser, args.n, args.rate, raw_path)
        r["index"] = i
        r["freq_mhz"] = args.freq
        r["port"] = args.port
        results.append(r)
        (args.out / f"{raw_path.stem}.json").write_text(json.dumps(r, indent=2) + "\n")
        print(json.dumps(r, indent=2))
        if not r.get("ok"):
            ser.close()
            return 1
        time.sleep(0.3)

    summary = {
        "ok": all(x.get("ok") for x in results),
        "count": len(results),
        "results": results,
        "status_preview": status,
    }
    (args.out / f"{args.tag}_summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    ser.close()
    return 0 if summary["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
