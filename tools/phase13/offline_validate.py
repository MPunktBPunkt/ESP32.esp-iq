#!/usr/bin/env python3
"""Offline Phase 13 checks on frozen Phase-12 captures + synthetic robustness (D4/D5)."""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from paths import EVIDENCE, PHASE12_PRIMARY, ensure_paths

ensure_paths()
from blind_decode import (  # noqa: E402
    ADV_WHITEN_CHANNELS,
    CRC_INIT_CANDIDATES,
    blind_decode_cap16,
    search_whiten_crc,
)
from gfsk_mod import add_awgn, modulate_gfsk  # noqa: E402
from ble_packet import build_adv_ind  # noqa: E402
from normalizer import complex_to_cap16_iq, cap16_iq_to_complex  # noqa: E402
from gfsk_mod import resample_linear  # noqa: E402

CAP_HZ = 16_000_000


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def blind_on_phase12() -> dict:
    """Prove whitening/CRCInit can be recovered from CAP16 without payload GT."""
    src = PHASE12_PRIMARY / "captures"
    # Use CRC-valid Phase-12 captures only as IQ input; do not feed payload into decoder
    cases = [
        "B1_P0_amp400_cfo0_conj0",
        "C_d80_P0_amp400_cfo0_conj0",
        "C_d200_P0_amp400_cfo0_conj0",
        "G4_P0_amp500_cfo0_conj0",
        "G5_P0_amp400_cfo5000_conj0",
        "G9_P2_amp400_cfo0_conj0",
    ]
    rows = []
    for name in cases:
        raw = (src / f"{name}.cap16").read_bytes()
        meta = json.loads((src / f"{name}.json").read_text())
        dec = blind_decode_cap16(raw, CAP_HZ)
        gt_payload = meta.get("tx_payload_hex")
        rows.append(
            {
                "capture": name,
                "sha256": hashlib.sha256(raw).hexdigest(),
                "aa_found": dec.aa_found,
                "whitening_status": dec.whitening_status,
                "crcinit_status": dec.crcinit_status,
                "crc_ok": dec.crc_ok,
                "channel_index": dec.channel_index,
                "crc_init": None if dec.crc_init is None else f"0x{dec.crc_init:06X}",
                "payload_hex": dec.payload_hex,
                "payload_match_posthoc": (
                    None if not dec.crc_ok else dec.payload_hex == gt_payload
                ),
                "n_hits": len(dec.whitening_hits),
                "note": dec.note,
            }
        )
    n_unique = sum(
        1
        for r in rows
        if r["crc_ok"] and r["whitening_status"] == "UNIQUE" and r["crcinit_status"] == "UNIQUE"
    )
    return {
        "n": len(rows),
        "n_unique_crc": n_unique,
        "rows": rows,
        "pass": n_unique >= 3,
    }


def synthetic_noise_iq_matrix() -> dict:
    """D4 offline AWGN + D5 I/Q polarity on synthetic CAP16-like samples."""
    vec = build_adv_ind(bytes.fromhex("ffeeddccbbaa"), bytes.fromhex("020106"), 37)
    iq40 = modulate_gfsk(vec.air_bits, sample_rate=40e6, symbol_rate=1e6, bt=0.5, freq_dev_hz=250e3)
    # pad and resample to 16e6 CAP16-like
    pad = np.zeros(2000, dtype=np.complex64)
    iq40p = np.concatenate([pad, iq40, pad])
    iq16 = resample_linear(iq40p, 40e6, 16e6).astype(np.complex64)
    # trim/pad to 16380
    if iq16.size < 16380:
        iq16 = np.concatenate([iq16, np.zeros(16380 - iq16.size, dtype=np.complex64)])
    else:
        iq16 = iq16[:16380]

    rows = []
    for snr in (None, 20, 12, 6, 0):
        iq = iq16.copy()
        if snr is not None:
            iq = add_awgn(iq, snr_db=float(snr), seed=13)
        raw = complex_to_cap16_iq(iq)
        dec = blind_decode_cap16(raw, CAP_HZ)
        rows.append(
            {
                "condition": "ideal" if snr is None else f"awgn_snr{snr}",
                "aa": dec.aa_found,
                "crc_ok": dec.crc_ok,
                "w": dec.whitening_status,
                "c": dec.crcinit_status,
                "payload_match": dec.payload_hex == vec.payload.hex() if dec.crc_ok else False,
            }
        )

    # D5 variants: apply after normalizer path by mutating complex then re-pack
    iq_n = cap16_iq_to_complex(complex_to_cap16_iq(iq16))
    variants = {
        "normal": iq_n,
        "conjugated": np.conj(iq_n),
        "swapped": iq_n.imag + 1j * iq_n.real,
        "inverted": iq_n.real - 1j * iq_n.imag,
    }
    d5 = []
    for name, iq in variants.items():
        raw = complex_to_cap16_iq(iq.astype(np.complex64))
        # For negative controls, allow trying wrong variants in decoder search
        dec = blind_decode_cap16(
            raw,
            CAP_HZ,
            try_conjugate=(name == "conjugated"),
            try_swap_iq=(name == "swapped"),
            try_invert=(name == "inverted"),
            early_exit_on_crc=True,
        )
        # Also try with ONLY normal search (no variant helpers) to show wrong IQ fails
        dec_normal_only = blind_decode_cap16(
            raw, CAP_HZ, try_conjugate=False, try_swap_iq=False, try_invert=False
        )
        d5.append(
            {
                "variant": name,
                "crc_with_matching_search": dec.crc_ok,
                "crc_normal_search_only": dec_normal_only.crc_ok,
                "aa_normal_search_only": dec_normal_only.aa_found,
            }
        )

    return {"noise": rows, "iq_variants": d5}


def unique_param_demo() -> dict:
    """On a known whitened PDU, show only one (ch, CRCInit) pair validates among candidates."""
    vec = build_adv_ind(bytes.fromhex("ffeeddccbbaa"), bytes.fromhex("020106"), 37)
    hits = search_whiten_crc(
        vec.whitened_pdu_and_crc,
        channels=ADV_WHITEN_CHANNELS,
        crc_inits=CRC_INIT_CANDIDATES,
    )
    # Also search all ADV channels + wrong inits already in CRC_INIT_CANDIDATES
    return {
        "n_hits": len(hits),
        "hits": [
            {
                "ch": h.channel_index,
                "seed": h.whitening_seed,
                "crc_init": f"0x{h.crc_init:06X}",
                "payload": h.payload_hex,
            }
            for h in hits
        ],
        "unique": len(hits) == 1 and hits[0].channel_index == 37 and hits[0].crc_init == 0x555555,
    }


def main() -> int:
    out = EVIDENCE / "offline"
    out.mkdir(parents=True, exist_ok=True)
    report = {
        "phase": "13_offline",
        "started": utc_now(),
        "blind_on_phase12_captures": blind_on_phase12(),
        "unique_param_demo": unique_param_demo(),
        "synthetic_d4_d5": synthetic_noise_iq_matrix(),
    }
    # Gate: blind unique CRC on ≥3 Phase-12 captures + unique param demo
    report["gate_offline_blind"] = {
        "pass": report["blind_on_phase12_captures"]["pass"] and report["unique_param_demo"]["unique"]
    }
    (out / "OFFLINE.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report["gate_offline_blind"], indent=2))
    print("blind unique", report["blind_on_phase12_captures"]["n_unique_crc"])
    print("param unique", report["unique_param_demo"]["unique"])
    return 0 if report["gate_offline_blind"]["pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
