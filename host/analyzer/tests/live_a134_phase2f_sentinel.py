#!/usr/bin/env python3
"""A-2026-134 Phase 2f — CAP16 burst-loop Sentinel → RF ENERGY EVENT → CAP16 forensics.

FACT (Phase15/16/2e): there is no true continuous IQ dump to host. "Sentinel" here is a
dense SerialLab CAP16 burst-loop with Phase2e constant-rail rejection and relative
band-energy detection (Phase16 BandTrigger pattern). The detecting CAP16 is the
high-rate snapshot associated with the event.

Modes:
  baseline   idle Sentinel noise/band stats
  synthetic  controlled .89 CW → detect → trusted CAP16
  aqara      WXKG CH11 press trials (only after synthetic PASS)
  all        baseline + synthetic (+ aqara if --aqara and synthetic PASS)
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
import threading
import time
import urllib.request
import zlib
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import serial

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "host/analyzer")]

from iqviz import decode_cap16, spectrum  # noqa: E402
from nco_iq_loopback import NcoIqTx, tone_iq10  # noqa: E402

OUT = ROOT / "docs/evidence/phase18-a134-slzb-iq/phase2f"
RX_PORT = "/dev/ttyACM0"
TX_PORT = "/dev/ttyACM2"
RATE_HZ = {0: 80e6, 1: 40e6, 6: 16e6}
SAT_RMS = 170.0
STICKY_SHA_PREFIX = "19d396bc65ffecf8"
IOB = "http://192.168.178.113:8087"
WXKG_ACTION = "zigbee.0.00158d000af29d9b.action"
WXKG_LQI = "zigbee.0.00158d000af29d9b.link_quality"
ZIGBEE_NATIVE = "system.adapter.zigbee.0"


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S.%fZ")


def ensure() -> None:
    for s in ("raw", "summaries", "scripts", "events"):
        (OUT / s).mkdir(parents=True, exist_ok=True)


class SentinelRx:
    """SerialLab CAP16 client that tolerates already-booted hubs (Phase2e pattern)."""

    def __init__(self, port: str = RX_PORT, boot_timeout: float = 90.0):
        self.port = port
        self.ser = serial.Serial()
        self.ser.port = port
        self.ser.baudrate = 115200
        self.ser.timeout = 0.5
        self.ser.write_timeout = 5
        self.ser.dsrdtr = False
        self.ser.rtscts = False
        self.ser.dtr = False
        self.ser.rts = False
        self.ser.open()
        try:
            self.ser.setDTR(False)
            self.ser.setRTS(False)
        except Exception:
            pass
        self._wait_ready(boot_timeout)

    def close(self) -> None:
        try:
            self.ser.close()
        except Exception:
            pass

    def _readline(self, timeout: float = 8.0) -> str:
        raw = b""
        t0 = time.time()
        while time.time() - t0 < timeout:
            c = self.ser.read(1)
            if not c:
                continue
            raw += c
            if raw.endswith(b"\n"):
                break
        return raw.decode("utf-8", "replace").strip()

    def _wait_ready(self, boot_timeout: float) -> None:
        self.ser.reset_input_buffer()
        self.ser.write(b"IQ CFG 64 6 2412\n")
        line = self._readline(2.0)
        if line.startswith("OK") or line.startswith("ERR"):
            self.ser.reset_input_buffer()
            return
        boot = (line + "\n").encode() if line else b""
        t0 = time.time()
        while time.time() - t0 < boot_timeout:
            chunk = self.ser.read(4096)
            if chunk:
                boot += chunk
            if b"SerialLab ready" in boot or b"[SYS] state=ready" in boot:
                time.sleep(1.0)
                self.ser.reset_input_buffer()
                for _ in range(12):
                    self.ser.write(b"IQ CFG 64 6 2412\n")
                    conf = self._readline(2.5)
                    if conf.startswith("OK") or conf.startswith("ERR"):
                        self.ser.reset_input_buffer()
                        return
                    time.sleep(0.3)
                    self.ser.reset_input_buffer()
                raise RuntimeError(f"banner seen but CFG failed last={conf!r}")
        raise RuntimeError("IqSerialLab not ready")

    def cfg(self, n: int, rate: int, freq: int) -> str:
        self.ser.reset_input_buffer()
        self.ser.write(f"IQ CFG {n} {rate} {freq}\n".encode())
        t0 = time.time()
        while time.time() - t0 < 4:
            line = self._readline(1.5)
            if line.startswith("OK") or line.startswith("ERR"):
                return line
        return ""

    def cap16(self, n: int, rate: int) -> tuple[str, bytes, dict]:
        t_cmd = time.time()
        self.ser.reset_input_buffer()
        self.ser.write(f"CAP16 {n} {rate}\n".encode())
        header = ""
        t0 = time.time()
        while time.time() - t0 < 45:
            line = self._readline(3.0)
            if line.startswith("DATA ") or line.startswith("ERR "):
                header = line
                break
        t_header = time.time()
        if header.startswith("ERR "):
            return header, b"", {"t_cmd": t_cmd, "t_header": t_header, "t_done": time.time(), "err": header}
        if not header.startswith("DATA "):
            raise RuntimeError(f"CAP16 fail: {header!r}")
        parts = header.split()
        n_hdr = int(parts[1])
        crc_hex = parts[2].lower()
        nbytes = n_hdr * 2
        payload = b""
        t1 = time.time()
        while len(payload) < nbytes and time.time() - t1 < 60:
            payload += self.ser.read(nbytes - len(payload))
        t_done = time.time()
        host_crc = f"{zlib.crc32(payload) & 0xFFFFFFFF:08x}"
        return header, payload, {
            "t_cmd": t_cmd,
            "t_header": t_header,
            "t_done": t_done,
            "n_header": n_hdr,
            "crc_header": crc_hex,
            "crc_host": host_crc,
            "crc_match": host_crc == crc_hex,
            "err": None,
        }


def is_constant_rail(payload: bytes) -> bool:
    if len(payload) < 4:
        return True
    i0, q0 = payload[0], payload[1]
    for j in range(1, len(payload) // 2):
        if payload[2 * j] != i0 or payload[2 * j + 1] != q0:
            return False
    return True


def band_metrics(z: np.ndarray, fs: float, f0: float, f1: float) -> dict:
    sp = spectrum(z, fs)
    freqs = np.asarray(sp["freqs_hz"], dtype=float)
    dbfs = np.asarray(sp["dbfs"], dtype=float)
    lo, hi = sorted((f0, f1))
    mask = (freqs >= lo) & (freqs <= hi)
    if not mask.any():
        return {
            "band_peak_dbfs": None,
            "band_power_frac": 0.0,
            "peak_bb_hz": float(sp["peak_freq_hz"]),
            "peak_dbfs": float(sp["peak_dbfs"]),
        }
    band_db = dbfs[mask]
    lin_all = 10 ** (dbfs / 20.0)
    lin_band = 10 ** (band_db / 20.0)
    frac = float(np.sum(lin_band ** 2) / max(float(np.sum(lin_all ** 2)), 1e-18))
    return {
        "band_peak_dbfs": float(np.max(band_db)),
        "band_power_frac": frac,
        "peak_bb_hz": float(sp["peak_freq_hz"]),
        "peak_dbfs": float(sp["peak_dbfs"]),
    }


def analyze_frame(
    seq: int,
    header: str,
    payload: bytes,
    stamps: dict,
    *,
    n: int,
    rate: int,
    lo: int,
    f0: float,
    f1: float,
    tag: str,
) -> dict:
    fs = RATE_HZ[rate]
    if header.startswith("ERR ") or not payload:
        return {
            "seq": seq,
            "tag": tag,
            "class": "INVALID_CAPTURE",
            "reason": "firmware_err_or_empty",
            "header": header,
            "host_utc": utc_now(),
            "stamps": stamps,
            "lo_mhz": lo,
            "rate": rate,
            "n": n,
            "sha256": None,
            "spectrum_trust": False,
            "triggered": False,
        }

    sha = hashlib.sha256(payload).hexdigest()
    if is_constant_rail(payload) or sha.startswith(STICKY_SHA_PREFIX):
        return {
            "seq": seq,
            "tag": tag,
            "class": "INVALID_CAPTURE",
            "reason": "constant_rail_phase2e",
            "header": header,
            "host_utc": utc_now(),
            "stamps": stamps,
            "lo_mhz": lo,
            "rate": rate,
            "n": n,
            "sha256": sha,
            "crc32": f"{zlib.crc32(payload) & 0xFFFFFFFF:08x}",
            "raw_unique_I": len(set(payload[::2])),
            "raw_unique_Q": len(set(payload[1::2])),
            "spectrum_trust": False,
            "triggered": False,
            "NOTE": "Phase2e constant-rail must never become RF ENERGY EVENT",
        }

    _, _, z = decode_cap16(payload)
    z = np.asarray(z, dtype=np.complex128)
    rms = float(np.sqrt(np.mean(np.real(z) ** 2 + np.imag(z) ** 2)))
    dc = float(np.abs(np.mean(z)))
    mag = np.abs(z)
    peak = float(np.max(mag)) if len(mag) else 0.0
    flat_dc = bool(peak > 0 and abs(rms - dc) / max(peak, 1e-9) < 0.02 and float(np.std(mag)) < 1.0)
    saturated = rms >= SAT_RMS
    uniq_i = len(set(payload[::2]))
    trust = (not saturated) and (not flat_dc) and uniq_i > 1 and bool(stamps.get("crc_match", True))
    bm = band_metrics(z, fs, f0, f1)

    return {
        "seq": seq,
        "tag": tag,
        "class": "OK" if trust else ("SATURATED" if saturated else "UNTRUSTED"),
        "header": header,
        "host_utc": utc_now(),
        "stamps": stamps,
        "lo_mhz": lo,
        "rate": rate,
        "n": n,
        "fs_hz": fs,
        "sha256": sha,
        "crc32": f"{zlib.crc32(payload) & 0xFFFFFFFF:08x}",
        "crc_match": stamps.get("crc_match"),
        "rms": rms,
        "dc_abs": dc,
        "flat_dc": flat_dc,
        "saturated": saturated,
        "spectrum_trust": trust,
        "raw_unique_I": uniq_i,
        "band_f0_hz": f0,
        "band_f1_hz": f1,
        **bm,
        "triggered": False,
    }


def save_raw(frame: dict, payload: bytes) -> None:
    from cap16_raw_format import write_raw_pair  # noqa: WPS433

    sha = (frame.get("sha256") or "none")[:16]
    path = OUT / "raw" / f"{frame['tag']}_{frame['seq']:04d}_{sha}.bin"
    rel = str(path.relative_to(ROOT))
    meta = {**frame, "raw_path": rel}
    n = int(frame.get("n") or frame.get("sample_count") or (len(payload) // 2))
    rate = int(frame.get("rate") or frame.get("rate_code") or 6)
    write_raw_pair(
        path,
        payload,
        meta,
        sample_count=n,
        rate_code=rate,
        device=str(frame.get("device") or "esp32s3-88"),
        device_port=frame.get("device_port") or frame.get("port") or RX_PORT,
    )
    frame["raw_path"] = rel


def run_sentinel_loop(
    rx: SentinelRx,
    *,
    n: int,
    rate: int,
    lo: int,
    f0: float,
    f1: float,
    count: int,
    tag: str,
    threshold_band_peak: float | None = None,
    threshold_band_frac: float | None = None,
    threshold_rms: float | None = None,
    stop_on_trigger: bool = False,
) -> list[dict]:
    rx.cfg(n, rate, lo)
    frames: list[dict] = []
    prev_done = None
    for i in range(count):
        header, payload, stamps = rx.cap16(n, rate)
        fr = analyze_frame(i, header, payload, stamps, n=n, rate=rate, lo=lo, f0=f0, f1=f1, tag=tag)
        if prev_done is not None and stamps.get("t_cmd") is not None:
            fr["gap_since_prev_s"] = stamps["t_cmd"] - prev_done
        prev_done = stamps.get("t_done")
        save_raw(fr, payload)

        if fr["class"] != "INVALID_CAPTURE" and fr.get("spectrum_trust"):
            hit = False
            reasons = []
            pk_ok = (
                threshold_band_peak is not None
                and fr.get("band_peak_dbfs") is not None
                and fr["band_peak_dbfs"] >= threshold_band_peak
            )
            frac_ok = (
                threshold_band_frac is not None
                and fr.get("band_power_frac") is not None
                and fr["band_power_frac"] >= threshold_band_frac
            )
            # Prefer band coincidence (peak AND fraction). Strong peak alone (+6 dB) also trips.
            if pk_ok and frac_ok:
                hit = True
                reasons.append(
                    f"band_peak>={threshold_band_peak:.1f}&frac>={threshold_band_frac:.3f}"
                )
            elif pk_ok and threshold_band_peak is not None and fr["band_peak_dbfs"] >= threshold_band_peak + 6.0:
                hit = True
                reasons.append(f"band_peak_strong>={threshold_band_peak + 6.0:.1f}")
            elif (
                threshold_rms is not None
                and fr.get("rms") is not None
                and fr["rms"] >= threshold_rms
                and pk_ok
            ):
                hit = True
                reasons.append(f"rms>={threshold_rms:.1f}&band_peak")
            if hit:
                fr["triggered"] = True
                fr["class"] = "RF_ENERGY_EVENT"
                fr["trigger_reasons"] = reasons
                fr["trigger_timestamp"] = stamps.get("t_header") or stamps.get("t_done")
                fr["capture_timestamp"] = stamps.get("t_done")
                fr["trigger_to_capture_delta_s"] = 0.0  # detecting CAP16 IS the snapshot

        frames.append(fr)
        print(
            f"  [{tag} {i}] class={fr['class']} trust={fr.get('spectrum_trust')} "
            f"rms={fr.get('rms')} band_pk={fr.get('band_peak_dbfs')} "
            f"frac={fr.get('band_power_frac')} sha={(fr.get('sha256') or '')[:10]}"
        )
        if stop_on_trigger and fr.get("triggered"):
            break
    return frames


def summarize_baseline(frames: list[dict]) -> dict:
    ok = [f for f in frames if f.get("spectrum_trust")]
    inv = [f for f in frames if f.get("class") == "INVALID_CAPTURE"]
    gaps = [f["gap_since_prev_s"] for f in frames if f.get("gap_since_prev_s") is not None]
    band_pk = [f["band_peak_dbfs"] for f in ok if f.get("band_peak_dbfs") is not None]
    band_frac = [f["band_power_frac"] for f in ok if f.get("band_power_frac") is not None]
    rms = [f["rms"] for f in ok if f.get("rms") is not None]
    return {
        "n_frames": len(frames),
        "n_trusted": len(ok),
        "n_invalid": len(inv),
        "gap_s_median": float(np.median(gaps)) if gaps else None,
        "gap_s_p95": float(np.percentile(gaps, 95)) if gaps else None,
        "rms_median": float(np.median(rms)) if rms else None,
        "rms_p95": float(np.percentile(rms, 95)) if rms else None,
        "band_peak_dbfs_median": float(np.median(band_pk)) if band_pk else None,
        "band_peak_dbfs_p95": float(np.percentile(band_pk, 95)) if band_pk else None,
        "band_frac_median": float(np.median(band_frac)) if band_frac else None,
        "band_frac_p95": float(np.percentile(band_frac, 95)) if band_frac else None,
        "unique_sha_trusted": len({f["sha256"] for f in ok if f.get("sha256")}),
    }


def derive_thresholds(base: dict, *, margin_db: float = 6.0, frac_mult: float = 2.5, rms_mult: float = 2.0) -> dict:
    """Relative thresholds from idle baseline — no dBm."""
    pk_med = base.get("band_peak_dbfs_median")
    pk_p95 = base.get("band_peak_dbfs_p95")
    frac_med = base.get("band_frac_median")
    rms = base.get("rms_p95")
    # Peak: median+margin, but never below a loose CW floor of -6 dBFS relative
    pk_thr = -6.0
    if pk_med is not None:
        pk_thr = max(-6.0, pk_med + margin_db)
    if pk_p95 is not None:
        pk_thr = max(pk_thr, pk_p95 + 3.0)
    thr = {
        "threshold_band_peak_dbfs": pk_thr,
        "threshold_band_frac": max(0.15, (frac_med or 0.04) * frac_mult),
        "threshold_rms": max(40.0, (rms or 15.0) * rms_mult),
        "tone_bb_tol_hz": 0.5e6,
        "from_baseline": base,
        "NOTE": "relative BB thresholds only; absolute RF sensitivity UNKNOWN",
    }
    return thr


def mode_baseline(args) -> dict:
    print("\n=== Phase2f baseline Sentinel (idle) ===")
    rx = SentinelRx(args.rx)
    try:
        frames = run_sentinel_loop(
            rx,
            n=args.n,
            rate=args.rate,
            lo=args.lo,
            f0=args.f0,
            f1=args.f1,
            count=args.baseline_count,
            tag="baseline",
        )
    finally:
        rx.close()
    stats = summarize_baseline(frames)
    thr = derive_thresholds(stats)
    out = {
        "mode": "baseline",
        "started_utc": utc_now(),
        "config": {
            "n": args.n,
            "rate": args.rate,
            "lo": args.lo,
            "f0": args.f0,
            "f1": args.f1,
            "port": args.rx,
            "architecture": "CAP16_burst_loop_sentinel_not_true_continuous_stream",
        },
        "stats": stats,
        "thresholds": thr,
        "frames_compact": [
            {
                k: f.get(k)
                for k in (
                    "seq",
                    "class",
                    "sha256",
                    "rms",
                    "spectrum_trust",
                    "band_peak_dbfs",
                    "band_power_frac",
                    "gap_since_prev_s",
                )
            }
            for f in frames
        ],
    }
    path = OUT / "summaries" / f"baseline_{utc_now()}.json"
    path.write_text(json.dumps(out, indent=2) + "\n")
    (OUT / "summaries" / "baseline_latest.json").write_text(json.dumps(out, indent=2) + "\n")
    print(json.dumps(stats, indent=2))
    print("thresholds:", json.dumps(thr, indent=2))
    return out


def _maybe_mark_tone_event(fr: dict, thr: dict, tone_hz: float) -> bool:
    """Extra synthetic gate: trusted frame with peak near tone and high band frac."""
    if fr.get("class") == "INVALID_CAPTURE" or not fr.get("spectrum_trust"):
        return False
    if fr.get("triggered"):
        return True
    tol = thr.get("tone_bb_tol_hz", 0.5e6)
    peak_f = fr.get("peak_bb_hz")
    frac = fr.get("band_power_frac") or 0.0
    pk = fr.get("band_peak_dbfs")
    if peak_f is None or pk is None:
        return False
    if abs(peak_f - tone_hz) <= tol and frac >= max(0.20, thr["threshold_band_frac"] * 0.5) and pk >= -3.0:
        fr["triggered"] = True
        fr["class"] = "RF_ENERGY_EVENT"
        fr["trigger_reasons"] = [f"tone_peak~{tone_hz:.0f}Hz frac={frac:.3f} pk={pk:.1f}"]
        fr["trigger_timestamp"] = (fr.get("stamps") or {}).get("t_header") or (fr.get("stamps") or {}).get("t_done")
        fr["capture_timestamp"] = (fr.get("stamps") or {}).get("t_done")
        fr["trigger_to_capture_delta_s"] = 0.0
        return True
    return False


def synthetic_trial(
    rx: SentinelRx,
    tx: NcoIqTx,
    *,
    n: int,
    rate: int,
    lo: int,
    f0: float,
    f1: float,
    thr: dict,
    hold_ms: int,
    delay_s: float,
    trial_id: int,
    sentinel_tries: int,
    tone_hz: float,
) -> dict:
    """HOLD + delay-swept CAP16 attempts (Phase16 coincidence pattern)."""
    delays = [
        delay_s,
        delay_s + 0.04,
        delay_s + 0.08,
        max(0.05, delay_s - 0.04),
        delay_s + 0.12,
        delay_s + 0.18,
        delay_s + 0.22,
        delay_s + 0.10,
    ]
    attempts = []
    frames_all: list[dict] = []
    events: list[dict] = []
    t_stim_first = None
    hold_last = {"reply": None, "err": None}

    for a, dly in enumerate(delays[: max(sentinel_tries, 4)]):
        t_stim = None
        hold_box: dict = {"reply": None, "err": None}

        def _hold(box=hold_box):
            nonlocal t_stim
            try:
                t_stim = time.time()
                box["reply"] = tx.hold(hold_ms)
            except Exception as e:
                box["err"] = str(e)

        th = threading.Thread(target=_hold, daemon=True)
        th.start()
        time.sleep(dly)
        # single CAP16 during this HOLD (dense aperture)
        rx.cfg(n, rate, lo)
        header, payload, stamps = rx.cap16(n, rate)
        fr = analyze_frame(
            len(frames_all),
            header,
            payload,
            stamps,
            n=n,
            rate=rate,
            lo=lo,
            f0=f0,
            f1=f1,
            tag=f"synth_t{trial_id:02d}",
        )
        # apply thresholds
        if fr["class"] != "INVALID_CAPTURE" and fr.get("spectrum_trust"):
            pk_ok = fr.get("band_peak_dbfs") is not None and fr["band_peak_dbfs"] >= thr["threshold_band_peak_dbfs"]
            frac_ok = fr.get("band_power_frac") is not None and fr["band_power_frac"] >= thr["threshold_band_frac"]
            if pk_ok and frac_ok:
                fr["triggered"] = True
                fr["class"] = "RF_ENERGY_EVENT"
                fr["trigger_reasons"] = ["band_peak&frac"]
                fr["trigger_timestamp"] = stamps.get("t_header")
                fr["capture_timestamp"] = stamps.get("t_done")
                fr["trigger_to_capture_delta_s"] = 0.0
            else:
                _maybe_mark_tone_event(fr, thr, tone_hz)
        save_raw(fr, payload)
        th.join(timeout=hold_ms / 1000.0 + 8.0)
        hold_last = hold_box
        if t_stim_first is None:
            t_stim_first = t_stim
        if fr.get("triggered") and t_stim is not None:
            fr["stimulus_timestamp"] = t_stim
            fr["stimulus_to_trigger_s"] = (fr.get("trigger_timestamp") or stamps.get("t_done")) - t_stim
            events.append(fr)
        frames_all.append(fr)
        attempts.append({"attempt": a, "delay_s": dly, "triggered": bool(fr.get("triggered")), "class": fr.get("class"),
                         "band_peak_dbfs": fr.get("band_peak_dbfs"), "band_power_frac": fr.get("band_power_frac"),
                         "peak_bb_hz": fr.get("peak_bb_hz"), "rms": fr.get("rms"), "hold_err": hold_box.get("err")})
        print(
            f"  [{fr['tag']} a{a} dly={dly:.2f}] class={fr['class']} "
            f"pk={fr.get('band_peak_dbfs')} frac={fr.get('band_power_frac')} "
            f"peak_f={fr.get('peak_bb_hz')} rms={fr.get('rms')}"
        )
        if fr.get("triggered"):
            break
        time.sleep(0.15)

    latencies = [e["stimulus_to_trigger_s"] for e in events if e.get("stimulus_to_trigger_s") is not None]
    follow = None
    if events:
        header, payload, stamps = rx.cap16(n, rate)
        follow = analyze_frame(
            0, header, payload, stamps, n=n, rate=rate, lo=lo, f0=f0, f1=f1, tag=f"synth_t{trial_id:02d}_follow"
        )
        save_raw(follow, payload)
        events[0]["followup_sha256"] = follow.get("sha256")
        events[0]["followup_trust"] = follow.get("spectrum_trust")
        events[0]["followup_class"] = follow.get("class")

    return {
        "trial": trial_id,
        "hold_reply": hold_last.get("reply"),
        "hold_err": hold_last.get("err"),
        "t_stim": t_stim_first,
        "n_frames": len(frames_all),
        "n_events": len(events),
        "n_trusted_events": len(events),
        "detected": len(events) > 0,
        "latencies_s": latencies,
        "attempts": attempts,
        "event": events[0] if events else None,
        "followup": {
            k: follow.get(k)
            for k in ("class", "sha256", "rms", "spectrum_trust", "band_peak_dbfs", "band_power_frac", "peak_bb_hz")
        }
        if follow
        else None,
        "frames_compact": [
            {
                k: f.get(k)
                for k in (
                    "seq",
                    "class",
                    "triggered",
                    "rms",
                    "band_peak_dbfs",
                    "band_power_frac",
                    "peak_bb_hz",
                    "sha256",
                    "stimulus_to_trigger_s",
                )
            }
            for f in frames_all
        ],
    }


def mode_synthetic(args, baseline: dict | None = None) -> dict:
    print("\n=== Phase2f synthetic .89 → Sentinel → CAP16 ===")
    if baseline is None:
        bl_path = OUT / "summaries" / "baseline_latest.json"
        if bl_path.exists():
            baseline = json.loads(bl_path.read_text())
        else:
            baseline = mode_baseline(args)
    thr = baseline["thresholds"]

    rx = SentinelRx(args.rx)
    tx = NcoIqTx(args.tx)
    trials = []
    try:
        print("TX", tx.info())
        try:
            tx.stop()
        except Exception:
            pass
        time.sleep(0.3)
        # Phase16 geometry: iq_tx ch=1 + BB tone observed at RX LO≈2404 (FACT).
        print("FREQ", tx.cmd("FREQ 2412", prefixes=("OK", "ERR")))
        print("CH", tx.cmd("CH 1", prefixes=("OK", "ERR", "CH")))
        iq = tone_iq10(8192, args.tone_hz, amp=args.amp)
        tx.load_iq10(iq)
        tx.nco(True)
        print("TX after load", tx.info())

        # idle false-trigger probe (no HOLD)
        print("--- idle false-trigger arm ---")
        idle_frames = run_sentinel_loop(
            rx,
            n=args.n,
            rate=args.rate,
            lo=args.lo,
            f0=args.f0,
            f1=args.f1,
            count=args.false_probe,
            tag="false_idle",
            threshold_band_peak=thr["threshold_band_peak_dbfs"],
            threshold_band_frac=thr["threshold_band_frac"],
            threshold_rms=thr["threshold_rms"],
        )
        false_hits = sum(1 for f in idle_frames if f.get("triggered"))

        for i in range(args.trials):
            print(f"--- synthetic trial {i} ---")
            # stagger delay to improve HOLD/CAP coincidence (Phase16 pattern)
            delay = args.hold_delay + (0.02 * (i % 5))
            tr = synthetic_trial(
                rx,
                tx,
                n=args.n,
                rate=args.rate,
                lo=args.lo,
                f0=args.f0,
                f1=args.f1,
                thr=thr,
                hold_ms=args.hold_ms,
                delay_s=delay,
                trial_id=i,
                sentinel_tries=args.sentinel_tries,
                tone_hz=args.tone_hz,
            )
            trials.append(tr)
            time.sleep(0.5)
        try:
            tx.stop()
        except Exception:
            pass
    finally:
        rx.close()
        try:
            tx.ser.close()
        except Exception:
            pass

    n_tx = len(trials)
    n_det = sum(1 for t in trials if t["detected"])
    n_trust = sum(1 for t in trials if t["n_trusted_events"] > 0)
    lats = [x for t in trials for x in t["latencies_s"]]
    report = {
        "mode": "synthetic",
        "started_utc": utc_now(),
        "geometry_FACT": {
            "tx": ".89 NCO-IQ-TX CW HOLD",
            "rx": ".88 SerialLab CAP16 burst-loop Sentinel",
            "lo_mhz_label": args.lo,
            "tone_bb_hz": args.tone_hz,
            "rate_code": args.rate,
            "NOTE": "absolute RF Hz/dBm UNKNOWN; BB relative only",
        },
        "thresholds": thr,
        "false_trigger_probe": {
            "n_frames": len(idle_frames),
            "n_false_triggers": false_hits,
            "false_trigger_rate": false_hits / max(len(idle_frames), 1),
        },
        "trials": trials,
        "metrics": {
            "n_transmitted_events": n_tx,
            "n_sentinel_detections": n_det,
            "n_trusted_cap16_events": n_trust,
            "detection_rate": n_det / max(n_tx, 1),
            "capture_success_rate": n_trust / max(n_tx, 1),
            "false_trigger_rate": false_hits / max(len(idle_frames), 1),
            "median_latency_s": float(np.median(lats)) if lats else None,
            "p95_latency_s": float(np.percentile(lats, 95)) if lats else None,
            "missed_trigger_count": n_tx - n_det,
        },
    }
    # PASS — measurement chain
    m = report["metrics"]
    report["verdict_measurement_chain"] = (
        "PASS"
        if (
            m["detection_rate"] >= 0.6
            and m["capture_success_rate"] >= 0.6
            and m["false_trigger_rate"] <= 0.2
            and baseline["stats"]["n_invalid"] == 0
            and baseline["stats"]["n_trusted"] >= max(3, args.baseline_count // 2)
        )
        else "FAIL"
    )
    path = OUT / "summaries" / f"synthetic_{utc_now()}.json"
    path.write_text(json.dumps(report, indent=2) + "\n")
    (OUT / "summaries" / "synthetic_latest.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report["metrics"], indent=2))
    print("verdict_measurement_chain:", report["verdict_measurement_chain"])
    return report


def iob_get(path: str):
    url = f"{IOB}/get/{path}"
    with urllib.request.urlopen(url, timeout=5) as r:
        return json.loads(r.read().decode())


def verify_aqara_live() -> dict:
    out = {"channel": None, "lqi": None, "action": None, "live": False}
    try:
        # native channel via objects is heavier; use simple-api states where possible
        act = iob_get(WXKG_ACTION)
        lqi = iob_get(WXKG_LQI)
        out["action"] = {"val": act.get("val"), "lc": act.get("lc"), "ts": act.get("ts")}
        out["lqi"] = {"val": lqi.get("val"), "lc": lqi.get("lc")}
        age_s = None
        if act.get("lc"):
            age_s = time.time() - (act["lc"] / 1000.0 if act["lc"] > 1e12 else act["lc"])
        out["action_age_s"] = age_s
        out["live"] = bool(lqi.get("val") and int(lqi["val"]) >= 40)
        # channel via admin-less heuristic: read adapter object if exposed
    except Exception as e:
        out["error"] = str(e)
    # try channel from objects via getPlainValue if available
    try:
        with urllib.request.urlopen(f"{IOB}/getPlainValue/system.adapter.zigbee.0.native.channel", timeout=3) as r:
            out["channel"] = int(r.read().decode().strip().strip('"'))
    except Exception:
        try:
            # fallback common path
            ch = iob_get("system.adapter.zigbee.0")
            native = (ch.get("native") or {}) if isinstance(ch, dict) else {}
            out["channel"] = native.get("channel")
        except Exception as e2:
            out["channel_error"] = str(e2)
    out["ok_for_aqara"] = bool(out.get("live") and out.get("channel") in (11, None))
    return out


def mode_aqara(args, synthetic: dict | None = None) -> dict:
    print("\n=== Phase2f Aqara WXKG (only after synthetic PASS) ===")
    if synthetic is None:
        sp = OUT / "summaries" / "synthetic_latest.json"
        if not sp.exists():
            raise RuntimeError("no synthetic_latest.json — run synthetic first")
        synthetic = json.loads(sp.read_text())
    if synthetic.get("verdict_measurement_chain") != "PASS":
        report = {
            "mode": "aqara",
            "skipped": True,
            "reason": "synthetic measurement chain not PASS",
            "synthetic_verdict": synthetic.get("verdict_measurement_chain"),
            "verdict_aqara_attribution": "NOT_REACHED",
        }
        path = OUT / "summaries" / f"aqara_{utc_now()}.json"
        path.write_text(json.dumps(report, indent=2) + "\n")
        (OUT / "summaries" / "aqara_latest.json").write_text(json.dumps(report, indent=2) + "\n")
        return report

    live = verify_aqara_live()
    (OUT / "summaries" / "aqara_live_check.json").write_text(json.dumps(live, indent=2) + "\n")

    def _write_aqara(report: dict) -> dict:
        path = OUT / "summaries" / f"aqara_{utc_now()}.json"
        path.write_text(json.dumps(report, indent=2) + "\n")
        (OUT / "summaries" / "aqara_latest.json").write_text(json.dumps(report, indent=2) + "\n")
        print("verdict_aqara_attribution:", report.get("verdict_aqara_attribution"))
        return report

    if not live.get("live"):
        return _write_aqara(
            {
                "mode": "aqara",
                "skipped": True,
                "reason": "WXKG not live (LQI/activity gate)",
                "live_check": live,
                "verdict_aqara_attribution": "NOT_REACHED",
                "NOTE": "CH11 confirmed when available; LQI gate failed — no press campaign",
            }
        )
    if live.get("channel") not in (None, 11):
        return _write_aqara(
            {
                "mode": "aqara",
                "skipped": True,
                "reason": f"coordinator channel={live.get('channel')} not CH11",
                "live_check": live,
                "verdict_aqara_attribution": "NOT_REACHED",
            }
        )

    bl = json.loads((OUT / "summaries" / "baseline_latest.json").read_text())
    thr = bl["thresholds"]
    # slightly more sensitive for short Zigbee bursts: keep peak gate, ease frac
    thr_aq = dict(thr)
    thr_aq["threshold_band_frac"] = min(thr["threshold_band_frac"], 0.08)

    rx = SentinelRx(args.rx)
    trials = []
    try:
        for i in range(args.aqara_trials):
            print(f"\n*** Aqara trial {i}: press WXKG once when prompted ***")
            # pre arm
            pre_lc = None
            try:
                pre_lc = iob_get(WXKG_ACTION).get("lc")
            except Exception:
                pass
            print("ARMING Sentinel for press window…")
            print(">>> PRESS WXKG NOW <<<")
            t_arm = time.time()
            frames = run_sentinel_loop(
                rx,
                n=args.n,
                rate=args.rate,
                lo=args.lo,
                f0=args.f0,
                f1=args.f1,
                count=args.aqara_frames,
                tag=f"aqara_t{i:02d}",
                threshold_band_peak=thr_aq["threshold_band_peak_dbfs"],
                threshold_band_frac=thr_aq["threshold_band_frac"],
                threshold_rms=thr_aq["threshold_rms"],
                stop_on_trigger=False,
            )
            # poll coordinator
            post = None
            try:
                post = iob_get(WXKG_ACTION)
            except Exception as e:
                post = {"error": str(e)}
            coord_edge = bool(post and post.get("lc") and post.get("lc") != pre_lc)
            events = [f for f in frames if f.get("triggered")]
            # timing vs coordinator lc
            coord_t = None
            if post and post.get("lc"):
                lc = post["lc"]
                coord_t = lc / 1000.0 if lc > 1e12 else float(lc)
            for ev in events:
                if coord_t and ev.get("trigger_timestamp"):
                    ev["coord_lc_s"] = coord_t
                    ev["trigger_minus_coord_s"] = ev["trigger_timestamp"] - coord_t

            trial = {
                "trial": i,
                "pre_lc": pre_lc,
                "post_action": post,
                "coordinator_edge": coord_edge,
                "n_frames": len(frames),
                "n_rf_energy_events": len(events),
                "events": events,
                "arm_duration_s": time.time() - t_arm,
            }
            # attribution gate for this trial
            trusted_ev = [e for e in events if e.get("spectrum_trust") or e.get("class") == "RF_ENERGY_EVENT"]
            trial["attribution_candidate"] = bool(coord_edge and trusted_ev)
            trials.append(trial)
            print(
                f"  coord_edge={coord_edge} rf_events={len(events)} "
                f"candidate={trial['attribution_candidate']}"
            )
            time.sleep(1.0)
    finally:
        rx.close()

    n_ok = sum(1 for t in trials if t["attribution_candidate"])
    verdict = "PASS" if n_ok >= max(1, (args.aqara_trials + 1) // 2) else ("PARTIAL" if n_ok >= 1 else "FAIL")
    report = {
        "mode": "aqara",
        "started_utc": utc_now(),
        "live_check": live,
        "thresholds": thr_aq,
        "trials": [
            {
                **{k: v for k, v in t.items() if k != "events"},
                "events_compact": [
                    {
                        k: e.get(k)
                        for k in (
                            "seq",
                            "class",
                            "sha256",
                            "rms",
                            "band_peak_dbfs",
                            "trigger_timestamp",
                            "trigger_minus_coord_s",
                            "spectrum_trust",
                        )
                    }
                    for e in t["events"]
                ],
            }
            for t in trials
        ],
        "n_attribution_candidates": n_ok,
        "verdict_aqara_attribution": verdict,
        "NOTE": "RF ENERGY EVENT ≠ Zigbee decode; timing from this chain only",
    }
    path = OUT / "summaries" / f"aqara_{utc_now()}.json"
    path.write_text(json.dumps(report, indent=2) + "\n")
    (OUT / "summaries" / "aqara_latest.json").write_text(json.dumps(report, indent=2) + "\n")
    print("verdict_aqara_attribution:", verdict)
    return report


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["baseline", "synthetic", "aqara", "all"])
    ap.add_argument("--rx", default=RX_PORT)
    ap.add_argument("--tx", default=TX_PORT)
    ap.add_argument("--n", type=int, default=2048)
    ap.add_argument("--rate", type=int, default=6)
    ap.add_argument("--lo", type=int, default=2404, help="RX LO label (Phase16: 2404 for ch1+2MHz)")
    ap.add_argument("--f0", type=float, default=1e6)
    ap.add_argument("--f1", type=float, default=3e6)
    ap.add_argument("--tone-hz", type=float, default=2e6)
    ap.add_argument("--amp", type=int, default=200)
    ap.add_argument("--hold-ms", type=int, default=1800)
    ap.add_argument("--hold-delay", type=float, default=0.12)
    ap.add_argument("--baseline-count", type=int, default=12)
    ap.add_argument("--trials", type=int, default=8)
    ap.add_argument("--sentinel-tries", type=int, default=4, help="CAP16 attempts during one HOLD")
    ap.add_argument("--false-probe", type=int, default=8)
    ap.add_argument("--aqara", action="store_true", help="with mode=all, also run aqara if synthetic PASS")
    ap.add_argument("--aqara-trials", type=int, default=3)
    ap.add_argument("--aqara-frames", type=int, default=8)
    args = ap.parse_args()
    ensure()

    impl_map = {
        "FACT": [
            "No true continuous IQ dump on .88; Sentinel = CAP16 burst-loop (Phase15/16)",
            "Phase2e constant-rail → INVALID_CAPTURE never triggers",
            "Band energy relative BB via iqviz.spectrum (Phase16 BandTrigger pattern)",
            "Detecting CAP16 is the high-rate snapshot (trigger_to_capture_delta=0)",
            "WiFi settle after each CAP16 ⇒ multi-second inter-frame gaps expected",
        ]
    }
    (OUT / "summaries" / "implementation_map.json").write_text(json.dumps(impl_map, indent=2) + "\n")

    baseline = synthetic = aqara = None
    if args.mode in ("baseline", "all"):
        baseline = mode_baseline(args)
    if args.mode in ("synthetic", "all"):
        synthetic = mode_synthetic(args, baseline)
    if args.mode == "aqara" or (args.mode == "all" and args.aqara):
        aqara = mode_aqara(args, synthetic)

    summary = {
        "phase": "2f-sentinel",
        "utc": utc_now(),
        "baseline_stats": (baseline or {}).get("stats"),
        "synthetic_verdict": (synthetic or {}).get("verdict_measurement_chain"),
        "synthetic_metrics": (synthetic or {}).get("metrics"),
        "aqara_verdict": (aqara or {}).get("verdict_aqara_attribution"),
        "aqara_skipped": (aqara or {}).get("skipped"),
    }
    (OUT / "summaries" / "phase2f_latest.json").write_text(json.dumps(summary, indent=2) + "\n")
    print("\n=== phase2f summary ===")
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
