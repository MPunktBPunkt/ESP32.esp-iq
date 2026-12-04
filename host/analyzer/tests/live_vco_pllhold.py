#!/usr/bin/env python3
"""One offset tune, then eight dumps, on .89 with the softap held on.

PLLHOLD calls set_chanfreq and set_rf_freq_offset once, then dump_once
eight times with 80 ms between dumps and no WiFi restart in that gap.
The question is whether the two air images seen under one cap code on
retuned captures also appear inside this single tune.

A capture is signal-bearing at the AIR-HOLD cut, twice the AIR-PAIRS
quiet median. That cut is not refit here.

DC image: signal and at least half the power in -2..+2 MHz.
Upper image: signal, under 0.20 in -2..+2 MHz, and at least 0.40 in +4..+8 MHz.

Both classes present: the switch sits after the tune.
One class at least twice and the other absent: this tune held one image.
Anything else, including a single loud dump, stays inconclusive.

302aaa is not a measured 2405 MHz. .88 is never opened.
N=16380, rate 6, 16 MS/s, Hann, I=int8, Q=-int8.
"""
from __future__ import annotations

import json
import sys
import time
import traceback
import zlib
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import serial

RX_SERIAL = "54CE025095"
TX_SERIAL = "0258691B"
N = 16380
RATE = 6
COUNT = 8
FS = 16_000_000
MHZ = 2405
FW = "0.3.7"

PRIOR_QUIET_MEDIAN_RMS = 12.971399766624334
SIGNAL_RMS_MIN = 2.0 * PRIOR_QUIET_MEDIAN_RMS
DC_M2_MIN = 0.50
UPPER_M2_MAX = 0.20
UPPER_P4_MIN = 0.40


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


def arm_tx(ser: serial.Serial) -> tuple[str, str]:
    ch = command(ser, "CH 1")
    state = command(ser, "ON")
    flood = command(ser, "BEACON 1")
    if "ch=1" not in ch or "on=1" not in state or "flood=1" not in flood:
        raise SystemExit(f"softap not armed: {ch} | {state} | {flood}")
    return ch, flood


def wait_ready(ser: serial.Serial) -> bool:
    t0 = time.time()
    saw_fw = False
    while time.time() - t0 < 20:
        line = read_line(ser, 0.5)
        if f"ESP-Hub v{FW}" in line:
            saw_fw = True
        if saw_fw and "state=ready" in line:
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


def cap_code(fields: dict) -> int | None:
    raw = fields.get("r62_1")
    if raw is None:
        return None
    code = int(raw, 16)
    high = fields.get("r62_2")
    if high is not None and (int(high, 16) & 0x10):
        code += 256
    return code


def mhz_bins(freqs: np.ndarray, power: np.ndarray) -> list[float]:
    return [band_fraction(freqs, power, lo * 1e6, (lo + 1) * 1e6) for lo in range(-8, 8)]


def centroid(freqs: np.ndarray, weights: np.ndarray, lo: float, hi: float) -> float | None:
    m = (freqs >= lo) & (freqs < hi) & (weights > 0)
    w = weights[m]
    if w.size == 0 or float(w.sum()) <= 0:
        return None
    return float((freqs[m] * w).sum() / w.sum())


def spectrum(payload: bytes) -> dict:
    raw = np.frombuffer(payload, dtype=np.uint8).astype(np.int16)
    raw = np.where(raw >= 128, raw - 256, raw).astype(np.float64)
    i = raw[0::2]
    q = -raw[1::2]
    z = i + 1j * q
    z = z - np.mean(z)
    rms = float(np.sqrt(np.mean(np.abs(z) ** 2)))
    window = np.hanning(z.size)
    spec = np.fft.fftshift(np.fft.fft(z * window))
    power = np.abs(spec) ** 2
    mag = np.abs(spec)
    freqs = np.fft.fftshift(np.fft.fftfreq(z.size, d=1.0 / FS))
    peak = int(np.argmax(power))
    row = {
        "rms": rms,
        "peak_hz": float(freqs[peak]),
        "peak_power": float(power[peak]),
        "peak_mag": float(mag[peak]),
        "centroid_hz": centroid(freqs, power, -8e6, 8e6),
        "band_m2_p2": band_fraction(freqs, power, -2e6, 2e6),
        "band_p4_p8": band_fraction(freqs, power, 4e6, 8e6),
        "band_p5_p75": band_fraction(freqs, power, 5e6, 7.5e6),
        "band_m75_m5": band_fraction(freqs, power, -7.5e6, -5e6),
        "bins_1mhz": mhz_bins(freqs, power),
    }
    row["signal"] = rms >= SIGNAL_RMS_MIN
    if row["signal"] and row["band_m2_p2"] >= DC_M2_MIN:
        row["image"] = "dc"
    elif (
        row["signal"]
        and row["band_m2_p2"] < UPPER_M2_MAX
        and row["band_p4_p8"] >= UPPER_P4_MIN
    ):
        row["image"] = "upper"
    elif row["signal"]:
        row["image"] = "other"
    else:
        row["image"] = "quiet"
    return row


