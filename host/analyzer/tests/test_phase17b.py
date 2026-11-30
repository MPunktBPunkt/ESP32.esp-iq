#!/usr/bin/env python3
"""Phase 17B offline tests — KnownWaveform CW / Dual / 16QAM + VSA helpers."""
from __future__ import annotations

import json
import math
import sys
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
AN = ROOT / "host" / "analyzer"
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(AN))

from capture import Capture, FrequencyField, Knowledge, new_capture_id, sha256_bytes, utc_now  # noqa: E402
from iqviz import decode_cap16  # noqa: E402
from vsa_known import analyze_dual_tone, analyze_qam16_known, fit_frequency_linearity, measure_cw_point  # noqa: E402
from waveforms.cw import make_cw  # noqa: E402
from waveforms.dual_tone import make_dual_tone  # noqa: E402
from waveforms.qam16 import make_qam16_rrc  # noqa: E402
from waveforms.base import align_n  # noqa: E402

OUT = ROOT / "docs" / "evidence" / "phase17b" / "offline"
OUT.mkdir(parents=True, exist_ok=True)
PASS, FAIL = [], []


def check(name: str, cond: bool, detail: str = "") -> None:
    (PASS if cond else FAIL).append({"test": name, "ok": cond, "detail": detail})
    print(("PASS" if cond else "FAIL"), name, detail)


def iq10_to_cap16_wire(iq10: bytes, *, gain: float = 0.25) -> bytes:
    """Down-convert IQ10 → CAP16 int8 wire for offline spectrum checks (not RF)."""
    import struct

    out = bytearray()
    for i in range(0, len(iq10), 4):
        w = struct.unpack_from("<I", iq10, i)[0]
        ii = w & 1023
        qq = (w >> 10) & 1023
        if ii >= 512:
            ii -= 1024
        if qq >= 512:
            qq -= 1024
        i8 = int(max(-127, min(127, round(ii * gain))))
        q8 = int(max(-127, min(127, round(qq * gain))))
        out.append(i8 & 0xFF)
        out.append((-q8) & 0xFF)
    return bytes(out)


def cap_from_wire(payload: bytes, fs: int) -> Capture:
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
        source="synthetic_known_waveform",
        payload_sha256=sha256_bytes(payload),
        payload_crc32=f"{zlib.crc32(payload) & 0xFFFFFFFF:08x}",
        valid=True,
    )


