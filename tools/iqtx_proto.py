#!/usr/bin/env python3
"""IQTX v1 frame encode/decode (CAP16 transport envelope → host IQCAP)."""
from __future__ import annotations

import hashlib
import socket
import struct
import time
import zlib
from dataclasses import dataclass
from pathlib import Path

MAGIC = b"IQTX"
VERSION = 1
HEADER_LEN = 40
HDR_STRUCT = "<4sBBHIIIIIIII"  # magic, ver, flags, reserved, then 8x u32


@dataclass
class IqtxFrame:
    capture_id: int
    sample_rate_hz: int
    sample_count: int
    capture_us: int
    freq_mhz: int
    payload_bytes: int
    payload_crc32: int
    unix_ts: int
    flags: int
    payload: bytes
    frame_crc32: int

    @property
    def payload_sha256(self) -> str:
        return hashlib.sha256(self.payload).hexdigest()


def encode_header(
    capture_id: int,
    sample_rate_hz: int,
    sample_count: int,
    capture_us: int,
    freq_mhz: int,
    payload: bytes,
    payload_crc32: int | None = None,
    unix_ts: int = 0,
    flags: int = 0x01,
) -> bytes:
    if payload_crc32 is None:
        payload_crc32 = zlib.crc32(payload) & 0xFFFFFFFF
    return struct.pack(
        HDR_STRUCT,
        MAGIC,
        VERSION,
        flags,
        0,
        capture_id,
        sample_rate_hz,
        sample_count,
        capture_us,
        freq_mhz,
        len(payload),
        payload_crc32,
        unix_ts,
    )


def frame_crc(header: bytes, payload: bytes) -> int:
    return zlib.crc32(header + payload) & 0xFFFFFFFF


def encode_frame(
    capture_id: int,
    sample_rate_hz: int,
    sample_count: int,
    capture_us: int,
    freq_mhz: int,
    payload: bytes,
    payload_crc32: int | None = None,
) -> bytes:
    hdr = encode_header(
        capture_id, sample_rate_hz, sample_count, capture_us, freq_mhz, payload, payload_crc32
    )
    crc = frame_crc(hdr, payload)
    return hdr + payload + struct.pack("<I", crc)


def decode_frame(blob: bytes) -> IqtxFrame:
    if len(blob) < HEADER_LEN + 4:
        raise ValueError("frame too short")
    hdr = blob[:HEADER_LEN]
    (
        magic,
        ver,
        flags,
        _res,
        capture_id,
        sample_rate_hz,
        sample_count,
        capture_us,
        freq_mhz,
        payload_bytes,
        payload_crc32,
        unix_ts,
    ) = struct.unpack(HDR_STRUCT, hdr)
    if magic != MAGIC:
        raise ValueError(f"bad magic {magic!r}")
    if ver != VERSION:
        raise ValueError(f"bad version {ver}")
    need = HEADER_LEN + payload_bytes + 4
    if len(blob) < need:
        raise ValueError(f"truncated frame: have {len(blob)} need {need}")
    payload = blob[HEADER_LEN : HEADER_LEN + payload_bytes]
    (frame_crc32,) = struct.unpack("<I", blob[HEADER_LEN + payload_bytes : need])
    calc = frame_crc(hdr, payload)
    if calc != frame_crc32:
        raise ValueError(f"frame_crc mismatch calc={calc:08x} got={frame_crc32:08x}")
    if len(payload) != payload_bytes:
        raise ValueError("payload_bytes mismatch")
    if sample_count * 2 != payload_bytes:
        raise ValueError(f"sample_count length mismatch: {sample_count}*2 != {payload_bytes}")
    pcrc = zlib.crc32(payload) & 0xFFFFFFFF
    if pcrc != payload_crc32:
        raise ValueError(f"payload_crc mismatch calc={pcrc:08x} got={payload_crc32:08x}")
    return IqtxFrame(
        capture_id=capture_id,
        sample_rate_hz=sample_rate_hz,
        sample_count=sample_count,
        capture_us=capture_us,
        freq_mhz=freq_mhz,
        payload_bytes=payload_bytes,
        payload_crc32=payload_crc32,
        unix_ts=unix_ts,
        flags=flags,
        payload=payload,
        frame_crc32=frame_crc32,
    )