def pllhold(ser: serial.Serial) -> tuple[dict, list[dict], str]:
    ser.write(f"PLLHOLD offset {COUNT} {N} {RATE} {MHZ}\n".encode())
    ser.flush()
    tune = ""
    end = ""
    rows: list[dict] = []
    t0 = time.time()
    while time.time() - t0 < 25:
        line = read_line(ser, 1.0)
        if line.startswith("PLLHOLDTUNE "):
            tune = line
            break
        if line.startswith("ERR "):
            return {"line": line}, [], line
    if not tune:
        return {}, [], "timeout waiting for PLLHOLDTUNE"
    while time.time() - t0 < 90:
        line = read_line(ser, 2.0)
        if not line:
            continue
        if line.startswith("PLLHOLDEND "):
            end = line
            break
        if not line.startswith("PLLHOLDREG "):
            continue
        fields = parse_kv(line)
        row = {"reg": line, "fields": fields, "cap_code": cap_code(fields), "index": len(rows)}
        if fields.get("err") != "ok":
            row["valid"] = False
            row["error"] = fields.get("err") or "err"
            row["image"] = "invalid"
            rows.append(row)
            continue
        header = read_line(ser, 2.0)
        row["header"] = header
        if not header.startswith("DATA "):
            row["valid"] = False
            row["error"] = header or "no DATA"
            row["image"] = "invalid"
            rows.append(row)
            continue
        parts = header.split()
        need = int(parts[1]) * 2
        payload = b""
        deadline = time.time() + 15
        while len(payload) < need and time.time() < deadline:
            payload += ser.read(need - len(payload))
        if len(payload) != need:
            row["valid"] = False
            row["error"] = f"short {len(payload)}/{need}"
            row["image"] = "invalid"
            rows.append(row)
            continue
        got = f"{zlib.crc32(payload) & 0xFFFFFFFF:08x}"
        row["crc_ok"] = got == parts[2]
        if not row["crc_ok"]:
            row["valid"] = False
            row["error"] = f"crc {got} != {parts[2]}"
            row["image"] = "invalid"
            rows.append(row)
            continue
        row["valid"] = True
        row.update(spectrum(payload))
        rows.append(row)
    return parse_kv(tune) | {"line": tune}, rows, end


def judge(rows: list[dict]) -> dict:
    dc = sum(1 for r in rows if r.get("image") == "dc")
    upper = sum(1 for r in rows if r.get("image") == "upper")
    other = sum(1 for r in rows if r.get("image") == "other")
    quiet = sum(1 for r in rows if r.get("image") == "quiet")
    if dc >= 1 and upper >= 1:
        where = "after_tune"
    elif (dc >= 2 and upper == 0) or (upper >= 2 and dc == 0):
        where = "in_tune"
    else:
        where = "inconclusive"
    return {
        "dc": dc,
        "upper": upper,
        "other": other,
        "quiet": quiet,
        "where": where,
    }


def main() -> int:
    rx_port = sys.argv[1] if len(sys.argv) > 1 else "/dev/ttyACM1"
    tx_port = sys.argv[2] if len(sys.argv) > 2 else "/dev/ttyUSB0"
    dest = Path(sys.argv[3]) if len(sys.argv) > 3 else Path(
        "docs/evidence/phase18-a134-slzb-iq/rfpll-vco-calibration/pllhold.json"
    )
    if Path(rx_port).name == "ttyACM0":
        raise SystemExit("refusing ttyACM0")
    if usb_serial(rx_port) != RX_SERIAL:
        raise SystemExit(f"{rx_port} is not .89")
    if usb_serial(tx_port) != TX_SERIAL:
        raise SystemExit(f"{tx_port} is not the softap dongle")

    started = now_iso()
    tx = hold_softap(tx_port)
    rx = None
    tune: dict = {}
    rows: list[dict] = []
    end_line = ""
    arm = ""
    end_state = ""
    error = ""
    try:
        ch, flood = arm_tx(tx)
        arm = f"{ch} | {flood}"
        print("arm", arm, flush=True)
        rx = open_port(rx_port)
        if not wait_ready(rx):
            raise SystemExit(f"no {FW} ready state")
        tune, rows, end_line = pllhold(rx)
        print("tune", tune.get("line", ""), flush=True)
        for row in rows:
            print(
                row.get("index"),
                row.get("image"),
                None if row.get("rms") is None else round(row["rms"], 1),
                None if row.get("peak_hz") is None else round(row["peak_hz"] / 1e6, 3),
                (row.get("fields") or {}).get("w"),
                row.get("cap_code"),
                flush=True,
            )
        print("end", end_line, flush=True)
        end_state = command(tx, "STATUS")
    except Exception:
        error = traceback.format_exc()
        print(error, flush=True)
    finally:
        try:
            if not end_state:
                end_state = command(tx, "STATUS")
            command(tx, "OFF")
        except Exception:
            pass
        tx.close()
        if rx is not None:
            rx.close()

    out = {
        "started": started,
        "when": now_iso(),
        "complete": error == "" and len(rows) == COUNT and end_line.startswith("PLLHOLDEND"),
        "error": error,
        "rx": {
            "port": rx_port,
            "serial": RX_SERIAL,
            "fw": FW,
            "n": N,
            "rate": RATE,
            "count": COUNT,
            "fs": FS,
            "gap_us": 80000,
            "path": "offset",
            "requested_mhz": MHZ,
        },
        "tx": {
            "port": tx_port,
            "serial": TX_SERIAL,
            "nominal_mhz": 2412,
            "kind": "classic ESP32 softap",
            "arm": arm,
            "end_status": end_state,
            "held_on": True,
        },
        "untouched": ".88 /dev/ttyACM0 serial 54CE026242",
        "signal_rms_min": SIGNAL_RMS_MIN,
        "tune": tune,
        "end": end_line,
        "judge": judge(rows) if rows else {},
        "captures": rows,
    }
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(out, indent=2) + "\n")
    print(json.dumps(out["judge"], indent=2), flush=True)
    print(f"wrote {dest}", flush=True)
    return 0 if out["complete"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
