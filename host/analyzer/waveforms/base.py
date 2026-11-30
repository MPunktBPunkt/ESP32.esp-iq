"""KnownWaveform abstraction — metadata + IQ10 bytes for NCO TX."""
from __future__ import annotations

import hashlib
import struct
from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class WaveformType(str, Enum):
    CW = "CW"
    DUAL_TONE = "DUAL_TONE"
    QAM16 = "QAM16"


DAC_FS_DEFAULT = 40_000_000
TX_N_ALIGN = 256
TX_N_MAX = 16128
TX_N_MIN = 256


def pack_iq10(i: int, q: int) -> int:
    return (i & 1023) | ((q & 1023) << 10)


def align_n(n: int) -> int:
    n = max(TX_N_MIN, min(TX_N_MAX, n))
    return (n // TX_N_ALIGN) * TX_N_ALIGN


def complex_to_iq10(z: list[complex], amp_scale: float = 400.0) -> bytes:
    """Map complex samples in ~[-1,1] to IQ10 words (amp_scale ≈ peak int)."""
    out = bytearray()
    for c in z:
        si = max(-511, min(511, int(round(c.real * amp_scale))))
        sq = max(-511, min(511, int(round(c.imag * amp_scale))))
        out += struct.pack("<I", pack_iq10(si, sq))
    return bytes(out)


@dataclass
class KnownWaveform:
    id: str
    type: str
    sample_rate_hz: int
    duration_s: float
    amplitude: float
    iq_format: str
    center_frequency_hz: Any  # "UNKNOWN" or label Hz
    bb_offset_hz: float | None
    expected_spectrum: dict[str, Any]
    expected_symbols: list | None
    metadata: dict[str, Any] = field(default_factory=dict)
    iq10: bytes = b""
    complex_samples: list[complex] = field(default_factory=list)

    def iq10_sha256(self) -> str:
        return hashlib.sha256(self.iq10).hexdigest()

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "type": self.type,
            "sample_rate_hz": self.sample_rate_hz,
            "duration_s": self.duration_s,
            "amplitude": self.amplitude,
            "iq_format": self.iq_format,
            "center_frequency_hz": self.center_frequency_hz,
            "bb_offset_hz": self.bb_offset_hz,
            "expected_spectrum": self.expected_spectrum,
            "expected_symbols": self.expected_symbols,
            "metadata": self.metadata,
            "n_samples": len(self.iq10) // 4,
            "iq10_sha256": self.iq10_sha256(),
        }
