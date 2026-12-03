#!/usr/bin/env python3
"""Coarse air check after the cap-byte result.

Stimulus: classic ESP32 softap on /dev/ttyUSB0, channel 1, UDP flood.
Receiver: .89 only (/dev/ttyACM1, serial 54CE025095), FW 0.3.5 PLLCAP.
.88 is never opened.

Rate 6 is 16 MS/s. A nominal 2412 MHz OFDM signal sits near 0 Hz on the
product path and near +7 MHz on an LO 7 MHz lower. This is not a CW peak
lock and not an absolute hertz measurement.

A priori, using median band fractions of the ON captures:

- product ON fraction in -2..+2 MHz exceeds the offset ON fraction there
- offset ON fraction in +5..+7.5 MHz exceeds the product ON fraction there
- each ON median RMS exceeds the matching OFF median RMS

Otherwise the capture did not show the shift, or the stimulus was not seen.
"""
from __future__ import annotations

import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import serial

RX_SERIAL = "54CE025095"
TX_SERIAL = "0258691B"
N = 16380
RATE = 6
FS = 16_000_000


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def usb_serial(port: str) -> str:
    node = Path("/sys/class/tty") / Path(port).name
    cur = node.resolve()
    for _ in range(10):
        serial_path = cur / "serial"
        if serial_path.is_file() and cur.name.startswith("tty") is False:
            text = serial_path.read_text().strip()
            if text and not text.startswith("0000:"):
                return text
        if cur.parent == cur:
            break
        cur = cur.parent
    raise SystemExit(f"no USB serial for {port}")


def open_port(port: str) -> serial.Serial:
    ser = serial.Serial()
    ser.port = port
    ser.baudrate = 115200
    ser.timeout = 0.2
    ser.write_timeout = 5
    ser.dsrdtr = False
    ser.rtscts = False
    ser.dtr = False
    ser.rts = False
    ser.open()
    try:
        ser.setDTR(False)
        ser.setRTS(False)
    except Exception:
        pass
    return ser


def read_line(ser: serial.Serial, timeout: float) -> str:
    raw = b""
    t0 = time.time()
    while time.time() - t0 < timeout:
        c = ser.read(1)
        if not c:
            continue
        if c == b"\n":
            return raw.decode("utf-8", "replace").strip()
        if c != b"\r":
            raw += c
    return ""


def command(ser: serial.Serial, cmd: str) -> str:
    ser.write((cmd + "\n").encode())
    ser.flush()
    t0 = time.time()
    while time.time() - t0 < 4:
        line = read_line(ser, 0.5)
        if line.startswith(("STATUS ", "ERR ")):
            return line
    return ""


def hold_softap(port: str) -> serial.Serial:
    """Open once. Closing this port resets the classic ESP32 and runs setup(), which turns the AP off."""
    ser = open_port(port)
    t0 = time.time()
    saw_ready = False
    while time.time() - t0 < 6:
        line = read_line(ser, 0.4)
        if "ready" in line:
            saw_ready = True
        if saw_ready and line.startswith("STATUS "):
            break
    ch = command(ser, "CH 1")
    on = command(ser, "ON")
    flood = command(ser, "BEACON 1")
    print("softap", ch, on, flood, flush=True)
    if "on=1" not in on or "ch=1" not in on or "flood=1" not in flood:
        ser.close()
        raise SystemExit(f"softap did not stay on: {ch} | {on} | {flood}")
    return ser


def wait_fw(ser: serial.Serial) -> bool:
    t0 = time.time()
    while time.time() - t0 < 12:
        line = read_line(ser, 0.5)
        if "ESP-Hub v0.3.5" in line:
            return True
    return False


