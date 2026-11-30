"""Shared Capture model — IQCAP and CAP16 both produce this."""
from __future__ import annotations

import hashlib
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any


class Knowledge(str, Enum):
    KNOWN = "known"
    UNKNOWN = "unknown"
    DERIVED = "derived"


@dataclass
class FrequencyField:
    """Absolute or baseband frequency with epistemic tag."""

    value_hz: float | None
    knowledge: Knowledge
    units: str = "Hz"
    reference: str | None = None  # e.g. baseband_dc | lo_programmed | calibrated_rf
    note: str | None = None

    def to_dict(self) -> dict:
        return {
            "value_hz": self.value_hz,
            "knowledge": self.knowledge.value,
            "units": self.units,
            "reference": self.reference,
            "note": self.note,
        }


@dataclass
class Capture:
    capture_id: str
    timestamp_utc: str
    sample_rate_hz: int
    sample_count: int
    # Wire CAP16 payload (bit-exact) — SoT for re-export
    wire_payload: bytes
    # Decoded views (shared; do not copy per UI)
    i: list[int]
    q: list[int]
    z: list[complex]
    center_frequency: FrequencyField
    frequency_units: str = "Hz"
    source: str = "unknown"  # iqcap | serial_cap16 | iqtx
    source_device: str | None = None
    source_firmware: str | None = None
    wire_format: str = "cap16_i_negq_int8"
    rate_code: int | None = None
    lo_programmed_mhz: int | None = None  # command label only; not abs RF FACT
    payload_sha256: str = ""
    payload_crc32: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)
    valid: bool = True  # framing/CRC ok — exists as capture

    def to_meta_dict(self) -> dict:
        """Serializable metadata without raw samples."""
        return {
            "capture_id": self.capture_id,
            "timestamp_utc": self.timestamp_utc,
            "sample_rate_hz": self.sample_rate_hz,
            "sample_count": self.sample_count,
            "center_frequency": self.center_frequency.to_dict(),
            "frequency_units": self.frequency_units,
            "source": self.source,
            "source_device": self.source_device,
            "source_firmware": self.source_firmware,
            "wire_format": self.wire_format,
            "rate_code": self.rate_code,
            "lo_programmed_mhz": self.lo_programmed_mhz,
            "payload_sha256": self.payload_sha256,
            "payload_crc32": self.payload_crc32,
            "metadata": self.metadata,
            "valid": self.valid,
            "nbytes": len(self.wire_payload),
        }


def new_capture_id() -> str:
    return str(uuid.uuid4())


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def absolute_rf_hz(center: FrequencyField, f_bb_hz: float) -> FrequencyField:
    """f_abs = f_center + f_bb only when center is known; else UNKNOWN."""
    if center.knowledge == Knowledge.KNOWN and center.value_hz is not None:
        return FrequencyField(
            value_hz=center.value_hz + f_bb_hz,
            knowledge=Knowledge.DERIVED,
            reference="lo_plus_bb",
            note="Only valid if center is calibrated/known; programmed LO alone is not abs RF FACT",
        )
    return FrequencyField(
        value_hz=None,
        knowledge=Knowledge.UNKNOWN,
        reference="absolute_rf",
        note="A-2026-127 C-RX-010: absolute RF Hz UNKNOWN without calibrated reference",
    )
