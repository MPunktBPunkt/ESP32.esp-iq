#!/usr/bin/env python3
"""Aggregate Phase-13 evidence into summary/PHASE13.json + comparison table."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from paths import EVIDENCE


def latest(glob_pat: str) -> Path | None:
    hits = sorted(EVIDENCE.glob(glob_pat))
    return hits[-1] if hits else None


def main() -> int:
    baseline = json.loads((EVIDENCE / "baseline" / "BASELINE.json").read_text())
    offline = json.loads((EVIDENCE / "offline" / "OFFLINE.json").read_text())
    p6 = json.loads((EVIDENCE / "phase6_revisit" / "PHASE6_REVISIT.json").read_text())

    rob_p = latest("robustness/*/summary/ROBUSTNESS.json")
    hc_p = latest("holdcap/*/summary/HOLDCAP.json")
    amb_p = latest("ambient/collect_*/summary/AMBIENT.json")
    dense_p = latest("ambient/dense_*/summary/DENSE.json")

    rob = json.loads(rob_p.read_text()) if rob_p else {}
    hc = json.loads(hc_p.read_text()) if hc_p else {}
    amb = json.loads(amb_p.read_text()) if amb_p else {}
    dense = json.loads(dense_p.read_text()) if dense_p else {}

    # Controlled-blind: holdcap CRC with UNIQUE whitening/CRCInit
    ctrl_blind = [
        r
        for r in hc.get("rows", [])
        if r.get("crc_ok")
        and r.get("whitening_status") == "UNIQUE"
        and r.get("crcinit_status") == "UNIQUE"
    ]

    comparison = [
        {
            "feature": "AA 0x8E89BED6",
            "controlled_tx": "FACT (reproducible; intermittent)",
            "ambient_this_session": "NONE (0/480 new captures)",
            "ambient_phase6_stored": "FACT (historical AA hits)",
        },
        {
            "feature": "PDU reconstruction",
            "controlled_tx": "FACT when CRC passes",
            "ambient_this_session": "not reached",
            "ambient_phase6_stored": "candidate bytes only; CRC fail",
        },
        {
            "feature": "CRC valid",
            "controlled_tx": f"FACT ({hc.get('crc_pass_rate', 0):.0%} single-shot; retries help)",
            "ambient_this_session": "not achieved",
            "ambient_phase6_stored": "not achieved (13L revisit 0 CRC)",
        },
        {
            "feature": "Payload",
            "controlled_tx": "FACT match post-hoc vs TX vector",
            "ambient_this_session": "n/a",
            "ambient_phase6_stored": "unknown / not CRC-proven",
        },
        {
            "feature": "Independent whitening",
            "controlled_tx": "FACT UNIQUE ch37 from CAP16 (no payload GT)",
            "ambient_this_session": "n/a (no AA)",
            "ambient_phase6_stored": "search yields NONE (no CRC)",
        },
        {
            "feature": "Independent CRCInit",
            "controlled_tx": "FACT UNIQUE 0x555555 among candidates",
            "ambient_this_session": "n/a",
            "ambient_phase6_stored": "search yields NONE",
        },
        {
            "feature": "CFO",
            "controlled_tx": "est. typically ~5–25 kHz residual; ±5/20 kHz TX CFO survivable intermittently",
            "ambient_this_session": "energetic non-AA bursts present",
            "ambient_phase6_stored": "AA with residual; CRC still fail",
        },
        {
            "feature": "RMS",
            "controlled_tx": "CRC clusters ~0.35–0.42; empty=0.0",
            "ambient_this_session": "some energetic captures without AA",
            "ambient_phase6_stored": "sufficient for AA historically",
        },
        {
            "feature": "Timing / HOLD-CAP",
            "controlled_tx": f"empty_capture {hc.get('empty_capture_rate', 0):.0%} single-shot",
            "ambient_this_session": "snapshot CAP only (no TX HOLD)",
            "ambient_phase6_stored": "snapshot CAP; packet may be truncated/corrupt",
        },
        {
            "feature": "capture completeness",
            "controlled_tx": "when energetic: often full ADV_IND in 1.026 ms window",
            "ambient_this_session": "no ADV AA locked",
            "ambient_phase6_stored": "AA found but PDU/CRC not valid — bit errors / sync likely",
        },
    ]

    gates = {
        "13A": baseline.get("gate_13A", {}),
        "13B": rob.get("gate_13B", {}),
        "13C": hc.get("gate_13C", {}),
        "13D": rob.get("gate_13D", {}),
        "13E": amb.get("gate_13E", {}),
        "13F_AA_ambient": {
            "pass": (amb.get("n_aa", 0) + dense.get("n_aa", 0)) >= 1,
            "n_aa_collect": amb.get("n_aa", 0),
            "n_aa_dense": dense.get("n_aa", 0),
        },
        "13_offline_blind": offline.get("gate_offline_blind", {}),
        "13_controlled_blind_rf": {
            "pass": len(ctrl_blind) >= 1,
            "n_unique_crc": len(ctrl_blind),
            "note": "Decoder never fed payload; whitening+CRCInit searched",
        },
        "13_FINAL_unknown_ambient": {
            "pass": False,
            "n_crc_ambient": amb.get("n_crc_unique", 0) + dense.get("n_crc", 0),
            "note": "No unknown ambient ADV CRC this session; Phase-6 revisit still 0 CRC",
        },
    }

    track_a = all(
        gates[k].get("pass")
        for k in ("13A", "13B", "13C", "13D", "13_offline_blind", "13_controlled_blind_rf")
    )
    verdict = "PARTIAL"
    if track_a and gates["13_FINAL_unknown_ambient"]["pass"]:
        verdict = "PASS"
    elif track_a:
        verdict = "PARTIAL_TRACK_A_PASS"

    summary = {
        "phase": 13,
        "started": datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ"),
        "verdict": verdict,
        "gates": gates,
        "holdcap_rates": {
            "empty_capture": hc.get("empty_capture_rate"),
            "aa_miss": hc.get("aa_miss_rate"),
            "aa_hit_crc_fail": hc.get("aa_hit_crc_fail_rate"),
            "crc_pass": hc.get("crc_pass_rate"),
            "counts": hc.get("counts"),
            "n": hc.get("n"),
        },
        "robustness_matrix": rob.get("matrix"),
        "ambient": {
            "collect_n": amb.get("n_captures"),
            "collect_aa": amb.get("n_aa"),
            "dense_n": dense.get("n"),
            "dense_aa": dense.get("n_aa"),
            "dense_energetic": dense.get("n_energetic"),
        },
        "phase6_revisit_n_crc": p6.get("n_crc_now"),
        "controlled_vs_ambient": comparison,
        "evidence_paths": {
            "baseline": "docs/evidence/phase13/baseline/",
            "offline": "docs/evidence/phase13/offline/",
            "robustness": str(rob_p.parent.parent) if rob_p else None,
            "holdcap": str(hc_p.parent.parent) if hc_p else None,
            "ambient_collect": str(amb_p.parent.parent) if amb_p else None,
            "ambient_dense": str(dense_p.parent.parent) if dense_p else None,
            "phase6_revisit": "docs/evidence/phase13/phase6_revisit/",
        },
    }
    out = EVIDENCE / "summary"
    out.mkdir(parents=True, exist_ok=True)
    (out / "PHASE13.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps({"verdict": verdict, "gates": {k: v.get("pass") for k, v in gates.items()}}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
