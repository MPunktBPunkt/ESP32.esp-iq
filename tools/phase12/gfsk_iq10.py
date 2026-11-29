"""BLE 1M GFSK → complex IQ → IQ10 packing for research/iq-tx PLAY path.

NCO is NOT used for modulation — FM is already in the IQ samples.
Packing FACT (iq_tx.h / Phase 9–11): word = I10[9:0] | Q10[19:10]<<10; upper12=0.
DAC Fs = 40e6 (RATE 40 on nco_iq_tx).
"""
from __future__ import annotations

import hashlib
import math
import struct
import zlib
from dataclasses import dataclass

import numpy as np

from paths import ensure_a122_on_path

ensure_a122_on_path()
from ble_packet import build_adv_ind  # noqa: E402
from gfsk_mod import modulate_gfsk  # noqa: E402

DAC_FS = 40_000_000.0
SYMBOL_RATE = 1_000_000.0
BT = 0.5
FREQ_DEV = 250_000.0


def pack_iq10(i: int, q: int) -> int:
    return (i & 1023) | ((q & 1023) << 10)


def complex_to_iq10(iq: np.ndarray, amp: int = 400) -> bytes:
    """Map complex float → packed IQ10 LE uint32 words; peak-normalized to amp."""
    iq = np.asarray(iq, dtype=np.complex64)
    peak = float(np.max(np.abs(iq))) or 1.0
    scale = float(amp) / peak
    out = bytearray()
    for z in iq:
        si = int(round(z.real * scale))
        sq = int(round(z.imag * scale))
        si = max(-512, min(511, si))
        sq = max(-512, min(511, sq))
        out += struct.pack("<I", pack_iq10(si, sq))
    return bytes(out)


def align256(n: int) -> int:
    return ((n + 255) // 256) * 256


@dataclass
class BleGfskTxVector:
    vector_id: str
    adv_a_hex: str
    adv_data_hex: str
    channel_index: int
    access_address: str
    crc_hex: str
    pdu_and_crc_hex: str
    payload_hex: str
    n_air_bits: int
    packet_duration_us: float
    dac_fs_hz: float
    cfo_hz: float
    amp_iq10: int
    n_tx_samples: int
    pad_pre_samples: int
    pad_post_samples: int
    iq10_sha256: str
    iq10_crc32: str
    air_bits: list[int]
    iq10: bytes
    complex_iq: np.ndarray


def build_tx_vector(
    *,
    vector_id: str,
    adv_a: bytes,
    adv_data: bytes,
    channel_index: int = 37,
    amp: int = 400,
    cfo_hz: float = 0.0,
    pad_pre_us: float = 40.0,
    pad_post_us: float = 40.0,
    n_tx: int | None = None,
    conjugate: bool = False,
) -> BleGfskTxVector:
    vec = build_adv_ind(adv_a, adv_data, channel_index=channel_index)
    fs = DAC_FS
    iq = modulate_gfsk(
        vec.air_bits,
        sample_rate=fs,
        symbol_rate=SYMBOL_RATE,
        bt=BT,
        freq_dev_hz=FREQ_DEV,
        amplitude=0.8,
        phase0=0.0,
        cfo_hz=cfo_hz,
    )
    if conjugate:
        iq = np.conj(iq)

    pre = int(round(pad_pre_us * 1e-6 * fs))
    post = int(round(pad_post_us * 1e-6 * fs))
    packet_n = int(iq.size)
    total_min = pre + packet_n + post
    if n_tx is None:
        n_tx = align256(max(total_min, 8192))
    else:
        n_tx = align256(n_tx)
        if n_tx < total_min:
            raise ValueError(f"n_tx={n_tx} < needed {total_min}")

    buf = np.zeros(n_tx, dtype=np.complex64)
    # center-ish packet with requested pre-pad
    start = pre
    if start + packet_n > n_tx:
        start = max(0, n_tx - packet_n - post)
    buf[start : start + packet_n] = iq
    raw = complex_to_iq10(buf, amp=amp)

    return BleGfskTxVector(
        vector_id=vector_id,
        adv_a_hex=adv_a.hex(),
        adv_data_hex=adv_data.hex(),
        channel_index=channel_index,
        access_address=f"0x{vec.access_address:08X}",
        crc_hex=vec.crc.hex(),
        pdu_and_crc_hex=vec.pdu_and_crc.hex(),
        payload_hex=vec.payload.hex(),
        n_air_bits=len(vec.air_bits),
        packet_duration_us=len(vec.air_bits) / SYMBOL_RATE * 1e6,
        dac_fs_hz=fs,
        cfo_hz=cfo_hz,
        amp_iq10=amp,
        n_tx_samples=n_tx,
        pad_pre_samples=start,
        pad_post_samples=n_tx - (start + packet_n),
        iq10_sha256=hashlib.sha256(raw).hexdigest(),
        iq10_crc32=f"{zlib.crc32(raw) & 0xFFFFFFFF:08x}",
        air_bits=list(vec.air_bits),
        iq10=raw,
        complex_iq=buf,
    )


def vector_meta(v: BleGfskTxVector) -> dict:
    return {
        "vector_id": v.vector_id,
        "adv_a_hex": v.adv_a_hex,
        "adv_data_hex": v.adv_data_hex,
        "channel_index": v.channel_index,
        "access_address": v.access_address,
        "crc_hex": v.crc_hex,
        "pdu_and_crc_hex": v.pdu_and_crc_hex,
        "payload_hex": v.payload_hex,
        "n_air_bits": v.n_air_bits,
        "packet_duration_us": v.packet_duration_us,
        "dac_fs_hz": v.dac_fs_hz,
        "cfo_hz": v.cfo_hz,
        "amp_iq10": v.amp_iq10,
        "n_tx_samples": v.n_tx_samples,
        "pad_pre_samples": v.pad_pre_samples,
        "pad_post_samples": v.pad_post_samples,
        "iq10_sha256": v.iq10_sha256,
        "iq10_crc32": v.iq10_crc32,
        "modulation": "BLE_1M_GFSK",
        "bt": BT,
        "freq_dev_hz": FREQ_DEV,
        "nco_role": "clear_only_not_modulation",
        "packing": "IQ10 I[9:0]|Q[19:10]<<10 LE uint32",
    }
