"""Burst/Event model — Phase 15 base + Phase 16 trigger/forensics fields."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any


class EventType(str, Enum):
    RF_BURST = "RF_BURST"
    NOISE = "NOISE"
    SATURATED = "SATURATED"
    UNKNOWN = "UNKNOWN"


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


@dataclass
class Event:
    id: str
    capture_id: str
    start_sample: int
    end_sample: int
    trigger_sample: int | None = None
    pretrigger_samples: int | None = None
    posttrigger_samples: int | None = None
    timestamp: str | None = None
    peak: float | None = None
    rms: float | None = None
    center_frequency_bb_hz: float | None = None
    bandwidth_hz: float | None = None
    trigger_type: str | None = None
    trigger_parameters: dict[str, Any] = field(default_factory=dict)
    event_type: str = EventType.RF_BURST.value
    modulation: str | None = None
    decoder: str | None = None
    decode_status: str | None = None
    protocol_frame: Any | None = None
    quality: dict[str, Any] | None = None
    trust: dict[str, Any] | None = None
    # Phase-15 compatibility aliases used by older UI bits
    # (start/end already present)

    def to_dict(self) -> dict:
        d = asdict(self)
        d["selection"] = SelectionRange(
            self.capture_id, self.start_sample, self.end_sample
        ).to_dict()
        return d
