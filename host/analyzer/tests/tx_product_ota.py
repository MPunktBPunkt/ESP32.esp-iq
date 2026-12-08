#!/usr/bin/env python3
"""Product TX surface and the A-2026-165 1 MHz relative check.

One image, two boards. The host builds the same IQ10 tone the December
runs loaded: 2560 words, 40 MS/s, 1 MHz, amplitude 400. Amplitude is a
property of those words, not a firmware command. The RX side uses the
existing CAP16 setting 16380 / rate 6 / label 2412. Absolute hertz and
power are not scored.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import struct
import sys
import time
import zlib
from datetime import datetime, timezone
from pathlib import Path

import serial

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tools"))

from iqviz import decode_cap16, spectrum  # noqa: E402

BOARDS = {
    "88": "54CE026242",
    "89": "54CE025095",
}


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def usb_serial(port: str) -> str:
    node = Path("/sys/class/tty") / Path(port).name
    cur = node.resolve()
    for _ in range(8):
        serial_path = cur / "serial"
        if serial_path.is_file():
            return serial_path.read_text().strip()
        if cur.parent == cur:
            break
        cur = cur.parent
    raise SystemExit(f"no USB serial for {port}")


def find_port(serial_id: str) -> str:
    hits = []
    for node in sorted(Path("/dev").glob("ttyACM*")):
        try:
            if usb_serial(str(node)) == serial_id:
                hits.append(str(node))
        except SystemExit:
            continue
    if len(hits) != 1:
        raise SystemExit(f"{serial_id} matched {hits}")
    return hits[0]


def tone_iq10(n: int = 2560, fs: int = 40_000_000, freq: int = 1_000_000, amp: int = 400) -> tuple[bytes, int]:
    words = []
    for i in range(n):
        theta = 2.0 * math.pi * freq * i / fs
        iv = int(round(amp * math.cos(theta)))
        qv = int(round(amp * math.sin(theta)))
        words.append((iv & 1023) | ((qv & 1023) << 10))
    raw = struct.pack("<" + "I" * n, *words)
    return raw, zlib.crc32(raw) & 0xFFFFFFFF


class Board:
    def __init__(self, port: str):
        self.port = port
        self.ser = serial.Serial()
        self.ser.port = port
        self.ser.baudrate = 115200
        self.ser.timeout = 0.3
        self.ser.write_timeout = 15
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

    def wait_ready(self, timeout_s: float = 40.0) -> str:
        deadline = time.time() + timeout_s
        buf = b""
        while time.time() < deadline:
            chunk = self.ser.read(256)
            if not chunk:
                continue
            buf += chunk
            if b"SerialLab ready" in buf or b"[SYS] state=ready" in buf:
                time.sleep(0.4)
                return buf.decode("utf-8", "replace")[-500:]
        raise TimeoutError("boot line not seen: " + buf.decode("utf-8", "replace")[-400:])

    def lines_until(self, prefixes: tuple[str, ...], timeout_s: float) -> str:
        deadline = time.time() + timeout_s
        buf = b""
        while time.time() < deadline:
            chunk = self.ser.read(256)
            if chunk:
                buf += chunk
            while b"\n" in buf:
                raw, _, buf = buf.partition(b"\n")
                row = raw.decode("utf-8", "replace").strip()
                if row.startswith(prefixes):
                    return row
        raise TimeoutError(f"no reply in {prefixes}: {buf[:180]!r}")

    def command(self, line: str, timeout_s: float = 12.0) -> str:
        self.ser.reset_input_buffer()
        self.ser.write((line + "\n").encode())
        self.ser.flush()
        return self.lines_until(("IQ", "OK", "ERR", "TX", "WIFICH", "DATA", "STARTED", "STOPPED", "LOADED", "READY"), timeout_s)

    def load(self, raw: bytes, crc: int) -> list[str]:
        n = len(raw) // 4
        self.ser.reset_input_buffer()
        self.ser.write(f"TX LOAD {n} {crc:08x}\n".encode())
        self.ser.flush()
        ready = self.lines_until(("READY", "ERR"), 5.0)
        if not ready.startswith("READY"):
            return [ready]
        self.ser.write(raw)
        self.ser.flush()
        loaded = self.lines_until(("LOADED", "ERR"), 20.0)
        return [ready, loaded]

    def capture(self) -> dict:
        line = self.command("RX CAPTURE", 20.0)
        out = {"line": line}
        if "err=ok" not in line or "valid=1" not in line:
            return out
        self.ser.reset_input_buffer()
        self.ser.write(b"IQ DUMP\n")
        self.ser.flush()
        deadline = time.time() + 20.0
        buf = b""
        while time.time() < deadline:
            chunk = self.ser.read(512)
            if not chunk:
                continue
            buf += chunk
            nl = buf.find(b"\n")
            if nl < 0:
                continue
            header = buf[:nl].decode("utf-8", "replace")
            if header.startswith("ERR"):
                out["dump"] = header
                return out
            if not header.startswith("DATA "):
                buf = buf[nl + 1 :]
                continue
            parts = header.split()
            n = int(parts[1])
            need = n * 2
            payload = buf[nl + 1 :]
            while len(payload) < need and time.time() < deadline:
                payload += self.ser.read(need - len(payload))
            payload = payload[:need]
            out["dump"] = header
            out["crc_match"] = (zlib.crc32(payload) & 0xFFFFFFFF) == int(parts[2], 16)
            _i, _q, samples = decode_cap16(payload)
            spec = spectrum(samples, 16_000_000)
            off = [
                (hz, db)
                for hz, db in zip(spec["freqs_hz"], spec["dbfs"])
                if abs(hz) >= 200_000
            ]
            off.sort(key=lambda item: item[1], reverse=True)
            acc = 0.0
            for sample in samples:
                acc += sample.real * sample.real + sample.imag * sample.imag
            out["peak_hz"] = off[0][0] if off else None
            out["rms"] = math.sqrt(acc / len(samples)) if samples else 0.0
            return out
        out["dump"] = "timeout"
        return out


def capture_window(board: Board, tries: int = 4) -> dict:
    """Repeat a CAP16 window when the device reports the known constant rail.

    The firmware already retries a sticky dump internally and then returns
    err=incomplete. That is an RX window, not a TX result. A later window
    can be valid once the STA is back. The attempt count stays in the record.
    """
    last: dict = {}
    for attempt in range(1, tries + 1):
        last = board.capture()
        last["attempt"] = attempt
        if last.get("crc_match") is True and "err=ok" in last.get("line", ""):
            return last
        time.sleep(0.8)
    return last


def require(name: str, cond: bool, detail: str, failures: list[str]) -> None:
    if not cond:
        failures.append(f"{name}: {detail}")


def direction(tx: Board, rx: Board, tx_name: str, rx_name: str) -> dict:
    failures: list[str] = []
    record: dict = {"tx": tx_name, "rx": rx_name, "failures": failures}
    record["tx_boot"] = tx.wait_ready()
    record["rx_boot"] = rx.wait_ready()

    for board, name in ((tx, "tx"), (rx, "rx")):
        status = board.command("RX STATUS")
        cfg = board.command("RX CONFIG 16380 6 2412")
        cap = capture_window(board)
        record[f"{name}_rx_smoke"] = {"status": status, "config": cfg, "capture": {k: v for k, v in cap.items() if k != "line"} | {"line": cap.get("line")}}
        require(f"{name} rx status", status.startswith("IQSTATUS"), status, failures)
        require(f"{name} rx config", cfg.startswith("OK ") and "freq_abs=UNKNOWN" in cfg, cfg, failures)
        require(f"{name} rx capture", cap.get("crc_match") is True and "err=ok" in cap.get("line", ""), str(cap.get("line")), failures)

    record["tx_status_before"] = tx.command("TX STATUS")
    record["bad_rate"] = tx.command("TX CONFIG 1 80")
    record["tx_config"] = tx.command("TX CONFIG 1 40")
    record["start_before_load"] = tx.command("TX START")
    raw, crc = tone_iq10()
    record["load"] = tx.load(raw, crc)
    record["start_before_release"] = tx.command("TX START")
    record["off"] = capture_window(rx)
    record["release"] = tx.command("TX RADIO release")
    record["start"] = tx.command("TX START", 15.0)
    time.sleep(0.2)
    record["on"] = capture_window(rx)
    record["stop"] = tx.command("TX STOP", 25.0)
    record["tx_status_after"] = tx.command("TX STATUS")

    require("bad_rate", record["bad_rate"].startswith("ERR bad_rate"), record["bad_rate"], failures)
    require("tx config", record["tx_config"].startswith("OK ") and "freq_abs=UNKNOWN" in record["tx_config"] and "power_dbm=UNKNOWN" in record["tx_config"], record["tx_config"], failures)
    require("start needs load or radio", record["start_before_load"].startswith("ERR "), record["start_before_load"], failures)
    require("loaded", any(row.startswith("LOADED ") and "format=IQ10" in row for row in record["load"]), str(record["load"]), failures)
    require("radio_busy", record["start_before_release"].startswith("ERR radio_busy"), record["start_before_release"], failures)
    require("release", record["release"].startswith("OK ") and "radio_owner=released" in record["release"], record["release"], failures)
    require("start", record["start"].startswith("STARTED ") and "nco_clear=forced" in record["start"] and "freq_abs=UNKNOWN" in record["start"], record["start"], failures)
    require("stop", record["stop"].startswith("STOPPED ") and "running=0" in record["stop"], record["stop"], failures)
    require("off crc", record["off"].get("crc_match") is True, str(record["off"].get("line")), failures)
    require("on crc", record["on"].get("crc_match") is True, str(record["on"].get("line")), failures)
    on_hz = record["on"].get("peak_hz")
    off_hz = record["off"].get("peak_hz")
    on_near = on_hz is not None and abs(on_hz - 1_000_000) <= 50_000
    off_near = off_hz is not None and abs(off_hz - 1_000_000) <= 50_000
    require("on peak near 1 MHz", on_near, str(on_hz), failures)
    require("off peak is not that tone", not off_near, str(off_hz), failures)
    record["pass"] = not failures
    return record


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--image", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    image = args.image.read_bytes()
    ports = {name: find_port(serial_id) for name, serial_id in BOARDS.items()}
    results = {
        "when": now_iso(),
        "image_sha256": hashlib.sha256(image).hexdigest(),
        "image_bytes": len(image),
        "ports": ports,
        "directions": [],
    }
    order = (("88", "89"), ("89", "88"))
    for tx_name, rx_name in order:
        tx = Board(ports[tx_name])
        rx = Board(ports[rx_name])
        try:
            results["directions"].append(direction(tx, rx, tx_name, rx_name))
        finally:
            try:
                tx.command("TX STOP", 25.0)
            except Exception:
                pass
            try:
                tx.command("TX RADIO restore", 25.0)
            except Exception:
                pass
            tx.close()
            rx.close()
            time.sleep(1.0)
    results["pass"] = all(item["pass"] for item in results["directions"])
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(results, indent=2) + "\n")
    print(json.dumps({"pass": results["pass"], "out": str(args.out)}, indent=2))
    return 0 if results["pass"] else 1


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"FAIL {type(exc).__name__}: {exc}", file=sys.stderr)
        raise
