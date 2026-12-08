#!/usr/bin/env python3
"""RX and TX product view. Research files stay behind /api/char."""
from __future__ import annotations

import argparse
import json
import re
import sys
import threading
import time
import urllib.error
import urllib.request
import zlib
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).resolve().parents[2]
ANALYZER = ROOT / "host" / "analyzer"
TOOLS = ROOT / "tools"
sys.path.insert(0, str(Path(__file__).resolve().parent))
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
from product_analysis import build_analysis, complex_spectrum, no_capture  # noqa: E402
from spectrum_trace import AVERAGE_COUNTS, SpectrumTrace  # noqa: E402
from trigger.conditions import BandTrigger, IqTrigger, PeakTrigger, PowerTrigger  # noqa: E402
from trigger.engine import PrePostConfig, TriggerEngine  # noqa: E402
from trigger.forensics import export_event_iqcap  # noqa: E402
from product_serial import (  # noqa: E402
    TONE_HZ,
    ProductSerial,
    check_iq10,
    decode_iq10_b64,
    parse_kv,
    tone_iq10,
)

STATIC = Path(__file__).resolve().parent / "static"
EVIDENCE_LIVE = ROOT / "docs" / "evidence" / "phase15" / "live"
EVIDENCE_P16 = ROOT / "docs" / "evidence" / "phase16" / "live"
# Lab names from A-2026-174. The ACM index is not an identity.
LAB_USB_SERIAL = {
    "54CE026242": ".88",
    "54CE025095": ".89",
}


def _product_firmware() -> str:
    text = (ROOT / "esp-iq" / "ProjectConfig.h").read_text(encoding="utf-8")
    found = re.search(r'#define\s+FW_VERSION\s+"([^"]+)"', text)
    if not found:
        raise RuntimeError("FW_VERSION missing")
    return found.group(1)


EXPECTED_FW = _product_firmware()

_lock = threading.Lock()
_serial_lock = threading.Lock()
_link: dict = {
    "conn": None,
    "port": "",
    "identity": None,
    "last_tx": None,
    "last_capture": None,
    "loopbacks": [],
    "product_view": None,
}
_open_ports: dict[str, ProductSerial] = {}
_loop_abort = threading.Event()
OFF_DC_HZ = 200_000.0
TONE_TOL_HZ = 50_000.0
LOOP_SAMPLES = 16380
LOOP_RATE_CODE = 6
LOOP_RX_LABEL_MHZ = 2412
# Product IQ CFG labels that are Wi-Fi channels 1..13. Not a measured carrier.
WIFI_CHANNEL_MHZ = {2407 + 5 * channel: channel for channel in range(1, 14)}


def _wifi_channel(mhz: int) -> int | None:
    """Nominal Wi-Fi label for a command frequency. Not a measured carrier."""
    if mhz == 2484:
        return 14
    if 2412 <= mhz <= 2472 and (mhz - 2412) % 5 == 0:
        return 1 + (mhz - 2412) // 5
    return None


def downconversion_command(mhz: int | None = None) -> dict:
    label = LOOP_RX_LABEL_MHZ if mhz is None else int(mhz)
    return {
        "command_label_mhz": label,
        "wifi_channel": _wifi_channel(label),
        "sent_as": "IQ CFG frequency label, then CAP16",
        "absolute_rf": "UNKNOWN",
    }
LOOP_EVIDENCE = ROOT / "docs" / "evidence" / "loopback-web" / "latest.json"
_LIMITS = {
    "baseband": "Trusted BB ±5 MHz on an analyzed window (A-2026-127)",
    "absolute_rf": "UNKNOWN",
    "power_dbm": "UNKNOWN",
    "eirp": "UNKNOWN",
    "phy": "NOT_PROVEN",
}
_engine = TriggerEngine()
_trace = SpectrumTrace()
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


def check_device(port: str) -> dict:
    """Open the USB serial once and read the boot banner.

    Opening the port restarts that board. A port that is already open
    keeps its banner. The expected version is the product tree, not a
    measurement.
    """
    known = {row["port"]: row for row in list_devices()}
    if port not in known:
        raise ValueError("no_device")
    base = known[port]
    try:
        with _serial_lock:
            _session(port)
            ident = dict(_link.get("identity") or {})
    except TimeoutError:
        return {
            "port": port,
            "usb_serial": base["usb_serial"],
            "name": base["name"],
            "firmware": None,
            "expected_firmware": EXPECTED_FW,
            "match": False,
            "replied": False,
            "error": "no reply",
        }
    firmware = ident.get("firmware") or "not reported"
    return {
        "port": port,
        "usb_serial": ident.get("usb_serial") or base["usb_serial"],
        "name": ident.get("name") or base["name"],
        "firmware": firmware,
        "expected_firmware": EXPECTED_FW,
        "match": firmware == EXPECTED_FW,
        "replied": True,
        "ip": ident.get("ip") or "not reported",
        "mdns": ident.get("mdns") or "not reported",
    }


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


