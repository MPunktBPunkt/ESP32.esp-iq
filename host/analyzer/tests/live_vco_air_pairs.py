#!/usr/bin/env python3
"""Paired ON/OFF air series with the PLLCAP register sidecar.

20 pairs per path. A pair is one capture with the classic-ESP32 softap on
channel 1, then one with it off. Product path first, then offset path.
The softap port stays open so the AP is not reset between captures.

A priori, fixed before the run:

Gate B1, reproducible shift.
- A hit is an ON capture whose RMS exceeds its paired OFF capture.
  Both captures must be valid.
- Product passes if at least 8 of 20 pairs are hits and the median
  fraction of those ON captures in -2..+2 MHz is at least 0.80.
- Offset passes if at least 8 of 20 pairs are hits and, on those ON
  captures, the median fraction in +4..+8 MHz exceeds the median
  fraction in -2..+2 MHz.

Gate B2, quantitative shift, from the mean power spectrum of the hit ON
captures minus the mean power spectrum of their paired OFF captures.
Centroid of the positive part of that difference over -8..+8 MHz.
- Product passes if the centroid is within 1.5 MHz of 0.
- Offset passes if the centroid is within 1.5 MHz of +7.0 MHz.

Gate B3, register sidecar.
- Every valid capture has PLLCAPREG.
- Product hits have w=306666 and r62_1=dc.
- Offset hits have w=302aaa and r62_1=e0.

N=16380 at 16 MS/s. Bin width is 16000000/16380 Hz, about 977 Hz.
This is not an absolute hertz calibration and not a Zigbee decode.
.88 is never opened.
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
PAIRS = 20


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def usb_serial(port: str) -> str:
    cur = (Path("/sys/class/tty") / Path(port).name).resolve()
    for _ in range(10):
        serial_path = cur / "serial"
        if serial_path.is_file():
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
    ser = open_port(port)
    t0 = time.time()
    saw_ready = False
    while time.time() - t0 < 6:
        line = read_line(ser, 0.4)
        if "ready" in line:
            saw_ready = True
        if saw_ready and line.startswith("STATUS "):
            break
    return ser


def set_tx(ser: serial.Serial, on: bool) -> str:
    if not on:
        return command(ser, "OFF")
    state = command(ser, "ON")
    flood = command(ser, "BEACON 1")
    if "on=1" not in state or "flood=1" not in flood:
        return f"BAD {state} | {flood}"
    return flood


def wait_fw(ser: serial.Serial) -> bool:
    t0 = time.time()
    while time.time() - t0 < 12:
        if "ESP-Hub v0.3.6" in read_line(ser, 0.5):
            return True
    return False


def parse_kv(line: str) -> dict:
    out = {}
    for tok in line.split():
        if "=" in tok:
            k, v = tok.split("=", 1)
            out[k] = v
    return out


def band_fraction(freqs: np.ndarray, power: np.ndarray, lo: float, hi: float) -> float:
    total = float(power.sum()) or 1.0
    m = (freqs >= lo) & (freqs < hi)
    return float(power[m].sum() / total)


def pllcap(ser: serial.Serial, path: str) -> dict:
    mhz = 2412 if path == "product" else 2405
    ser.write(f"PLLCAP {path} {N} {RATE} {mhz}\n".encode())
    ser.flush()
    reg = ""
    header = ""
    t0 = time.time()
    while time.time() - t0 < 30:
        line = read_line(ser, 1.0)
        if line.startswith("PLLCAPREG "):
            reg = line
            continue
        if line.startswith(("DATA ", "ERR ")):
            header = line
            break
    row = {"reg": reg, "header": header, "fields": parse_kv(reg)}
    if not header.startswith("DATA "):
        row["error"] = header or "timeout"
        return row
    need = int(header.split()[1]) * 2
    payload = b""
    while len(payload) < need and time.time() - t0 < 40:
        payload += ser.read(need - len(payload))
    if len(payload) != need:
        row["error"] = f"short {len(payload)}/{need}"
        return row
    raw = np.frombuffer(payload, dtype=np.uint8).astype(np.int16)
    raw = np.where(raw >= 128, raw - 256, raw).astype(np.float64)
    i = raw[0::2]
    q = -raw[1::2]
    z = i + 1j * q
    z = z - np.mean(z)
    rms = float(np.sqrt(np.mean(np.abs(z) ** 2)))
    spec = np.fft.fftshift(np.fft.fft(z * np.hanning(z.size)))
    power = np.abs(spec) ** 2
    freqs = np.fft.fftshift(np.fft.fftfreq(z.size, d=1.0 / FS))
    row.update(
        {
            "rms": rms,
            "band_m2_p2": band_fraction(freqs, power, -2e6, 2e6),
            "band_p4_p8": band_fraction(freqs, power, 4e6, 8e6),
            "band_p5_p75": band_fraction(freqs, power, 5e6, 7.5e6),
            "band_m75_m5": band_fraction(freqs, power, -7.5e6, -5e6),
            "power": power,
            "freqs": freqs,
        }
    )
    return row


def centroid(freqs: np.ndarray, weights: np.ndarray, lo: float, hi: float) -> float | None:
    m = (freqs >= lo) & (freqs < hi) & (weights > 0)
    w = weights[m]
    if w.size == 0 or float(w.sum()) <= 0:
        return None
    return float((freqs[m] * w).sum() / w.sum())


def slim(row: dict) -> dict:
    keep = {k: v for k, v in row.items() if k not in ("power", "freqs")}
    return keep


def main() -> int:
    rx_port = sys.argv[1] if len(sys.argv) > 1 else "/dev/ttyACM1"
    tx_port = sys.argv[2] if len(sys.argv) > 2 else "/dev/ttyUSB0"
    dest = Path(sys.argv[3]) if len(sys.argv) > 3 else Path(
        "docs/evidence/phase18-a134-slzb-iq/rfpll-vco-calibration/air-pairs.json"
    )
    if Path(rx_port).name == "ttyACM0":
        raise SystemExit("refusing ttyACM0")
    if usb_serial(rx_port) != RX_SERIAL:
        raise SystemExit(f"{rx_port} is not .89")
    if usb_serial(tx_port) != TX_SERIAL:
        raise SystemExit(f"{tx_port} is not the softap dongle")

    tx = hold_softap(tx_port)
    rx = None
    pairs = []
    try:
        ch = command(tx, "CH 1")
        armed = set_tx(tx, True)
        print("arm", ch, armed, flush=True)
        if "flood=1" not in armed or "ch=1" not in ch:
            raise SystemExit(f"softap not armed: {ch} | {armed}")
        rx = open_port(rx_port)
        if not wait_fw(rx):
            raise SystemExit("no 0.3.6 banner")
        for path in ("product", "offset"):
            for index in range(1, PAIRS + 1):
                on_state = set_tx(tx, True)
                on = pllcap(rx, path)
                off_state = set_tx(tx, False)
                off = pllcap(rx, path)
                on_rms = on.get("rms")
                off_rms = off.get("rms")
                hit = (
                    on_rms is not None
                    and off_rms is not None
                    and "error" not in on
                    and "error" not in off
                    and on_rms > off_rms
                )
                pairs.append(
                    {
                        "path": path,
                        "index": index,
                        "on_state": on_state,
                        "off_state": off_state,
                        "hit": hit,
                        "on": slim(on),
                        "off": slim(off),
                        "_on_power": on.get("power"),
                        "_off_power": off.get("power"),
                        "_freqs": on.get("freqs"),
                    }
                )
                print(
                    path,
                    index,
                    "hit" if hit else "miss",
                    None if on_rms is None else round(on_rms, 1),
                    None if off_rms is None else round(off_rms, 1),
                    on.get("fields", {}).get("w"),
                    on.get("fields", {}).get("r62_1"),
                    flush=True,
                )
        summary = summarize(pairs)
    finally:
        try:
            command(tx, "OFF")
        except Exception:
            pass
        tx.close()
        if rx is not None:
            rx.close()

    out = {
        "started": pairs[0]["on"].get("header", "") and now_iso(),
        "when": now_iso(),
        "rx": {"port": rx_port, "serial": RX_SERIAL, "fw": "0.3.6", "n": N, "rate": RATE, "fs": FS},
        "tx": {"port": tx_port, "serial": TX_SERIAL, "nominal_mhz": 2412, "kind": "classic ESP32 softap"},
        "untouched": ".88 /dev/ttyACM0 serial 54CE026242",
        "pairs_per_path": PAIRS,
        "bin_hz": FS / N,
        "summary": summary,
        "pairs": [{k: v for k, v in p.items() if not k.startswith("_")} for p in pairs],
    }
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(out, indent=2) + "\n")
    print(json.dumps(summary, indent=2), flush=True)
    print(f"wrote {dest}", flush=True)
    return 0


def summarize(pairs: list[dict]) -> dict:
    out = {}
    for path in ("product", "offset"):
        rows = [p for p in pairs if p["path"] == path]
        hits = [p for p in rows if p["hit"]]
        freqs = next((p["_freqs"] for p in hits if p.get("_freqs") is not None), None)
        diff_c = None
        if freqs is not None and hits:
            on_mean = np.mean([p["_on_power"] for p in hits], axis=0)
            off_mean = np.mean([p["_off_power"] for p in hits], axis=0)
            diff = on_mean - off_mean
            diff_c = centroid(freqs, diff, -8e6, 8e6)
        def med(key: str) -> float | None:
            vals = [p["on"][key] for p in hits if key in p["on"]]
            if not vals:
                return None
            return float(np.median(vals))

        out[path] = {
            "pairs": len(rows),
            "hits": len(hits),
            "hit_median_m2": med("band_m2_p2"),
            "hit_median_p4": med("band_p4_p8"),
            "hit_median_p5": med("band_p5_p75"),
            "hit_median_m5": med("band_m75_m5"),
            "diff_centroid_hz": diff_c,
            "hit_w": sorted({p["on"].get("fields", {}).get("w") for p in hits}),
            "hit_r62_1": sorted({p["on"].get("fields", {}).get("r62_1") for p in hits}),
            "hit_pre_r62_1": sorted({p["on"].get("fields", {}).get("pre_r62_1") for p in hits}),
            "hit_post_r62_1": sorted({p["on"].get("fields", {}).get("post_r62_1") for p in hits}),
        }
    return out


if __name__ == "__main__":
    raise SystemExit(main())