def recv_exact(sock: socket.socket, n: int, timeout: float = 30.0) -> bytes:
    sock.settimeout(timeout)
    buf = bytearray()
    t0 = time.time()
    while len(buf) < n:
        if time.time() - t0 > timeout:
            raise TimeoutError(f"recv_exact timeout want={n} have={len(buf)}")
        chunk = sock.recv(n - len(buf))
        if not chunk:
            raise ConnectionError(f"socket closed want={n} have={len(buf)}")
        buf.extend(chunk)
    return bytes(buf)


def read_line(sock: socket.socket, timeout: float = 8.0) -> str:
    sock.settimeout(timeout)
    buf = bytearray()
    t0 = time.time()
    while time.time() - t0 < timeout:
        ch = sock.recv(1)
        if not ch:
            break
        if ch == b"\n":
            break
        if ch != b"\r":
            buf.extend(ch)
    return buf.decode(errors="replace").strip()


def connect(host: str, port: int, timeout: float = 8.0) -> socket.socket:
    return socket.create_connection((host, port), timeout=timeout)


def cmd_ping(host: str, port: int) -> str:
    with connect(host, port) as s:
        s.sendall(b"PING\n")
        return read_line(s)


def cmd_last(host: str, port: int) -> IqtxFrame:
    with connect(host, port) as s:
        s.sendall(b"LAST\n")
        # Peek: ERR vs binary IQTX
        first = recv_exact(s, 4, timeout=10.0)
        if first == b"ERR ":
            rest = read_line(s)
            raise RuntimeError(f"ERR {rest}")
        if first != MAGIC:
            raise RuntimeError(f"unexpected response prefix {first!r}")
        rest_hdr = recv_exact(s, HEADER_LEN - 4)
        hdr = first + rest_hdr
        payload_bytes = struct.unpack_from("<I", hdr, 28)[0]
        payload = recv_exact(s, payload_bytes)
        crc = recv_exact(s, 4)
        return decode_frame(hdr + payload + crc)


def cmd_cap_and_fetch(
    host: str,
    port: int,
    samples: int = 4096,
    rate_code: int = 0,
    freq_mhz: int = 2442,
    reconnect_wait_s: float = 12.0,
    reconnect_tries: int = 40,
) -> IqtxFrame:
    """Issue CAP (WiFi drops), reconnect, LAST."""
    try:
        with connect(host, port) as s:
            s.sendall(f"CAP {samples} {rate_code} {freq_mhz}\n".encode())
            ack = read_line(s, timeout=5.0)
            if not ack.startswith("ACK"):
                raise RuntimeError(f"expected ACK CAP, got {ack!r}")
    except (OSError, ConnectionError, TimeoutError):
        pass  # expected once dump kills WiFi

    deadline = time.time() + reconnect_wait_s + reconnect_tries * 0.5
    last_err: Exception | None = None
    while time.time() < deadline:
        try:
            # wait until TCP accepts again
            time.sleep(0.4)
            return cmd_last(host, port)
        except Exception as e:  # noqa: BLE001 — retry until WiFi/TCP back
            last_err = e
            continue
    raise RuntimeError(f"reconnect/LAST failed: {last_err}")


def frame_to_iqcap(frame: IqtxFrame, out_path: Path, source_extra: dict | None = None) -> dict:
    from iqcap_tool import write_iqcap

    header = {
        "format": "iqcap",
        "version": 1,
        "sample_rate_hz": frame.sample_rate_hz,
        "sample_count": frame.sample_count,
        "capture_us": frame.capture_us,
        "wire_format": "cap16_i_negq_int8",
        "q_negated_on_wire": bool(frame.flags & 0x01),
        "payload_length": frame.payload_bytes,
        "payload_crc32": f"{frame.payload_crc32:08x}",
        "payload_sha256": frame.payload_sha256,
        "center_frequency_hz": frame.freq_mhz * 1_000_000 if frame.freq_mhz else "UNKNOWN",
        "source": {
            "project": "ESP32.esp-iq",
            "audit": "A-2026-125",
            "transport": "iqtx_v1",
            "capture_id": frame.capture_id,
            **(source_extra or {}),
        },
        "capture_timestamp_utc": "UNKNOWN",
        "iqtx_frame_crc32": f"{frame.frame_crc32:08x}",
        "tuning_freq_mhz_metadata": frame.freq_mhz,
    }
    write_iqcap(out_path, header, frame.payload)
    return header
