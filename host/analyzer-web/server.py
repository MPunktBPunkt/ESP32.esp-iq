#!/usr/bin/env python3
"""RX product view for the IQ analyzer. Research files stay behind /api/char."""
from __future__ import annotations

import argparse
import json
import sys
import threading
import time
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).resolve().parents[2]
ANALYZER = ROOT / "host" / "analyzer"
TOOLS = ROOT / "tools"
sys.path.insert(0, str(TOOLS))
sys.path.insert(0, str(ANALYZER))
sys.path.insert(0, str(ANALYZER / "sources"))
sys.path.insert(0, str(ANALYZER / "trigger"))

from a127_sot import SOT  # noqa: E402
from analyzer import (  # noqa: E402
    analyze_capture,
    calculate_waterfall,
)
from cap16_source import capture_cap16  # noqa: E402
from events import SelectionRange  # noqa: E402
from export_iqcap import capture_to_iqcap  # noqa: E402
from iqcap_source import load_iqcap  # noqa: E402
from trigger.conditions import BandTrigger, IqTrigger, PeakTrigger, PowerTrigger  # noqa: E402
from trigger.engine import PrePostConfig, TriggerEngine  # noqa: E402
from trigger.forensics import export_event_iqcap  # noqa: E402

STATIC = Path(__file__).resolve().parent / "static"
EVIDENCE_LIVE = ROOT / "docs" / "evidence" / "phase15" / "live"
EVIDENCE_P16 = ROOT / "docs" / "evidence" / "phase16" / "live"
# Lab names from A-2026-174. The ACM index is not an identity.
LAB_USB_SERIAL = {
    "54CE026242": ".88",
    "54CE025095": ".89",
}

_lock = threading.Lock()
_engine = TriggerEngine()
_state: dict = {
    "capture": None,
    "analysis": None,
    "selection": None,
    "frozen": False,
    "history": [],  # spectrum frame summaries for waterfall
    "rx": None,
    "live_cfg": {"port": "", "samples": 16380, "rate_code": 6, "lo_mhz": 2412},
    "events": [],
    "selected_event_id": None,
    "arm_thread": None,
    "arm_stop": False,
    "arm_timings": {},
}


def _set_capture(cap, *, append_history: bool = True) -> dict:
    sel = SelectionRange(cap.capture_id, 0, cap.sample_count)
    with _lock:
        n_trig = len(_state["events"])
    analysis = analyze_capture(cap, sel, n_trigger_events=n_trig)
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


def _condition_from_cfg(cfg: dict):
    t = (cfg.get("type") or "POWER").upper()
    if t == "OFF" or t == "NONE":
        return None
    if t == "BAND":
        return BandTrigger(
            band_start_bb_hz=float(cfg.get("band_start_bb_hz", -2e6)),
            band_stop_bb_hz=float(cfg.get("band_stop_bb_hz", 2e6)),
            threshold_dbfs=float(cfg.get("threshold_dbfs", -15)),
            min_band_fraction=float(cfg.get("min_band_fraction", 0.1)),
        )
    if t == "PEAK":
        return PeakTrigger(
            min_rms=float(cfg.get("min_rms", 20)),
            band_start_bb_hz=cfg.get("band_start_bb_hz"),
            band_stop_bb_hz=cfg.get("band_stop_bb_hz"),
        )
    if t == "IQ":
        return IqTrigger(threshold=float(cfg.get("threshold", 60)))
    return PowerTrigger(
        threshold=float(cfg.get("threshold", 30)),
        window_samples=int(cfg.get("window_samples", 256)),
        hop_samples=int(cfg.get("hop_samples", 128)),
        hold_windows=int(cfg.get("hold_windows", 1)),
    )


def session_summary() -> dict:
    with _lock:
        cap = _state["capture"]
        an = _state["analysis"]
        trig = _engine.status()
        base = {
            "frozen": _state["frozen"],
            "history_len": len(_state["history"]),
            "a127": SOT.to_dict(),
            "live_cfg": dict(_state["live_cfg"]),
            "trigger": trig,
            "events": [e.to_dict() for e in _state["events"]],
            "selected_event_id": _state["selected_event_id"],
            "arm_timings": dict(_state["arm_timings"]),
        }
        if not cap or not an:
            return {"error": "no_capture", **base}
        return {
            **base,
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
            "frequency_axis": an["spectrum"].get("frequency_axis"),
            "bandwidths": an.get("bandwidths") or an["spectrum"].get("bandwidths"),
            "characterization": an.get("characterization"),
            "pipeline_status": an.get("pipeline_status"),
        }


