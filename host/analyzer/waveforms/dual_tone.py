"""Dual-tone KnownWaveform."""
from __future__ import annotations

import math

from waveforms.base import (
    DAC_FS_DEFAULT,
    KnownWaveform,
    WaveformType,
    align_n,
    complex_to_iq10,
)


def make_dual_tone(
    *,
    f1_hz: float,
    f2_hz: float,
    a1: float = 0.5,
    a2: float = 0.5,
    n: int = 8192,
    fs: float = DAC_FS_DEFAULT,
    amp_scale: float = 200.0,
) -> KnownWaveform:
    n = align_n(n)
    z: list[complex] = []
    for k in range(n):
        th1 = 2.0 * math.pi * f1_hz * k / fs
        th2 = 2.0 * math.pi * f2_hz * k / fs
        re = a1 * math.cos(th1) + a2 * math.cos(th2)
        im = a1 * math.sin(th1) + a2 * math.sin(th2)
        z.append(complex(re, im))
    # normalize peak to ~1 before amp_scale
    pk = max(abs(c) for c in z) or 1.0
    z = [c / pk for c in z]
    iq10 = complex_to_iq10(z, amp_scale=amp_scale)
    return KnownWaveform(
        id=f"DUAL_{int(f1_hz)}_{int(f2_hz)}_a{a1}_{a2}",
        type=WaveformType.DUAL_TONE.value,
        sample_rate_hz=int(fs),
        duration_s=n / fs,
        amplitude=max(a1, a2),
        iq_format="iq10_packed_le",
        center_frequency_hz="UNKNOWN",
        bb_offset_hz=(f1_hz + f2_hz) / 2,
        expected_spectrum={
            "peaks_bb_hz": [f1_hz, f2_hz],
            "imd_candidates_hz": [
                2 * f1_hz - f2_hz,
                2 * f2_hz - f1_hz,
                3 * f1_hz - 2 * f2_hz,
                3 * f2_hz - 2 * f1_hz,
            ],
            "amplitude_ratio_a1_a2": a1 / a2 if a2 else None,
        },
        expected_symbols=None,
        metadata={
            "f1_hz": f1_hz,
            "f2_hz": f2_hz,
            "a1": a1,
            "a2": a2,
            "amp_scale": amp_scale,
            "generator": "phase17b_dual_tone",
        },
        iq10=iq10,
        complex_samples=z,
    )
