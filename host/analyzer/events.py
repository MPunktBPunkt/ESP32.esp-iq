"""Neutral Burst/Event model — no protocol classification in Phase 15."""
from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any


@dataclass
class Event:
    id: str
    capture_id: str
    start_sample: int
    end_sample: int
    timestamp: str | None = None
    peak: float | None = None
    rms: float | None = None
    center_frequency_bb_hz: float | None = None
    bandwidth_hz: float | None = None
    modulation: str | None = None
    decoder: str | None = None
    decode_status: str | None = None
    protocol_frame: Any | None = None

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class SelectionRange:
    capture_id: str
    start_sample: int
    end_sample: int

    @property
    def i0(self) -> int:
        return self.start_sample

    @property
    def i1(self) -> int:
        return self.end_sample

    def to_dict(self) -> dict:
        return {
            "capture_id": self.capture_id,
            "start_sample": self.start_sample,
            "end_sample": self.end_sample,
            "i0": self.start_sample,
            "i1": self.end_sample,
        }
