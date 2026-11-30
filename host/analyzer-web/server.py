#!/usr/bin/env python3
"""Phase 14 V0 — ESP32 IQ Analyzer web host (architecture validation).

Offline IQCAP → shared decode → spectrum / IQ / constellation JSON.
Cross-view linking via SelectionRange. Not a full VSA.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).resolve().parents[2]
TOOLS = ROOT / "tools"
sys.path.insert(0, str(TOOLS))

from iqcap_tool import read_iqcap  # noqa: E402
from iqviz import decode_cap16, spectrum  # noqa: E402

STATIC = Path(__file__).resolve().parent / "static"
DEFAULT_IQCAP = ROOT / "docs" / "evidence" / "phase3" / "iqcap" / "capture_A_4096_80Msps.iqcap"

# Session state: one active capture (V0)
_state: dict = {
    "path": None,
    "header": None,
    "payload": None,
    "i": None,
    "q": None,
    "z": None,
    "selection": None,
    "measurement": None,
}


def load_iqcap(path: Path) -> dict:
    header, payload, _info = read_iqcap(path)
    i_vals, q_vals, z = decode_cap16(payload)
    n = len(z)
    fs = int(header["sample_rate_hz"])
    sel = {"i0": 0, "i1": n, "t0_s": 0.0, "t1_s": n / fs}
    meas = {
        "id": "v0-session",
        "source": {"type": "iqcap", "path": str(path)},
        "lo_programmed_mhz": None,
        "center_frequency_hz": header.get("center_frequency_hz"),
        "sample_rate_hz": fs,
        "capture_length_samples": n,
        "channel_profile_id": None,
        "selection": sel,
        "views": ["spectrum", "iq", "constellation"],
        "notes": {
            "amplitude": "relative dBFS / int8 — not dBm",
            "frequency": "baseband-relative unless LO programmed is shown separately",
            "continuous": "V0 is offline single-burst only",
        },
    }
    _state.update(
        path=str(path),
        header=header,
        payload=payload,
        i=i_vals,
        q=q_vals,
        z=z,
        selection=sel,
        measurement=meas,
    )
    return {"ok": True, "measurement": meas, "header": header}


def slice_range(sel: dict | None = None) -> tuple[int, int]:
    n = len(_state["z"] or [])
    s = sel or _state["selection"] or {"i0": 0, "i1": n}
    i0 = max(0, min(n, int(s["i0"])))
    i1 = max(i0 + 1, min(n, int(s["i1"])))
    return i0, i1


def api_spectrum() -> dict:
    if not _state["z"]:
        return {"error": "no_capture"}
    i0, i1 = slice_range()
    z = _state["z"][i0:i1]
    fs = int(_state["header"]["sample_rate_hz"])
    # Downsample for UI if huge
    spec = spectrum(z, fs)
    # Decimate plot points
    step = max(1, len(spec["freqs_hz"]) // 1024)
    return {
        "freqs_bb_hz": spec["freqs_hz"][::step],
        "dbfs": spec["dbfs"][::step],
        "selection": _state["selection"],
        "axis_note": "Baseband-relative Hz; dBFS relative — not calibrated dBm / absolute RF",
    }


def api_iq(max_points: int = 2000) -> dict:
    if not _state["z"]:
        return {"error": "no_capture"}
    i0, i1 = slice_range()
    i_vals = _state["i"][i0:i1]
    q_vals = _state["q"][i0:i1]
    fs = int(_state["header"]["sample_rate_hz"])
    step = max(1, len(i_vals) // max_points)
    t = [(i0 + k) / fs for k in range(0, len(i_vals), step)]
    return {
        "t_s": t,
        "i": i_vals[::step],
        "q": q_vals[::step],
        "selection": _state["selection"],
    }


def api_constellation(max_points: int = 4000) -> dict:
    if not _state["z"]:
        return {"error": "no_capture"}
    i0, i1 = slice_range()
    i_vals = _state["i"][i0:i1]
    q_vals = _state["q"][i0:i1]
    step = max(1, len(i_vals) // max_points)
    return {"i": i_vals[::step], "q": q_vals[::step], "selection": _state["selection"]}


def api_bursts() -> dict:
    """V0 stub: single full-capture burst + optional energy sub-bursts."""
    if not _state["z"]:
        return {"bursts": []}
    fs = int(_state["header"]["sample_rate_hz"])
    n = len(_state["z"])
    # Simple energy islands
    mag = [abs(z) for z in _state["z"]]
    thr = sorted(mag)[int(0.75 * (n - 1))] if n else 0
    bursts = []
    in_b = False
    start = 0
    for idx, m in enumerate(mag):
        if not in_b and m >= thr and thr > 0:
            in_b = True
            start = idx
        elif in_b and m < thr * 0.5:
            in_b = False
            if idx - start >= 32:
                bursts.append(_burst(start, idx, fs, mag))
    if in_b and n - start >= 32:
        bursts.append(_burst(start, n, fs, mag))
    if not bursts:
        bursts = [_burst(0, n, fs, mag)]
    # Cap list
    bursts = bursts[:32]
    return {"bursts": bursts, "note": "V0 energy islands — not protocol decode"}


def _burst(i0: int, i1: int, fs: float, mag: list[float]) -> dict:
    window = mag[i0:i1] or [0.0]
    peak = max(window)
    rms = math.sqrt(sum(x * x for x in window) / len(window))
    return {
        "id": f"b{i0}_{i1}",
        "i0": i0,
        "i1": i1,
        "t0_s": i0 / fs,
        "t1_s": i1 / fs,
        "duration_s": (i1 - i0) / fs,
        "peak": peak,
        "rms": rms,
        "crc_status": null_str(),
        "protocol": None,
    }


def null_str():
    return None


def set_selection(i0: int, i1: int) -> dict:
    if not _state["z"]:
        return {"error": "no_capture"}
    n = len(_state["z"])
    fs = int(_state["header"]["sample_rate_hz"])
    i0 = max(0, min(n - 1, i0))
    i1 = max(i0 + 1, min(n, i1))
    sel = {"i0": i0, "i1": i1, "t0_s": i0 / fs, "t1_s": i1 / fs}
    _state["selection"] = sel
    if _state["measurement"]:
        _state["measurement"]["selection"] = sel
    return {"ok": True, "selection": sel}


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(STATIC), **kwargs)

    def log_message(self, fmt: str, *args) -> None:
        sys.stderr.write("[analyzer-web] " + (fmt % args) + "\n")

    def _json(self, code: int, obj: dict) -> None:
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:  # noqa: N802
        u = urlparse(self.path)
        if u.path == "/api/health":
            return self._json(200, {"ok": True, "phase": 14, "mode": "V0"})
        if u.path == "/api/measurement":
            return self._json(200, _state["measurement"] or {"error": "no_capture"})
        if u.path == "/api/spectrum":
            return self._json(200, api_spectrum())
        if u.path == "/api/iq":
            return self._json(200, api_iq())
        if u.path == "/api/constellation":
            return self._json(200, api_constellation())
        if u.path == "/api/bursts":
            return self._json(200, api_bursts())
        if u.path == "/api/load":
            qs = parse_qs(u.query)
            path = Path(qs.get("path", [str(DEFAULT_IQCAP)])[0])
            if not path.is_absolute():
                path = (ROOT / path).resolve()
            try:
                return self._json(200, load_iqcap(path))
            except Exception as e:  # noqa: BLE001
                return self._json(400, {"error": str(e)})
        return super().do_GET()

    def do_POST(self) -> None:  # noqa: N802
        u = urlparse(self.path)
        n = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(n) if n else b"{}"
        try:
            body = json.loads(raw.decode() or "{}")
        except json.JSONDecodeError:
            return self._json(400, {"error": "bad_json"})
        if u.path == "/api/selection":
            return self._json(200, set_selection(int(body["i0"]), int(body["i1"])))
        if u.path == "/api/load":
            path = Path(body.get("path", str(DEFAULT_IQCAP)))
            if not path.is_absolute():
                path = (ROOT / path).resolve()
            try:
                return self._json(200, load_iqcap(path))
            except Exception as e:  # noqa: BLE001
                return self._json(400, {"error": str(e)})
        return self._json(404, {"error": "not_found"})


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="0.0.0.0")
    ap.add_argument("--port", type=int, default=8746)
    ap.add_argument("--iqcap", type=Path, default=DEFAULT_IQCAP)
    args = ap.parse_args()
    STATIC.mkdir(parents=True, exist_ok=True)
    if args.iqcap.exists():
        load_iqcap(args.iqcap.resolve())
        print("Loaded", args.iqcap)
    else:
        print("WARN: default IQCAP missing", args.iqcap)
    httpd = ThreadingHTTPServer((args.host, args.port), Handler)
    print(f"ESP32 IQ Analyzer V0  http://{args.host}:{args.port}/")
    print(f"LAN test: http://<host-ip>:{args.port}/")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("stop")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
