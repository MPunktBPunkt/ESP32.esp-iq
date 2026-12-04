#!/usr/bin/env python3
"""Held-on air series. No ON/OFF pairing.

The classic-ESP32 softap stays on channel 1 with the flood running for
the whole run. Series A is the product path, then series B is the offset
path. A capture is never dropped because it has no OFF mate. An invalid
capture stays in the log with its error and whatever PLLCAPREG arrived.

A priori, frozen before this run from AIR-PAIRS (offset ON captures with
RMS < 15, n=11, median RMS 12.971399766624334). A capture is
signal-bearing when it is valid and its RMS is at least twice that
median. The cut is not refit on this run.

Decision, all required, evaluated only on signal-bearing captures:

H1. At least 8 signal-bearing captures on each path.
H2. Product median peak within 1.5 MHz of 0, P10..P90 of those peaks
    inside -2..+2 MHz, and median power fraction in -2..+2 MHz >= 0.50.
H3. Offset median fraction in -2..+2 MHz < 0.20, median fraction in
    +4..+8 MHz >= 0.40, and the +4..+8 median exceeds the -2..+2 median.
H4. Offset median peak within 1.5 MHz of +7.0 MHz, and P10..P90 of those
    peaks lies inside +4..+8 MHz.

The full-band centroid within 1.5 MHz of +7.0 MHz is reported and is not
part of H4. AIR-PAIRS already showed mirror energy in -7.5..-5 MHz on the
loud offset captures, which pulls a full-band centroid off +7. A one-sided
+7 MHz claim additionally needs the offset median in -7.5..-5 MHz to sit
at least 0.10 below the +4..+8 median.

PASS on the decision question requires H1, H2, H3, and H4.
302aaa is not treated as a measured 2405 MHz. .88 is never opened.

N=16380, rate 6, 16 MS/s, Hann, I=int8, Q=-int8. Bin width 16000000/16380 Hz.
"""
from __future__ import annotations

import json
import sys
import time
import traceback
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import serial

RX_SERIAL = "54CE025095"
TX_SERIAL = "0258691B"
N = 16380
RATE = 6
FS = 16_000_000
ATTEMPTS = 30

