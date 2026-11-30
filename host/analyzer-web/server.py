#!/usr/bin/env python3
"""Phase 15 — Live IQ Analyzer Web Host (Capture Model + Trust + Live CAP16)."""
from __future__ import annotations

import argparse
import json
import sys
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).resolve().parents[2]
ANALYZER = ROOT / "host" / "analyzer"
TOOLS = ROOT / "tools"
sys.path.insert(0, str(TOOLS))
sys.path.insert(0, str(ANALYZER))
sys.path.insert(0, str(ANALYZER / "sources"))

from a127_sot import SOT  # noqa: E402
from analyzer import (  # noqa: E402
    analyze_capture,
    calculate_waterfall,
    detect_events,
)
from cap16_source import capture_cap16  # noqa: E402
from events import SelectionRange  # noqa: E402
from export_iqcap import capture_to_iqcap  # noqa: E402
from iqcap_source import load_iqcap  # noqa: E402

STATIC = Path(__file__).resolve().parent / "static"
DEFAULT_IQCAP = ROOT / "docs" / "evidence" / "phase3" / "iqcap" / "capture_A_4096_80Msps.iqcap"
EVIDENCE_LIVE = ROOT / "docs" / "evidence" / "phase15" / "live"

_lock = threading.Lock()
_state: dict = {
    "capture": None,
    "analysis": None,
    "selection": None,
    "frozen": False,
    "history": [],  # spectrum frame summaries for waterfall
    "rx": None,
    "live_cfg": {"port": "/dev/ttyACM0", "samples": 4096, "rate_code": 0, "lo_mhz": None},
}


def _set_capture(cap, *, append_history: bool = True) -> dict:
    sel = SelectionRange(cap.capture_id, 0, cap.sample_count)
    analysis = analyze_capture(cap, sel)
    with _lock:
        _state["capture"] = cap
        _state["analysis"] = analysis
        _state["selection"] = sel
        _state["frozen"] = False
        if append_history:
            fr = {
                "capture_id": cap.capture_id,
                "timestamp_utc": cap.timestamp_utc,
                "magnitude_dbfs": analysis["spectrum"]["magnitude_dbfs"],
                "peak_bb_hz": analysis["spectrum"]["peak_bb_hz"],
                "peak_trust_label": analysis["spectrum"]["peak_trust_label"],
            }
            _state["history"].append(fr)
            _state["history"] = _state["history"][-64:]
    return {"ok": True, "analysis": analysis}


