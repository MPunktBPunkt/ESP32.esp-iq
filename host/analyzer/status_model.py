"""Pipeline status architecture — Measurement ≠ PHY ≠ Protocol.

Phase 17A implements presence of these states as an explicit model.
Not all states are advanced automatically yet (PHY/PROTOCOL remain future).
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any


class PipelineState(str, Enum):
    CAPTURED = "CAPTURED"
    SIGNAL_PRESENT = "SIGNAL_PRESENT"
    BURST_CANDIDATE = "BURST_CANDIDATE"
    EVENT_CREATED = "EVENT_CREATED"
    PHY_CANDIDATE = "PHY_CANDIDATE"
    PHY_VALIDATED = "PHY_VALIDATED"
    PROTOCOL_VALIDATED = "PROTOCOL_VALIDATED"


@dataclass
class PipelineStatus:
    """Independent of MeasurementQuality / trust_label."""

    captured: bool = False
    signal_present: bool = False
    signal_presence_status: str = "UNKNOWN"  # VALID | ESTIMATED | UNKNOWN
    burst_candidate: bool = False
    event_created: bool = False
    n_events: int = 0
    phy_candidate: bool | None = None  # None = not evaluated
    phy_validated: bool | None = None
    protocol_validated: bool | None = None
    highest_state: str = PipelineState.CAPTURED.value
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def build_pipeline_status(
    *,
    capture_valid: bool,
    signal_present: bool,
    signal_presence_status: str,
    n_energy_islands: int,
    n_trigger_events: int,
) -> PipelineStatus:
    notes: list[str] = []
    if capture_valid:
        notes.append("Capture available")
    if signal_present:
        notes.append("Signal energy detected (characterization)")
    else:
        notes.append("No significant signal energy vs noise estimate")
    if n_energy_islands > 0:
        notes.append(f"Burst candidates (energy islands): {n_energy_islands}")
    if n_trigger_events > 0:
        notes.append(f"Trigger Events: {n_trigger_events}")
    else:
        notes.append("events=0 means no Event object — not «no signal»")

    highest = PipelineState.CAPTURED
    if signal_present:
        highest = PipelineState.SIGNAL_PRESENT
    if n_energy_islands > 0:
        highest = PipelineState.BURST_CANDIDATE
    if n_trigger_events > 0:
        highest = PipelineState.EVENT_CREATED

    return PipelineStatus(
        captured=capture_valid,
        signal_present=signal_present,
        signal_presence_status=signal_presence_status,
        burst_candidate=n_energy_islands > 0,
        event_created=n_trigger_events > 0,
        n_events=n_trigger_events,
        phy_candidate=None,
        phy_validated=None,
        protocol_validated=None,
        highest_state=highest.value,
        notes=notes,
    )
