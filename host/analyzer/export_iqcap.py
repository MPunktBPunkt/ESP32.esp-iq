"""Freeze Capture → IQCAP v1 (bit-exact wire payload)."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from iqcap_tool import write_iqcap  # noqa: E402

from capture import Capture  # noqa: E402


def capture_to_iqcap(capture: Capture, out_path: Path | str) -> dict:
    out_path = Path(out_path)
    header = {
        "format": "iqcap",
        "version": 1,
        "sample_rate_hz": capture.sample_rate_hz,
        "sample_count": capture.sample_count,
        "capture_us": int(round(1e6 * capture.sample_count / capture.sample_rate_hz)),
        "wire_format": capture.wire_format,
        "q_negated_on_wire": True,
        "payload_length": len(capture.wire_payload),
        "payload_crc32": capture.payload_crc32,
        "payload_sha256": capture.payload_sha256,
        "center_frequency_hz": "UNKNOWN",
        "lo_programmed_mhz": capture.lo_programmed_mhz,
        "source": {
            "project": "ESP32.esp-iq",
            "phase": 15,
            "capture_source": capture.source,
            "device": capture.source_device,
            "capture_id": capture.capture_id,
        },
        "capture_timestamp_utc": capture.timestamp_utc,
        "calibration_state": "relative_bb_only",
        "frequency_note": "absolute RF Hz UNKNOWN (A-2026-127 C-RX-010)",
    }
    info = write_iqcap(out_path, header, capture.wire_payload)
    return {"ok": True, "path": str(out_path), **info, "capture_id": capture.capture_id}
