"""UI-independent TriggerEngine + state machine + event assembly."""
from __future__ import annotations

import sys
import time
import uuid
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from capture import Capture  # noqa: E402
from events import Event, EventType  # noqa: E402
from quality import evaluate_quality  # noqa: E402
from trigger.conditions import TriggerCondition, TriggerHit  # noqa: E402


class TriggerState(str, Enum):
    DISARMED = "DISARMED"
    ARMED = "ARMED"
    WAITING = "WAITING"
    TRIGGERED = "TRIGGERED"
    CAPTURING = "CAPTURING"
    POSTTRIGGER = "POSTTRIGGER"
    COMPLETE = "COMPLETE"
    ERROR = "ERROR"
    TIMEOUT = "TIMEOUT"
    ABORTED = "ABORTED"


@dataclass
class PrePostConfig:
    """Fractions of the event window around trigger_sample (configurable)."""

    pre_fraction: float = 0.25
    post_fraction: float = 0.75
    event_window_samples: int | None = None  # default: auto from hold / capture
    # Honest CAP16 limit note
    hardware_pretrigger_ring: str = "NOT_PROVEN"
    strategy: str = "software_mark_within_cap16_window"

    def to_dict(self) -> dict:
        return {
            "pre_fraction": self.pre_fraction,
            "post_fraction": self.post_fraction,
            "event_window_samples": self.event_window_samples,
            "hardware_pretrigger_ring": self.hardware_pretrigger_ring,
            "strategy": self.strategy,
            "limitation": (
                "No continuous 80 MS/s host stream; pre/post are sample indices "
                "inside a CAP16/IQCAP window (A-121/A-127). True on-chip pretrigger "
                "ring to host is UNKNOWN/not proven."
            ),
        }


def build_event_from_hit(
    capture: Capture,
    hit: TriggerHit,
    condition: TriggerCondition,
    prepost: PrePostConfig,
    *,
    event_type: str | None = None,
) -> Event:
    n = capture.sample_count
    win = prepost.event_window_samples or max(256, min(n, hit.metrics.get("i1", n) - hit.metrics.get("i0", 0) or n // 4))
    pre = int(round(win * prepost.pre_fraction))
    post = int(round(win * prepost.post_fraction))
    # Ensure pre+post covers win
    if pre + post < win:
        post = win - pre
    trig = max(0, min(n - 1, hit.trigger_sample))
    start = max(0, trig - pre)
    end = min(n, trig + post)
    # If clipped, shift window to stay within capture when possible
    need = pre + post
    if end - start < need and n >= need:
        if start == 0:
            end = min(n, need)
        elif end == n:
            start = max(0, n - need)

    seg = capture.z[start:end] or [0j]
    import math

    rms = math.sqrt(sum(abs(x) ** 2 for x in seg) / len(seg))
    peak = max(abs(x) for x in seg)
    q = evaluate_quality(capture)
    # Classify event type without protocol guess
    if q.saturation:
        et = EventType.SATURATED.value
    elif event_type:
        et = event_type
    elif rms < 5.0:
        et = EventType.NOISE.value
    else:
        et = EventType.RF_BURST.value

    bb = hit.metrics.get("peak_bb_hz")
    return Event(
        id=str(uuid.uuid4()),
        capture_id=capture.capture_id,
        start_sample=start,
        trigger_sample=trig,
        end_sample=end,
        pretrigger_samples=trig - start,
        posttrigger_samples=end - trig,
        timestamp=capture.timestamp_utc,
        peak=peak,
        rms=rms,
        center_frequency_bb_hz=float(bb) if bb is not None else None,
        bandwidth_hz=None,
        trigger_type=condition.name,
        trigger_parameters={
            **condition.params_dict(),
            "hit": hit.to_dict(),
            "prepost": prepost.to_dict(),
        },
        event_type=et,
        quality=q.to_dict(),
        trust={
            "spectrum_trust": q.spectrum_trust,
            "measurement_trusted": q.measurement_trusted,
            "trust_label": q.trust_label.value,
            "note": "Trigger success ≠ measurement trust",
        },
    )


@dataclass
class TriggerEngine:
    condition: TriggerCondition | None = None
    prepost: PrePostConfig = field(default_factory=PrePostConfig)
    state: TriggerState = TriggerState.DISARMED
    last_error: str | None = None
    events: list[Event] = field(default_factory=list)
    armed_at: float | None = None
    timeout_s: float = 30.0
    timings: dict[str, float] = field(default_factory=dict)

    def configure(self, condition: TriggerCondition, prepost: PrePostConfig | None = None) -> None:
        self.condition = condition
        if prepost is not None:
            self.prepost = prepost

    def disarm(self) -> TriggerState:
        self.state = TriggerState.DISARMED
        self.armed_at = None
        return self.state

    def abort(self) -> TriggerState:
        self.state = TriggerState.ABORTED
        self.armed_at = None
        return self.state

    def arm(self) -> TriggerState:
        if self.condition is None:
            self.state = TriggerState.ERROR
            self.last_error = "no_condition"
            return self.state
        self.state = TriggerState.ARMED
        self.armed_at = time.time()
        self.events = []
        self.last_error = None
        return self.state

    def process_capture(self, capture: Capture, *, clear_events: bool = False) -> list[Event]:
        """Evaluate trigger on one Capture (IQCAP or CAP16). Multiple hits → multiple events."""
        t0 = time.time()
        if self.condition is None:
            self.state = TriggerState.ERROR
            self.last_error = "no_condition"
            return []
        if self.state in (TriggerState.DISARMED, TriggerState.ABORTED):
            # Offline/post-hoc still allowed via force path
            pass
        if self.state == TriggerState.ARMED:
            self.state = TriggerState.WAITING
        if self.armed_at and (time.time() - self.armed_at) > self.timeout_s and self.state == TriggerState.WAITING:
            self.state = TriggerState.TIMEOUT
            return []

        self.state = TriggerState.CAPTURING
        hits = self.condition.evaluate(capture)
        self.state = TriggerState.TRIGGERED if hits else self.state
        if hits:
            self.state = TriggerState.POSTTRIGGER
        new_events = [
            build_event_from_hit(capture, h, self.condition, self.prepost) for h in hits
        ]
        if clear_events:
            self.events = new_events
        else:
            self.events.extend(new_events)
        self.state = TriggerState.COMPLETE if new_events else (
            TriggerState.WAITING if self.state != TriggerState.DISARMED else TriggerState.DISARMED
        )
        self.timings["last_process_s"] = time.time() - t0
        return new_events

    def status(self) -> dict:
        return {
            "state": self.state.value,
            "condition": None if self.condition is None else self.condition.params_dict(),
            "prepost": self.prepost.to_dict(),
            "n_events": len(self.events),
            "last_error": self.last_error,
            "timeout_s": self.timeout_s,
            "timings": dict(self.timings),
        }
