"""Central Off-DC / artifact band definitions for CAP16 spectral analysis.

Excludes DC, the known −540 kHz artifact, and its +540 kHz mirror lobe.
"""
from __future__ import annotations

# Known floor artifact (Phase 2i/2G)
ARTIFACT_CENTER_HZ = -540_000.0
ARTIFACT_HALFWIDTH_HZ = 250_000.0

# Positive-side mirror of the same artifact (observed ≈ +527…+539 kHz in Phase 2G)
MIRROR_LO_HZ = 450_000.0
MIRROR_HI_HZ = 650_000.0

# Off-DC: Zigbee-class sidebands away from DC and both artifact lobes.
# Positive lower edge starts at +0.7 MHz (above mirror window).
# Negative upper edge stops at −0.9 MHz (below artifact−250 kHz = −790 kHz).
OFFDC_BANDS_HZ: list[tuple[float, float]] = [
    (0.7e6, 3.0e6),
    (-3.0e6, -0.9e6),
]

ARTIFACT_BAND_HZ: tuple[float, float] = (
    ARTIFACT_CENTER_HZ - ARTIFACT_HALFWIDTH_HZ,
    ARTIFACT_CENTER_HZ + ARTIFACT_HALFWIDTH_HZ,
)

MIRROR_BAND_HZ: tuple[float, float] = (MIRROR_LO_HZ, MIRROR_HI_HZ)


def in_any_band(f_hz: float, bands: list[tuple[float, float]]) -> bool:
    return any(lo <= f_hz <= hi for lo, hi in bands)


def offdc_bands() -> list[tuple[float, float]]:
    return list(OFFDC_BANDS_HZ)
