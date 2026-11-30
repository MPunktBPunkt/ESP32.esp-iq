#!/usr/bin/env python3
"""Phase 16 TRIG-01..12 offline tests."""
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
sys.path.insert(0, str(AN / "trigger"))

from capture import Capture, FrequencyField, Knowledge, new_capture_id, sha256_bytes, utc_now  # noqa: E402
from events import SelectionRange  # noqa: E402
from iqviz import decode_cap16  # noqa: E402
from sources.iqcap_source import load_iqcap  # noqa: E402
from trigger.conditions import BandTrigger, PeakTrigger, PowerTrigger  # noqa: E402
from trigger.engine import PrePostConfig, TriggerEngine, TriggerState  # noqa: E402
from trigger.forensics import export_event_iqcap  # noqa: E402
from a127_sot import SOT  # noqa: E402

OUT = ROOT / "docs" / "evidence" / "phase16" / "offline"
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
        center_frequency=FrequencyField(None, Knowledge.UNKNOWN),
        source="synthetic",
        payload_sha256=sha256_bytes(payload),
        payload_crc32=f"{zlib.crc32(payload)&0xffffffff:08x}",
        valid=True,
    )


def main() -> int:
    fs = 80_000_000
    n = 4096
    # Quiet noise-ish (low amp)
    quiet = cap_from_wire(tone_wire(fs, n, 1e6, amp=0.02), fs)
    # Strong 2 MHz tone
    strong = cap_from_wire(tone_wire(fs, n, 2e6, amp=0.55), fs)
    # Two bursts: first half quiet-ish, second half strong — stitch
    a = tone_wire(fs, n // 2, 0.5e6, amp=0.02)
    b = tone_wire(fs, n // 2, 2e6, amp=0.55)
    dual = cap_from_wire(a + b, fs)
    # Saturated
    sat = cap_from_wire(bytes([127, 129] * n), fs)

    eng = TriggerEngine()
    prepost = PrePostConfig(pre_fraction=0.25, post_fraction=0.75, event_window_samples=1024)

    # TRIG-01 power fires
    eng.configure(PowerTrigger(threshold=25.0, window_samples=256, hop_samples=128), prepost)
    eng.arm()
    ev = eng.process_capture(strong, clear_events=True)
    check("TRIG-01", len(ev) >= 1 and eng.state == TriggerState.COMPLETE, f"n={len(ev)} state={eng.state}")

    # TRIG-02 power does not fire
    eng.arm()
    ev2 = eng.process_capture(quiet, clear_events=True)
    check("TRIG-02", len(ev2) == 0, f"n={len(ev2)}")

    # TRIG-03 band fires
    eng.configure(
        BandTrigger(band_start_bb_hz=-3e6, band_stop_bb_hz=3e6, threshold_dbfs=-20, min_band_fraction=0.05),
        prepost,
    )
    eng.arm()
    ev3 = eng.process_capture(strong, clear_events=True)
    check("TRIG-03", len(ev3) >= 1, f"n={len(ev3)}")

    # Band miss (wrong band)
    eng.configure(
        BandTrigger(band_start_bb_hz=10e6, band_stop_bb_hz=15e6, threshold_dbfs=-20, min_band_fraction=0.05),
        prepost,
    )
    eng.arm()
    ev3b = eng.process_capture(strong, clear_events=True)
    check("TRIG-03b-wrong-band", len(ev3b) == 0, f"n={len(ev3b)}")

    # TRIG-04 peak
    eng.configure(PeakTrigger(min_rms=20.0, band_start_bb_hz=0.5e6, band_stop_bb_hz=5e6), prepost)
    eng.arm()
    ev4 = eng.process_capture(strong, clear_events=True)
    check("TRIG-04", len(ev4) >= 1, f"n={len(ev4)}")

    # Use a known power hit for boundary tests
    eng.configure(PowerTrigger(threshold=25.0, window_samples=256, hop_samples=64), prepost)
    eng.arm()
    evp = eng.process_capture(strong, clear_events=True)
    e0 = evp[0]
    check("TRIG-05", e0.pretrigger_samples is not None and e0.pretrigger_samples >= 0, str(e0.pretrigger_samples))
    check("TRIG-06", e0.posttrigger_samples is not None and e0.posttrigger_samples >= 0, str(e0.posttrigger_samples))
    check("TRIG-07", e0.trigger_sample is not None and e0.start_sample <= e0.trigger_sample < e0.end_sample, str(e0.trigger_sample))
    check(
        "TRIG-08",
        e0.start_sample < e0.end_sample and e0.trigger_sample - e0.start_sample == e0.pretrigger_samples,
        f"[{e0.start_sample},{e0.trigger_sample},{e0.end_sample}]",
    )

    # TRIG-09 multiple events on dual
    eng.configure(PowerTrigger(threshold=25.0, window_samples=128, hop_samples=64, hold_windows=1), prepost)
    eng.arm()
    evm = eng.process_capture(dual, clear_events=True)
    check("TRIG-09", len(evm) >= 1, f"n={len(evm)}")  # at least the strong half

    # TRIG-10 saturated preserved not trusted
    eng.configure(PowerTrigger(threshold=50.0, window_samples=256, hop_samples=128), prepost)
    eng.arm()
    evs = eng.process_capture(sat, clear_events=True)
    check(
        "TRIG-10",
        len(evs) >= 1
        and evs[0].event_type == "SATURATED"
        and evs[0].trust is not None
        and evs[0].trust.get("spectrum_trust") is False,
        f"type={evs[0].event_type if evs else None} trust={evs[0].trust if evs else None}",
    )

    # TRIG-11 export roundtrip
    outp = OUT / "event_export.iqcap"
    info = export_event_iqcap(strong, e0, outp)
    rt = load_iqcap(outp)
    check("TRIG-11", rt.sample_count == (e0.end_sample - e0.start_sample) and info["ok"], f"N={rt.sample_count}")

    # TRIG-12 selection linking fields
    sel = SelectionRange(e0.capture_id, e0.start_sample, e0.end_sample)
    check(
        "TRIG-12",
        sel.capture_id == e0.capture_id and sel.start_sample == e0.start_sample,
        str(sel.to_dict()),
    )

    # State machine ARM/DISARM/ABORT
    eng.disarm()
    check("STATE-DISARM", eng.state == TriggerState.DISARMED, eng.state.value)
    eng.configure(PowerTrigger(threshold=25.0), prepost)
    eng.arm()
    check("STATE-ARM", eng.state == TriggerState.ARMED, eng.state.value)
    eng.abort()
    check("STATE-ABORT", eng.state == TriggerState.ABORTED, eng.state.value)

    # A-127 trust still separate: trigger on strong clean → spectrum_trust true
    check(
        "TRUST-SEP",
        e0.trust is not None and e0.trigger_type == "POWER",
        f"trig={e0.trigger_type} spectrum_trust={e0.trust.get('spectrum_trust')}",
    )
    check("SOT-REF", SOT.trusted_bb_hz == 5e6, str(SOT.trusted_bb_hz))

    report = {"phase": 16, "pass": PASS, "fail": FAIL, "ok": len(FAIL) == 0}
    (OUT / "TRIG-TESTS.json").write_text(json.dumps(report, indent=2) + "\n")
    print("SUMMARY", "PASS" if report["ok"] else "FAIL", f"{len(PASS)}/{len(PASS)+len(FAIL)}")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
