"""One serial session for the esp-iq 0.4.0 product commands.

Opening the port resets the board, so Load, Start and Stop must share the
session. This module sends IQ/RX and TX only. It does not read or write
RF registers.
"""
from __future__ import annotations

import base64
import math
import re
import struct
import time
import zlib

import serial

TX_RATE_HZ = 40_000_000
TONE_HZ = 1_000_000
MAX_SAMPLES = 16128
ALIGN = 256


def tone_iq10(n: int = 2560, amp: int = 400, freq: int = TONE_HZ, fs: int = TX_RATE_HZ) -> tuple[bytes, int]:
    """Host IQ10 words. Amplitude is a 10-bit count, not dBm. freq is the tone inside the buffer."""
    if amp < 0 or amp > 511:
        raise ValueError("amplitude_counts")
    words = []
    for i in range(n):
        theta = 2.0 * math.pi * freq * i / fs
        iv = int(round(amp * math.cos(theta)))
        qv = int(round(amp * math.sin(theta)))
        words.append((iv & 1023) | ((qv & 1023) << 10))
    raw = struct.pack("<" + "I" * n, *words)
    return raw, zlib.crc32(raw) & 0xFFFFFFFF


def check_iq10(raw: bytes) -> tuple[int, int]:
    if len(raw) % 4:
        raise ValueError("align")
    n = len(raw) // 4
    if n < 256 or n > MAX_SAMPLES or n % ALIGN:
        raise ValueError("bad_samples")
    words = struct.unpack("<" + "I" * n, raw)
    if any(word >> 20 for word in words):
        raise ValueError("format")
    return n, zlib.crc32(raw) & 0xFFFFFFFF


def decode_iq10_b64(text: str) -> bytes:
    try:
        raw = base64.b64decode(text, validate=True)
    except Exception as exc:  # noqa: BLE001
        raise ValueError("format") from exc
    check_iq10(raw)
    return raw


def parse_kv(line: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for tok in line.split():
        if "=" in tok:
            key, value = tok.split("=", 1)
            out[key] = value
    return out


class ProductSerial:
    def __init__(self, port: str, boot_timeout: float = 40.0):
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
        self.identity = self._wait_ready(boot_timeout)

    def close(self) -> None:
        try:
            self.ser.setDTR(False)
            self.ser.setRTS(False)
        except Exception:
            pass
        self.ser.close()

    def _wait_ready(self, timeout_s: float) -> dict:
        deadline = time.time() + timeout_s
        buf = b""
        while time.time() < deadline:
            chunk = self.ser.read(512)
            if chunk:
                buf += chunk
            if b"SerialLab ready" in buf:
                time.sleep(0.4)
                extra = self.ser.read(4096)
                if extra:
                    buf += extra
                text = buf.decode("utf-8", "replace")
                version = re.search(r"ESP-Hub v([0-9.]+)", text)
                ip = re.search(r"\[WiFi\] IP: (\d+\.\d+\.\d+\.\d+)", text)
                mdns = re.search(r"\[mDNS\] (\S+)", text)
                return {
                    "firmware": version.group(1) if version else "not reported",
                    "ip": ip.group(1) if ip else "not reported",
                    "mdns": mdns.group(1) if mdns else "not reported",
                    "image_sha256": "not reported by the device",
                    "mac": "not reported by serial status",
                }
        raise TimeoutError("SerialLab ready not seen")

    def _readline(self, timeout: float) -> str:
        raw = b""
        deadline = time.time() + timeout
        while time.time() < deadline:
            char = self.ser.read(1)
            if not char:
                continue
            raw += char
            if raw.endswith(b"\n"):
                break
        return raw.decode("utf-8", "replace").strip()

    def lines_until(self, prefixes: tuple[str, ...], timeout_s: float) -> str:
        deadline = time.time() + timeout_s
        while time.time() < deadline:
            line = self._readline(min(1.5, max(0.2, deadline - time.time())))
            if line.startswith(prefixes):
                return line
        raise TimeoutError("no product reply")

    def command(self, line: str, timeout_s: float = 12.0) -> str:
        self.ser.reset_input_buffer()
        self.ser.write((line + "\n").encode())
        self.ser.flush()
        return self.lines_until(
            ("IQ", "OK", "ERR", "TX", "WIFICH", "DATA", "STARTED", "STOPPED", "LOADED", "READY"),
            timeout_s,
        )

    def load_iq10(self, raw: bytes) -> list[str]:
        n, crc = check_iq10(raw)
        self.ser.reset_input_buffer()
        self.ser.write(f"TX LOAD {n} {crc:08x}\n".encode())
        self.ser.flush()
        ready = self.lines_until(("READY", "ERR"), 8.0)
        if not ready.startswith("READY"):
            return [ready]
        self.ser.write(raw)
        self.ser.flush()
        loaded = self.lines_until(("LOADED", "ERR"), 20.0)
        return [ready, loaded]

    def cfg(self, samples: int, rate: int, freq_mhz: int) -> str:
        return self.command(f"IQ CFG {samples} {int(rate)} {int(freq_mhz)}", 8.0)

    def cap16(self, samples: int, rate: int) -> tuple[str, bytes]:
        self.ser.reset_input_buffer()
        self.ser.write(f"CAP16 {samples} {int(rate)}\n".encode())
        self.ser.flush()
        header = self.lines_until(("DATA", "ERR"), 25.0)
        if not header.startswith("DATA "):
            raise RuntimeError(header or "CAP16 fail")
        parts = header.split()
        n = int(parts[1])
        crc_hex = parts[2].lower()
        nbytes = n * 2
        payload = b""
        deadline = time.time() + 40.0
        while len(payload) < nbytes and time.time() < deadline:
            payload += self.ser.read(nbytes - len(payload))
        if f"{zlib.crc32(payload) & 0xFFFFFFFF:08x}" != crc_hex:
            raise RuntimeError("CAP16 CRC mismatch")
        return header, payload