def session_summary() -> dict:
    with _lock:
        cap = _state["capture"]
        an = _state["analysis"]
        if not cap or not an:
            return {"error": "no_capture"}
        return {
            "capture": an["capture"],
            "selection": an["selection"],
            "quality": an["quality"],
            "spectrum_peak": {
                "bb_hz": an["spectrum"]["peak_bb_hz"],
                "trusted": an["spectrum"]["peak_frequency_trusted"],
                "label": an["spectrum"]["peak_trust_label"],
                "reason": an["spectrum"]["peak_reason"],
                "absolute": an["spectrum"]["absolute_peak"],
            },
            "trust_region": an["spectrum"]["trust_region"],
            "frozen": _state["frozen"],
            "history_len": len(_state["history"]),
            "a127": SOT.to_dict(),
            "live_cfg": dict(_state["live_cfg"]),
        }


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

    def _read_json(self) -> dict:
        n = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(n) if n else b"{}"
        try:
            return json.loads(raw.decode() or "{}")
        except json.JSONDecodeError:
            return {}

    def do_GET(self) -> None:  # noqa: N802
        u = urlparse(self.path)
        if u.path == "/api/health":
            return self._json(
                200,
                {
                    "ok": True,
                    "phase": 15,
                    "mode": "live_iq_analyzer",
                    "trusted_bb_mhz": SOT.trusted_bb_hz / 1e6,
                    "saturation_rms": SOT.saturation_rms,
                },
            )
        if u.path == "/api/session":
            return self._json(200, session_summary())
        if u.path == "/api/analysis":
            with _lock:
                an = _state["analysis"]
            return self._json(200, an or {"error": "no_capture"})
        if u.path == "/api/spectrum":
            with _lock:
                an = _state["analysis"]
            return self._json(200, (an or {}).get("spectrum") or {"error": "no_capture"})
        if u.path == "/api/iq":
            with _lock:
                an = _state["analysis"]
            return self._json(200, (an or {}).get("iq") or {"error": "no_capture"})
        if u.path == "/api/constellation":
            with _lock:
                an = _state["analysis"]
            return self._json(200, (an or {}).get("constellation") or {"error": "no_capture"})
        if u.path == "/api/events":
            with _lock:
                an = _state["analysis"]
            return self._json(200, {"events": (an or {}).get("events") or []})
        if u.path == "/api/waterfall":
            with _lock:
                hist = list(_state["history"])
            return self._json(200, calculate_waterfall(hist))
        if u.path == "/api/bursts":
            # alias events for Phase-14 UI compatibility
            with _lock:
                an = _state["analysis"]
            ev = (an or {}).get("events") or []
            bursts = [
                {
                    "id": e["id"],
                    "i0": e["start_sample"],
                    "i1": e["end_sample"],
                    "t0_s": e["start_sample"] / ((_state["capture"].sample_rate_hz) if _state["capture"] else 1),
                    "t1_s": e["end_sample"] / ((_state["capture"].sample_rate_hz) if _state["capture"] else 1),
                    "duration_s": (e["end_sample"] - e["start_sample"])
                    / ((_state["capture"].sample_rate_hz) if _state["capture"] else 1),
                    "peak": e.get("peak"),
                    "rms": e.get("rms"),
                }
                for e in ev
            ]
            return self._json(200, {"bursts": bursts})
        if u.path == "/api/load":
            qs = parse_qs(u.query)
            path = Path(qs.get("path", [str(DEFAULT_IQCAP)])[0])
            if not path.is_absolute():
                path = (ROOT / path).resolve()
            try:
                cap = load_iqcap(path)
                return self._json(200, _set_capture(cap))
            except Exception as e:  # noqa: BLE001
                return self._json(400, {"error": str(e)})
        return super().do_GET()

    def do_POST(self) -> None:  # noqa: N802
        u = urlparse(self.path)
        body = self._read_json()
        if u.path == "/api/load":
            path = Path(body.get("path", str(DEFAULT_IQCAP)))
            if not path.is_absolute():
                path = (ROOT / path).resolve()
            try:
                return self._json(200, _set_capture(load_iqcap(path)))
            except Exception as e:  # noqa: BLE001
                return self._json(400, {"error": str(e)})
        if u.path == "/api/selection":
            with _lock:
                cap = _state["capture"]
            if not cap:
                return self._json(400, {"error": "no_capture"})
            i0 = int(body.get("i0", body.get("start_sample", 0)))
            i1 = int(body.get("i1", body.get("end_sample", cap.sample_count)))
            sel = SelectionRange(cap.capture_id, i0, i1)
            an = analyze_capture(cap, sel)
            with _lock:
                _state["selection"] = sel
                _state["analysis"] = an
            return self._json(200, {"ok": True, "selection": sel.to_dict(), "analysis": an})
        if u.path == "/api/live/cfg":
            with _lock:
                _state["live_cfg"].update(
                    {
                        k: body[k]
                        for k in ("port", "samples", "rate_code", "lo_mhz")
                        if k in body
                    }
                )
            return self._json(200, {"ok": True, "live_cfg": _state["live_cfg"]})
        if u.path == "/api/live/capture":
            with _lock:
                cfg = dict(_state["live_cfg"])
                frozen = _state["frozen"]
            if frozen:
                return self._json(400, {"error": "frozen — unfreeze first"})
            try:
                cfg.update({k: body[k] for k in ("port", "samples", "rate_code", "lo_mhz") if k in body})
                cap = capture_cap16(
                    port=cfg.get("port") or "/dev/ttyACM0",
                    samples=int(cfg.get("samples") or 4096),
                    rate_code=int(cfg.get("rate_code") or 0),
                    lo_mhz=cfg.get("lo_mhz"),
                )
                with _lock:
                    _state["live_cfg"] = cfg
                return self._json(200, _set_capture(cap))
            except Exception as e:  # noqa: BLE001
                return self._json(500, {"error": str(e)})
        if u.path == "/api/freeze":
            with _lock:
                _state["frozen"] = True
            return self._json(200, {"ok": True, "frozen": True})
        if u.path == "/api/unfreeze":
            with _lock:
                _state["frozen"] = False
            return self._json(200, {"ok": True, "frozen": False})
        if u.path == "/api/export/iqcap":
            with _lock:
                cap = _state["capture"]
            if not cap:
                return self._json(400, {"error": "no_capture"})
            EVIDENCE_LIVE.mkdir(parents=True, exist_ok=True)
            name = body.get("name") or f"live_{cap.capture_id[:8]}.iqcap"
            out = EVIDENCE_LIVE / Path(name).name
            try:
                info = capture_to_iqcap(cap, out)
                with _lock:
                    _state["frozen"] = True
                return self._json(200, info)
            except Exception as e:  # noqa: BLE001
                return self._json(500, {"error": str(e)})
        return self._json(404, {"error": "not_found"})


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="0.0.0.0")
    ap.add_argument("--port", type=int, default=8746)
    ap.add_argument("--iqcap", type=Path, default=DEFAULT_IQCAP)
    ap.add_argument("--rx-port", default="/dev/ttyACM0")
    args = ap.parse_args()
    STATIC.mkdir(parents=True, exist_ok=True)
    with _lock:
        _state["live_cfg"]["port"] = args.rx_port
    if args.iqcap.exists():
        _set_capture(load_iqcap(args.iqcap.resolve()), append_history=True)
        print("Loaded", args.iqcap)
    httpd = ThreadingHTTPServer((args.host, args.port), Handler)
    print(f"ESP32 IQ Analyzer Phase15  http://{args.host}:{args.port}/")
    print(f"Trusted BB ±{SOT.trusted_bb_hz/1e6:.0f} MHz (A-127); sat RMS>={SOT.saturation_rms}")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("stop")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
