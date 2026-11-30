#!/usr/bin/env python3
"""Phase 13L — Revisit A-122 Phase-6 ambient AA-hit captures with Phase-13 blind decode."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from paths import A122_REAL_RF, EVIDENCE, ensure_paths

ensure_paths()
from blind_decode import blind_decode_cap16  # noqa: E402

CAP_HZ = 16_000_000

# Documented AA-hit captures from A-122 Phase 6 / 6B
AA_HITS = [
    "R1b_f2402_i159",
    "R1b_f2402_i241",
    "R1_f2402_i024",
    "R1c_f2402_i085",
    "R1c_f2402_i114",
]


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def main() -> int:
    out = EVIDENCE / "phase6_revisit"
    out.mkdir(parents=True, exist_ok=True)
    cap_dir = A122_REAL_RF / "capture"
    rows = []
    for tag in AA_HITS:
        raw_path = cap_dir / f"{tag}.raw"
        if not raw_path.exists():
            rows.append({"tag": tag, "error": "missing_raw"})
            continue
        raw = raw_path.read_bytes()
        # Phase-12/13 style: ADV channel search + broader CFO
        dec = blind_decode_cap16(
            raw,
            CAP_HZ,
            try_conjugate=True,
            whiten_channels=tuple(range(40)),  # broader than ADV-only for revisit
        )
        # Also ADV-only
        dec_adv = blind_decode_cap16(raw, CAP_HZ, try_conjugate=True)
        row = {
            "tag": tag,
            "sha256_prefix": __import__("hashlib").sha256(raw).hexdigest()[:16],
            "nbytes": len(raw),
            "blind_all_ch": {
                "aa": dec.aa_found,
                "crc_ok": dec.crc_ok,
                "w": dec.whitening_status,
                "c": dec.crcinit_status,
                "ch": dec.channel_index,
                "payload": dec.payload_hex,
                "n_hits": len(dec.whitening_hits),
                "note": dec.note,
                "failure_class": dec.failure_class,
            },
            "blind_adv_ch": {
                "aa": dec_adv.aa_found,
                "crc_ok": dec_adv.crc_ok,
                "w": dec_adv.whitening_status,
                "c": dec_adv.crcinit_status,
                "ch": dec_adv.channel_index,
                "payload": dec_adv.payload_hex,
                "note": dec_adv.note,
            },
        }
        rows.append(row)
        print(tag, "aa", dec.aa_found, "crc", dec.crc_ok, dec.note)

    n_crc = sum(1 for r in rows if r.get("blind_all_ch", {}).get("crc_ok"))
    report = {
        "phase": "13L",
        "started": utc_now(),
        "source": str(cap_dir),
        "historical_claim": (
            "A-122 Phase 6: AA 0x8E89BED6 FACT; full PDU/CRC not proven (C-PHY-017). "
            "This revisit does not rewrite that claim without new CRC evidence."
        ),
        "n": len(rows),
        "n_crc_now": n_crc,
        "rows": rows,
        "new_crc_evidence": n_crc > 0,
    }
    (out / "PHASE6_REVISIT.json").write_text(json.dumps(report, indent=2) + "\n")
    print("n_crc_now", n_crc)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