def pllcap(ser: serial.Serial, path: str) -> dict:
    mhz = 2412 if path == "product" else 2405
    ser.write(f"PLLCAP {path} {N} {RATE} {mhz}\n".encode())
    ser.flush()
    header = ""
    t0 = time.time()
    while time.time() - t0 < 30:
        line = read_line(ser, 1.0)
        if line.startswith(("DATA ", "ERR ")):
            header = line
            break
    if not header.startswith("DATA "):
        return {"header": header, "error": header or "timeout"}
    parts = header.split()
    need = int(parts[1]) * 2
    payload = b""
    while len(payload) < need and time.time() - t0 < 40:
        payload += ser.read(need - len(payload))
    if len(payload) != need:
        return {"header": header, "error": f"short {len(payload)}/{need}"}
    raw = np.frombuffer(payload, dtype=np.uint8).astype(np.int16)
    raw = np.where(raw >= 128, raw - 256, raw).astype(np.float64)
    i = raw[0::2]
    q = -raw[1::2]
    z = i + 1j * q
    clip = float(np.mean((np.abs(i) >= 127) | (np.abs(q) >= 127)))
    z = z - np.mean(z)
    rms = float(np.sqrt(np.mean(np.abs(z) ** 2)))
    win = np.hanning(z.size)
    spec = np.fft.fftshift(np.fft.fft(z * win))
    power = np.abs(spec) ** 2
    freqs = np.fft.fftshift(np.fft.fftfreq(z.size, d=1.0 / FS))
    total = float(power.sum()) or 1.0

    def band(lo_hz: float, hi_hz: float) -> float:
        m = (freqs >= lo_hz) & (freqs < hi_hz)
        return float(power[m].sum() / total)

    return {
        "header": header,
        "rms": rms,
        "clip": clip,
        "band_m2_p2": band(-2e6, 2e6),
        "band_p5_p75": band(5e6, 7.5e6),
        "band_m75_m5": band(-7.5e6, -5e6),
    }


def capture_set(port: str, path: str, count: int) -> list[dict]:
    ser = open_port(port)
    if not wait_fw(ser):
        ser.close()
        return [{"error": "no boot banner"}]
    rows = []
    for _ in range(count):
        rows.append(pllcap(ser, path))
        print(path, rows[-1].get("rms"), rows[-1].get("error"), flush=True)
    ser.close()
    return rows


def median(rows: list[dict], key: str) -> float | None:
    vals = [r[key] for r in rows if key in r]
    if not vals:
        return None
    return float(np.median(vals))


def main() -> int:
    rx = sys.argv[1] if len(sys.argv) > 1 else "/dev/ttyACM1"
    tx = sys.argv[2] if len(sys.argv) > 2 else "/dev/ttyUSB0"
    if Path(rx).name == "ttyACM0":
        raise SystemExit("refusing ttyACM0")
    if usb_serial(rx) != RX_SERIAL:
        raise SystemExit(f"rx {rx} is not .89")
    if usb_serial(tx) != TX_SERIAL:
        raise SystemExit(f"tx {tx} is not the softap dongle")

    on_lines: list[str] = []
    off_lines: list[str] = []
    on_product: list[dict] = []
    on_offset: list[dict] = []
    off_product: list[dict] = []
    off_offset: list[dict] = []
    held = None
    try:
        held = hold_softap(tx)
        on_lines = ["held open", "CH 1", "ON", "BEACON 1 confirmed"]
        time.sleep(0.8)
        on_product = capture_set(rx, "product", 8)
        on_offset = capture_set(rx, "offset", 8)
        off = command(held, "OFF")
        off_lines = [off]
        print("softap off", off, flush=True)
        time.sleep(0.4)
        off_product = capture_set(rx, "product", 4)
        off_offset = capture_set(rx, "offset", 4)
    finally:
        if held is not None:
            try:
                command(held, "OFF")
            except Exception as exc:
                print("softap off failed", exc, flush=True)
            held.close()

    summary = {
        "started": now_iso(),
        "rx": {"port": rx, "serial": RX_SERIAL, "fw": "0.3.5", "n": N, "rate": RATE, "fs": FS},
        "tx": {
            "port": tx,
            "serial": TX_SERIAL,
            "role": "classic ESP32 softap, nominal channel 1, not an S3 and not a calibrated tone",
            "on": on_lines,
            "off": off_lines,
        },
        "untouched": ".88 /dev/ttyACM0 serial 54CE026242",
        "on_product": on_product,
        "on_offset": on_offset,
        "off_product": off_product,
        "off_offset": off_offset,
        "median": {
            "on_product_rms": median(on_product, "rms"),
            "on_offset_rms": median(on_offset, "rms"),
            "off_product_rms": median(off_product, "rms"),
            "off_offset_rms": median(off_offset, "rms"),
            "on_product_m2": median(on_product, "band_m2_p2"),
            "on_offset_m2": median(on_offset, "band_m2_p2"),
            "on_product_p5": median(on_product, "band_p5_p75"),
            "on_offset_p5": median(on_offset, "band_p5_p75"),
            "on_product_m5": median(on_product, "band_m75_m5"),
            "on_offset_m5": median(on_offset, "band_m75_m5"),
        },
    }
    dest = Path(sys.argv[3]) if len(sys.argv) > 3 else Path(
        "docs/evidence/phase18-a134-slzb-iq/rfpll-vco-calibration/air-softap.json"
    )
    dest.write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps(summary["median"], indent=2), flush=True)
    print(f"wrote {dest}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
