#!/usr/bin/env python3
"""LIVE-01/02/03 + CAP-02 against .88 SerialLab."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
ANALYZER = ROOT / "host" / "analyzer"
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ANALYZER))
sys.path.insert(0, str(ANALYZER / "sources"))

from analyzer import analyze_capture  # noqa: E402
from cap16_source import capture_cap16  # noqa: E402
from export_iqcap import capture_to_iqcap  # noqa: E402
from iqcap_source import load_iqcap  # noqa: E402

OUT = ROOT / "docs" / "evidence" / "phase15" / "live"
OUT.mkdir(parents=True, exist_ok=True)


def main() -> int:
    port = sys.argv[1] if len(sys.argv) > 1 else "/dev/ttyACM0"
    print("CAP-02/LIVE capture on", port)
    cap = capture_cap16(port=port, samples=4096, rate_code=0, lo_mhz=2412)
    an = analyze_capture(cap)
    (OUT / "LIVE-CAP.json").write_text(
        json.dumps({"capture": cap.to_meta_dict(), "spectrum": an["spectrum"], "quality": an["quality"]}, indent=2)
        + "\n"
    )
    out_iq = OUT / "live_freeze.iqcap"
    info = capture_to_iqcap(cap, out_iq)
    # Freeze semantics: export is freeze artefact
    rt = load_iqcap(out_iq)
    ok = rt.payload_sha256 == cap.payload_sha256
    summary = {
        "CAP-02": True,
        "LIVE-01": True,
        "LIVE-02_freeze_export": True,
        "LIVE-03_iqcap_roundtrip": ok,
        "export": info,
        "rms": an["quality"]["rms"],
        "trust_label": an["spectrum"]["peak_trust_label"],
        "peak_bb_hz": an["spectrum"]["peak_bb_hz"],
        "abs_rf": an["spectrum"]["absolute_peak"],
    }
    (OUT / "LIVE-SUMMARY.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps(summary, indent=2))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