def _identity_for(port: str) -> dict:
    serial = _usb_serial(Path(port))
    base = {
        "port": port,
        "usb_serial": serial,
        "name": LAB_USB_SERIAL.get(serial, "unbekannt") if serial else "unbekannt",
        "firmware": "not reported",
        "ip": "not reported",
        "mdns": "not reported",
        "image_sha256": "not reported by the device",
        "mac": "not reported by serial status",
    }
    return base


def _close_port_locked(port: str) -> None:
    """Caller holds _serial_lock."""
    conn = _open_ports.pop(port, None)
    if conn is None and _link.get("port") == port:
        conn = _link.get("conn")
    if conn is not None:
        try:
            conn.close()
        except Exception:
            pass
    if _link.get("port") == port:
        _link["conn"] = None
        _link["port"] = ""


def _session(port: str, *, keep_others: bool = False) -> ProductSerial:
    """Caller holds _serial_lock.

    The ordinary product path closes every other port. A loopback passes
    keep_others so the transmitter stays open while the receiver is opened.
    Opening a port still resets that board.
    """
    if not keep_others:
        for other in list(_open_ports):
            if other != port:
                _close_port_locked(other)
        if _link.get("conn") is not None and _link.get("port") not in ("", port):
            try:
                _link["conn"].close()
            except Exception:
                pass
            _link["conn"] = None
            _link["port"] = ""
    if port in _open_ports:
        _link["conn"] = _open_ports[port]
        _link["port"] = port
        return _open_ports[port]
    sys.stderr.write(f"[analyzer-web] open {port}\n")
    sys.stderr.flush()
    opened = ProductSerial(port)
    ident = _identity_for(port)
    ident.update(opened.identity)
    _open_ports[port] = opened
    _link["conn"] = opened
    _link["port"] = port
    _link["identity"] = ident
    return opened


def strongest_off_dc(freqs, magnitudes, min_hz: float = OFF_DC_HZ):
    """Strongest FFT bin outside the DC neighbourhood. None if there is no such bin."""
    best = None
    for freq, mag in zip(freqs, magnitudes):
        freq = float(freq)
        mag = float(mag)
        if abs(freq) < min_hz:
            continue
        if best is None or mag > best[1]:
            best = (freq, mag)
    return best


def measured_spectrum(samples, sample_rate_hz: int) -> dict:
    """FFT of received I/Q samples. One implementation, shared with the views."""
    return complex_spectrum(samples, sample_rate_hz, min_hz=OFF_DC_HZ)


def loopback_verdict(*, started: bool, capture_ok: bool, crc_ok: bool, peak_hz: float | None) -> str:
    """One direction. TX start alone is not a pass."""
    if not started or not capture_ok or not crc_ok or peak_hz is None:
        return "FAIL"
    if abs(peak_hz) < OFF_DC_HZ:
        return "FAIL"
    if abs(peak_hz - float(TONE_HZ)) <= TONE_TOL_HZ:
        return "PASS"
    return "FAIL"


def _remember_tx(lines: list[str], extra: dict | None = None) -> dict:
    last = lines[-1] if lines else ""
    row = {
        "lines": lines,
        "last": last,
        "fields": parse_kv(last),
        "ok": bool(last) and not last.startswith("ERR"),
        "freq_abs": "UNKNOWN",
        "power_dbm": "UNKNOWN",
    }
    if extra:
        row.update(extra)
    _link["last_tx"] = row
    return row


def _remember_capture(cap) -> None:
    _link["last_capture"] = {
        "capture_id": cap.capture_id,
        "timestamp_utc": cap.timestamp_utc,
        "sample_count": cap.sample_count,
        "sample_rate_hz": cap.sample_rate_hz,
        "rate_code": cap.rate_code,
        "rf_label_mhz": cap.lo_programmed_mhz,
        "payload_crc32": cap.payload_crc32,
        "freq_abs": "UNKNOWN",
    }


