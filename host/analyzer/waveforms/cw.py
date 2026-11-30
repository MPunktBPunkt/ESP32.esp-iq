"""CW KnownWaveform: x[n] = A * exp(j*2π*f*n/Fs) with IQ sign variants."""
from __future__ import annotations

import math

from waveforms.base import (
    DAC_FS_DEFAULT,
    KnownWaveform,
    WaveformType,
    align_n,
    complex_to_iq10,
)


def make_cw(
    *,
    f_bb_hz: float,
    n: int = 8192,
    fs: float = DAC_FS_DEFAULT,
    amp: float = 0.5,
    amp_scale: float = 200.0,
    q_sign: float = 1.0,
    phase_rad: float = 0.0,
) -> KnownWaveform:
    """q_sign=+1 → Q=+sin (standard); q_sign=-1 → Q=-sin (conjugate sense)."""
    n = align_n(n)
    z: list[complex] = []
    for k in range(n):
        th = 2.0 * math.pi * f_bb_hz * k / fs + phase_rad
        z.append(complex(amp * math.cos(th), q_sign * amp * math.sin(th)))
    iq10 = complex_to_iq10(z, amp_scale=amp_scale)
    return KnownWaveform(
        id=f"CW_f{int(f_bb_hz)}_q{int(q_sign)}_n{n}",
        type=WaveformType.CW.value,
        sample_rate_hz=int(fs),
        duration_s=n / fs,
        amplitude=amp,
        iq_format="iq10_packed_le",
        center_frequency_hz="UNKNOWN",
        bb_offset_hz=f_bb_hz * (1.0 if q_sign >= 0 else -1.0),
        expected_spectrum={
            "peaks_bb_hz": [f_bb_hz if q_sign >= 0 else -f_bb_hz],
            "note": "Expected peak at bb_offset; image depends on IQ balance",
        },
        expected_symbols=None,
        metadata={
            "f_bb_hz": f_bb_hz,
            "q_sign": q_sign,
            "amp_scale": amp_scale,
            "phase_rad": phase_rad,
            "generator": "phase17b_cw",
        },
        iq10=iq10,
        complex_samples=z,
    )
