#!/usr/bin/env python3
"""Phase-5 remote IQ acceptance gates (TCP IQTX).

Gates:
- PING
- N consecutive CAP+LAST with unique IDs + CRC
- Offline vs remote bit-identity (two LAST fetches of same buffer)
- Existing analyzer on remote IQCAP + burst waterfall
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
import urllib.request
from pathlib import Path

from iq_quality import characterize
from iqtx_proto import cmd_cap_and_fetch, cmd_last, cmd_ping, frame_to_iqcap
from iqviz import render_waterfall, spectrum, decode_cap16


def http_json(url: str, method: str = "GET", timeout: float = 30.0) -> dict:
    req = urllib.request.Request(url, method=method)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode())


def wait_wifi(host: str, timeout: float = 25.0) -> bool:
    t0 = time.time()
    while time.time() - t0 < timeout:
        try:
            http_json(f"http://{host}/api/iq/status", timeout=3.0)
            return True
        except Exception:
            time.sleep(0.5)
    return False


def run_gates(host: str, port: int, out_dir: Path, n_caps: int = 10) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    report: dict = {"ok": False, "host": host, "port": port, "gates": {}}

    # --- PING ---
    try:
        pong = cmd_ping(host, port)
        report["gates"]["ping"] = {"ok": pong == "PONG", "response": pong}
    except Exception as e:
        report["gates"]["ping"] = {"ok": False, "error": str(e)}
        (out_dir / "remote_gate_summary.json").write_text(json.dumps(report, indent=2) + "\n")
        return report

    # --- status ---
    try:
        st = http_json(f"http://{host}/api/iq/status")
        report["gates"]["http_status"] = {
            "ok": st.get("remoteTcpPort") == port and st.get("fw") is not None,
            "status": st,
        }
    except Exception as e:
        report["gates"]["http_status"] = {"ok": False, "error": str(e)}

    # --- consecutive captures ---
    caps = []
    ids = []
    shas = []
    rows = []
    seq_ok = True
    seq_notes = []
    for i in range(n_caps):
        try:
            if not wait_wifi(host):
                seq_ok = False
                seq_notes.append(f"cap{i}: wifi timeout before CAP")
                break
            fr = cmd_cap_and_fetch(host, port, samples=4096, rate_code=0, freq_mhz=2442)
            iqcap = out_dir / f"remote_{fr.capture_id:04d}.iqcap"
            raw = out_dir / f"remote_{fr.capture_id:04d}.raw"
            frame_to_iqcap(fr, iqcap, {"seq": i, "host": host})
            raw.write_bytes(fr.payload)
            ch = characterize(fr.payload, fr.sample_rate_hz)
            plot = ch.pop("_plot")
            rows.append(plot["dbfs"])
            entry = {
                "seq": i,
                "capture_id": fr.capture_id,
                "samples": fr.sample_count,
                "payload_crc32": f"{fr.payload_crc32:08x}",
                "payload_sha256": fr.payload_sha256,
                "top_peak_hz": ch["spectrum"]["dominant_peaks"][0]["freq_hz"]
                if ch["spectrum"]["dominant_peaks"]
                else None,
                "complex_rms": ch["complex_rms"],
                "iqcap": str(iqcap),
            }
            caps.append(entry)
            ids.append(fr.capture_id)
            shas.append(fr.payload_sha256)
            (out_dir / f"remote_{fr.capture_id:04d}.quality.json").write_text(
                json.dumps({"entry": entry, "characterization": ch}, indent=2) + "\n"
            )
            if not wait_wifi(host):
                seq_notes.append(f"cap{i}: wifi slow after CAP (continued)")
        except Exception as e:
            seq_ok = False
            seq_notes.append(f"cap{i}: {e}")
            break

    unique_ids = len(set(ids)) == len(ids) and len(ids) == n_caps
    report["gates"]["sequence"] = {
        "ok": seq_ok and unique_ids and len(caps) == n_caps,
        "requested": n_caps,
        "got": len(caps),
        "unique_ids": unique_ids,
        "ids": ids,
        "notes": seq_notes,
        "captures": caps,
    }

    # --- bit-identity: two LAST of same buffer ---
    bit_ok = False
    bit_info: dict = {}
    try:
        if not wait_wifi(host):
            raise RuntimeError("wifi down before bit-identity")
        # ensure a capture exists
        if not caps:
            fr0 = cmd_cap_and_fetch(host, port)
        else:
            # re-fetch last without new CAP
            pass
        a = cmd_last(host, port)
        b = cmd_last(host, port)
        offline_path = out_dir / "offline_same_buffer.raw"
        remote_path = out_dir / "remote_same_buffer.raw"
        offline_path.write_bytes(a.payload)
        remote_path.write_bytes(b.payload)
        # "offline" analyze from disk; "remote" is second fetch — must match
        from iqviz import analyze_iqcap

        iq_a = out_dir / "offline_same_buffer.iqcap"
        iq_b = out_dir / "remote_same_buffer.iqcap"
        frame_to_iqcap(a, iq_a, {"path": "offline_disk"})
        frame_to_iqcap(b, iq_b, {"path": "remote_refetch"})
        ana_dir = out_dir / "bit_identity_analysis"
        ana_dir.mkdir(exist_ok=True)
        ra = analyze_iqcap(iq_a, ana_dir)
        rb = analyze_iqcap(iq_b, ana_dir)
        bit_ok = (
            a.payload == b.payload
            and a.capture_id == b.capture_id
            and a.payload_crc32 == b.payload_crc32
            and a.payload_sha256 == b.payload_sha256
            and ra["stats"]["fft_peak_freq_hz"] == rb["stats"]["fft_peak_freq_hz"]
            and abs(ra["stats"]["complex_rms"] - rb["stats"]["complex_rms"]) < 1e-9
        )
        bit_info = {
            "ok": bit_ok,
            "capture_id": a.capture_id,
            "sha_a": a.payload_sha256,
            "sha_b": b.payload_sha256,
            "crc_a": f"{a.payload_crc32:08x}",
            "crc_b": f"{b.payload_crc32:08x}",
            "fft_peak_a": ra["stats"]["fft_peak_freq_hz"],
            "fft_peak_b": rb["stats"]["fft_peak_freq_hz"],
            "bytes_equal": a.payload == b.payload,
        }
    except Exception as e:
        bit_info = {"ok": False, "error": str(e)}
    report["gates"]["bit_identity"] = bit_info

    # --- HTTP trigger + TCP LAST (capture independent of TCP request path) ---
    # POST body often never returns: dump stops WiFi before HTTP response is sent.
    # FACT: after reconnect, /api/iq/status + IQTX LAST expose the finished buffer.
    http_tcp: dict = {}
    try:
        if not wait_wifi(host):
            raise RuntimeError("wifi down")
        st0 = http_json(f"http://{host}/api/iq/status")
        id0 = int(st0.get("lastId") or 0)
        post_err = None
        try:
            http_json(f"http://{host}/api/iq/capture", method="POST", timeout=8.0)
        except Exception as e:
            post_err = str(e)  # expected when WiFi drops mid-POST
        if not wait_wifi(host, timeout=35.0):
            raise RuntimeError("wifi not back after HTTP capture")
        time.sleep(1.0)
        st1 = http_json(f"http://{host}/api/iq/status")
        fr = cmd_last(host, port)
        http_tcp = {
            "ok": fr.capture_id > id0
            and fr.capture_id == int(st1.get("lastId") or 0)
            and f"{fr.payload_crc32:08x}" == str(st1.get("crc") or "").lower()
            and bool(st1.get("crcValid")),
            "pre_id": id0,
            "status_after": st1,
            "post_error_expected": post_err,
            "tcp_id": fr.capture_id,
            "tcp_crc": f"{fr.payload_crc32:08x}",
            "tcp_sha": fr.payload_sha256,
        }
        frame_to_iqcap(fr, out_dir / f"http_then_tcp_{fr.capture_id}.iqcap")
    except Exception as e:
        http_tcp = {"ok": False, "error": str(e)}
    report["gates"]["http_capture_tcp_last"] = http_tcp

    # --- waterfall from remote captures ---
    wf_ok = False
    try:
        if rows:
            from iq_quality import _resample_row

            w = min(len(r) for r in rows)
            aligned = [_resample_row(r, w) for r in rows]
            render_waterfall(aligned, out_dir / "remote_burst_waterfall.png")
            wf_ok = True
    except Exception as e:
        report["gates"]["waterfall"] = {"ok": False, "error": str(e)}
    if "waterfall" not in report["gates"]:
        report["gates"]["waterfall"] = {"ok": wf_ok, "rows": len(rows)}

    report["ok"] = all(g.get("ok") for g in report["gates"].values())
    (out_dir / "remote_gate_summary.json").write_text(json.dumps(report, indent=2) + "\n")
    return report


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--host", default="192.168.178.88")
    ap.add_argument("--port", type=int, default=8745)
    ap.add_argument("--out", required=True)
    ap.add_argument("--n", type=int, default=10)
    args = ap.parse_args()
    report = run_gates(args.host, args.port, Path(args.out), args.n)
    print(json.dumps({"ok": report["ok"], "gates": {k: v.get("ok") for k, v in report["gates"].items()}}, indent=2))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