def evidence_view() -> dict:
    return {
        "identity": _link["identity"],
        "last_tx": _link["last_tx"],
        "last_capture": _link["last_capture"],
        "loopbacks": [_public_loop(row) for row in _link.get("loopbacks") or []],
        "limits": dict(_LIMITS),
        "connected_port": _link["port"] or None,
    }


def _public_loop(row: dict) -> dict:
    """Evidence keeps the measured spectrum and drops the decimated IQ scatter."""
    return {key: value for key, value in row.items() if key != "iq"}


def _load_stored_loops() -> None:
    if not LOOP_EVIDENCE.is_file():
        return
    try:
        runs = json.loads(LOOP_EVIDENCE.read_text()).get("runs") or []
    except (OSError, json.JSONDecodeError):
        return
    if isinstance(runs, list):
        _link["loopbacks"] = [row for row in runs if isinstance(row, dict)]


_load_stored_loops()


def _lean_loop(row: dict) -> dict:
    """Disk record. The IQ arrays stay in the iqcap; the spectrum stays here."""
    out = {key: value for key, value in row.items() if key != "iq"}
    return out


def _store_loop(summary: dict) -> None:
    direction = summary.get("direction")
    LOOP_EVIDENCE.parent.mkdir(parents=True, exist_ok=True)
    previous = []
    if LOOP_EVIDENCE.exists():
        try:
            previous = json.loads(LOOP_EVIDENCE.read_text()).get("runs") or []
        except (OSError, json.JSONDecodeError):
            previous = []
    prior = next((row for row in previous if row.get("direction") == direction), None)
    if prior and prior.get("verdict") == "PASS" and summary.get("verdict") != "PASS":
        return
    kept = [row for row in _link.get("loopbacks") or [] if row.get("direction") != direction]
    kept.append(summary)
    _link["loopbacks"] = kept
    runs = [_lean_loop(row) for row in previous if row.get("direction") != direction]
    runs.append(_lean_loop(summary))
    LOOP_EVIDENCE.write_text(json.dumps({"runs": runs, "limits": dict(_LIMITS)}, indent=2) + "\n")


def _sta_http(ip: str) -> int:
    """HTTP status of the device page. 0 means no response. Does not open USB."""
    if not ip or ip == "not reported":
        return 0
    try:
        with urllib.request.urlopen(f"http://{ip}/", timeout=5) as resp:
            resp.read(64)
            return int(resp.status)
    except urllib.error.HTTPError as exc:
        return int(exc.code)
    except Exception:
        return 0


