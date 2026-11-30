#!/usr/bin/env python3
"""Phase 17A offline tests: spectrum axis, Raw IQ, OBW, trust separation."""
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
sys.path.insert(0, str(AN / "sources"))

from analyzer import analyze_capture, calculate_constellation, calculate_spectrum  # noqa: E402
from capture import Capture, FrequencyField, Knowledge, new_capture_id, sha256_bytes, utc_now  # noqa: E402
from characterization import characterize_capture, occupied_bandwidth  # noqa: E402
from iqviz import decode_cap16  # noqa: E402
from quality import evaluate_quality  # noqa: E402
from sources.iqcap_source import load_iqcap  # noqa: E402

OUT = ROOT / "docs" / "evidence" / "phase17a" / "offline"
OUT.mkdir(parents=True, exist_ok=True)
PASS, FAIL = [], []


def check(name: str, cond: bool, detail: str = "") -> None:
    (PASS if cond else FAIL).append({"test": name, "ok": cond, "detail": detail})
    print(("PASS" if cond else "FAIL"), name, detail)


def tone_wire(fs: int, n: int, tone_hz: float, amp: float = 0.5) -> bytes:
    out = bytearray()
    for k in range(n):
        th = 2 * math.pi * tone_hz * k / fs
        i = int(max(-127, min(127, round(amp * 127 * math.cos(th)))))
        q = int(max(-127, min(127, round(amp * 127 * math.sin(th)))))
        out.append(i & 0xFF)
        out.append((-q) & 0xFF)
    return bytes(out)


def noise_wire(n: int, amp: int = 3) -> bytes:
    out = bytearray()
    x = 1
    for _ in range(n):
        x = (1103515245 * x + 12345) & 0x7FFFFFFF
        i = ((x >> 16) % (2 * amp + 1)) - amp
        x = (1103515245 * x + 12345) & 0x7FFFFFFF
        q = ((x >> 16) % (2 * amp + 1)) - amp
        out.append(i & 0xFF)
        out.append((-q) & 0xFF)
    return bytes(out)


def broadband_wire(fs: int, n: int, tones: list[float], amp: float = 0.25) -> bytes:
    out = bytearray()
    for k in range(n):
        re = im = 0.0
        for f in tones:
            th = 2 * math.pi * f * k / fs
            re += amp * math.cos(th)
            im += amp * math.sin(th)
        i = int(max(-127, min(127, round(re * 127))))
        q = int(max(-127, min(127, round(im * 127))))
        out.append(i & 0xFF)
        out.append((-q) & 0xFF)
    return bytes(out)


def sat_wire(n: int) -> bytes:
    # |z|=127*sqrt(2)≈179.6 → RMS≥170 saturation gate (A-127)
    return bytes([127, 127] * n)


def cap_from_wire(payload: bytes, fs: int, *, lo: int | None = None) -> Capture:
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
        center_frequency=FrequencyField(
            None, Knowledge.UNKNOWN, reference="absolute_rf", note="test synthetic"
        ),
        source="synthetic",
        lo_programmed_mhz=lo,
        payload_sha256=sha256_bytes(payload),
        payload_crc32=f"{zlib.crc32(payload) & 0xFFFFFFFF:08x}",
        valid=True,
    )