def _run_trigger_on_current(*, clear: bool = True) -> list:
    with _lock:
        cap = _state["capture"]
        sel = _state["selection"]
    if not cap:
        return []
    ev = _engine.process_capture(cap, clear_events=clear)
    with _lock:
        if clear:
            _state["events"] = list(_engine.events)
        else:
            _state["events"].extend(ev)
        n_trig = len(_state["events"])
        use_sel = sel or SelectionRange(cap.capture_id, 0, cap.sample_count)
        _state["analysis"] = analyze_capture(cap, use_sel, n_trigger_events=n_trig)
    return ev


def _usb_serial(port: Path) -> str:
    cur = (Path("/sys/class/tty") / port.name).resolve()
    for _ in range(8):
        serial_path = cur / "serial"
        if serial_path.is_file():
            return serial_path.read_text().strip()
        if cur.parent == cur:
            break
        cur = cur.parent
    return ""


def list_devices() -> list[dict]:
    found = []
    for node in sorted(Path("/dev").glob("ttyACM*")):
        serial = _usb_serial(node)
        if not serial:
            continue
        found.append(
            {
                "port": str(node),
                "usb_serial": serial,
                "name": LAB_USB_SERIAL.get(serial, "unbekannt"),
            }
        )
    return found


def _iqcap_path(raw: str) -> Path | None:
    text = (raw or "").strip()
    if not text:
        return None
    path = Path(text)
    if not path.is_absolute():
        path = (ROOT / path).resolve()
    return path


def _configured_port() -> str:
    with _lock:
        return str(_state["live_cfg"].get("port") or "").strip()


