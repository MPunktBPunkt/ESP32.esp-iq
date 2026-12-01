#!/usr/bin/env python3
"""A-2026-134 Phase 2c — real Aqara Zigbee RF vs esp-iq CAP16.

No artificial AF.DataRequest traffic. Primary stimulus: WXKG11LM presses.
Coordinator events via ioBroker simple-api :8087. CAP16 on .88 SerialLab.

HARD CONSTRAINT: ioBroker zigbee.0 owns SLZB-06 TCP :6638 (ZNP).
This script MUST NOT open zigpy-znp / socket://…:6638 / AF.DataRequest.
Observe network only through ioBroker; RF only through ESP-IQ .88.
Optional CW chain uses .89 UART only — never the SLZB.

Modes:
  baseline          idle LO/N characterization
  single-once       one guided single-press attempt (default first step)
  single-series     N guided single presses
  double-series / hold-series
  sensor-watch      WSDCGQ11LM report correlation (after switch work)

Timebases (NOT force-synced):
  host_wall_s       time.time() on CAP16 host
  iob_lc_ms         ioBroker state.lc (ms)
  capture stamps    t_cmd / t_header / t_done around CAP16
"""
from __future__ import annotations

import argparse
import json
import sys
import threading
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "host/analyzer"), str(ROOT / "host/analyzer/sources")]

import serial  # noqa: E402
import zlib  # noqa: E402

from iqviz import decode_cap16, spectrum  # noqa: E402
from nco_iq_loopback import NcoIqTx  # noqa: E402
from waveforms.cw import make_cw  # noqa: E402

OUT = ROOT / "docs/evidence/phase18-a134-slzb-iq/phase2c"
IOB = "http://192.168.178.113:8087"
RX_PORT = "/dev/ttyACM0"
TX_PORT = "/dev/ttyACM2"
# NOTE: do not open SLZB :6638 — zigbee.0 owns ZNP

SW_IEEE = "00158d000af29d9b"
TH_IEEE = "00158d0005447a81"
SW_PREFIX = f"zigbee.0.{SW_IEEE}"
TH_PREFIX = f"zigbee.0.{TH_IEEE}"

SAT_RMS = 170.0
BAND_HZ = 2.0e6
DC_EXCLUDE_HZ = 50e3
DEFAULT_RATE = 6
DEFAULT_N = 2048  # faster USB cadence; RF aperture short but coincidence duty improves
DEFAULT_LOS = (2400, 2405, 2410)


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S.%fZ")


def iob_get(path: str) -> dict:
    with urllib.request.urlopen(f"{IOB}/get/{path}", timeout=5) as r:
        return json.loads(r.read().decode())


def poll_states(ids: list[str]) -> dict[str, dict]:
    out = {}
    for i in ids:
        try:
            o = iob_get(i)
            out[i] = {
                "val": o.get("val"),
                "ts": o.get("ts"),
                "lc": o.get("lc"),
                "from": o.get("from"),
                "wall_host_s": time.time(),
            }
        except Exception as e:
            out[i] = {"error": str(e), "wall_host_s": time.time()}
    return out


class EventPoller:
    """Background poller for zigbee state edges (lc/val changes)."""

    def __init__(self, ids: list[str], period_s: float = 0.08):
        self.ids = ids
        self.period_s = period_s
        self.events: list[dict] = []
        self._stop = threading.Event()
        self._prev: dict[str, tuple] = {}
        self._th: threading.Thread | None = None

    def start(self) -> None:
        self._th = threading.Thread(target=self._run, daemon=True)
        self._th.start()

    def stop(self) -> None:
        self._stop.set()
        if self._th:
            self._th.join(timeout=3)

    def _run(self) -> None:
        while not self._stop.is_set():
            snap = poll_states(self.ids)
            wall = time.time()
            for i, o in snap.items():
                if "error" in o:
                    continue
                key = (o.get("lc"), o.get("val") if not isinstance(o.get("val"), (dict, list)) else str(o.get("val"))[:120])
                if i not in self._prev:
                    self._prev[i] = key
                    continue
                if key != self._prev[i]:
                    self.events.append(
                        {
                            "id": i,
                            "val": o.get("val"),
                            "lc": o.get("lc"),
                            "ts": o.get("ts"),
                            "wall_host_s": wall,
                            "prev_lc": self._prev[i][0],
                        }
                    )
                    self._prev[i] = key
            time.sleep(self.period_s)