def run_loopback(tx_port: str, rx_port: str) -> dict:
    """One direction. Caller does not hold the serial lock.

    Both ports stay open. TX STOP runs even when the capture fails, and
    TX RADIO restore follows it. Closing USB is not the recovery path.
    A started transmitter without a CRC-valid capture is FAIL.
    """
    _loop_abort.clear()
    tx_ident = _identity_for(tx_port)
    rx_ident = _identity_for(rx_port)
    started = False
    start_line = ""
    stop_line = ""
    restore_line = ""
    wifich_line = ""
    cap = None
    error = ""
    tone_crc = 0
    with _serial_lock:
        tx = None
        try:
            for other in list(_open_ports):
                if other not in (tx_port, rx_port):
                    _close_port_locked(other)
            tx = _session(tx_port, keep_others=True)
            rx = _session(rx_port, keep_others=True)
            tx_ident = _identity_for(tx_port)
            tx_ident.update(tx.identity)
            rx_ident = _identity_for(rx_port)
            rx_ident.update(rx.identity)
            if _loop_abort.is_set():
                raise RuntimeError("aborted")
            cfg = tx.command("TX CONFIG 1 40", 12.0)
            if str(cfg).startswith("ERR"):
                raise RuntimeError(cfg)
            raw, tone_crc = tone_iq10()
            loaded = tx.load_iq10(raw)
            if not any(str(line).startswith("LOADED") for line in loaded):
                raise RuntimeError(loaded[-1] if loaded else "load failed")
            released = tx.command("TX RADIO release free", 12.0)
            if str(released).startswith("ERR"):
                raise RuntimeError(released)
            if _loop_abort.is_set():
                raise RuntimeError("aborted")
            start_line = tx.command("TX START", 45.0)
            started = str(start_line).startswith("STARTED")
            if not started:
                raise RuntimeError(start_line or "start failed")
            if _loop_abort.is_set():
                raise RuntimeError("aborted")
            cap = capture_cap16(
                port=rx_port,
                samples=LOOP_SAMPLES,
                rate_code=LOOP_RATE_CODE,
                lo_mhz=LOOP_RX_LABEL_MHZ,
                rx=rx,
            )
        except Exception as exc:  # noqa: BLE001
            error = str(exc)
        finally:
            if tx is not None:
                try:
                    stop_line = tx.command("TX STOP", 25.0)
                except Exception as exc:  # noqa: BLE001
                    stop_line = f"ERR stop {exc}"
                try:
                    restore_line = tx.command("TX RADIO restore", 25.0)
                except Exception as exc:  # noqa: BLE001
                    restore_line = f"ERR restore {exc}"
                try:
                    wifich_line = tx.command("WIFICH", 8.0)
                except Exception as exc:  # noqa: BLE001
                    wifich_line = f"ERR wifich {exc}"
    capture_ok = (
        cap is not None
        and bool(getattr(cap, "valid", False))
        and cap.sample_count == LOOP_SAMPLES
        and int(cap.sample_rate_hz) == 16_000_000
        and not error
    )
    crc_ok = bool(capture_ok and cap.payload_crc32 and len(str(cap.payload_crc32)) == 8)
    peak = None
    spectrum = None
    measured = None
    iq = None
    if capture_ok:
        _remember_capture(cap)
        try:
            measured = measured_spectrum(cap.z, cap.sample_rate_hz)
        except ValueError as exc:
            error = str(exc)
            capture_ok = False
            crc_ok = False
        else:
            peak = (measured["peak_bb_hz"], measured["peak_relative_db"])
            analysis = analyze_capture(cap)
            spectrum = dict(analysis["spectrum"])
            spectrum.pop("absolute_peak", None)
            spectrum.update(
                {
                    "frequencies_bb_hz": measured["frequencies_bb_hz"],
                    "magnitude_dbfs": measured["magnitude_dbfs"],
                    "peak_bb_hz": measured["peak_bb_hz"],
                    "peak_dbfs": measured["peak_relative_db"],
                    "peak_bin": measured["peak_bin"],
                    "peak_bin_shifted": measured["peak_bin_shifted"],
                    "fft_size": measured["fft_size"],
                    "frequency_resolution_hz": measured["frequency_resolution_hz"],
                    "window": measured["window"],
                    "sample_rate_hz": measured["sample_rate_hz"],
                    "axis_note": (
                        "Baseband frequency. Absolute RF UNKNOWN. "
                        "Relative dB is the normalized FFT, not dBm."
                    ),
                }
            )
            overlays = [item for item in spectrum.get("overlays") or [] if item.get("kind") != "peak"]
            overlays.append(
                {
                    "kind": "peak",
                    "bb_start_hz": measured["peak_bb_hz"],
                    "bb_stop_hz": measured["peak_bb_hz"],
                }
            )
            spectrum["overlays"] = overlays
            axis = dict(spectrum.get("frequency_axis") or {})
            axis["absolute_rf_hz"] = "UNKNOWN"
            axis["display"] = "baseband MHz"
            spectrum["frequency_axis"] = axis
            scatter = analysis.get("constellation") or {}
            iq = {
                "i": scatter.get("i") or [],
                "q": scatter.get("q") or [],
                "view": "relative baseband IQ from the CAP16 samples",
            }
            try:
                LOOP_EVIDENCE.parent.mkdir(parents=True, exist_ok=True)
                stem = f"{tx_ident.get('name', 'tx')}-to-{rx_ident.get('name', 'rx')}".replace(".", "")
                capture_to_iqcap(cap, LOOP_EVIDENCE.parent / f"{stem}.iqcap")
            except Exception as exc:  # noqa: BLE001
                sys.stderr.write(f"[analyzer-web] loopback evidence: {exc}\n")
    restore_kv = parse_kv(restore_line)
    sta_ip = restore_kv.get("ip") or ""
    http_status = _sta_http(sta_ip)
    radio_restore = (
        restore_line.startswith("OK ")
        and restore_kv.get("radio_owner") == "hub"
        and restore_kv.get("wifi") == "up"
        and wifich_line.startswith("WIFICH ")
        and parse_kv(wifich_line).get("ok") == "1"
        and http_status == 200
    )
    peak_hz = None if peak is None else peak[0]
    verdict = loopback_verdict(
        started=started,
        capture_ok=capture_ok,
        crc_ok=crc_ok,
        peak_hz=peak_hz,
    )
    summary = {
        "timestamp_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "direction": f"{tx_ident.get('name')} TX → {rx_ident.get('name')} RX",
        "verdict": verdict,
        "error": error,
        "tx": {
            "device": tx_ident.get("name"),
            "usb_serial": tx_ident.get("usb_serial"),
            "port": tx_port,
            "channel_label": 1,
            "fs_hz": 40_000_000,
            "waveform": "IQ10 host tone",
            "tone_hz_in_words": TONE_HZ,
            "sample_count": 2560,
            "amplitude_counts": 400,
            "tone_crc32": f"{tone_crc:08x}",
            "nco_clear": "forced",
            "started": started,
            "start": start_line,
            "stop": stop_line,
            "state_after_stop": parse_kv(stop_line).get("state"),
            "restore": restore_line,
            "wifich": wifich_line,
            "sta_ip": sta_ip,
            "http_status": http_status,
            "radio_restore": "PASS" if radio_restore else "FAIL",
        },
        "rx": {
            "device": rx_ident.get("name"),
            "usb_serial": rx_ident.get("usb_serial"),
            "port": rx_port,
            "fs_hz": None if cap is None else cap.sample_rate_hz,
            "sample_count": None if cap is None else cap.sample_count,
            "rate_code": LOOP_RATE_CODE,
            "rf_label_mhz": LOOP_RX_LABEL_MHZ,
            "crc32": None if cap is None else cap.payload_crc32,
            "capture_id": None if cap is None else cap.capture_id,
            "valid": bool(capture_ok),
        },
        "measurement": {
            "peak_bb_hz": peak_hz,
            "peak_relative_db": None if measured is None else measured["peak_relative_db"],
            "peak_bin": None if measured is None else measured["peak_bin"],
            "peak_bin_shifted": None if measured is None else measured["peak_bin_shifted"],
            "peak_source": "strongest FFT bin with |f| >= 200 kHz, from the CAP16 samples",
            "tone_window_hz": TONE_TOL_HZ,
            "fft_size": None if measured is None else measured["fft_size"],
            "window": None if measured is None else measured["window"],
            "frequency_resolution_hz": None if measured is None else measured["frequency_resolution_hz"],
        },
        "limits": dict(_LIMITS),
        "spectrum": spectrum,
        "iq": iq,
    }
    _store_loop(summary)
    return summary


