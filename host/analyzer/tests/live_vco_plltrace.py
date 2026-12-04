#!/usr/bin/env python3
"""One time-resolved tune trace on .89, softap held.

Sequence inside PLLTRACE, after the port-open reset and state=ready:

  S0   snapshot, phy lock held, before this command tunes
  S0B  ckgen bit-4 clear, then snapshot (PLLHOLD offset path, labeled)
  S1   set_chanfreq(2412, 0) once
  S2   snapshot
  S3   set_rf_freq_offset(0, 2405, 0) once, function-table log
  S4   snapshot immediately
  S5   +1 ms, S6 +10 ms, S7 +80 ms, from the offset return
  S7R  RX-enable tail used by PLLHOLD, then snapshot
  S8   CAP16
  S9   snapshot
  S10  +80 ms snapshot
  S11  CAP16
  S12  snapshot

No second set_chanfreq, no second set_rf_freq_offset, no Wi-Fi restart
between the two captures. N=16380, rate 6, 16 MS/s, Hann, I=int8, Q=-int8.
Bin width is 16000000/16380 Hz. .88 is never opened.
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
FS = 16_000_000
FW = "0.3.8"
BIN_HZ = FS / N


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


def stats(payload: bytes) -> dict:
    raw = np.frombuffer(payload, dtype=np.uint8).astype(np.int16)
    raw = np.where(raw >= 128, raw - 256, raw).astype(np.float64)
    i = raw[0::2]
    q = -raw[1::2]
    i_mean = float(np.mean(i))
    q_mean = float(np.mean(q))
    i_rms = float(np.sqrt(np.mean(i * i)))
    q_rms = float(np.sqrt(np.mean(q * q)))
    dc_mag = float(np.hypot(i_mean, q_mean))
    z = (i - i_mean) + 1j * (q - q_mean)
    rms = float(np.sqrt(np.mean(np.abs(i + 1j * q) ** 2)))
    window = np.hanning(z.size)
    spec = np.fft.fftshift(np.fft.fft(z * window))
    power = np.abs(spec) ** 2
    mag = np.abs(spec)
    freqs = np.fft.fftshift(np.fft.fftfreq(z.size, d=1.0 / FS))
    peak = int(np.argmax(power))
    guard = np.ones(power.size, dtype=bool)
    lo = max(0, peak - 2)
    hi = min(power.size, peak + 3)
    guard[lo:hi] = False
    floor = float(np.median(mag[guard])) if np.any(guard) else 0.0
    peak_hz = float(freqs[peak])
    return {
        "i_mean": i_mean,
        "q_mean": q_mean,
        "i_rms": i_rms,
        "q_rms": q_rms,
        "dc_mag": dc_mag,
        "rms": rms,
        "peak_hz": peak_hz,
        "peak_bin": peak_hz / BIN_HZ,
        "peak_mag": float(mag[peak]),
        "noise_floor_mag": floor,
        "bin_hz": BIN_HZ,
    }


def read_payload(ser: serial.Serial, header: str) -> tuple[bytes, str]:
    parts = header.split()
    need = int(parts[1]) * 2
    payload = b""
    deadline = time.time() + 20
    while len(payload) < need and time.time() < deadline:
        payload += ser.read(need - len(payload))
    if len(payload) != need:
        return payload, f"short {len(payload)}/{need}"
    got = f"{zlib.crc32(payload) & 0xFFFFFFFF:08x}"
    if got != parts[2]:
        return payload, f"crc {got} != {parts[2]}"
    return payload, ""


def run_trace(ser: serial.Serial) -> dict:
    sent = now_iso()
    ser.write(b"PLLTRACE\n")
    ser.flush()
    lines: list[str] = []
    snaps: list[dict] = []
    writes: list[dict] = []
    caps: list[dict] = []
    payloads: list[bytes] = []
    meta: dict = {}
    dig = ""
    gap = ""
    end = ""
    t0 = time.time()
    while time.time() - t0 < 180:
        line = read_line(ser, 2.0)
        if not line:
            continue
        host_s = time.time() - t0
        if line.startswith("ERR "):
            return {"error": line, "sent": sent, "lines": lines}
        if line.startswith("DATA "):
            payload, err = read_payload(ser, line)
            payloads.append(payload)
            if caps:
                caps[-1]["payload_error"] = err
                caps[-1]["crc_ok"] = err == ""
                if err == "":
                    caps[-1].update(stats(payload))
            continue
        lines.append(line)
        if line.startswith("PLLMETA "):
            meta = parse_kv(line)
            meta["line"] = line
            meta["host_s"] = host_s
        elif line.startswith("PLLDIG "):
            dig = line
        elif line.startswith("PLLSNAP "):
            fields = parse_kv(line)
            fields["line"] = line
            fields["host_s"] = host_s
            snaps.append(fields)
        elif line.startswith("PLLWR "):
            fields = parse_kv(line)
            fields["host_s"] = host_s
            writes.append(fields)
        elif line.startswith("PLLGAP "):
            gap = line
        elif line.startswith("PLLCAP "):
            fields = parse_kv(line)
            fields["line"] = line
            fields["host_s"] = host_s
            caps.append(fields)
        elif line.startswith("PLLTRACEEND"):
            end = line
            break
    return {
        "sent": sent,
        "meta": meta,
        "digital": dig,
        "snaps": snaps,
        "writes": writes,
        "gap": gap,
        "caps": caps,
        "payloads": payloads,
        "end": end,
        "host_elapsed_s": time.time() - t0,
    }


def main() -> int:
    rx_port = sys.argv[1] if len(sys.argv) > 1 else "/dev/ttyACM1"
    tx_port = sys.argv[2] if len(sys.argv) > 2 else "/dev/ttyUSB0"
    dest = Path(sys.argv[3]) if len(sys.argv) > 3 else Path(
        "docs/evidence/phase18-a134-slzb-iq/rfpll-vco-calibration/plltrace.json"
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
    result: dict = {}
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
        result = run_trace(rx)
        print("meta", result.get("meta", {}).get("line", ""), flush=True)
        print("snaps", len(result.get("snaps", [])), "writes", len(result.get("writes", [])), flush=True)
        for snap in result.get("snaps", []):
            print(snap.get("id"), snap.get("t_us"), snap.get("w"), snap.get("cap"), flush=True)
        for cap in result.get("caps", []):
            print(
                cap.get("step"),
                cap.get("err"),
                None if cap.get("peak_hz") is None else round(cap["peak_hz"], 1),
                None if cap.get("dc_mag") is None else round(cap["dc_mag"], 3),
                None if cap.get("rms") is None else round(cap["rms"], 2),
                flush=True,
            )
        print("end", result.get("end", ""), flush=True)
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

    payloads = result.get("payloads") or []
    for i, blob in enumerate(payloads):
        raw_path = dest.parent / f"plltrace-cap{i}.bin"
        raw_path.write_bytes(blob)
    out = {
        "started": started,
        "when": now_iso(),
        "complete": error == "" and result.get("end") == "PLLTRACEEND" and len(result.get("snaps", [])) >= 11,
        "error": error or result.get("error", ""),
        "bin_hz": BIN_HZ,
        "rx": {
            "port": rx_port,
            "serial": RX_SERIAL,
            "fw": FW,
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
        "meta": result.get("meta", {}),
        "digital": result.get("digital", ""),
        "snaps": result.get("snaps", []),
        "writes": result.get("writes", []),
        "gap": result.get("gap", ""),
        "caps": result.get("caps", []),
        "end": result.get("end", ""),
        "host_elapsed_s": result.get("host_elapsed_s"),
    }
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(out, indent=2) + "\n")
    print(f"wrote {dest}", flush=True)
    return 0 if out["complete"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
