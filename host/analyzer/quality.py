"""Measurement quality / trust gate (A-2026-127)."""
from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from enum import Enum

from a127_sot import SOT
from capture import Capture


class TrustLabel(str, Enum):
    TRUSTED = "TRUSTED"
    VISIBLE_NOT_TRUSTED = "VISIBLE_NOT_TRUSTED"
    INVALID_SATURATED = "INVALID_SATURATED"
    UNKNOWN = "UNKNOWN"


@dataclass
class TrustRegion:
    lower_bb_hz: float
    upper_bb_hz: float
    reason: str
    citation: str

    def to_dict(self) -> dict:
        return asdict(self)

    def contains(self, f_bb_hz: float) -> bool:
        return self.lower_bb_hz <= f_bb_hz <= self.upper_bb_hz


@dataclass
class MeasurementQuality:
    rms: float
    peak: float
    saturation: bool
    clipped: bool
    dc_contaminated: bool
    spectrum_trust: bool
    frequency_trust: bool
    capture_exists: bool
    capture_analyzable: bool
    measurement_trusted: bool
    trust_label: TrustLabel
    reasons: list[str]
    trust_region: TrustRegion

    def to_dict(self) -> dict:
        d = asdict(self)
        d["trust_label"] = self.trust_label.value
        d["trust_region"] = self.trust_region.to_dict()
        return d


def default_trust_region() -> TrustRegion:
    t = SOT.trusted_bb_hz
    return TrustRegion(
        lower_bb_hz=-t,
        upper_bb_hz=+t,
        reason="A-127 trusted analysis span (relative BB, clean frames)",
        citation=SOT.citations["trusted_span"],
    )


def evaluate_quality(
    capture: Capture,
    *,
    peak_bb_hz: float | None = None,
    fft_bin_hz: float | None = None,
) -> MeasurementQuality:
    """
    Distinguishes:
      capture exists / analyzable / measurement trusted
    Saturation (RMS>=170): capture still valid+analyzable for display;
    spectrum_trust=false (C-RX-007).
    """
    reasons: list[str] = []
    region = default_trust_region()

    mag = [abs(z) for z in capture.z] or [0.0]
    rms = math.sqrt(sum(m * m for m in mag) / len(mag))
    peak = max(mag)
    sat = rms >= SOT.saturation_rms
    if sat:
        reasons.append(
            f"RMS={rms:.1f} >= {SOT.saturation_rms} → spectrum_trust=false ({SOT.citations['saturation']})"
        )

    # Near-DC: only flag when peak is at/near DC bin — no invented exclusion width
    # beyond "0 Hz offset contaminated" (C-RX-006). Use one FFT bin if known.
    dc_contaminated = False
    if peak_bb_hz is not None:
        bin_w = fft_bin_hz if fft_bin_hz and fft_bin_hz > 0 else (capture.sample_rate_hz / max(len(capture.z), 1))
        if abs(peak_bb_hz) <= bin_w:
            dc_contaminated = True
            reasons.append(
                f"|peak_bb|={peak_bb_hz:.1f} Hz ≤ bin≈{bin_w:.1f} → near-DC mapping not trusted "
                f"({SOT.citations['near_dc']})"
            )

    spectrum_trust = capture.valid and not sat
    frequency_trust = spectrum_trust and not dc_contaminated
    if peak_bb_hz is not None and spectrum_trust and not region.contains(peak_bb_hz):
        frequency_trust = False
        reasons.append(
            f"peak_bb={peak_bb_hz:.1f} Hz outside trusted ±{SOT.trusted_bb_hz/1e6:.0f} MHz "
            f"→ visible/not trusted ({SOT.citations['trusted_span']})"
        )

    if spectrum_trust and frequency_trust and peak_bb_hz is not None and region.contains(peak_bb_hz):
        label = TrustLabel.TRUSTED
        measurement_trusted = True
    elif sat:
        label = TrustLabel.INVALID_SATURATED
        measurement_trusted = False
    elif peak_bb_hz is not None:
        label = TrustLabel.VISIBLE_NOT_TRUSTED
        measurement_trusted = False
    else:
        label = TrustLabel.UNKNOWN if not capture.valid else (
            TrustLabel.TRUSTED if spectrum_trust else TrustLabel.VISIBLE_NOT_TRUSTED
        )
        measurement_trusted = bool(spectrum_trust and not dc_contaminated)

    if not reasons and spectrum_trust:
        reasons.append("clean frame within A-127 gates")

    return MeasurementQuality(
        rms=rms,
        peak=peak,
        saturation=sat,
        clipped=sat,  # operational alias for AGC latch/clip class
        dc_contaminated=dc_contaminated,
        spectrum_trust=spectrum_trust,
        frequency_trust=frequency_trust,
        capture_exists=True,
        capture_analyzable=capture.valid and len(capture.z) > 0,
        measurement_trusted=measurement_trusted,
        trust_label=label,
        reasons=reasons,
        trust_region=region,
    )


def classify_frequency_bb(f_bb_hz: float, quality: MeasurementQuality) -> dict:
    """Per-peak epistemic badge for UI."""
    inside = quality.trust_region.contains(f_bb_hz)
    if quality.saturation:
        return {
            "f_bb_hz": f_bb_hz,
            "label": TrustLabel.INVALID_SATURATED.value,
            "frequency_trusted": False,
            "reason": "saturated_frame",
        }
    if quality.dc_contaminated and abs(f_bb_hz) <= abs(quality.trust_region.upper_bb_hz):
        # Caller sets dc_contaminated when peak is within one FFT bin of DC (C-RX-006).
        if abs(f_bb_hz) < 1e6:  # only apply when this peak is the near-DC one under test
            pass
    if inside and quality.spectrum_trust and not quality.dc_contaminated:
        return {
            "f_bb_hz": f_bb_hz,
            "label": TrustLabel.TRUSTED.value,
            "frequency_trusted": True,
            "reason": "inside_trusted_span_clean",
        }
    if not inside:
        return {
            "f_bb_hz": f_bb_hz,
            "label": TrustLabel.VISIBLE_NOT_TRUSTED.value,
            "frequency_trusted": False,
            "reason": "outside_trusted_span",
        }
    if quality.dc_contaminated:
        return {
            "f_bb_hz": f_bb_hz,
            "label": TrustLabel.VISIBLE_NOT_TRUSTED.value,
            "frequency_trusted": False,
            "reason": "near_dc_mapping_contaminated",
        }
    return {
        "f_bb_hz": f_bb_hz,
        "label": TrustLabel.VISIBLE_NOT_TRUSTED.value,
        "frequency_trusted": False,
        "reason": "spectrum_not_trusted",
    }
