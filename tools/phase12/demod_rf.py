"""RF CAP16 → BLE 1M demod wrapper around A-122 Fallback-D core.

Adds deterministic sample-phase / conjugate / CFO-bias search for lab captures.
Does NOT invent a new PHY; reuses gfsk_demod.decode_ble1m.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass

import numpy as np

from paths import ensure_a122_on_path

ensure_a122_on_path()
from gfsk_demod import (  # noqa: E402
    DecodeResult,
    decide_bits,
    find_aa,
    fm_discriminator,
    soft_symbols,
)
from gfsk_demod import decode_ble1m as decode_ble1m_core  # noqa: E402
from ble_packet import (  # noqa: E402
    ADV_AA,
    ADV_CRC_INIT,
    bits_to_bytes,
    dewhiten_bytes,
    verify_crc,
)
from normalizer import cap16_iq_to_complex  # noqa: E402


@dataclass
class RfDecode:
    ok: bool
    access_address: int | None
    pdu_and_crc: bytes | None
    crc_ok: bool
    aa_offset_bits: int | None
    sample_offset: int | None
    conjugate: bool
    cfo_hz_est: float | None
    note: str
    n_bits: int
    payload_hex: str | None = None
    pdu_header_hex: str | None = None
    crc_hex: str | None = None

    def to_dict(self) -> dict:
        d = asdict(self)
        if self.access_address is not None:
            d["access_address"] = f"0x{self.access_address:08X}"
        if self.pdu_and_crc is not None:
            d["pdu_and_crc_hex"] = self.pdu_and_crc.hex()
        d.pop("pdu_and_crc", None)
        return d


def _decode_from_bits(
    bits: list[int], channel_index: int, note_prefix: str = ""
) -> DecodeResult:
    aa_off = find_aa(bits)
    if aa_off < 0:
        return DecodeResult(False, None, None, False, None, len(bits), None, note_prefix + "AA not found")
    rest = bits[aa_off + 32 :]
    max_bits = min(len(rest), 42 * 8)
    rest = rest[:max_bits]
    if len(rest) < 16:
        return DecodeResult(False, ADV_AA, None, False, None, len(bits), aa_off, note_prefix + "truncated")
    whitened = bits_to_bytes(rest)
    plain = dewhiten_bytes(whitened, channel_index)
    if len(plain) < 5:
        return DecodeResult(False, ADV_AA, None, False, None, len(bits), aa_off, note_prefix + "short")
    length = plain[1] & 0x3F
    need = 2 + length + 3
    if len(plain) < need:
        return DecodeResult(
            False, ADV_AA, plain[: len(plain)], False, None, len(bits), aa_off, note_prefix + f"need {need}"
        )
    pdu_crc = plain[:need]
    crc_ok = verify_crc(pdu_crc, ADV_CRC_INIT)
    return DecodeResult(
        ok=crc_ok,
        access_address=ADV_AA,
        pdu_and_crc=pdu_crc,
        crc_ok=crc_ok,
        bit_errors_vs_truth=None,
        n_bits=len(bits),
        aa_offset_bits=aa_off,
        note=("crc_ok" if crc_ok else "crc_fail") if not note_prefix else note_prefix + ("crc_ok" if crc_ok else "crc_fail"),
    )


def estimate_cfo_hz(iq: np.ndarray, sample_rate: float) -> float:
    """Mean instantaneous frequency over high-energy samples (Hz)."""
    freq = fm_discriminator(iq)
    mag = np.abs(iq[1:])
    thr = float(np.percentile(mag, 70))
    mask = mag >= thr
    if not np.any(mask):
        return float(np.mean(freq) * sample_rate / (2 * np.pi))
    return float(np.mean(freq[mask]) * sample_rate / (2 * np.pi))


def decode_cap16_ble1m(
    raw: bytes | np.ndarray,
    sample_rate: float,
    *,
    channel_index: int = 37,
    symbol_rate: float = 1e6,
    try_conjugate: bool = True,
    cfo_search_hz: tuple[float, ...] = (0.0, 2000.0, -2000.0, 5000.0, -5000.0, 10000.0, -10000.0),
) -> RfDecode:
    iq0 = cap16_iq_to_complex(raw).astype(np.complex64)
    # DC removal
    iq0 = iq0 - np.mean(iq0)

    sps = int(round(sample_rate / symbol_rate))
    if sps < 2:
        return RfDecode(False, None, None, False, None, None, False, None, f"sps={sps}", 0)

    candidates: list[tuple[bool, int, float, DecodeResult, float]] = []
    pol_list = [False, True] if try_conjugate else [False]

    for conj in pol_list:
        iq = np.conj(iq0) if conj else iq0
        # apply CFO as phase ramp (negative of estimated bias trials)
        for cfo in cfo_search_hz:
            if cfo != 0.0:
                t = np.arange(iq.size, dtype=np.float64) / sample_rate
                iq_c = (iq * np.exp(-1j * 2 * np.pi * cfo * t)).astype(np.complex64)
            else:
                iq_c = iq
            freq = fm_discriminator(iq_c)
            # also remove residual discriminator DC
            freq = freq - np.median(freq)
            for off in range(sps):
                soft = soft_symbols(freq[off:], sps)
                bits = decide_bits(soft)
                dec = _decode_from_bits(bits, channel_index)
                if dec.access_address is not None:
                    cfo_est = estimate_cfo_hz(iq_c, sample_rate)
                    candidates.append((conj, off, cfo, dec, cfo_est))
                    if dec.crc_ok:
                        payload = None
                        hdr = None
                        crc_h = None
                        if dec.pdu_and_crc is not None and len(dec.pdu_and_crc) >= 5:
                            length = dec.pdu_and_crc[1] & 0x3F
                            hdr = dec.pdu_and_crc[:2].hex()
                            payload = dec.pdu_and_crc[2 : 2 + length].hex()
                            crc_h = dec.pdu_and_crc[-3:].hex()
                        return RfDecode(
                            ok=True,
                            access_address=dec.access_address,
                            pdu_and_crc=dec.pdu_and_crc,
                            crc_ok=True,
                            aa_offset_bits=dec.aa_offset_bits,
                            sample_offset=off,
                            conjugate=conj,
                            cfo_hz_est=cfo_est,
                            note=f"crc_ok conj={conj} off={off} cfo_try={cfo}",
                            n_bits=dec.n_bits,
                            payload_hex=payload,
                            pdu_header_hex=hdr,
                            crc_hex=crc_h,
                        )

    # Prefer any AA hit even if CRC fail
    if candidates:
        # pick longest pdu / any AA
        conj, off, cfo, dec, cfo_est = candidates[0]
        payload = hdr = crc_h = None
        if dec.pdu_and_crc is not None and len(dec.pdu_and_crc) >= 5:
            length = dec.pdu_and_crc[1] & 0x3F
            hdr = dec.pdu_and_crc[:2].hex()
            payload = dec.pdu_and_crc[2 : 2 + length].hex() if len(dec.pdu_and_crc) >= 2 + length else None
            crc_h = dec.pdu_and_crc[-3:].hex() if len(dec.pdu_and_crc) >= 3 else None
        return RfDecode(
            ok=False,
            access_address=dec.access_address,
            pdu_and_crc=dec.pdu_and_crc,
            crc_ok=bool(dec.crc_ok),
            aa_offset_bits=dec.aa_offset_bits,
            sample_offset=off,
            conjugate=conj,
            cfo_hz_est=cfo_est,
            note=f"aa_only conj={conj} off={off} cfo_try={cfo} {dec.note}",
            n_bits=dec.n_bits,
            payload_hex=payload,
            pdu_header_hex=hdr,
            crc_hex=crc_h,
        )

    return RfDecode(False, None, None, False, None, None, False, None, "AA not found", 0)


def gfsk_energy_stats(raw: bytes, sample_rate: float) -> dict:
    """Quick Gate-12B metrics: not CW-like, FM deviation present."""
    iq = cap16_iq_to_complex(raw).astype(np.complex64)
    iq = iq - np.mean(iq)
    rms = float(np.sqrt(np.mean(np.abs(iq) ** 2)))
    freq = fm_discriminator(iq)
    mag = np.abs(iq[1:])
    thr = float(np.percentile(mag, 75))
    mask = mag >= thr
    f_active = freq[mask] if np.any(mask) else freq
    # convert rad/sample → Hz
    f_hz = f_active * sample_rate / (2 * np.pi)
    return {
        "complex_rms": rms,
        "n_samples": int(iq.size),
        "active_frac": float(np.mean(mask)) if mask.size else 0.0,
        "freq_hz_std": float(np.std(f_hz)),
        "freq_hz_p10": float(np.percentile(f_hz, 10)),
        "freq_hz_p90": float(np.percentile(f_hz, 90)),
        "freq_hz_mean": float(np.mean(f_hz)),
        "looks_gfsk_like": bool(np.std(f_hz) > 50e3 and rms > 0.02),
        "looks_cw_like": bool(np.std(f_hz) < 15e3 and rms > 0.05),
    }
