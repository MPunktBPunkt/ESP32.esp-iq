"""Blind BLE 1M advertising decode from CAP16 IQ.

Decoder inputs (allowed): BLE 1M PHY rules, ADV AA 0x8E89BED6, sample rate,
IQ format, general packet structure.

Decoder must NOT use: expected payload, expected CRC, known whitening channel,
or known CRCInit as forced ground truth. Whitening channel and CRCInit are
searched over protocol-allowed candidates; uniqueness is classified.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field

import numpy as np

from paths import ensure_paths

ensure_paths()
from ble_packet import ADV_AA, ADV_CRC_INIT, bits_to_bytes, ble_crc24, dewhiten_bytes  # noqa: E402
from gfsk_demod import decide_bits, find_aa, fm_discriminator, soft_symbols  # noqa: E402
from normalizer import cap16_iq_to_complex  # noqa: E402

# Advertising channels only (Core Spec Vol 6 Part B §2.1.2 / whitening §3.2)
ADV_WHITEN_CHANNELS = (37, 38, 39)

# Protocol-allowed CRCInit for LE advertising; plus negative-control values
# so uniqueness can be demonstrated experimentally (not assumed).
CRC_INIT_CANDIDATES = (
    ADV_CRC_INIT,  # 0x555555 — advertising
    0x000000,  # negative
    0xFFFFFF,  # negative
    0xAAAAAA,  # negative
)


@dataclass
class AaCandidate:
    sample_offset: int
    conjugate: bool
    invert_freq: bool
    swap_iq: bool
    cfo_try_hz: float
    cfo_est_hz: float
    aa_offset_bits: int
    n_bits: int
    whitened_hex: str
    confidence: float


@dataclass
class WhitenCrcHit:
    channel_index: int
    whitening_seed: int
    crc_init: int
    pdu_and_crc_hex: str
    header_hex: str
    payload_hex: str
    crc_hex: str
    length: int


@dataclass
class BlindDecode:
    aa_found: bool
    access_address: str | None
    n_aa_candidates: int
    best_aa: AaCandidate | None
    whitened_pdu_hex: str | None
    header_raw_hex: str | None
    length_field: int | None
    whitening_hits: list[WhitenCrcHit] = field(default_factory=list)
    whitening_status: str = "NONE"  # UNIQUE | AMBIGUOUS | NONE
    crcinit_status: str = "NONE"
    crc_ok: bool = False
    payload_hex: str | None = None
    pdu_and_crc_hex: str | None = None
    crc_hex: str | None = None
    channel_index: int | None = None
    crc_init: int | None = None
    note: str = ""
    failure_class: str | None = None

    def to_dict(self) -> dict:
        d = asdict(self)
        if self.best_aa is not None:
            d["best_aa"] = asdict(self.best_aa)
        d["whitening_hits"] = [asdict(h) for h in self.whitening_hits]
        if self.crc_init is not None:
            d["crc_init"] = f"0x{self.crc_init:06X}"
        return d


def estimate_cfo_hz(iq: np.ndarray, sample_rate: float) -> float:
    freq = fm_discriminator(iq)
    mag = np.abs(iq[1:])
    thr = float(np.percentile(mag, 70))
    mask = mag >= thr
    f = freq[mask] if np.any(mask) else freq
    return float(np.mean(f) * sample_rate / (2 * np.pi))


def _iq_variants(iq0: np.ndarray, *, try_conj: bool, try_swap: bool, try_invert: bool):
    """Yield (label_fields, iq) variants. Correct lab path is normal CAP16 (I,-Q).

    Other variants are negative controls for Phase 13D5 (conjugate / swap / invert).
    """
    specs = [dict(conjugate=False, swap_iq=False, invert_freq=False)]
    if try_conj:
        specs.append(dict(conjugate=True, swap_iq=False, invert_freq=False))
    if try_swap:
        specs.append(dict(conjugate=False, swap_iq=True, invert_freq=False))
    if try_invert:
        specs.append(dict(conjugate=False, swap_iq=False, invert_freq=True))
    for v in specs:
        iq = iq0
        if v["swap_iq"]:
            iq = iq.imag + 1j * iq.real
        if v["conjugate"]:
            iq = np.conj(iq)
        if v["invert_freq"]:
            # Invert FM polarity: conjugate (I, Q) → (I, -Q)
            iq = iq.real - 1j * iq.imag
        yield v, np.asarray(iq, dtype=np.complex64)


def _whitened_after_aa(bits: list[int], aa_off: int, max_bytes: int = 42) -> bytes:
    rest = bits[aa_off + 32 : aa_off + 32 + max_bytes * 8]
    return bits_to_bytes(rest)


def search_whiten_crc(
    whitened: bytes,
    *,
    channels: tuple[int, ...] = ADV_WHITEN_CHANNELS,
    crc_inits: tuple[int, ...] = CRC_INIT_CANDIDATES,
) -> list[WhitenCrcHit]:
    """Independent whitening + CRCInit search. No payload knowledge used."""
    hits: list[WhitenCrcHit] = []
    if len(whitened) < 5:
        return hits
    for ch in channels:
        plain = dewhiten_bytes(whitened, ch)
        length = plain[1] & 0x3F
        need = 2 + length + 3
        if length > 37 or len(plain) < need:
            continue
        pdu_crc = plain[:need]
        pdu, crc = pdu_crc[:-3], pdu_crc[-3:]
        for init in crc_inits:
            if ble_crc24(pdu, init) == crc:
                hits.append(
                    WhitenCrcHit(
                        channel_index=ch,
                        whitening_seed=ch | 0x40,
                        crc_init=init,
                        pdu_and_crc_hex=pdu_crc.hex(),
                        header_hex=pdu_crc[:2].hex(),
                        payload_hex=pdu_crc[2 : 2 + length].hex(),
                        crc_hex=crc.hex(),
                        length=length,
                    )
                )
    return hits


def classify_hits(hits: list[WhitenCrcHit]) -> tuple[str, str]:
    if not hits:
        return "NONE", "NONE"
    chans = {h.channel_index for h in hits}
    inits = {h.crc_init for h in hits}
    w = "UNIQUE" if len(chans) == 1 else "AMBIGUOUS"
    c = "UNIQUE" if len(inits) == 1 else "AMBIGUOUS"
    return w, c


def blind_decode_cap16(
    raw: bytes | np.ndarray,
    sample_rate: float,
    *,
    symbol_rate: float = 1e6,
    cfo_search_hz: tuple[float, ...] = (
        0.0,
        2000.0,
        -2000.0,
        5000.0,
        -5000.0,
        10000.0,
        -10000.0,
        20000.0,
        -20000.0,
        50000.0,
        -50000.0,
    ),
    try_conjugate: bool = True,
    try_swap_iq: bool = False,
    try_invert: bool = False,
    whiten_channels: tuple[int, ...] = ADV_WHITEN_CHANNELS,
    crc_inits: tuple[int, ...] = CRC_INIT_CANDIDATES,
    early_exit_on_crc: bool = True,
) -> BlindDecode:
    iq0 = cap16_iq_to_complex(raw).astype(np.complex64)
    iq0 = iq0 - np.mean(iq0)
    sps = int(round(sample_rate / symbol_rate))
    if sps < 2:
        return BlindDecode(
            False, None, 0, None, None, None, None, note=f"sps={sps}", failure_class="timing"
        )

    aa_cands: list[AaCandidate] = []
    crc_hits_all: list[tuple[AaCandidate, list[WhitenCrcHit]]] = []

    for vfields, iq_base in _iq_variants(
        iq0, try_conj=try_conjugate, try_swap=try_swap_iq, try_invert=try_invert
    ):
        for cfo in cfo_search_hz:
            if cfo != 0.0:
                t = np.arange(iq_base.size, dtype=np.float64) / sample_rate
                iq = (iq_base * np.exp(-1j * 2 * np.pi * cfo * t)).astype(np.complex64)
            else:
                iq = iq_base
            freq = fm_discriminator(iq)
            freq = freq - np.median(freq)
            cfo_est = estimate_cfo_hz(iq, sample_rate)
            for off in range(sps):
                soft = soft_symbols(freq[off:], sps)
                bits = decide_bits(soft)
                aa_off = find_aa(bits)
                if aa_off < 0:
                    continue
                # soft confidence: AA bit agreement is exact by construction; use soft magnitude
                conf = float(np.mean(np.abs(soft))) if len(soft) else 0.0
                whitened = _whitened_after_aa(bits, aa_off)
                cand = AaCandidate(
                    sample_offset=off,
                    conjugate=bool(vfields["conjugate"]),
                    invert_freq=bool(vfields["invert_freq"]),
                    swap_iq=bool(vfields["swap_iq"]),
                    cfo_try_hz=float(cfo),
                    cfo_est_hz=float(cfo_est),
                    aa_offset_bits=int(aa_off),
                    n_bits=len(bits),
                    whitened_hex=whitened.hex(),
                    confidence=conf,
                )
                aa_cands.append(cand)
                hits = search_whiten_crc(whitened, channels=whiten_channels, crc_inits=crc_inits)
                if hits:
                    crc_hits_all.append((cand, hits))
                    if early_exit_on_crc:
                        break
            if early_exit_on_crc and crc_hits_all:
                break
        if early_exit_on_crc and crc_hits_all:
            break

    if not aa_cands:
        return BlindDecode(
            False,
            None,
            0,
            None,
            None,
            None,
            None,
            note="AA not found",
            failure_class="aa_miss",
        )

    if crc_hits_all:
        best_aa, hits = crc_hits_all[0]
        # Collect all unique hits across early-exit path (may be multiple ch/init)
        # If early_exit, re-search all ADV channels on this whitened stream fully
        hits = search_whiten_crc(
            bytes.fromhex(best_aa.whitened_hex),
            channels=whiten_channels,
            crc_inits=crc_inits,
        )
        wstat, cstat = classify_hits(hits)
        if not hits:
            # shouldn't happen
            pass
        chosen = hits[0] if len(hits) == 1 else (hits[0] if wstat == "UNIQUE" and cstat == "UNIQUE" else None)
        # Prefer ADV_CRC_INIT + matching channel uniqueness
        if len(hits) > 1:
            uniq_ch = {h.channel_index for h in hits}
            uniq_init = {h.crc_init for h in hits}
            if len(uniq_ch) == 1 and len(uniq_init) == 1:
                chosen = hits[0]
            else:
                chosen = None  # AMBIGUOUS — do not pick
        note = f"crc_ok w={wstat} c={cstat}"
        if chosen is None and hits:
            note = f"AMBIGUOUS w={wstat} c={cstat} n_hits={len(hits)}"
        return BlindDecode(
            aa_found=True,
            access_address=f"0x{ADV_AA:08X}",
            n_aa_candidates=len(aa_cands),
            best_aa=best_aa,
            whitened_pdu_hex=best_aa.whitened_hex,
            header_raw_hex=hits[0].header_hex if hits else None,
            length_field=hits[0].length if hits else None,
            whitening_hits=hits,
            whitening_status=wstat,
            crcinit_status=cstat,
            crc_ok=chosen is not None,
            payload_hex=None if chosen is None else chosen.payload_hex,
            pdu_and_crc_hex=None if chosen is None else chosen.pdu_and_crc_hex,
            crc_hex=None if chosen is None else chosen.crc_hex,
            channel_index=None if chosen is None else chosen.channel_index,
            crc_init=None if chosen is None else chosen.crc_init,
            note=note,
            failure_class=None if chosen is not None else "ambiguous_params",
        )

    # AA only — reconstruct PDU candidate with each channel (no CRC claim)
    best = aa_cands[0]
    whitened = bytes.fromhex(best.whitened_hex)
    header = length = None
    # try channel 37 just for length parse visibility (not a CRC claim)
    for ch in whiten_channels:
        plain = dewhiten_bytes(whitened, ch)
        if len(plain) >= 2:
            length = plain[1] & 0x3F
            header = plain[:2].hex()
            break
    return BlindDecode(
        aa_found=True,
        access_address=f"0x{ADV_AA:08X}",
        n_aa_candidates=len(aa_cands),
        best_aa=best,
        whitened_pdu_hex=best.whitened_hex,
        header_raw_hex=header,
        length_field=length,
        whitening_hits=[],
        whitening_status="NONE",
        crcinit_status="NONE",
        crc_ok=False,
        note="aa_only crc_fail",
        failure_class="aa_hit_crc_fail",
    )


def peak_rms(raw: bytes) -> dict:
    iq = cap16_iq_to_complex(raw).astype(np.complex64)
    iq = iq - np.mean(iq)
    mag = np.abs(iq)
    return {
        "complex_rms": float(np.sqrt(np.mean(mag**2))),
        "peak": float(np.max(mag)) if mag.size else 0.0,
        "n_samples": int(iq.size),
    }
