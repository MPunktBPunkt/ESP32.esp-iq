#!/usr/bin/env python3
"""Phase 13A — Freeze Phase-12 known-vector baseline (no decoder changes)."""
from __future__ import annotations

import hashlib
import json
import shutil
from datetime import datetime, timezone

from paths import EVIDENCE, PHASE12_PRIMARY, ensure_paths

ensure_paths()
from demod_rf import decode_cap16_ble1m  # noqa: E402 — Phase-12 decoder unchanged

CAP_HZ = 16_000_000


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def main() -> int:
    out = EVIDENCE / "baseline"
    out.mkdir(parents=True, exist_ok=True)

    src = PHASE12_PRIMARY
    # Primary CRC+payload reference: B1 from Phase-12 FINAL PASS
    tx_meta = json.loads((src / "tx_vectors" / "P0_amp400_cfo0_conj0.json").read_text())
    cap_meta = json.loads((src / "captures" / "B1_P0_amp400_cfo0_conj0.json").read_text())
    cap_path = src / "captures" / "B1_P0_amp400_cfo0_conj0.cap16"
    iq10_path = src / "tx_vectors" / "P0_amp400_cfo0_conj0.iq10"
    raw = cap_path.read_bytes()
    iq10 = iq10_path.read_bytes()

    # Re-run Phase-12 decoder only (no Phase-13 blind changes) to freeze decode fields
    dec = decode_cap16_ble1m(raw, CAP_HZ, channel_index=37, try_conjugate=True)

    baseline = {
        "phase": "13A",
        "frozen_at": utc_now(),
        "source_evidence": str(src.relative_to(src.parents[2])),
        "source_run_id": "B1",
        "note": "Unmodified Phase-12 decoder; baseline freeze only — no Phase-13 decode changes.",
        "tx_vector_id": tx_meta["vector_id"],
        "iq10_sha256": hashlib.sha256(iq10).hexdigest(),
        "iq10_sha256_meta": tx_meta["iq10_sha256"],
        "payload_hex": tx_meta["payload_hex"],
        "crc_hex": tx_meta["crc_hex"],
        "pdu_and_crc_hex": tx_meta["pdu_and_crc_hex"],
        "whitening": {
            "channel_index": tx_meta["channel_index"],
            "whitening_seed": tx_meta["channel_index"] | 0x40,
            "rule": "LFSR init = channel_index | 0x40 (BLE Core)",
        },
        "crc_init": "0x555555",
        "tx_amplitude_iq10": tx_meta["amp_iq10"],
        "tx_frequency_offset_hz": tx_meta["cfo_hz"],
        "cap16_configuration": {
            "sample_rate_hz": CAP_HZ,
            "samples": 16380,
            "rate_code": 6,
            "rx_mhz_documented": 2412,
        },
        "decoder_configuration": {
            "module": "tools/phase12/demod_rf.py::decode_cap16_ble1m",
            "channel_index_fixed": 37,
            "crc_init_fixed": "0x555555",
            "try_conjugate": True,
            "cfo_search_hz": [0.0, 2000.0, -2000.0, 5000.0, -5000.0, 10000.0, -10000.0],
            "normalizer": "CAP16 (I,-Q)",
        },
        "capture_sha256": hashlib.sha256(raw).hexdigest(),
        "capture_sha256_meta": cap_meta.get("sha256"),
        "decoded": {
            "aa": None if dec.access_address is None else f"0x{dec.access_address:08X}",
            "pdu_and_crc_hex": None if dec.pdu_and_crc is None else dec.pdu_and_crc.hex(),
            "crc_ok": dec.crc_ok,
            "payload_hex": dec.payload_hex,
            "crc_hex": dec.crc_hex,
            "sample_offset": dec.sample_offset,
            "conjugate": dec.conjugate,
            "cfo_hz_est": dec.cfo_hz_est,
            "note": dec.note,
        },
        "phase12_capture_meta_energy": cap_meta.get("energy"),
        "gate_13A": {
            "pass": bool(
                dec.crc_ok
                and dec.payload_hex == tx_meta["payload_hex"]
                and hashlib.sha256(iq10).hexdigest() == tx_meta["iq10_sha256"]
                and hashlib.sha256(raw).hexdigest() == cap_meta.get("sha256")
            )
        },
    }

    # Copy artefacts into baseline folder for self-contained freeze
    shutil.copy2(cap_path, out / "baseline_B1.cap16")
    shutil.copy2(iq10_path, out / "baseline_P0.iq10")
    (out / "baseline_P0_tx.json").write_text(json.dumps(tx_meta, indent=2) + "\n")
    (out / "BASELINE.json").write_text(json.dumps(baseline, indent=2) + "\n")
    print(json.dumps(baseline["gate_13A"], indent=2))
    print("decoded", baseline["decoded"]["aa"], "crc", baseline["decoded"]["crc_ok"])
    print("Evidence:", out)
    return 0 if baseline["gate_13A"]["pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
