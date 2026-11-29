#!/usr/bin/env python3
"""IQCAP v1 tooling for ESP32.esp-iq CAP16 artefacts.

Stores raw CAP16 wire bytes bit-exact and keeps decode assumptions in a JSON
header. This follows the A-2026-124 draft container closely.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import struct
import sys
import zlib
from pathlib import Path

MAGIC = b"IQCAP"
VERSION = 1


def utc_now() -> str:
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def parse_cap16_meta(meta_path: Path) -> dict:
    meta = json.loads(meta_path.read_text())
    payload_path = Path(meta["raw"])
    payload = payload_path.read_bytes()
    if len(payload) != meta["nbytes"]:
        raise ValueError(f"payload length mismatch: {len(payload)} != {meta['nbytes']}")
    crc_calc = zlib.crc32(payload) & 0xFFFFFFFF
    if f"{crc_calc:08x}" != meta["crc_hex"].lower():
        raise ValueError(f"CRC mismatch: calc {crc_calc:08x} header {meta['crc_hex']}")
    if meta.get("crc_calc", meta["crc_hex"]).lower() != meta["crc_hex"].lower():
        raise ValueError("meta crc_calc != crc_hex")
    meta["_payload_path"] = str(payload_path)
    meta["_payload_bytes"] = payload
    return meta


def iqcap_header_from_cap16(meta: dict) -> dict:
    return {
        "format": "iqcap",
        "version": VERSION,
        "sample_rate_hz": meta["sample_rate_hz"],
        "sample_count": meta["samples"],
        "capture_us": meta["cap_us"],
        "wire_format": "cap16_i_negq_int8",
        "q_negated_on_wire": True,
        "payload_length": meta["nbytes"],
        "payload_crc32": meta["crc_hex"].lower(),
        "payload_sha256": meta["sha256"],
        "center_frequency_hz": meta.get("freq_mhz", 0) * 1_000_000 if meta.get("freq_mhz") else "UNKNOWN",
        "source": {
            "project": "ESP32.esp-iq",
            "audit": "A-2026-125",
            "device_mac": "68:b6:b3:29:33:9c",
            "port": meta.get("port", "UNKNOWN"),
            "capture_id": meta.get("index", "UNKNOWN"),
        },
        "capture_timestamp_utc": utc_now(),
        "fw": {
            "transport_header": meta["header"],
        },
    }


def write_iqcap(out_path: Path, header: dict, payload: bytes) -> dict:
    header_bytes = json.dumps(header, sort_keys=True, separators=(",", ":")).encode("utf-8")
    crc = zlib.crc32(header_bytes + payload) & 0xFFFFFFFF
    blob = b"".join(
        [
            MAGIC,
            bytes([VERSION]),
            struct.pack("<H", len(header_bytes)),
            header_bytes,
            payload,
            struct.pack("<I", crc),
        ]
    )
    out_path.write_bytes(blob)
    return {
        "iqcap_path": str(out_path),
        "iqcap_sha256": hashlib.sha256(blob).hexdigest(),
        "header_crc32": f"{crc:08x}",
        "header_len": len(header_bytes),
        "payload_len": len(payload),
    }


def read_iqcap(path: Path) -> tuple[dict, bytes, dict]:
    data = path.read_bytes()
    if data[:5] != MAGIC:
        raise ValueError("bad magic")
    version = data[5]
    if version != VERSION:
        raise ValueError(f"unsupported version {version}")
    header_len = struct.unpack_from("<H", data, 6)[0]
    header_start = 8
    header_end = header_start + header_len
    header_bytes = data[header_start:header_end]
    crc_expect = struct.unpack_from("<I", data, len(data) - 4)[0]
    payload = data[header_end:-4]
    crc_calc = zlib.crc32(header_bytes + payload) & 0xFFFFFFFF
    if crc_calc != crc_expect:
        raise ValueError(f"iqcap crc mismatch {crc_calc:08x} != {crc_expect:08x}")
    header = json.loads(header_bytes.decode("utf-8"))
    info = {
        "iqcap_sha256": hashlib.sha256(data).hexdigest(),
        "container_crc32": f"{crc_expect:08x}",
        "payload_sha256": hashlib.sha256(payload).hexdigest(),
        "payload_len": len(payload),
        "header_len": header_len,
    }
    return header, payload, info


def cmd_from_cap16(args: argparse.Namespace) -> int:
    meta = parse_cap16_meta(Path(args.meta))
    header = iqcap_header_from_cap16(meta)
    header["capture_timestamp_utc"] = args.timestamp or header["capture_timestamp_utc"]
    if args.center_hz is not None:
        header["center_frequency_hz"] = args.center_hz
    info = write_iqcap(Path(args.out), header, meta["_payload_bytes"])
    report = {
        "ok": True,
        "header": header,
        **info,
    }
    Path(args.out_json).write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))
    return 0


def cmd_inspect(args: argparse.Namespace) -> int:
    header, payload, info = read_iqcap(Path(args.iqcap))
    report = {
        "ok": True,
        "header": header,
        **info,
        "payload_crc32": f"{zlib.crc32(payload) & 0xFFFFFFFF:08x}",
    }
    if args.out_json:
        Path(args.out_json).write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))
    return 0


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("from-cap16", help="convert phase2 CAP16 json/raw into IQCAP")
    p.add_argument("--meta", required=True, help="phase2 CAP16 metadata JSON")
    p.add_argument("--out", required=True, help="target .iqcap path")
    p.add_argument("--out-json", required=True, help="sidecar result json")
    p.add_argument("--timestamp", help="override capture_timestamp_utc")
    p.add_argument("--center-hz", type=int, help="override center frequency")
    p.set_defaults(func=cmd_from_cap16)

    p = sub.add_parser("inspect", help="inspect and validate an IQCAP")
    p.add_argument("--iqcap", required=True)
    p.add_argument("--out-json")
    p.set_defaults(func=cmd_inspect)
    return ap


def main() -> int:
    ap = build_parser()
    args = ap.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