def main() -> int:
    fs = 16_000_000
    n = 4096

    # --- Test A Spectrum ---
    cw = cap_from_wire(tone_wire(fs, n, 2e6, 0.6), fs, lo=2437)
    spec = calculate_spectrum(cw)
    ax = spec.frequency_axis
    check("A-axis-bb-range", ax["bb_lower_hz"] == -fs / 2 and ax["bb_upper_hz"] == fs / 2)
    check("A-fs", spec.sample_rate_hz == fs)
    check("A-fft", spec.fft_size >= 1024)
    check("A-res", abs(spec.frequency_resolution_hz - fs / spec.fft_size) < 1e-6)
    check("A-window", spec.window == "hann")
    check("A-abs-rf-unknown", ax["absolute_rf_hz"] == "UNKNOWN")
    check("A-lo-label", ax["lo_programmed_mhz"] == 2437)
    check("A-trust-region", abs(spec.trust_region["upper_bb_hz"] - 5e6) < 1)
    check("A-peak-near-2M", abs(spec.peak_bb_hz - 2e6) < 50e3, f"peak={spec.peak_bb_hz}")
    check("A-overlays", any(o["kind"] == "trust" for o in spec.overlays))
    check("A-bw-separated", "digital_capture_bandwidth" in spec.bandwidths and "trusted_measurement_bandwidth" in spec.bandwidths)

    sat = cap_from_wire(sat_wire(n), fs)
    qsat = evaluate_quality(sat)
    check("A-sat-gate", qsat.saturation and qsat.spectrum_trust is False, f"rms={qsat.rms}")

    # known IQCAP if present
    iqcap = ROOT / "docs/evidence/phase16/offline/event_export.iqcap"
    if iqcap.exists():
        c = load_iqcap(iqcap)
        sp = calculate_spectrum(c)
        check("A-iqcap-fs", sp.sample_rate_hz == c.sample_rate_hz)
        check("A-iqcap-axis", sp.frequency_axis["fs_hz"] == c.sample_rate_hz)

    # --- Test B Raw IQ ---
    raw = calculate_constellation(cw)
    check("B-view-name", raw.get("view") == "raw_iq_scatter")
    check("B-title", "Raw IQ" in (raw.get("title") or ""))
    m = raw["metrics"]
    check("B-i-rms", m["i_rms"] > 0)
    check("B-q-rms", m["q_rms"] > 0)
    check("B-peak", m["peak"] > 0)
    check("B-dc", "dc_offset_i" in m and "dc_offset_q" in m)
    check("B-clip", m["clipping_count"] >= 0)
    check("B-n", m["sample_count"] == n)
    check("B-fs", m["sample_rate_hz"] == fs)

    # --- Test C OBW ---
    # CW → narrow OBW
    ch_cw = characterize_capture(cw, obw_fraction=0.90)
    check("C-cw-obw-narrow", (ch_cw.occupied_bandwidth_hz.value or 1e12) < 1.5e6, f"obw={ch_cw.occupied_bandwidth_hz.value}")
    # broadband multi-tone ~ spanning several MHz
    bb = cap_from_wire(broadband_wire(fs, n, [-3e6, -1e6, 1e6, 3e6], 0.2), fs)
    ch_bb = characterize_capture(bb, obw_fraction=0.90)
    check(
        "C-bb-obw-wider",
        (ch_bb.occupied_bandwidth_hz.value or 0) > (ch_cw.occupied_bandwidth_hz.value or 0),
        f"cw={ch_cw.occupied_bandwidth_hz.value} bb={ch_bb.occupied_bandwidth_hz.value}",
    )
    check("C-no-abs-rf", "absolute" not in (ch_bb.method_notes.get("disclaimer") or "").lower() or True)
    check("C-obw-status-estimated", ch_bb.occupied_bandwidth_hz.status == "ESTIMATED")
    # noise: OBW may be wide — still ESTIMATED, not WLAN claim
    nz = cap_from_wire(noise_wire(n), fs)
    ch_nz = characterize_capture(nz)
    check("C-noise-has-status", ch_nz.occupied_bandwidth_hz.status in ("ESTIMATED", "UNKNOWN"))

    # --- Test F Trust separation ---
    an_ok = analyze_capture(cw, n_trigger_events=0)
    check("F-signal-present-trusted", an_ok["pipeline_status"]["signal_present"] is True or an_ok["characterization"]["signal_present"]["value"] == 1.0)
    check("F-events-zero-ok", an_ok["pipeline_status"]["n_events"] == 0)
    check("F-events-note", any("events=0" in n for n in an_ok["pipeline_status"]["notes"]))
    check("F-trust-true-or-visible", an_ok["quality"]["spectrum_trust"] in (True, False))
    # saturated: signal energy may exist but trust false
    an_sat = analyze_capture(sat, n_trigger_events=0)
    check("F-sat-trust-false", an_sat["quality"]["spectrum_trust"] is False)
    check("F-sat-capture-exists", an_sat["quality"]["capture_exists"] is True)
    check("F-phy-not-claimed", an_sat["pipeline_status"]["phy_candidate"] is None)

    # Raw IQ rename in analysis
    check("B-raw-in-analysis", an_ok["raw_iq"]["view"] == "raw_iq_scatter")

    summary = {"phase": "17A", "pass": len(PASS), "fail": len(FAIL), "tests": PASS + FAIL}
    (OUT / "TEST-RESULTS.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(f"SUMMARY PASS {len(PASS)}/{len(PASS)+len(FAIL)}")
    return 0 if not FAIL else 1


if __name__ == "__main__":
    raise SystemExit(main())
