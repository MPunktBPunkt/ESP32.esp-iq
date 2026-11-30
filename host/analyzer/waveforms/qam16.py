"""Known 16-QAM frame with Root-Raised-Cosine pulse shaping."""
from __future__ import annotations

import math

from waveforms.base import (
    DAC_FS_DEFAULT,
    KnownWaveform,
    WaveformType,
    align_n,
    complex_to_iq10,
)

# I,Q ∈ {-3,-1,+1,+3} — all 16 symbols in row-major order
SYMBOLS_16QAM = [
    complex(i, q)
    for i in (-3, -1, 1, 3)
    for q in (-3, -1, 1, 3)
]


def rrc_taps(sps: int, beta: float, span_symbols: int = 6) -> list[float]:
    """Root-raised-cosine FIR taps (normalized energy)."""
    n_taps = span_symbols * sps
    if n_taps % 2 == 0:
        n_taps += 1
    mid = n_taps // 2
    h: list[float] = []
    for i in range(n_taps):
        t = (i - mid) / sps
        if abs(t) < 1e-12:
            val = (1.0 + beta * (4.0 / math.pi - 1.0))
        elif beta > 0 and abs(abs(t) - 1.0 / (4.0 * beta)) < 1e-12:
            val = (beta / math.sqrt(2.0)) * (
                (1 + 2 / math.pi) * math.sin(math.pi / (4 * beta))
                + (1 - 2 / math.pi) * math.cos(math.pi / (4 * beta))
            )
        else:
            num = math.sin(math.pi * t * (1 - beta)) + 4 * beta * t * math.cos(
                math.pi * t * (1 + beta)
            )
            den = math.pi * t * (1 - (4 * beta * t) ** 2)
            val = num / den if abs(den) > 1e-12 else 0.0
        h.append(val)
    e = math.sqrt(sum(x * x for x in h)) or 1.0
    return [x / e for x in h]


def _convolve(x: list[complex], h: list[float]) -> list[complex]:
    n = len(x) + len(h) - 1
    y = [0j] * n
    for i, xv in enumerate(x):
        for j, hv in enumerate(h):
            y[i + j] += xv * hv
    return y


def make_qam16_rrc(
    *,
    n_symbol_reps: int = 4,
    sps: int = 8,
    beta: float = 0.25,
    guard_symbols: int = 8,
    fs: float = DAC_FS_DEFAULT,
    amp_scale: float = 180.0,
    n_pad_to: int | None = 8192,
) -> KnownWaveform:
    """Deterministic 16-QAM: all constellation points repeated, RRC shaped."""
    # normalize symbols by sqrt(10)
    scale = 1.0 / math.sqrt(10.0)
    syms = [s * scale for s in SYMBOLS_16QAM] * n_symbol_reps
    # preamble: alternating BPSK-like for sync hint
    preamble = [complex(1.0, 0.0), complex(-1.0, 0.0)] * 16
    training = [complex(1.0 / math.sqrt(2), 1.0 / math.sqrt(2))] * 16
    guard = [0j] * guard_symbols
    seq = guard + preamble + training + syms + guard

    # upsample
    up: list[complex] = []
    for s in seq:
        up.append(s)
        up.extend([0j] * (sps - 1))
    h = rrc_taps(sps, beta)
    shaped = _convolve(up, h)
    # trim / pad to TX length
    n_target = align_n(n_pad_to or len(shaped))
    if len(shaped) >= n_target:
        shaped = shaped[:n_target]
    else:
        shaped = shaped + [0j] * (n_target - len(shaped))
    # peak normalize
    pk = max(abs(c) for c in shaped) or 1.0
    shaped = [c / pk for c in shaped]
    iq10 = complex_to_iq10(shaped, amp_scale=amp_scale)

    return KnownWaveform(
        id=f"QAM16_sps{sps}_beta{beta}_rep{n_symbol_reps}",
        type=WaveformType.QAM16.value,
        sample_rate_hz=int(fs),
        duration_s=len(shaped) / fs,
        amplitude=1.0,
        iq_format="iq10_packed_le",
        center_frequency_hz="UNKNOWN",
        bb_offset_hz=0.0,
        expected_spectrum={
            "note": "Pulse-shaped 16-QAM — broadband vs CW; not OFDM",
            "approx_null_to_null_hz": (1 + beta) / (sps / fs) if sps else None,
        },
        expected_symbols=[
            {"re": s.real, "im": s.imag} for s in (SYMBOLS_16QAM * n_symbol_reps)
        ],
        metadata={
            "sps": sps,
            "beta": beta,
            "pulse": "root_raised_cosine",
            "symbol_alphabet": "16QAM_IQpm1_pm3_norm_sqrt10",
            "n_symbol_reps": n_symbol_reps,
            "guard_symbols": guard_symbols,
            "preamble_len": len(preamble),
            "training_len": len(training),
            "amp_scale": amp_scale,
            "generator": "phase17b_qam16_rrc",
            "rrc_span_symbols": 6,
        },
        iq10=iq10,
        complex_samples=shaped,
    )
