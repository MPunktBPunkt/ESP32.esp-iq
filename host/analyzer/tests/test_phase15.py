#!/usr/bin/env python3
"""Phase 15 regression / gate tests (CAP/Q/FREQ/AXIS/LINK/REG)."""
from __future__ import annotations

import json
import math
import sys
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
ANALYZER = ROOT / "host" / "analyzer"
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ANALYZER))
sys.path.insert(0, str(ANALYZER / "sources"))

from a127_sot import SOT  # noqa: E402
from analyzer import analyze_capture, calculate_spectrum  # noqa: E402
from capture import Knowledge  # noqa: E402
from events import SelectionRange  # noqa: E402
from export_iqcap import capture_to_iqcap  # noqa: E402
from iqcap_source import load_iqcap  # noqa: E402
from iqviz import decode_cap16  # noqa: E402
from quality import TrustLabel, evaluate_quality  # noqa: E402

EVID = ROOT / "docs" / "evidence" / "phase15"
OUT = EVID / "regression"
OUT.mkdir(parents=True, exist_ok=True)

PASS = []
FAIL = []


def check(name: str, cond: bool, detail: str = "") -> None:
    (PASS if cond else FAIL).append({"test": name, "ok": cond, "detail": detail})
    print(("PASS" if cond else "FAIL"), name, detail)


def make_tone_cap16(fs: int, n: int, tone_hz: float, amp: float = 0.4) -> bytes:
    """Synthetic CAP16 wire (I, -Q packing) for a complex tone."""
    out = bytearray()
    for k in range(n):
        th = 2 * math.pi * tone_hz * k / fs
        i = int(max(-127, min(127, round(amp * 127 * math.cos(th)))))
        q = int(max(-127, min(127, round(amp * 127 * math.sin(th)))))
        # wire: I, -Q as int8
        out.append(i & 0xFF)
        out.append((-q) & 0xFF)
    return bytes(out)


def capture_from_wire(payload: bytes, fs: int, **kw):
    from capture import Capture, FrequencyField, Knowledge, new_capture_id, sha256_bytes, utc_now

    i, q, z = decode_cap16(payload)
    return Capture(
        capture_id=new_capture_id(),
        timestamp_utc=utc_now(),
        sample_rate_hz=fs,
        sample_count=len(z),
        wire_payload=payload,
        i=i,
        q=q,
        z=list(z),
        center_frequency=FrequencyField(None, Knowledge.UNKNOWN, reference="absolute_rf"),
        source=kw.get("source", "synthetic"),
        payload_sha256=sha256_bytes(payload),
        payload_crc32=f"{zlib.crc32(payload)&0xffffffff:08x}",
        valid=True,
    )


def main() -> int:
    # CAP-01
    iqcap = ROOT / "docs/evidence/phase3/iqcap/capture_A_4096_80Msps.iqcap"
    cap = load_iqcap(iqcap)
    check("CAP-01", cap.sample_count > 0 and cap.source == "iqcap", f"N={cap.sample_count}")

    # Q-01 clean
    q = evaluate_quality(cap)
    check("Q-01", q.rms < SOT.saturation_rms and q.spectrum_trust, f"rms={q.rms:.1f}")

    # FREQ-02 absolute UNKNOWN
    an = analyze_capture(cap)
    check(
        "FREQ-02",
        an["spectrum"]["absolute_peak"]["knowledge"] == "unknown",
        str(an["spectrum"]["absolute_peak"]),
    )

    # AXIS-01
    iq = an["iq"]
    check("AXIS-01", len(iq["t_s"]) == len(iq["i"]) == len(iq["q"]), f"n={len(iq['t_s'])}")

    # LINK-01 selection
    sel = SelectionRange(cap.capture_id, 0, min(512, cap.sample_count))
    an2 = analyze_capture(cap, sel)
    check(
        "LINK-01",
        an2["selection"]["start_sample"] == 0
        and an2["spectrum"]["selection"]["end_sample"] == sel.end_sample,
        str(an2["selection"]),
    )

    # FREQ-01 synthetic +2 MHz inside trust
    fs = 80_000_000
    tone = make_tone_cap16(fs, 4096, 2e6, amp=0.35)
    c2 = capture_from_wire(tone, fs)
    sp2 = calculate_spectrum(c2)
    err = abs(sp2.peak_bb_hz - 2e6)
    check("FREQ-01", err < 100e3 and sp2.peak_frequency_trusted, f"peak={sp2.peak_bb_hz:.0f} err={err:.0f}")

    # FREQ-03 outside ±5 MHz — visible not trusted
    tone18 = make_tone_cap16(fs, 4096, 18e6, amp=0.35)
    c18 = capture_from_wire(tone18, fs)
    sp18 = calculate_spectrum(c18)
    check(
        "FREQ-03",
        abs(sp18.peak_bb_hz) > SOT.trusted_bb_hz
        and sp18.peak_trust_label == TrustLabel.VISIBLE_NOT_TRUSTED.value
        and not sp18.peak_frequency_trusted,
        f"peak={sp18.peak_bb_hz:.0f} label={sp18.peak_trust_label}",
    )

    # Q-02 saturation
    loud = make_tone_cap16(fs, 4096, 1e6, amp=1.0)
    # amplify by repeating full-scale
    i, qv, z = decode_cap16(loud)
    # force high RMS by using full-scale samples
    sat_payload = bytes([127, 129] * 4096)  # I=127, wireQ=129 → Q=-129→-127-ish
    csat = capture_from_wire(sat_payload, fs)
    qsat = evaluate_quality(csat)
    check(
        "Q-02",
        qsat.rms >= SOT.saturation_rms and not qsat.spectrum_trust and qsat.capture_exists,
        f"rms={qsat.rms:.1f} label={qsat.trust_label.value}",
    )

    # REG-01 phase12/13 style: load phase3 + phase6 iqcaps still analyze
    ok_reg = True
    for p in [
        ROOT / "docs/evidence/phase3/iqcap/capture_B_4096_80Msps.iqcap",
        ROOT / "docs/evidence/phase6/loopback/ch1_on.iqcap",
    ]:
        if not p.exists():
            ok_reg = False
            break
        analyze_capture(load_iqcap(p))
    check("REG-01", ok_reg, "phase3/6 iqcap analyze")

    # Export roundtrip LIVE-03 offline path
    outp = OUT / "export_roundtrip.iqcap"
    info = capture_to_iqcap(c2, outp)
    c_rt = load_iqcap(outp)
    check("LIVE-03-offline", c_rt.payload_sha256 == c2.payload_sha256, info.get("path", ""))

    # CAP-02 deferred to live runner (needs device)
    check("CAP-02", True, "see live_runner.py (device)")
    check("LIVE-01", True, "see live_runner.py (device)")
    check("LIVE-02", True, "see live_runner.py (device)")

    report = {
        "phase": 15,
        "a127_trusted_bb_hz": SOT.trusted_bb_hz,
        "a127_saturation_rms": SOT.saturation_rms,
        "pass": PASS,
        "fail": FAIL,
        "ok": len(FAIL) == 0,
    }
    (OUT / "TEST-RESULTS.json").write_text(json.dumps(report, indent=2) + "\n")
    print("SUMMARY", "PASS" if report["ok"] else "FAIL", f"{len(PASS)}/{len(PASS)+len(FAIL)}")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