def _arm_loop():
    t_arm = time.time()
    while True:
        with _lock:
            if _state["arm_stop"] or _engine.state.value in ("DISARMED", "ABORTED", "TIMEOUT"):
                break
            cfg = dict(_state["live_cfg"])
            timeout = _engine.timeout_s
            armed_at = _engine.armed_at
        if armed_at and (time.time() - armed_at) > timeout:
            _engine.state = _engine.state.TIMEOUT if hasattr(_engine.state, "TIMEOUT") else _engine.state
            from trigger.engine import TriggerState

            _engine.state = TriggerState.TIMEOUT
            break
        try:
            t0 = time.time()
            port = str(cfg.get("port") or "").strip()
            if not port:
                raise RuntimeError("no_device")
            cap = capture_cap16(
                port=port,
                samples=int(cfg.get("samples") or 16380),
                rate_code=int(cfg.get("rate_code") if cfg.get("rate_code") is not None else 6),
                lo_mhz=cfg.get("lo_mhz"),
            )
            cap_s = time.time() - t0
            _set_capture(cap, append_history=True)
            t1 = time.time()
            ev = _run_trigger_on_current(clear=True)
            proc_s = time.time() - t1
            with _lock:
                _state["arm_timings"] = {
                    "capture_latency_s": cap_s,
                    "process_s": proc_s,
                    "armed_elapsed_s": time.time() - t_arm,
                }
            if ev:
                with _lock:
                    _state["frozen"] = True
                    _state["selected_event_id"] = ev[0].id
                    sel = SelectionRange(cap.capture_id, ev[0].start_sample, ev[0].end_sample)
                    _state["selection"] = sel
                    _state["analysis"] = analyze_capture(
                        cap, sel, n_trigger_events=len(_state["events"])
                    )
                break
        except Exception as e:  # noqa: BLE001
            _engine.last_error = str(e)
            from trigger.engine import TriggerState

            _engine.state = TriggerState.ERROR
            break
        time.sleep(0.05)
    with _lock:
        _state["arm_thread"] = None
        _state["arm_stop"] = False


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
        if u.path == "/api/devices":
            return self._json(200, {"devices": list_devices()})
        if u.path == "/api/health":
            return self._json(
                200,
                {
                    "ok": True,
                    "surface": "rx",
                    "mode": "rx_product",
                    "trusted_bb_mhz": SOT.trusted_bb_hz / 1e6,
                    "saturation_rms": SOT.saturation_rms,
                    "trigger_state": _engine.state.value,
                },
            )
        if u.path == "/api/char/summary":
            p = ROOT / "docs/evidence/phase17b/live/RF-IQ-CHARACTERIZATION.json"
            if not p.exists():
                return self._json(404, {"error": "no_characterization_evidence"})
            return self._json(200, json.loads(p.read_text()))
        if u.path == "/api/char/qam16":
            p = ROOT / "docs/evidence/phase17b/live/qam16_constellation.json"
            if not p.exists():
                return self._json(404, {"error": "no_qam16_evidence"})
            return self._json(200, json.loads(p.read_text()))
        if u.path == "/api/trigger/status":
            return self._json(200, _engine.status())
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
        if u.path in ("/api/constellation", "/api/raw_iq"):
            with _lock:
                an = _state["analysis"]
            return self._json(
                200,
                (an or {}).get("raw_iq")
                or (an or {}).get("constellation")
                or {"error": "no_capture"},
            )
        if u.path == "/api/characterization":
            with _lock:
                an = _state["analysis"]
            return self._json(
                200,
                (an or {}).get("characterization") or {"error": "no_capture"},
            )
        if u.path == "/api/pipeline":
            with _lock:
                an = _state["analysis"]
            return self._json(
                200,
                (an or {}).get("pipeline_status") or {"error": "no_capture"},
            )
        if u.path == "/api/bandwidths":
            with _lock:
                an = _state["analysis"]
            return self._json(
                200,
                (an or {}).get("bandwidths")
                or ((an or {}).get("spectrum") or {}).get("bandwidths")
                or {"error": "no_capture"},
            )
        if u.path == "/api/events":
            with _lock:
                ev = [e.to_dict() for e in _state["events"]]
                fs = _state["capture"].sample_rate_hz if _state["capture"] else 1
            return self._json(200, {"events": ev, "sample_rate_hz": fs})
        if u.path == "/api/timeline":
            with _lock:
                cap = _state["capture"]
                ev = list(_state["events"])
            fs = cap.sample_rate_hz if cap else 1
            n = cap.sample_count if cap else 0
            return self._json(
                200,
                {
                    "capture_id": None if not cap else cap.capture_id,
                    "n_samples": n,
                    "sample_rate_hz": fs,
                    "events": [
                        {
                            "id": e.id,
                            "start_sample": e.start_sample,
                            "trigger_sample": e.trigger_sample,
                            "end_sample": e.end_sample,
                            "t0_s": e.start_sample / fs,
                            "trig_s": (e.trigger_sample or e.start_sample) / fs,
                            "t1_s": e.end_sample / fs,
                            "trigger_type": e.trigger_type,
                            "event_type": e.event_type,
                            "trust_label": (e.trust or {}).get("trust_label"),
                        }
                        for e in ev
                    ],
                },
            )
        if u.path == "/api/waterfall":
            with _lock:
                hist = list(_state["history"])
            return self._json(200, calculate_waterfall(hist))
        if u.path == "/api/bursts":
            with _lock:
                ev = list(_state["events"])
                fs = _state["capture"].sample_rate_hz if _state["capture"] else 1
            bursts = [
                {
                    "id": e.id,
                    "i0": e.start_sample,
                    "i1": e.end_sample,
                    "trigger_sample": e.trigger_sample,
                    "t0_s": e.start_sample / fs,
                    "t1_s": e.end_sample / fs,
                    "duration_s": (e.end_sample - e.start_sample) / fs,
                    "peak": e.peak,
                    "rms": e.rms,
                    "trigger_type": e.trigger_type,
                    "event_type": e.event_type,
                    "bb_hz": e.center_frequency_bb_hz,
                    "trust_label": (e.trust or {}).get("trust_label"),
                }
                for e in ev
            ]
            return self._json(200, {"bursts": bursts})
        if u.path == "/api/load":
            qs = parse_qs(u.query)
            path = _iqcap_path(qs.get("path", [""])[0])
            if path is None:
                return self._json(400, {"error": "path_required"})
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
            path = _iqcap_path(str(body.get("path") or ""))
            if path is None:
                return self._json(400, {"error": "path_required"})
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
            with _lock:
                n_trig = len(_state["events"])
            an = analyze_capture(cap, sel, n_trigger_events=n_trig)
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
                port = str(cfg.get("port") or "").strip()
                if not port:
                    return self._json(400, {"error": "no_device"})
                cap = capture_cap16(
                    port=port,
                    samples=int(cfg.get("samples") or 16380),
                    rate_code=int(cfg.get("rate_code") if cfg.get("rate_code") is not None else 6),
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
        if u.path == "/api/trigger/configure":
            cond = _condition_from_cfg(body)
            prepost = PrePostConfig(
                pre_fraction=float(body.get("pre_fraction", 0.25)),
                post_fraction=float(body.get("post_fraction", 0.75)),
                event_window_samples=body.get("event_window_samples"),
            )
            if cond is None:
                _engine.disarm()
                _engine.condition = None
                return self._json(200, {"ok": True, "type": "OFF", "status": _engine.status()})
            _engine.configure(cond, prepost)
            if "timeout_s" in body:
                _engine.timeout_s = float(body["timeout_s"])
            return self._json(200, {"ok": True, "status": _engine.status()})
        if u.path == "/api/trigger/arm":
            if not _configured_port():
                return self._json(400, {"error": "no_device"})
            if _engine.condition is None:
                return self._json(400, {"error": "configure trigger first"})
            with _lock:
                if _state["arm_thread"] and _state["arm_thread"].is_alive():
                    return self._json(400, {"error": "already_arming"})
                _state["arm_stop"] = False
                _state["frozen"] = False
            _engine.arm()
            th = threading.Thread(target=_arm_loop, daemon=True)
            with _lock:
                _state["arm_thread"] = th
            th.start()
            return self._json(200, {"ok": True, "status": _engine.status()})
        if u.path == "/api/trigger/disarm":
            with _lock:
                _state["arm_stop"] = True
            return self._json(200, {"ok": True, "status": _engine.disarm()})
        if u.path == "/api/trigger/abort":
            with _lock:
                _state["arm_stop"] = True
            return self._json(200, {"ok": True, "status": _engine.abort()})
        if u.path == "/api/trigger/run":
            # Post-hoc on current capture (offline forensics)
            if _engine.condition is None:
                cfg = body if body.get("type") else {"type": "POWER", "threshold": 30}
                cond = _condition_from_cfg(cfg)
                if cond is None:
                    return self._json(400, {"error": "no_condition"})
                _engine.configure(
                    cond,
                    PrePostConfig(
                        pre_fraction=float(body.get("pre_fraction", 0.25)),
                        post_fraction=float(body.get("post_fraction", 0.75)),
                        event_window_samples=body.get("event_window_samples"),
                    ),
                )
            _engine.arm()
            t0 = time.time()
            ev = _run_trigger_on_current(clear=True)
            with _lock:
                _state["arm_timings"]["last_run_s"] = time.time() - t0
                if ev:
                    _state["selected_event_id"] = ev[0].id
            return self._json(
                200,
                {
                    "ok": True,
                    "n_events": len(ev),
                    "events": [e.to_dict() for e in ev],
                    "status": _engine.status(),
                },
            )
        if u.path == "/api/event/select":
            eid = body.get("id")
            with _lock:
                cap = _state["capture"]
                ev = next((e for e in _state["events"] if e.id == eid), None)
            if not cap or not ev:
                return self._json(404, {"error": "event_not_found"})
            sel = SelectionRange(cap.capture_id, ev.start_sample, ev.end_sample)
            with _lock:
                n_trig = len(_state["events"])
            an = analyze_capture(cap, sel, n_trigger_events=n_trig)
            with _lock:
                _state["selected_event_id"] = ev.id
                _state["selection"] = sel
                _state["analysis"] = an
            return self._json(200, {"ok": True, "event": ev.to_dict(), "selection": sel.to_dict()})
        if u.path == "/api/event/export":
            eid = body.get("id")
            with _lock:
                cap = _state["capture"]
                ev = next((e for e in _state["events"] if e.id == eid), None)
            if not cap or not ev:
                return self._json(404, {"error": "event_not_found"})
            EVIDENCE_P16.mkdir(parents=True, exist_ok=True)
            out = EVIDENCE_P16 / f"event_{eid[:8]}.iqcap"
            try:
                info = export_event_iqcap(cap, ev, out)
                return self._json(200, info)
            except Exception as e:  # noqa: BLE001
                return self._json(500, {"error": str(e)})
        return self._json(404, {"error": "not_found"})


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="0.0.0.0")
    ap.add_argument("--port", type=int, default=8746)
    ap.add_argument("--iqcap", type=Path, default=None)
    ap.add_argument("--rx-port", default="")
    args = ap.parse_args()
    STATIC.mkdir(parents=True, exist_ok=True)
    if args.rx_port:
        with _lock:
            _state["live_cfg"]["port"] = args.rx_port
    if args.iqcap is not None and args.iqcap.exists():
        _set_capture(load_iqcap(args.iqcap.resolve()), append_history=True)
        print("Loaded", args.iqcap)
    httpd = ThreadingHTTPServer((args.host, args.port), Handler)
    print(f"ESP32 IQ Analyzer  http://{args.host}:{args.port}/")
    print(f"Trusted BB ±{SOT.trusted_bb_hz/1e6:.0f} MHz (A-127); absolute RF UNKNOWN")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("stop")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
