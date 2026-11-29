#!/usr/bin/env python3
"""Phase 12A — Offline BLE 1M reference vector + GFSK↔demod roundtrip (Gate 12A).

Reuses A-2026-122 tools (ble_packet / gfsk_mod / gfsk_demod / normalizer).
Also validates IQ10 packing roundtrip at DAC 40 Msps.
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parent))

from paths import A122_PARAMS, EVIDENCE, ensure_a122_on_path  # noqa: E402
from gfsk_iq10 import DAC_FS, build_tx_vector, complex_to_iq10, vector_meta  # noqa: E402
from demod_rf import decode_cap16_ble1m  # noqa: E402

ensure_a122_on_path()
from ble_packet import build_adv_ind, verify_crc  # noqa: E402
from gfsk_demod import decode_ble1m  # noqa: E402
from gfsk_mod import add_awgn, load_params, modulate_gfsk, resample_linear  # noqa: E402
from normalizer import complex_to_cap16_iq, normalize_cap16  # noqa: E402


def run_case(
    name: str,
    params: dict,
    *,
    snr_db: float | None = None,
    cfo_hz: float = 0.0,
    amplitude: float | None = None,
    conjugate: bool = False,
    wrong_sample_rate: bool = False,
    timing_frac: float = 0.0,
    adv_data: bytes = bytes.fromhex("020106"),
) -> dict:
    vec = build_adv_ind(
        bytes.fromhex("ffeeddccbbaa"),
        adv_data,
        channel_index=int(params["channel_index"]),
    )
    fs = float(params["synthetic_sample_rate_hz"])
    amp = float(params["amplitude"] if amplitude is None else amplitude)
    iq = modulate_gfsk(
        vec.air_bits,
        sample_rate=fs,
        symbol_rate=float(params["symbol_rate_hz"]),
        bt=float(params["bt"]),
        freq_dev_hz=float(params["frequency_deviation_hz"]),
        amplitude=amp,
        phase0=0.0,
        cfo_hz=cfo_hz,
    )
    if conjugate:
        iq = np.conj(iq)
    if snr_db is not None:
        iq = add_awgn(iq, snr_db, seed=int(params["random_seed"]) + abs(hash(name)) % 1000)
    if timing_frac:
        # fractional sample shift via linear interp
        shift = timing_frac
        x = np.arange(len(iq), dtype=np.float64)
        xp = x + shift
        re = np.interp(x, xp, iq.real, left=0.0, right=0.0)
        im = np.interp(x, xp, iq.imag, left=0.0, right=0.0)
        iq = (re + 1j * im).astype(np.complex64)

    pad = np.zeros(int(0.00005 * fs), dtype=np.complex64)
    iq = np.concatenate([pad, iq, pad])

    # CAP16-like @ 16 MS/s (Phase-12 relevant rate)
    fs_cap = 16_000_000.0
    iq_cap = resample_linear(iq, fs, fs_cap)
    raw = complex_to_cap16_iq(iq_cap)
    decode_rate = fs_cap / 2.0 if wrong_sample_rate else fs_cap

    # Demod via robust RF wrapper (also covers ideal)
    dec = decode_cap16_ble1m(
        raw,
        decode_rate,
        channel_index=int(params["channel_index"]),
        try_conjugate=True,
    )

    # Also run A-122 core on resampled synth rate for baseline
    iq_dec = resample_linear(iq_cap, fs_cap, fs) if not wrong_sample_rate else iq_cap
    dem_rate = fs if not wrong_sample_rate else decode_rate
    if conjugate and not wrong_sample_rate:
        # core expects correct polarity; RF wrapper handles conj — for core use original path
        pass
    core = decode_ble1m(
        iq_dec if not conjugate else np.conj(iq_dec),
        sample_rate=dem_rate,
        symbol_rate=float(params["symbol_rate_hz"]),
        channel_index=int(params["channel_index"]),
        truth_bits=vec.air_bits,
    )

    expect = not wrong_sample_rate  # conjugate should still pass via robust decoder
    # For wrong_sample_rate expect fail; conjugate expect pass via try_conjugate
    if wrong_sample_rate:
        expect_success = False
    else:
        expect_success = True

    ok = bool(dec.crc_ok and dec.pdu_and_crc == vec.pdu_and_crc) if expect_success else (not dec.crc_ok)

    return {
        "case": name,
        "expect_success": expect_success,
        "gate_pass": ok if expect_success else (dec.access_address is None or not dec.crc_ok),
        "decode_ok": dec.ok,
        "crc_ok": dec.crc_ok,
        "aa": None if dec.access_address is None else f"0x{dec.access_address:08X}",
        "payload_match": bool(dec.pdu_and_crc is not None and dec.pdu_and_crc == vec.pdu_and_crc),
        "pdu_and_crc_hex": None if dec.pdu_and_crc is None else dec.pdu_and_crc.hex(),
        "expected_pdu_and_crc_hex": vec.pdu_and_crc.hex(),
        "core_crc_ok": core.crc_ok,
        "core_note": core.note,
        "rf_note": dec.note,
        "cfo_hz": cfo_hz,
        "snr_db": snr_db,
        "amplitude": amp,
        "conjugate": conjugate,
        "wrong_sample_rate": wrong_sample_rate,
        "timing_frac": timing_frac,
        "ground_truth_crc_selfcheck": verify_crc(vec.pdu_and_crc),
        "n_air_bits": len(vec.air_bits),
    }


def iq10_roundtrip(params: dict) -> dict:
    """GFSK @ 40 Msps → IQ10 → float IQ → CAP16-like → demod."""
    tv = build_tx_vector(
        vector_id="P12A_iq10_rt",
        adv_a=bytes.fromhex("ffeeddccbbaa"),
        adv_data=bytes.fromhex("020106"),
        channel_index=int(params["channel_index"]),
        amp=400,
        cfo_hz=0.0,
        n_tx=12288,
    )
    # unpack IQ10 → complex roughly
    words = np.frombuffer(tv.iq10, dtype=np.uint32)
    i = (words & 1023).astype(np.int32)
    q = ((words >> 10) & 1023).astype(np.int32)
    i = np.where(i >= 512, i - 1024, i).astype(np.float32)
    q = np.where(q >= 512, q - 1024, q).astype(np.float32)
    iq = (i + 1j * q).astype(np.complex64)
    # resample 40→16 Msps for CAP16-like
    iq16 = resample_linear(iq, DAC_FS, 16e6)
    raw = complex_to_cap16_iq(iq16)
    dec = decode_cap16_ble1m(raw, 16e6, channel_index=int(params["channel_index"]))
    meta = vector_meta(tv)
    return {
        "vector": meta,
        "decode_ok": dec.ok,
        "crc_ok": dec.crc_ok,
        "payload_match": bool(dec.pdu_and_crc is not None and dec.pdu_and_crc.hex() == tv.pdu_and_crc_hex),
        "aa": None if dec.access_address is None else f"0x{dec.access_address:08X}",
        "note": dec.note,
        "iq10_sha256": tv.iq10_sha256,
    }


def main() -> int:
    out = EVIDENCE / "12a_offline"
    out.mkdir(parents=True, exist_ok=True)
    params = load_params(A122_PARAMS)

    cases = [
        ("A_ideal", dict()),
        ("B_cfo_p5khz", dict(cfo_hz=5e3)),
        ("C_cfo_m5khz", dict(cfo_hz=-5e3)),
        ("D_awgn_snr12", dict(snr_db=12.0)),
        ("E_amplitude_0p3", dict(amplitude=0.3)),
        ("F_conjugate", dict(conjugate=True)),
        ("G_wrong_sample_rate", dict(wrong_sample_rate=True)),
        ("H_timing_0p4", dict(timing_frac=0.4)),
        ("I_payload_alt", dict(adv_data=bytes.fromhex("02010603094142"))),
    ]

    summary = []
    for name, kwargs in cases:
        print(f"=== {name} ===")
        r = run_case(name, params, **kwargs)
        summary.append(r)
        print(
            f"  expect={r['expect_success']} gate={r['gate_pass']} "
            f"crc={r['crc_ok']} match={r['payload_match']} aa={r['aa']} note={r['rf_note']}"
        )
        (out / f"{name}.json").write_text(json.dumps(r, indent=2) + "\n")

    print("=== IQ10_roundtrip ===")
    rt = iq10_roundtrip(params)
    print(f"  crc={rt['crc_ok']} match={rt['payload_match']} aa={rt['aa']} note={rt['note']}")
    (out / "iq10_roundtrip.json").write_text(json.dumps(rt, indent=2) + "\n")

    pos = [s for s in summary if s["expect_success"]]
    neg = [s for s in summary if not s["expect_success"]]
    pos_ok = all(s["gate_pass"] and s["crc_ok"] and s["payload_match"] for s in pos)
    neg_ok = all(s["gate_pass"] for s in neg)
    iq10_ok = bool(rt["crc_ok"] and rt["payload_match"])

    report = {
        "phase": "12A",
        "gate": "PASS" if (pos_ok and neg_ok and iq10_ok) else "FAIL",
        "positive_pass": pos_ok,
        "negative_pass": neg_ok,
        "iq10_roundtrip_pass": iq10_ok,
        "reused_a122_tools": True,
        "a122_params": str(A122_PARAMS),
        "cases": summary,
        "iq10_roundtrip": rt,
    }
    (out / "GATE12A.json").write_text(json.dumps(report, indent=2) + "\n")
    print("\nGate 12A:", report["gate"])
    return 0 if report["gate"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