def _public_fft(measured: dict) -> dict:
    """The browser analysis keeps the dB FFT. Linear power stays on the trace."""
    return {key: value for key, value in measured.items() if key != "power"}


def spectrum_acquire(
    port: str,
    samples: int,
    rate_code: int,
    trace_mode: str = "normal",
    averages: int = 8,
    label_mhz: int = LOOP_RX_LABEL_MHZ,
) -> dict:
    """One product CAP16, then one AnalysisResult. The spectrum curve is the trace.

    Constellation and I/Q stay this capture. Center and span are not arguments.
    The command label is not a measured carrier.
    """
    if rate_code not in SOT.sample_rates_hz:
        raise ValueError("rate")
    if samples < 256 or samples > 16380:
        raise ValueError("points")
    label_mhz = int(label_mhz)
    if label_mhz not in WIFI_CHANNEL_MHZ:
        raise ValueError("channel")
    with _serial_lock:
        cap = capture_cap16(
            port=port,
            samples=samples,
            rate_code=rate_code,
            lo_mhz=label_mhz,
            rx=_session(port),
        )
        _remember_capture(cap)
    if not cap.valid or cap.sample_count != samples or not cap.payload_crc32:
        raise RuntimeError("capture")
    analysis = build_analysis(cap)
    measured = dict(analysis["fft"])
    measured["tune_label_mhz"] = label_mhz
    with _lock:
        _trace.configure(trace_mode, averages)
        traced = _trace.push(measured)
    ident = _identity_for(port)
    live = _link.get("identity") or {}
    if live.get("port") == port:
        ident.update(live)
    peak_hz = traced["peak_bb_hz"]
    spectrum = {
        "frequencies_bb_hz": traced["frequencies_bb_hz"],
        "magnitude_dbfs": traced["magnitude_dbfs"],
        "peak_bb_hz": peak_hz,
        "peak_dbfs": traced["peak_relative_db"],
        "sample_rate_hz": traced["sample_rate_hz"],
        "fft_size": traced["fft_size"],
        "window": traced["window"],
        "frequency_resolution_hz": traced["frequency_resolution_hz"],
        "overlays": [{"kind": "peak", "bb_start_hz": peak_hz, "bb_stop_hz": peak_hz}],
        "axis_note": (
            "Baseband frequency. Absolute RF UNKNOWN. "
            "Relative dB is this spectrum trace, not dBm. " + traced["definition"]
        ),
        "frequency_axis": {
            "bb_lower_hz": -traced["sample_rate_hz"] / 2,
            "bb_upper_hz": traced["sample_rate_hz"] / 2,
            "absolute_rf_hz": "UNKNOWN",
            "display": "baseband MHz",
        },
    }
    public = dict(analysis)
    public_fft = _public_fft(measured)
    public["fft"] = public_fft
    public["magnitude_db"] = public_fft["magnitude_dbfs"]
    public["i_spectrum"] = _public_fft(analysis["i_spectrum"]) if "power" in analysis["i_spectrum"] else analysis["i_spectrum"]
    public["q_spectrum"] = _public_fft(analysis["q_spectrum"]) if "power" in analysis["q_spectrum"] else analysis["q_spectrum"]
    analysis = public
    payload = {
        "state": "COMPLETE",
        "rx": {
            "device": ident.get("name"),
            "usb_serial": ident.get("usb_serial"),
            "port": port,
            "capture": "CAP16",
            "sample_count": cap.sample_count,
            "fs_hz": cap.sample_rate_hz,
            "rate_code": rate_code,
            "crc32": cap.payload_crc32,
            "crc": "OK",
            "capture_id": cap.capture_id,
            "valid": True,
        },
        "measurement": {
            "peak_bb_hz": peak_hz,
            "peak_relative_db": traced["peak_relative_db"],
            "peak_bin": traced["peak_bin"],
            "peak_bin_shifted": traced["peak_bin_shifted"],
            "peak_source": "strongest off-DC bin of the displayed spectrum trace",
            "fft_size": traced["fft_size"],
            "window": traced["window"],
            "frequency_resolution_hz": traced["frequency_resolution_hz"],
        },
        "capture_peak": {
            "peak_bb_hz": measured["peak_bb_hz"],
            "peak_relative_db": measured["peak_relative_db"],
            "peak_bin": measured["peak_bin"],
            "peak_source": "strongest off-DC bin of this capture, before the spectrum trace",
        },
        "trace": {
            "mode": traced["mode"],
            "count": traced["count"],
            "target": traced["target"],
            "axis_reset": traced["axis_reset"],
            "definition": traced["definition"],
            "tune_label_mhz": traced.get("tune_label_mhz"),
            "iq_filter": "NOT_IMPLEMENTED",
            "display_vbw": "DISPLAY_ONLY",
        },
        "spectrum": spectrum,
        "analysis": analysis,
        "limits": dict(_LIMITS),
        "command_label_mhz": cap.lo_programmed_mhz,
        "downconversion": downconversion_command(cap.lo_programmed_mhz),
    }
    _link["product_view"] = payload
    return payload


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
            with _serial_lock:
                cap = capture_cap16(
                    port=port,
                    samples=int(cfg.get("samples") or 16380),
                    rate_code=int(cfg.get("rate_code") if cfg.get("rate_code") is not None else 6),
                    lo_mhz=cfg.get("lo_mhz"),
                    rx=_session(port),
                )
                _remember_capture(cap)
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

    def setup(self):
        super().setup()
        # Idle browser sockets must not sit forever. Serial work does not read this socket.
        self.connection.settimeout(180)

    def log_message(self, fmt: str, *args) -> None:
        sys.stderr.write("[analyzer-web] " + (fmt % args) + "\n")

    def end_headers(self) -> None:
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def _json(self, code: int, obj: dict) -> None:
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _port(self, body: dict) -> str:
        return str(body.get("port") or "").strip()

    def _tx_status(self, port: str):
        if not port:
            return self._json(400, {"error": "no_device"})
        try:
            with _serial_lock:
                line = _session(port).command("TX STATUS", 12.0)
                row = _remember_tx([line])
                row["identity"] = dict(_link["identity"] or {})
            return self._json(200, row)
        except Exception as e:  # noqa: BLE001
            return self._json(500, {"error": str(e), "freq_abs": "UNKNOWN", "power_dbm": "UNKNOWN"})

    def _tx_config(self, body: dict):
        port = self._port(body)
        if not port:
            return self._json(400, {"error": "no_device"})
        try:
            channel = int(body.get("channel"))
            rate = int(body.get("rate_msps"))
        except (TypeError, ValueError):
            return self._json(400, {"error": "cfg"})
        if channel < 1 or channel > 13:
            return self._json(400, {"error": "channel", "freq_abs": "UNKNOWN", "power_dbm": "UNKNOWN"})
        try:
            with _serial_lock:
                line = _session(port).command(f"TX CONFIG {channel} {rate}", 12.0)
                row = _remember_tx([line], {"channel_label": channel, "rate_msps": rate})
                row["identity"] = dict(_link["identity"] or {})
            return self._json(200, row)
        except Exception as e:  # noqa: BLE001
            return self._json(500, {"error": str(e), "freq_abs": "UNKNOWN", "power_dbm": "UNKNOWN"})

    def _tx_load(self, body: dict):
        port = self._port(body)
        if not port:
            return self._json(400, {"error": "no_device"})
        kind = str(body.get("waveform") or "tone")
        try:
            if kind == "tone":
                n = int(body.get("samples") or 2560)
                amp = int(body.get("amplitude") if body.get("amplitude") is not None else 400)
                tone_hz = int(body.get("tone_hz") or TONE_HZ)
                if tone_hz <= 0 or tone_hz >= 20_000_000:
                    return self._json(400, {"error": "tone_hz"})
                raw, crc = tone_iq10(n, amp, tone_hz)
                extra = {
                    "waveform": "host_iq10_tone",
                    "tone_hz_in_iq": tone_hz,
                    "fs_hz": 40_000_000,
                    "amplitude_counts": amp,
                    "n": n,
                    "crc32": f"{crc:08x}",
                    "note": f"{tone_hz} Hz is the tone in the IQ10 words at 40 MS/s, not absolute RF",
                }
            elif kind == "file":
                raw = decode_iq10_b64(str(body.get("iq10_b64") or ""))
                n = len(raw) // 4
                crc = zlib.crc32(raw) & 0xFFFFFFFF
                extra = {
                    "waveform": "host_iq10_file",
                    "n": n,
                    "crc32": f"{crc:08x}",
                    "note": "Loaded IQ10 words. No frequency or power is inferred.",
                }
            else:
                return self._json(400, {"error": "waveform"})
            check_iq10(raw)
        except ValueError as e:
            return self._json(400, {"error": str(e), "freq_abs": "UNKNOWN", "power_dbm": "UNKNOWN"})
        try:
            with _serial_lock:
                lines = _session(port).load_iq10(raw)
                row = _remember_tx(lines, extra)
                row["identity"] = dict(_link["identity"] or {})
            return self._json(200, row)
        except Exception as e:  # noqa: BLE001
            return self._json(500, {"error": str(e), "freq_abs": "UNKNOWN", "power_dbm": "UNKNOWN"})

    def _close_session(self, port: str):
        if not port:
            return self._json(400, {"error": "no_device"})
        _loop_abort.set()
        with _serial_lock:
            _close_port_locked(port)
        return self._json(200, {"ok": True, "closed": True})

    def _loopback_run(self, body: dict):
        tx_port = str(body.get("tx_port") or "").strip()
        rx_port = str(body.get("rx_port") or "").strip()
        waveform = str(body.get("waveform") or "tone")
        if not tx_port:
            return self._json(400, {"error": "no_tx_device", "verdict": "FAIL", "limits": dict(_LIMITS)})
        if not rx_port:
            return self._json(400, {"error": "no_rx_device", "verdict": "FAIL", "limits": dict(_LIMITS)})
        if tx_port == rx_port:
            return self._json(400, {"error": "tx_equals_rx", "verdict": "FAIL", "limits": dict(_LIMITS)})
        if waveform != "tone":
            return self._json(400, {"error": "invalid_waveform", "verdict": "FAIL", "limits": dict(_LIMITS)})
        if body.get("wifi_free") is not True:
            return self._json(
                400,
                {
                    "error": "wifi_policy",
                    "verdict": "FAIL",
                    "detail": "IQ playback needs the station released. The checkbox stays off, so Wi-Fi was not touched.",
                    "limits": dict(_LIMITS),
                },
            )
        return self._json(200, run_loopback(tx_port, rx_port))

    def _tx_simple(self, body: dict, command: str, timeout_s: float):
        port = self._port(body)
        if not port:
            return self._json(400, {"error": "no_device"})
        try:
            with _serial_lock:
                line = _session(port).command(command, timeout_s)
                row = _remember_tx([line], {"command": command})
                row["identity"] = dict(_link["identity"] or {})
            return self._json(200, row)
        except Exception as e:  # noqa: BLE001
            return self._json(500, {"error": str(e), "freq_abs": "UNKNOWN", "power_dbm": "UNKNOWN"})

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
            return self._json(
                200,
                {
                    "devices": list_devices(),
                    "expected_firmware": EXPECTED_FW,
                    "downconversion": downconversion_command(),
                },
            )
        if u.path == "/api/evidence":
            return self._json(200, evidence_view())
        if u.path == "/api/tx/status":
            qs = parse_qs(u.query)
            port = (qs.get("port") or [""])[0].strip()
            return self._tx_status(port)
        if u.path == "/api/health":
            return self._json(
                200,
                {
                    "ok": True,
                    "surface": "rx_tx",
                    "mode": "product",
                    "loopback": "one_direction",
                    "absolute_rf": "UNKNOWN",
                    "power_dbm": "UNKNOWN",
                    "phy": "NOT_PROVEN",
                    "expected_firmware": EXPECTED_FW,
                    "downconversion": downconversion_command(),
                    "trusted_bb_mhz": SOT.trusted_bb_hz / 1e6,
                    "saturation_rms": SOT.saturation_rms,
                    "trigger_state": _engine.state.value,
                    "views": "one capture; spectrum, constellation, iq",
                },
            )
        if u.path == "/api/product/analysis":
            return self._json(200, _link.get("product_view") or no_capture())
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
                with _serial_lock:
                    cap = capture_cap16(
                        port=port,
                        samples=int(cfg.get("samples") or 16380),
                        rate_code=int(cfg.get("rate_code") if cfg.get("rate_code") is not None else 6),
                        lo_mhz=cfg.get("lo_mhz"),
                        rx=_session(port),
                    )
                    _remember_capture(cap)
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
        if u.path == "/api/tx/config":
            return self._tx_config(body)
        if u.path == "/api/tx/load":
            return self._tx_load(body)
        if u.path == "/api/tx/release":
            command = "TX RADIO release free" if body.get("wifi_free") is True else "TX RADIO release keep"
            return self._tx_simple(body, command, 12.0)
        if u.path == "/api/tx/start":
            return self._tx_simple(body, "TX START", 45.0)
        if u.path == "/api/tx/stop":
            return self._tx_simple(body, "TX STOP", 25.0)
        if u.path == "/api/tx/restore":
            return self._tx_simple(body, "TX RADIO restore", 25.0)
        if u.path == "/api/session/close":
            return self._close_session(self._port(body))
        if u.path == "/api/device/check":
            port = self._port(body)
            if not port:
                return self._json(400, {"error": "no_device", "replied": False, "expected_firmware": EXPECTED_FW})
            try:
                return self._json(200, check_device(port))
            except ValueError as exc:
                return self._json(400, {"error": str(exc), "replied": False, "expected_firmware": EXPECTED_FW})
            except Exception as exc:  # noqa: BLE001
                return self._json(500, {"error": str(exc), "replied": False, "expected_firmware": EXPECTED_FW})
        if u.path == "/api/trace/clear":
            with _lock:
                _trace.clear()
                row = _trace.status()
            return self._json(200, {"ok": True, "trace": row})
        if u.path == "/api/spectrum/acquire":
            port = self._port(body)
            if not port:
                return self._json(400, {"error": "no_device", "state": "ERROR"})
            try:
                samples = int(body.get("samples") or 16380)
                rate_code = int(body.get("rate_code") if body.get("rate_code") is not None else 6)
                averages = int(body.get("averages") or 8)
            except (TypeError, ValueError):
                return self._json(400, {"error": "points", "state": "ERROR"})
            trace_mode = str(body.get("trace_mode") or "normal")
            if averages not in AVERAGE_COUNTS:
                return self._json(400, {"error": "averages", "state": "ERROR"})
            try:
                label_mhz = int(body.get("label_mhz") if body.get("label_mhz") is not None else LOOP_RX_LABEL_MHZ)
            except (TypeError, ValueError):
                return self._json(400, {"error": "channel", "state": "ERROR"})
            if label_mhz not in WIFI_CHANNEL_MHZ:
                return self._json(400, {"error": "channel", "state": "ERROR", "absolute_rf": "UNKNOWN"})
            try:
                return self._json(200, spectrum_acquire(port, samples, rate_code, trace_mode, averages, label_mhz))
            except ValueError as exc:
                return self._json(400, {"error": str(exc), "state": "ERROR"})
            except Exception as exc:  # noqa: BLE001
                sys.stderr.write(f"[analyzer-web] acquire failed: {exc}\n")
                return self._json(500, {"error": str(exc), "state": "ERROR", "limits": dict(_LIMITS)})
        if u.path == "/api/loopback/run":
            return self._loopback_run(body)
        if u.path == "/api/loopback/abort":
            _loop_abort.set()
            return self._json(200, {"ok": True, "stopping": True})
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
