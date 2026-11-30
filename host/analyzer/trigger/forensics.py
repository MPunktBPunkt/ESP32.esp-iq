"""Event → IQCAP forensic extract (sample-range slice of CAP16 wire)."""
from __future__ import annotations

import sys
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from iqcap_tool import write_iqcap  # noqa: E402
from iqviz import decode_cap16  # noqa: E402

from capture import Capture, FrequencyField, Knowledge, new_capture_id, sha256_bytes, utc_now  # noqa: E402
from events import Event  # noqa: E402


def extract_event_capture(capture: Capture, event: Event) -> Capture:
    i0 = max(0, event.start_sample)
    i1 = min(capture.sample_count, event.end_sample)
    # CAP16 wire: 2 bytes/sample
    wire = capture.wire_payload[i0 * 2 : i1 * 2]
    i_vals, q_vals, z = decode_cap16(wire)
    return Capture(
        capture_id=new_capture_id(),
        timestamp_utc=utc_now(),
        sample_rate_hz=capture.sample_rate_hz,
        sample_count=len(z),
        wire_payload=wire,
        i=i_vals,
        q=q_vals,
        z=list(z),
        center_frequency=FrequencyField(
            None, Knowledge.UNKNOWN, reference="absolute_rf", note=capture.center_frequency.note
        ),
        source=capture.source,
        source_device=capture.source_device,
        source_firmware=capture.source_firmware,
        rate_code=capture.rate_code,
        lo_programmed_mhz=capture.lo_programmed_mhz,
        payload_sha256=sha256_bytes(wire),
        payload_crc32=f"{zlib.crc32(wire) & 0xFFFFFFFF:08x}",
        metadata={
            "parent_capture_id": capture.capture_id,
            "event": event.to_dict(),
            "extract": "event_sample_range",
        },
        valid=True,
    )


def export_event_iqcap(capture: Capture, event: Event, out_path: Path | str) -> dict:
    out_path = Path(out_path)
    sub = extract_event_capture(capture, event)
    header = {
        "format": "iqcap",
        "version": 1,
        "sample_rate_hz": sub.sample_rate_hz,
        "sample_count": sub.sample_count,
        "capture_us": int(round(1e6 * sub.sample_count / sub.sample_rate_hz)),
        "wire_format": sub.wire_format,
        "q_negated_on_wire": True,
        "payload_length": len(sub.wire_payload),
        "payload_crc32": sub.payload_crc32,
        "payload_sha256": sub.payload_sha256,
        "center_frequency_hz": "UNKNOWN",
        "lo_programmed_mhz": sub.lo_programmed_mhz,
        "calibration_state": "relative_bb_only",
        "forensic_event": {
            "event_id": event.id,
            "parent_capture_id": capture.capture_id,
            "start_sample": event.start_sample,
            "trigger_sample": event.trigger_sample,
            "end_sample": event.end_sample,
            "trigger_type": event.trigger_type,
            "trigger_parameters": event.trigger_parameters,
            "event_type": event.event_type,
            "quality": event.quality,
            "trust": event.trust,
            "timestamp": event.timestamp,
            "source": capture.source,
        },
        "source": {
            "project": "ESP32.esp-iq",
            "phase": 16,
            "kind": "event_extract",
        },
        "capture_timestamp_utc": sub.timestamp_utc,
    }
    info = write_iqcap(out_path, header, sub.wire_payload)
    return {"ok": True, "path": str(out_path), "event_id": event.id, **info}