PRIOR_QUIET_MEDIAN_RMS = 12.971399766624334
SIGNAL_RMS_MIN = 2.0 * PRIOR_QUIET_MEDIAN_RMS
MIN_SIGNAL = 8
PRODUCT_M2_MIN = 0.50
OFFSET_M2_MAX = 0.20
OFFSET_P4_MIN = 0.40
PEAK_WINDOW_HZ = 1.5e6
OFFSET_PEAK_CENTER_HZ = 7.0e6
MIRROR_MARGIN = 0.10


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
    """Wait until setup() has finished. The version banner is printed before
    WiFiManager, and a PLLCAP sent in that window is swallowed. The chip then
    stops answering later commands on the same boot."""
    t0 = time.time()
    saw_fw = False
    while time.time() - t0 < 20:
        line = read_line(ser, 0.5)
        if "ESP-Hub v0.3.6" in line:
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
    fields = parse_kv(reg)
    row = {
        "reg": reg,
        "header": header,
        "fields": fields,
        "cap_code": cap_code(fields),
        "on": 1,
    }
    if not header.startswith("DATA "):
        row["error"] = header or "timeout"
        row["valid"] = False
        return row
    parts = header.split()
    need = int(parts[1]) * 2
    row["n"] = int(parts[1])
    row["crc"] = parts[2] if len(parts) > 2 else ""
    row["us"] = int(parts[3]) if len(parts) > 3 and parts[3].isdigit() else None
    payload = b""
    while len(payload) < need and time.time() - t0 < 40:
        payload += ser.read(need - len(payload))
    if len(payload) != need:
        row["error"] = f"short {len(payload)}/{need}"
        row["valid"] = False
        return row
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
    row.update(
        {
            "valid": True,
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
    )
    row["signal"] = rms >= SIGNAL_RMS_MIN
    return row


def dist(vals: list[float]) -> dict | None:
    if not vals:
        return None
    a = np.asarray(vals, dtype=float)
    return {
        "n": int(a.size),
        "median": float(np.median(a)),
        "min": float(np.min(a)),
        "max": float(np.max(a)),
        "p10": float(np.percentile(a, 10)),
        "p90": float(np.percentile(a, 90)),
    }


def take(rows: list[dict], key: str) -> list[float]:
    return [float(r[key]) for r in rows if r.get(key) is not None]


def inside(span: dict | None, lo: float, hi: float) -> bool:
    if span is None:
        return False
    return span["p10"] >= lo and span["p90"] < hi


def near(span: dict | None, center: float, window: float) -> bool:
    if span is None:
        return False
    return abs(span["median"] - center) <= window


def example(rows: list[dict], mode: str) -> dict | None:
    valid = [r for r in rows if r.get("valid")]
    if not valid:
        return None
    if mode == "max":
        pick = max(valid, key=lambda r: r["rms"])
    else:
        med = float(np.median([r["rms"] for r in valid]))
        pick = min(valid, key=lambda r: abs(r["rms"] - med))
    keys = (
        "index", "rms", "peak_hz", "peak_mag", "centroid_hz",
        "band_m2_p2", "band_p4_p8", "band_p5_p75", "band_m75_m5",
        "bins_1mhz", "cap_code", "signal", "crc",
    )
    out = {k: pick.get(k) for k in keys}
    fields = pick.get("fields") or {}
    out["w"] = fields.get("w")
    out["r62_1"] = fields.get("r62_1")
    out["r62_7"] = fields.get("r62_7")
    out["r62_11"] = fields.get("r62_11")
    out["r62_12"] = fields.get("r62_12")
    return out


def summarize(rows: list[dict]) -> dict:
    out = {}
    for path in ("product", "offset"):
        group = [r for r in rows if r["path"] == path]
        valid = [r for r in group if r.get("valid")]
        signal = [r for r in valid if r.get("signal")]
        out[path] = {
            "attempts": len(group),
            "valid": len(valid),
            "invalid": len(group) - len(valid),
            "signal": len(signal),
            "all_valid": {
                "rms": dist(take(valid, "rms")),
                "peak_hz": dist(take(valid, "peak_hz")),
                "centroid_hz": dist(take(valid, "centroid_hz")),
                "band_m2_p2": dist(take(valid, "band_m2_p2")),
                "band_p4_p8": dist(take(valid, "band_p4_p8")),
                "band_p5_p75": dist(take(valid, "band_p5_p75")),
                "band_m75_m5": dist(take(valid, "band_m75_m5")),
            },
            "signal_bearing": {
                "rms": dist(take(signal, "rms")),
                "peak_hz": dist(take(signal, "peak_hz")),
                "centroid_hz": dist(take(signal, "centroid_hz")),
                "band_m2_p2": dist(take(signal, "band_m2_p2")),
                "band_p4_p8": dist(take(signal, "band_p4_p8")),
                "band_p5_p75": dist(take(signal, "band_p5_p75")),
                "band_m75_m5": dist(take(signal, "band_m75_m5")),
            },
            "w": sorted({(r.get("fields") or {}).get("w") for r in valid}),
            "r62_1": sorted({(r.get("fields") or {}).get("r62_1") for r in valid}),
            "cap_code": sorted({r.get("cap_code") for r in valid}),
            "example_median_rms": example(group, "median"),
            "example_max_rms": example(group, "max"),
        }
    product = out["product"]["signal_bearing"]
    offset = out["offset"]["signal_bearing"]
    h1 = out["product"]["signal"] >= MIN_SIGNAL and out["offset"]["signal"] >= MIN_SIGNAL
    h2 = (
        near(product["peak_hz"], 0.0, PEAK_WINDOW_HZ)
        and inside(product["peak_hz"], -2e6, 2e6)
        and product["band_m2_p2"] is not None
        and product["band_m2_p2"]["median"] >= PRODUCT_M2_MIN
    )
    h3 = (
        offset["band_m2_p2"] is not None
        and offset["band_p4_p8"] is not None
        and offset["band_m2_p2"]["median"] < OFFSET_M2_MAX
        and offset["band_p4_p8"]["median"] >= OFFSET_P4_MIN
        and offset["band_p4_p8"]["median"] > offset["band_m2_p2"]["median"]
    )
    h4 = near(offset["peak_hz"], OFFSET_PEAK_CENTER_HZ, PEAK_WINDOW_HZ) and inside(
        offset["peak_hz"], 4e6, 8e6
    )
    centroid_near = near(offset["centroid_hz"], OFFSET_PEAK_CENTER_HZ, PEAK_WINDOW_HZ)
    mirror_ok = (
        offset["band_m75_m5"] is not None
        and offset["band_p4_p8"] is not None
        and offset["band_m75_m5"]["median"] <= offset["band_p4_p8"]["median"] - MIRROR_MARGIN
    )
    out["gates"] = {
        "H1_count": h1,
        "H2_product_near_0": h2,
        "H3_offset_upper": h3,
        "H4_offset_peak_7mhz": h4,
        "centroid_near_7mhz": centroid_near,
        "mirror_below_upper": mirror_ok,
        "pass": bool(h1 and h2 and h3 and h4),
    }
    return out


def a_priori() -> dict:
    return {
        "source": "AIR-PAIRS offset ON captures with RMS < 15, n=11",
        "prior_quiet_median_rms": PRIOR_QUIET_MEDIAN_RMS,
        "signal_rms_min": SIGNAL_RMS_MIN,
        "attempts_per_path": ATTEMPTS,
        "min_signal_each_path": MIN_SIGNAL,
        "product_m2_min": PRODUCT_M2_MIN,
        "offset_m2_max": OFFSET_M2_MAX,
        "offset_p4_min": OFFSET_P4_MIN,
        "peak_window_hz": PEAK_WINDOW_HZ,
        "offset_peak_center_hz": OFFSET_PEAK_CENTER_HZ,
        "mirror_margin": MIRROR_MARGIN,
        "pass_requires": ["H1", "H2", "H3", "H4"],
        "centroid_not_in_pass": True,
    }


def main() -> int:
    rx_port = sys.argv[1] if len(sys.argv) > 1 else "/dev/ttyACM1"
    tx_port = sys.argv[2] if len(sys.argv) > 2 else "/dev/ttyUSB0"
    dest = Path(sys.argv[3]) if len(sys.argv) > 3 else Path(
        "docs/evidence/phase18-a134-slzb-iq/rfpll-vco-calibration/air-hold.json"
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
    rows: list[dict] = []
    arm = ""
    end_state = ""
    error = ""
    try:
        ch, flood = arm_tx(tx)
        arm = f"{ch} | {flood}"
        print("arm", arm, flush=True)
        rx = open_port(rx_port)
        if not wait_ready(rx):
            raise SystemExit("no 0.3.6 ready state")
        for path in ("product", "offset"):
            for index in range(1, ATTEMPTS + 1):
                row = pllcap(rx, path)
                row["path"] = path
                row["index"] = index
                rows.append(row)
                print(
                    path,
                    index,
                    "ok" if row.get("valid") else row.get("error"),
                    None if row.get("rms") is None else round(row["rms"], 1),
                    None if row.get("peak_hz") is None else round(row["peak_hz"] / 1e6, 3),
                    (row.get("fields") or {}).get("w"),
                    row.get("cap_code"),
                    "sig" if row.get("signal") else "-",
                    flush=True,
                )
        end_state = command(tx, "STATUS")
        print("end", end_state, flush=True)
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

    summary = summarize(rows) if rows else {}
    out = {
        "started": started,
        "when": now_iso(),
        "complete": error == "" and len(rows) == ATTEMPTS * 2,
        "error": error,
        "a_priori": a_priori(),
        "rx": {
            "port": rx_port,
            "serial": RX_SERIAL,
            "fw": "0.3.6",
            "n": N,
            "rate": RATE,
            "fs": FS,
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
        "bin_hz": FS / N,
        "summary": summary,
        "captures": rows,
    }
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(out, indent=2) + "\n")
    print(json.dumps(summary.get("gates", {}), indent=2), flush=True)
    print(f"wrote {dest}", flush=True)
    return 0 if out["complete"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