def main() -> int:
    fs_tx = 40_000_000

    # CW generation
    cw = make_cw(f_bb_hz=2e6, n=2048, fs=fs_tx, amp=0.5)
    check("CW-gen-n-align", len(cw.iq10) // 4 == align_n(2048))
    check("CW-meta", cw.type == "CW" and cw.bb_offset_hz == 2e6)
    check("CW-sha", len(cw.iq10_sha256()) == 64)
    check("CW-expected-peak", cw.expected_spectrum["peaks_bb_hz"] == [2e6])

    # CW spectrum expected (host-side, TX rate as analysis fs for known IQ)
    # Use complex_samples directly as Capture via int8 remapping at same fs conceptually —
    # analyze at fs_tx with wire from iq10
    wire = iq10_to_cap16_wire(cw.iq10, gain=0.2)
    # CAP16 decode uses sample count = len/2; fs for spectrum = tx fs for this offline check
    cap = cap_from_wire(wire, fs_tx)
    # Downsample spectrum check: peak should be near 2 MHz
    from iqviz import spectrum

    sp = spectrum(cap.z, fs_tx)
    check("CW-spectrum-peak", abs(sp["peak_freq_hz"] - 2e6) < 50e3, f"peak={sp['peak_freq_hz']}")

    m = measure_cw_point(cap, requested_f_bb_hz=2e6)
    check("CW-measure-err-small", abs(m["frequency_error_hz"]) < 50e3, f"err={m['frequency_error_hz']}")
    check("CW-abs-rf-note", "UNKNOWN" in m["note"])

    # Q sign flip → opposite BB
    cw_n = make_cw(f_bb_hz=2e6, n=2048, q_sign=-1.0)
    check("CW-qsign-offset", cw_n.bb_offset_hz == -2e6)
    wire_n = iq10_to_cap16_wire(cw_n.iq10, gain=0.2)
    cap_n = cap_from_wire(wire_n, fs_tx)
    sp_n = spectrum(cap_n.z, fs_tx)
    check("CW-qsign-peak-neg", sp_n["peak_freq_hz"] < 0, f"peak={sp_n['peak_freq_hz']}")

    # Dual tone
    dt = make_dual_tone(f1_hz=-5e6, f2_hz=5e6, n=4096)
    check("DUAL-gen", dt.type == "DUAL_TONE")
    check("DUAL-peaks-meta", set(dt.expected_spectrum["peaks_bb_hz"]) == {-5e6, 5e6})
    wire_d = iq10_to_cap16_wire(dt.iq10, gain=0.15)
    cap_d = cap_from_wire(wire_d, fs_tx)
    ad = analyze_dual_tone(cap_d, f1_hz=-5e6, f2_hz=5e6)
    check("DUAL-detect", ad["detected"] is True, str(ad.get("tone1")))
    check("DUAL-sep", ad["frequency_separation_hz"] is not None and abs(ad["frequency_separation_hz"] - 10e6) < 100e3)

    dt2 = make_dual_tone(f1_hz=-2e6, f2_hz=2e6, a1=1.0, a2=0.5, n=4096)
    check("DUAL-amp-meta", dt2.metadata["a1"] == 1.0 and dt2.metadata["a2"] == 0.5)
    wire_d2 = iq10_to_cap16_wire(dt2.iq10, gain=0.15)
    ad2 = analyze_dual_tone(cap_from_wire(wire_d2, fs_tx), f1_hz=-2e6, f2_hz=2e6)
    check("DUAL-asym-detect", ad2["detected"] is True)

    # Image: report field exists
    check("IMAGE-field", "image_rejection_db" in m)

    # 16QAM generation
    qam = make_qam16_rrc(n_symbol_reps=2, sps=8, beta=0.25, n_pad_to=4096)
    check("QAM-type", qam.type == "QAM16")
    check("QAM-rrc-meta", qam.metadata["pulse"] == "root_raised_cosine")
    check("QAM-sps", qam.metadata["sps"] == 8)
    check("QAM-symbols", len(qam.expected_symbols) == 32)
    check("QAM-n-align", (len(qam.iq10) // 4) % 256 == 0)

    # Analyze QAM on its own complex path via wire
    wire_q = iq10_to_cap16_wire(qam.iq10, gain=0.2)
    aq = analyze_qam16_known(cap_from_wire(wire_q, fs_tx), sps=8, beta=0.25)
    check("QAM-status-est", aq.get("status") == "ESTIMATED")
    check("QAM-views-separated", "raw_iq_scatter" in aq["view_modes"] and "equalized_16qam" in aq["view_modes"])
    check("QAM-symbol-count", (aq.get("symbol_count") or 0) > 16)
    check("QAM-evm-present", aq.get("evm_rms") is not None)
    check("QAM-eq-points", len(aq.get("equalized_constellation") or []) > 0)

    # Metadata roundtrip
    d = qam.to_dict()
    check("META-roundtrip-id", d["id"] == qam.id)
    check("META-sha", d["iq10_sha256"] == qam.iq10_sha256())

    # Frequency linearity fit
    pts = []
    for f in (-5e6, -2e6, 2e6, 5e6):
        w = make_cw(f_bb_hz=f, n=2048)
        c = cap_from_wire(iq10_to_cap16_wire(w.iq10, gain=0.2), fs_tx)
        pts.append(measure_cw_point(c, requested_f_bb_hz=f))
    fit = fit_frequency_linearity(pts)
    check("FIT-status", fit["status"] == "ESTIMATED")
    check("FIT-slope-near-1", abs(fit["slope"] - 1.0) < 0.05, f"slope={fit['slope']}")
    check("FIT-r2", fit["r_squared"] > 0.99, f"r2={fit['r_squared']}")

    # Near-DC special
    cw0 = make_cw(f_bb_hz=0.0, n=2048)
    m0 = measure_cw_point(cap_from_wire(iq10_to_cap16_wire(cw0.iq10), fs_tx), requested_f_bb_hz=0.0)
    check("DC-special", m0["near_dc_special"] is True)

    # More CW freqs generation
    for f in (-10e6, -1e6, 1e6, 10e6):
        w = make_cw(f_bb_hz=f, n=2048)
        check(f"CW-gen-{int(f)}", len(w.iq10) > 0)

    # Dual IMD candidates listed but not falsely claimed on clean synth
    check("IMD-list", len(dt.expected_spectrum["imd_candidates_hz"]) == 4)
    check("IMD-clean-none-or-est", isinstance(ad.get("imd"), list))

    # align bounds
    check("ALIGN-max", align_n(20000) == 16128)
    check("ALIGN-min", align_n(10) == 256)

    summary = {"phase": "17B", "pass": len(PASS), "fail": len(FAIL), "tests": PASS + FAIL}
    (OUT / "TEST-RESULTS.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(f"SUMMARY PASS {len(PASS)}/{len(PASS)+len(FAIL)}")
    return 0 if not FAIL else 1


if __name__ == "__main__":
    raise SystemExit(main())