def rms_series(z: np.ndarray, win: int = 64) -> np.ndarray:
    mag2 = np.abs(z) ** 2
    if len(mag2) < win:
        return np.array([float(np.sqrt(np.mean(mag2)))])
    kernel = np.ones(win) / win
    return np.sqrt(np.convolve(mag2, kernel, mode="valid"))


def stft_db(z: np.ndarray, fs: float, nfft: int = 256, hop: int = 64):
    z = np.asarray(z, dtype=np.complex128)
    if len(z) < nfft:
        nfft = max(16, len(z) // 2 * 2)
        hop = max(1, nfft // 4)
    win = np.hanning(nfft)
    frames = []
    for i in range(0, len(z) - nfft + 1, hop):
        seg = z[i : i + nfft] * win
        X = np.fft.fftshift(np.fft.fft(seg))
        frames.append(10 * np.log10(np.abs(X) ** 2 + 1e-18))
    if not frames:
        return None, None, None
    S = np.vstack(frames).T
    freqs = np.fft.fftshift(np.fft.fftfreq(nfft, 1 / fs))
    times = (np.arange(S.shape[1]) * hop + nfft / 2) / fs
    return times, freqs, S


def analyze_capture(z: np.ndarray, fs: float) -> dict:
    z = np.asarray(z, dtype=np.complex128)
    mag = np.abs(z)
    rms = float(np.sqrt(np.mean(mag**2)))
    peak_env = float(np.max(mag))
    dc = float(np.abs(np.mean(z)))
    saturated = rms >= SAT_RMS
    # DC-dominated flatline (common LO/sat artifact)
    flat_dc = bool(peak_env > 0 and abs(rms - dc) / max(peak_env, 1e-9) < 0.02 and float(np.std(mag)) < 1.0)
    rs = rms_series(z, 64)
    rms_peak = float(np.max(rs)) if len(rs) else rms
    med = float(np.median(mag))
    thr = max(3.5 * med, 0.3 * peak_env) if med > 0 else peak_env
    above = mag >= thr
    best = cur = 0
    start = best_s = 0
    for i, a in enumerate(above):
        if a:
            if cur == 0:
                start = i
            cur += 1
            if cur > best:
                best, best_s = cur, start
        else:
            cur = 0
    burst = z[best_s : best_s + best] if best > 8 else z
    sp_full = spectrum(z, fs)
    sp_burst = spectrum(burst, fs) if len(burst) >= 16 else sp_full
    freqs = np.asarray(sp_full["freqs_hz"])
    dbfs = np.asarray(sp_full["dbfs"])
    p = 10.0 ** (dbfs / 10.0)
    band = (np.abs(freqs) <= BAND_HZ) & (np.abs(freqs) >= DC_EXCLUDE_HZ)
    band_power = float(np.sum(p[band])) if band.any() else 0.0
    bf = np.asarray(sp_burst["freqs_hz"])
    bd = np.asarray(sp_burst["dbfs"])
    pk = int(np.argmax(bd))
    mask = bd >= (bd[pk] - 6.0)
    if mask.any():
        occ = float(bf[mask].max() - bf[mask].min())
        blo, bhi = float(bf[mask].min()), float(bf[mask].max())
    else:
        occ = blo = bhi = None
    # IQ distribution
    re = np.real(z)
    im = np.imag(z)
    return {
        "rms": rms,
        "peak_env": peak_env,
        "rms_peak_slide64": rms_peak,
        "dc_abs": dc,
        "noise_floor_proxy_median_mag": med,
        "clip_frac_mag_ge_120": float(np.mean(mag >= 120)),
        "saturated": saturated,
        "flat_dc_artifact": flat_dc,
        "spectrum_trust": (not saturated) and (not flat_dc),
        "burst_samples": int(best),
        "burst_start_sample": int(best_s),
        "burst_duration_s": (best / fs) if fs else None,
        "band_power_pm2mhz": band_power,
        "spectrum_peak_bb_hz": float(sp_full["peak_freq_hz"]),
        "spectrum_peak_dbfs": float(sp_full["peak_dbfs"]),
        "burst_spectrum_peak_bb_hz": float(sp_burst["peak_freq_hz"]),
        "burst_occ6db_width_hz": occ,
        "burst_occ6db_lo_hz": blo,
        "burst_occ6db_hi_hz": bhi,
        "iq_real_mean": float(np.mean(re)),
        "iq_imag_mean": float(np.mean(im)),
        "iq_real_std": float(np.std(re)),
        "iq_imag_std": float(np.std(im)),
        "fs_hz": float(fs),
        "n": int(len(z)),
    }


def save_iq(path: Path, z, meta: dict) -> None:
    raw = np.empty((len(z), 2), dtype=np.float32)
    raw[:, 0] = np.real(z)
    raw[:, 1] = np.imag(z)
    path.write_bytes(raw.tobytes())
    path.with_suffix(".json").write_text(json.dumps(meta, indent=2) + "\n")


def plot_bundle(stem: Path, z, fs: float, title: str, metrics: dict) -> dict:
    paths = {}
    rs = rms_series(z, 64)
    tr = np.arange(len(rs)) / fs
    fig, ax = plt.subplots(figsize=(8, 2.8))
    ax.plot(tr * 1e3, rs, lw=0.8)
    ax.set_xlabel("time (ms)")
    ax.set_ylabel("|z| RMS (slide64)")
    ax.set_title(f"{title} — power proxy")
    ax.grid(True, alpha=0.3)
    p = stem.with_name(stem.name + "_power.png")
    fig.tight_layout()
    fig.savefig(p, dpi=120)
    plt.close(fig)
    paths["power"] = str(p.relative_to(ROOT))

    sp = spectrum(z, fs)
    fig, ax = plt.subplots(figsize=(8, 2.8))
    ax.plot(np.asarray(sp["freqs_hz"]) / 1e6, sp["dbfs"], lw=0.7)
    ax.set_xlabel("BB MHz vs configured LO")
    ax.set_ylabel("dBFS rel")
    ax.set_title(f"{title} — full FFT")
    ax.grid(True, alpha=0.3)
    p = stem.with_name(stem.name + "_spectrum.png")
    fig.tight_layout()
    fig.savefig(p, dpi=120)
    plt.close(fig)
    paths["spectrum"] = str(p.relative_to(ROOT))

    bs = metrics["burst_start_sample"]
    bn = max(metrics["burst_samples"], 64)
    burst = z[bs : bs + bn]
    spb = spectrum(burst, fs) if len(burst) >= 16 else sp
    fig, ax = plt.subplots(figsize=(8, 2.8))
    ax.plot(np.asarray(spb["freqs_hz"]) / 1e6, spb["dbfs"], lw=0.7, color="C1")
    ax.set_xlabel("BB MHz vs configured LO")
    ax.set_ylabel("dBFS rel")
    ax.set_title(f"{title} — burst-centered FFT")
    ax.grid(True, alpha=0.3)
    p = stem.with_name(stem.name + "_burst_fft.png")
    fig.tight_layout()
    fig.savefig(p, dpi=120)
    plt.close(fig)
    paths["burst_fft"] = str(p.relative_to(ROOT))

    times, freqs, S = stft_db(z, fs)
    if S is not None:
        fig, ax = plt.subplots(figsize=(8, 3.2))
        extent = [times[0] * 1e3, times[-1] * 1e3, freqs[0] / 1e6, freqs[-1] / 1e6]
        im = ax.imshow(S, origin="lower", aspect="auto", extent=extent, cmap="viridis")
        ax.set_xlabel("time (ms)")
        ax.set_ylabel("BB MHz")
        ax.set_title(f"{title} — STFT")
        fig.colorbar(im, ax=ax, fraction=0.046, pad=0.04)
        p = stem.with_name(stem.name + "_waterfall.png")
        fig.tight_layout()
        fig.savefig(p, dpi=120)
        plt.close(fig)
        paths["waterfall"] = str(p.relative_to(ROOT))

    fig, ax = plt.subplots(figsize=(8, 2.6))
    tb = np.arange(len(burst)) / fs * 1e3
    ax.plot(tb, np.real(burst), lw=0.6, label="I")
    ax.plot(tb, np.imag(burst), lw=0.6, label="Q")
    ax.set_xlabel("burst time (ms)")
    ax.set_ylabel("amp")
    ax.set_title(f"{title} — IQ burst window")
    ax.legend(loc="upper right", fontsize=8)
    ax.grid(True, alpha=0.3)
    p = stem.with_name(stem.name + "_iq.png")
    fig.tight_layout()
    fig.savefig(p, dpi=120)
    plt.close(fig)
    paths["iq"] = str(p.relative_to(ROOT))
    return paths


RATE_HZ = {0: 80e6, 1: 40e6, 6: 16e6}


class Cap16Rx:
    """SerialLab CAP16 client that tolerates already-booted hubs.

    Opening USB CDC often reboots ESP-Hub; we wait for 'SerialLab ready'
    OR accept an already-live port that answers IQ CFG.
    Never touches SLZB/ZNP.
    """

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
        # Fast path: already live?
        self.ser.reset_input_buffer()
        self.ser.write(b"IQ CFG 64 6 2400\n")
        line = self._readline(2.0)
        if line.startswith("OK") or line.startswith("ERR"):
            # drain any residual
            self.ser.reset_input_buffer()
            return
        # Boot path: wait for banner (open often resets ESP-Hub)
        boot = (line + "\n").encode() if line else b""
        t0 = time.time()
        while time.time() - t0 < boot_timeout:
            chunk = self.ser.read(4096)
            if chunk:
                boot += chunk
            if b"SerialLab ready" in boot or b"[SYS] state=ready" in boot:
                # hub keeps printing after ready; drain then retry CFG
                time.sleep(1.2)
                self.ser.reset_input_buffer()
                for _ in range(8):
                    self.ser.write(b"IQ CFG 64 6 2400\n")
                    conf = self._readline(2.5)
                    if conf.startswith("OK") or conf.startswith("ERR"):
                        self.ser.reset_input_buffer()
                        return
                    # ignore hub log lines; brief pause
                    time.sleep(0.4)
                    self.ser.reset_input_buffer()
                raise RuntimeError(f"SerialLab banner seen but CFG failed last={conf!r}")
        raise RuntimeError("IqSerialLab not ready (no banner / CFG)")

    def close(self) -> None:
        try:
            self.ser.close()
        except Exception:
            pass

    def cfg(self, samples: int, rate: int, freq_mhz: int) -> str:
        self.ser.reset_input_buffer()
        self.ser.write(f"IQ CFG {samples} {rate} {freq_mhz}\n".encode())
        t0 = time.time()
        while time.time() - t0 < 4:
            line = self._readline(1.5)
            if line.startswith("OK") or line.startswith("ERR"):
                return line
        return ""

    def cap16(self, samples: int, rate: int) -> tuple[str, bytes]:
        self.ser.reset_input_buffer()
        self.ser.write(f"CAP16 {samples} {rate}\n".encode())
        t0 = time.time()
        header = ""
        while time.time() - t0 < 20:
            line = self._readline(2.0)
            if line.startswith("DATA ") or line.startswith("ERR "):
                header = line
                break
        if not header.startswith("DATA "):
            raise RuntimeError(f"CAP16 fail: {header!r}")
        parts = header.split()
        n = int(parts[1])
        crc_hex = parts[2].lower()
        nbytes = n * 2
        payload = b""
        t1 = time.time()
        while len(payload) < nbytes and time.time() - t1 < 40:
            payload += self.ser.read(nbytes - len(payload))
        if f"{zlib.crc32(payload) & 0xFFFFFFFF:08x}" != crc_hex:
            raise RuntimeError("CAP16 CRC mismatch")
        return header, payload


def cap16_stamped(rx: Cap16Rx, samples: int, rate: int, lo_mhz: int) -> dict:
    """CAP16 with host wall stamps around RF/transfer phases."""
    t_cfg0 = time.time()
    cfg = rx.cfg(samples, rate, lo_mhz)
    t_cfg1 = time.time()
    t_cmd = time.time()
    header, payload = rx.cap16(samples, rate)
    t_done = time.time()
    # header time approx = t_done - transfer; keep estimate honest
    t_header = t_cmd + max(0.0, (t_done - t_cmd) * 0.05)  # weak estimate; also store t_done
    _, _, z = decode_cap16(payload)
    z = np.asarray(z, dtype=np.complex128)
    fs = RATE_HZ[rate]
    m = analyze_capture(z, fs)
    return {
        "cfg": cfg,
        "header": header,
        "lo_mhz_configured": lo_mhz,
        "rate_code": rate,
        "samples": samples,
        "sample_rate_hz": fs,
        "t_cfg0": t_cfg0,
        "t_cfg1": t_cfg1,
        "t_cmd": t_cmd,
        "t_header_est": t_header,
        "t_done": t_done,
        # FACT: exact RF aperture bounds UNKNOWN; command issued at t_cmd, transfer done at t_done
        "rf_window_host_estimate": {
            "t_start": t_cmd,
            "t_end": t_done,
            "note": "USB transfer dominates t_done-t_cmd; RF likely near t_cmd",
        },
        "metrics": m,
        "z": z,
    }


def sw_event_ids() -> list[str]:
    return [
        f"{SW_PREFIX}.action",
        f"{SW_PREFIX}.single",
        f"{SW_PREFIX}.double",
        f"{SW_PREFIX}.hold",
        f"{SW_PREFIX}.msg_from_zigbee",
        f"{SW_PREFIX}.link_quality",
    ]


def th_event_ids() -> list[str]:
    return [
        f"{TH_PREFIX}.temperature",
        f"{TH_PREFIX}.humidity",
        f"{TH_PREFIX}.pressure",
        f"{TH_PREFIX}.msg_from_zigbee",
        f"{TH_PREFIX}.link_quality",
        f"{TH_PREFIX}.battery",
    ]


def classify_press_events(events: list[dict]) -> dict:
    """Pick best press label from polled edges."""
    actions = [e for e in events if e["id"].endswith(".action") and e.get("val") in ("single", "double", "hold")]
    msg = [e for e in events if e["id"].endswith(".msg_from_zigbee")]
    label = actions[0]["val"] if actions else None
    t_event = None
    src = None
    if actions:
        t_event = actions[0]["lc"] / 1000.0
        src = "action.lc"
    elif msg:
        t_event = msg[0]["lc"] / 1000.0
        src = "msg_from_zigbee.lc"
    return {
        "event_type": label,
        "event_timestamp_iob_s": t_event,
        "event_timestamp_source": src,
        "n_edges": len(events),
        "actions": actions,
        "messages": msg[:5],
        "all_events": events,
    }


def correlate_caps(caps: list[dict], t_event_s: float | None) -> list[dict]:
    rows = []
    for c in caps:
        row = {
            "cap_id": c["cap_id"],
            "lo": c["lo_mhz_configured"],
            "saturated": c["metrics"]["saturated"],
            "flat_dc": c["metrics"]["flat_dc_artifact"],
            "spectrum_trust": c["metrics"]["spectrum_trust"],
            "rms": c["metrics"]["rms"],
            "band_power_pm2mhz": c["metrics"]["band_power_pm2mhz"],
            "t_cmd": c["t_cmd"],
            "t_done": c["t_done"],
        }
        if t_event_s is None:
            row["event_in_rf_window_est"] = None
            row["dt_event_minus_t_cmd_s"] = None
        else:
            # honest: event vs command/done window (USB-dominated); not air-time proof
            row["event_in_cmd_done_window"] = c["t_cmd"] <= t_event_s <= c["t_done"]
            row["dt_event_minus_t_cmd_s"] = t_event_s - c["t_cmd"]
            row["dt_event_minus_t_done_s"] = t_event_s - c["t_done"]
        rows.append(row)
    return rows


def run_baseline(rx: Cap16Rx, los: list[int], n: int, rate: int, reps: int) -> dict:
    out_dir = OUT / "baseline"
    out_dir.mkdir(parents=True, exist_ok=True)
    rows = []
    for lo in los:
        for i in range(reps):
            cap = cap16_stamped(rx, n, rate, lo)
            z = cap.pop("z")
            stem = f"idle_lo{lo}_{i:02d}_{utc_now()}"
            meta = {k: v for k, v in cap.items() if k != "z"}
            meta["phase"] = "2c-baseline"
            meta["cap_id"] = stem
            save_iq(out_dir / f"{stem}.f32iq", z, meta)
            if meta["metrics"]["spectrum_trust"]:
                plots = plot_bundle(out_dir / stem, z, cap["sample_rate_hz"], stem, meta["metrics"])
                meta["plots"] = plots
            rows.append(meta)
            m = meta["metrics"]
            print(
                f"baseline LO={lo} i={i} rms={m['rms']:.1f} sat={m['saturated']} "
                f"flat={m['flat_dc_artifact']} trust={m['spectrum_trust']} wall={cap['t_done']-cap['t_cmd']:.3f}s"
            )
    summary = {
        "phase": "2c-baseline",
        "n": n,
        "rate": rate,
        "los": los,
        "reps": reps,
        "rows": [{k: r[k] for k in r if k != "z"} for r in rows],
        "unsat_trust_by_lo": {},
    }
    for lo in los:
        subset = [r for r in rows if r["lo_mhz_configured"] == lo]
        ok = [r for r in subset if r["metrics"]["spectrum_trust"]]
        summary["unsat_trust_by_lo"][str(lo)] = {
            "trust": len(ok),
            "total": len(subset),
            "rms_med": float(np.median([r["metrics"]["rms"] for r in subset])),
        }
    (OUT / "summaries" / "baseline_summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    return summary


def guided_press_trial(
    rx: Cap16Rx,
    *,
    event_type: str,
    test_id: str,
    los: list[int],
    n: int,
    rate: int,
    pre_caps: int,
    post_caps: int,
    countdown_s: float,
) -> dict:
    """Idle → announce press → dense CAP16 + event poll → idle."""
    sub = {"single": "single", "double": "double", "hold": "hold"}[event_type]
    out_dir = OUT / "wxkg11lm" / sub
    out_dir.mkdir(parents=True, exist_ok=True)
    plot_dir = out_dir / "plots"
    plot_dir.mkdir(exist_ok=True)

    poller = EventPoller(sw_event_ids(), period_s=0.06)
    poller.start()
    caps_meta = []
    lo_cycle = list(los)

    def one_cap(tag: str, idx: int, lo: int) -> dict:
        cap = cap16_stamped(rx, n, rate, lo)
        z = cap.pop("z")
        stem = f"{test_id}_{tag}_{idx:03d}_lo{lo}_{utc_now()}"
        meta = {k: v for k, v in cap.items()}
        meta.update(
            {
                "cap_id": stem,
                "test_id": test_id,
                "tag": tag,
                "device_ieee": f"0x{SW_IEEE}",
                "requested_event_type": event_type,
                "phase": "2c",
            }
        )
        save_iq(out_dir / f"{stem}.f32iq", z, meta)
        # Always plot for the first single-once style evaluation when trust or near event
        if meta["metrics"]["spectrum_trust"] or tag in ("press", "post"):
            try:
                meta["plots"] = plot_bundle(plot_dir / stem, z, meta["sample_rate_hz"], stem, meta["metrics"])
            except Exception as e:
                meta["plot_error"] = str(e)
        # drop heavy z
        caps_meta.append(meta)
        m = meta["metrics"]
        print(
            f"  [{tag} {idx}] LO={lo} rms={m['rms']:.1f} sat={m['saturated']} "
            f"trust={m['spectrum_trust']} bandP={m['band_power_pm2mhz']:.3e}"
        )
        return meta

    print(f"\n=== {test_id} idle pre ({pre_caps} caps) ===")
    for i in range(pre_caps):
        one_cap("pre", i, lo_cycle[i % len(lo_cycle)])

    print("\n" + "!" * 60)
    if event_type == "single":
        print("PRESS NOW — einmal kurz drücken (single)")
    elif event_type == "double":
        print("PRESS NOW — zweimal kurz (double)")
    else:
        print("PRESS NOW — halten (hold ~1s) dann loslassen")
    print("!" * 60 + "\n")
    sys.stdout.flush()
    time.sleep(countdown_s)

    n_press = max(8, post_caps)  # denser during/after press window
    print(f"=== {test_id} press window ({n_press} caps) ===")
    t_announce = time.time()
    for i in range(n_press):
        one_cap("press", i, lo_cycle[i % len(lo_cycle)])
        # stop early if we already saw the desired action and took a few more
        wanted = [e for e in poller.events if e["id"].endswith(".action") and e.get("val") == event_type]
        if wanted and i >= 3:
            break

    print(f"=== {test_id} idle post ({post_caps} caps) ===")
    for i in range(post_caps):
        one_cap("post", i, lo_cycle[i % len(lo_cycle)])

    time.sleep(0.3)
    poller.stop()
    ev = classify_press_events(poller.events)
    corr = correlate_caps(caps_meta, ev["event_timestamp_iob_s"])

    # idle vs press contrast on trusted captures
    def stats(tag):
        rows = [c for c in caps_meta if c["tag"] == tag and c["metrics"]["spectrum_trust"]]
        if not rows:
            return {"n_trust": 0}
        return {
            "n_trust": len(rows),
            "rms_med": float(np.median([c["metrics"]["rms"] for c in rows])),
            "rms_p95": float(np.percentile([c["metrics"]["rms"] for c in rows], 95)),
            "band_p95": float(np.percentile([c["metrics"]["band_power_pm2mhz"] for c in rows], 95)),
            "peak_p95": float(np.percentile([c["metrics"]["peak_env"] for c in rows], 95)),
        }

    trial = {
        "test_id": test_id,
        "device_ieee": f"0x{SW_IEEE}",
        "event_type_requested": event_type,
        "event_type_observed": ev["event_type"],
        "event_timestamp_iob_s": ev["event_timestamp_iob_s"],
        "event_timestamp_source": ev["event_timestamp_source"],
        "t_announce_host_s": t_announce,
        "coordinator_event": ev["event_type"] == event_type or (ev["n_edges"] > 0 and ev["event_type"] is not None),
        "iq_capture_count": len(caps_meta),
        "correlation": corr,
        "contrast": {"pre": stats("pre"), "press": stats("press"), "post": stats("post")},
        "events": ev,
        "captures": [{k: c[k] for k in c if k != "z"} for c in caps_meta],
        "timebases": {
            "host_wall": "time.time() on CAP16 host",
            "iob_lc_ms": "ioBroker state.lc",
            "rf_window": "t_cmd..t_done host window (USB-dominated); NOT calibrated air-time",
            "sync": "NOT force-synced",
            "slzb": "owned by zigbee.0 — not opened by this script",
        },
        "rx": {"n": n, "rate": rate, "los": los, "port": RX_PORT},
    }
    path = out_dir / f"{test_id}_trial.json"
    path.write_text(json.dumps(trial, indent=2) + "\n")
    print(
        f"TRIAL {test_id}: coord_event={trial['coordinator_event']} observed={ev['event_type']} "
        f"edges={ev['n_edges']} trust_pre={trial['contrast']['pre'].get('n_trust')} "
        f"trust_press={trial['contrast']['press'].get('n_trust')}"
    )
    return trial


def cw_chain_check(rx: Cap16Rx, n: int, rate: int, lo: int) -> dict:
    """Optional .89 CW control — measurement chain only."""
    out_dir = OUT / "baseline" / "cw89"
    out_dir.mkdir(parents=True, exist_ok=True)
    tx = NcoIqTx(TX_PORT)
    rows = []
    try:
        info = tx.info()
        try:
            tx.stop()
        except Exception:
            pass
        # off
        for i in range(2):
            cap = cap16_stamped(rx, n, rate, lo)
            z = cap.pop("z")
            stem = f"cw89_off_{i}_{utc_now()}"
            meta = {**{k: v for k, v in cap.items()}, "cap_id": stem, "tag": "cw_off"}
            save_iq(out_dir / f"{stem}.f32iq", z, meta)
            rows.append(meta)
        wf = make_cw(f_bb_hz=1e6, n=8192, amp=0.4, amp_scale=200)
        tx.load_iq10(wf.iq10)
        tx.nco(True)
        for i in range(3):
            box = {}

            def _hold():
                try:
                    box["r"] = tx.hold(1500)
                except Exception as e:
                    box["e"] = str(e)

            th = threading.Thread(target=_hold, daemon=True)
            th.start()
            time.sleep(0.15)
            cap = cap16_stamped(rx, n, rate, lo)
            th.join(timeout=5)
            z = cap.pop("z")
            stem = f"cw89_on_{i}_{utc_now()}"
            meta = {**{k: v for k, v in cap.items()}, "cap_id": stem, "tag": "cw_on", "hold": box}
            save_iq(out_dir / f"{stem}.f32iq", z, meta)
            if meta["metrics"]["spectrum_trust"]:
                meta["plots"] = plot_bundle(out_dir / stem, z, meta["sample_rate_hz"], stem, meta["metrics"])
            rows.append(meta)
            print(f"cw89 on i={i} rms={meta['metrics']['rms']:.1f} trust={meta['metrics']['spectrum_trust']}")
        try:
            tx.stop()
        except Exception:
            pass
    finally:
        tx.close()
    summary = {"phase": "2c-cw89-chain", "tx_info": info if "info" in dir() else None, "rows": rows}
    # scrub z if any
    (OUT / "summaries" / "cw89_chain.json").write_text(json.dumps(summary, indent=2, default=str) + "\n")
    return summary


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "mode",
        choices=["baseline", "single-once", "single-series", "double-series", "hold-series", "sensor-watch", "cw89"],
    )
    ap.add_argument("--n", type=int, default=DEFAULT_N)
    ap.add_argument("--rate", type=int, default=DEFAULT_RATE)
    ap.add_argument("--reps", type=int, default=5)
    ap.add_argument("--pre", type=int, default=3)
    ap.add_argument("--post", type=int, default=3)
    ap.add_argument("--countdown", type=float, default=2.0)
    ap.add_argument("--los", default="2400,2405,2410")
    args = ap.parse_args()
    los = [int(x) for x in args.los.split(",") if x.strip()]

    for d in [
        OUT / "baseline",
        OUT / "wxkg11lm" / "single",
        OUT / "wxkg11lm" / "double",
        OUT / "wxkg11lm" / "hold",
        OUT / "wsdcgq11lm",
        OUT / "summaries",
        OUT / "captures",
        OUT / "spectra",
        OUT / "waterfalls",
    ]:
        d.mkdir(parents=True, exist_ok=True)

    # connectivity check
    conn = iob_get("zigbee.0.info.connection")
    print("zigbee.0.connection", conn.get("val"), "host", utc_now())

    rx = Cap16Rx(RX_PORT, boot_timeout=90)
    try:
        if args.mode == "baseline":
            run_baseline(rx, los, args.n, args.rate, args.reps)
        elif args.mode == "cw89":
            cw_chain_check(rx, args.n, args.rate, los[0])
        elif args.mode == "single-once":
            guided_press_trial(
                rx,
                event_type="single",
                test_id=f"S_{utc_now()[:15]}",
                los=los,
                n=args.n,
                rate=args.rate,
                pre_caps=args.pre,
                post_caps=args.post,
                countdown_s=args.countdown,
            )
        elif args.mode == "single-series":
            trials = []
            for i in range(1, args.reps + 1):
                trials.append(
                    guided_press_trial(
                        rx,
                        event_type="single",
                        test_id=f"S{i:02d}",
                        los=los,
                        n=args.n,
                        rate=args.rate,
                        pre_caps=args.pre,
                        post_caps=args.post,
                        countdown_s=args.countdown,
                    )
                )
                time.sleep(3.0)
            (OUT / "summaries" / "single_series.json").write_text(json.dumps(trials, indent=2) + "\n")
        elif args.mode == "double-series":
            trials = []
            for i in range(1, args.reps + 1):
                trials.append(
                    guided_press_trial(
                        rx,
                        event_type="double",
                        test_id=f"D{i:02d}",
                        los=los,
                        n=args.n,
                        rate=args.rate,
                        pre_caps=args.pre,
                        post_caps=args.post,
                        countdown_s=args.countdown,
                    )
                )
                time.sleep(3.0)
            (OUT / "summaries" / "double_series.json").write_text(json.dumps(trials, indent=2) + "\n")
        elif args.mode == "hold-series":
            trials = []
            for i in range(1, args.reps + 1):
                trials.append(
                    guided_press_trial(
                        rx,
                        event_type="hold",
                        test_id=f"H{i:02d}",
                        los=los,
                        n=args.n,
                        rate=args.rate,
                        pre_caps=args.pre,
                        post_caps=args.post,
                        countdown_s=args.countdown,
                    )
                )
                time.sleep(3.0)
            (OUT / "summaries" / "hold_series.json").write_text(json.dumps(trials, indent=2) + "\n")
        elif args.mode == "sensor-watch":
            # watch TH reports while capturing
            out_dir = OUT / "wsdcgq11lm"
            poller = EventPoller(th_event_ids(), 0.1)
            poller.start()
            caps = []
            print("sensor-watch: capturing while polling WSDCGQ11LM for 60s")
            t_end = time.time() + 60
            i = 0
            while time.time() < t_end:
                lo = los[i % len(los)]
                cap = cap16_stamped(rx, args.n, args.rate, lo)
                z = cap.pop("z")
                stem = f"TH_{i:03d}_lo{lo}_{utc_now()}"
                meta = {**cap, "cap_id": stem, "device_ieee": f"0x{TH_IEEE}"}
                save_iq(out_dir / f"{stem}.f32iq", z, meta)
                caps.append(meta)
                i += 1
                print(f"TH cap {i} LO={lo} rms={meta['metrics']['rms']:.1f} trust={meta['metrics']['spectrum_trust']}")
            poller.stop()
            summary = {
                "phase": "2c-sensor-watch",
                "events": poller.events,
                "captures": caps,
                "correlation": correlate_caps(caps, None),
            }
            # attach per-event correlation
            for e in poller.events:
                if e.get("lc"):
                    e["corr"] = correlate_caps(caps, e["lc"] / 1000.0)
            (OUT / "summaries" / "sensor_watch.json").write_text(json.dumps(summary, indent=2, default=str) + "\n")
    finally:
        rx.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
