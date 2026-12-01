#!/usr/bin/env python3
"""A-2026-134 Phase 2 — minimal SLZB TX A/B/A attribution vs esp-iq CAP16.

Constraints:
- No C6/H2 sniffer
- No AF.DataRequest floods (Phase-1 ~28k rejected)
- Prefer exactly 1 AF.DataRequest per TX event (fallback ≤3)
- Reuse SerialLab CAP16 / iqviz / NcoIqTx
- Honest PASS/PARTIAL/FAIL on SLZB attribution only
"""
from __future__ import annotations

import asyncio
import json
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "host/analyzer"), str(ROOT / "host/analyzer/sources")]

from cap16_source import capture_cap16  # noqa: E402
from iqviz import spectrum  # noqa: E402
from nco_iq_loopback import NcoIqTx, SerialLabRx  # noqa: E402
from waveforms.cw import make_cw  # noqa: E402

OUT = ROOT / "docs/evidence/phase18-a134-slzb-iq/phase2"
for sub in ("baseline", "tx", "baseline_after", "cw89", "plots"):
    (OUT / sub).mkdir(parents=True, exist_ok=True)

RX_PORT = "/dev/ttyACM0"
TX_PORT = "/dev/ttyACM2"
SLZB = "socket://192.168.178.133:6638"

LO_MHZ = 2405
RATE = 6
N_RX = 16380
SAT_RMS = 170.0
BAND_HZ = 2.0e6
DC_EXCLUDE_HZ = 50e3

# Experimental design (short lab run — saturation retries dominated wall time)
ABA_CYCLES = 6
CAPS_PER_PHASE = 2
# Host cannot hard-sync a ~1ms CAP16 RF aperture to one air frame (USB latency).
# Use the smallest overlap sequence: 3 DataRequests fired concurrent with each TX CAP16.
TX_REQUESTS_PER_EVENT = 3  # few, not a flood; never a background infinite loop
MAX_REQUESTS_PER_CAPTURE = 3
MAX_UNSAT_TRIES = 3
CW_CAPS = 2

# Attribution thresholds (relative, dimensionless CAP16 units)
# Require TX distribution shift vs both idle phases, not a single optical FFT.
RMS_P95_RATIO_MIN = 1.4
PEAK_P95_RATIO_MIN = 1.5
BAND_P95_RATIO_MIN = 1.4
MIN_TX_UNSAT = 4
MIN_IDLE_UNSAT = 4


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S.%fZ")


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
        p = np.abs(X) ** 2
        frames.append(10 * np.log10(p + 1e-18))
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
    saturated = rms >= SAT_RMS
    # sliding RMS peak
    rs = rms_series(z, 64)
    rms_peak = float(np.max(rs)) if len(rs) else rms
    # envelope run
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
    # burst-centered occupied width (6 dB)
    bf = np.asarray(sp_burst["freqs_hz"])
    bd = np.asarray(sp_burst["dbfs"])
    pk = int(np.argmax(bd))
    mask = bd >= (bd[pk] - 6.0)
    if mask.any():
        occ = float(bf[mask].max() - bf[mask].min())
        blo, bhi = float(bf[mask].min()), float(bf[mask].max())
    else:
        occ = blo = bhi = None
    return {
        "rms": rms,
        "peak_env": peak_env,
        "rms_peak_slide64": rms_peak,
        "saturated": saturated,
        "spectrum_trust": not saturated,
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
    t = np.arange(len(z)) / fs
    mag = np.abs(z)
    rs = rms_series(z, 64)
    tr = np.arange(len(rs)) / fs

    # power / RMS over time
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

    # full + burst spectrum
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

    # waterfall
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

    # IQ burst trace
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


class ZnpOneShot:
    """Connect per TX event (CAP16 blocks long enough to stale a held ZNP socket)."""

    def __init__(self):
        self.network = None

    async def probe_network(self):
        from zigpy_znp.api import ZNP
        from zigpy_znp.config import CONFIG_SCHEMA

        znp = ZNP(CONFIG_SCHEMA({"device": {"path": SLZB}}))
        await znp.connect()
        await znp.load_network_info()
        self.network = {
            "channel": int(znp.network_info.channel),
            "pan_id": int(znp.network_info.pan_id),
            "ext_pan_id": str(znp.network_info.extended_pan_id),
            "ieee": str(znp.node_info.ieee),
            "model": znp.node_info.model,
            "version": znp.node_info.version,
            "nominal_fc_mhz_ieee": 2405 + 5 * (int(znp.network_info.channel) - 11),
        }
        await znp.disconnect()
        return self.network

    async def tx_event(self, n: int, tsn_base: int) -> list:
        """Fresh connect → exactly n DataRequests → disconnect."""
        assert 1 <= n <= 3
        from zigpy_znp.api import ZNP
        from zigpy_znp.commands.af import AF, LatencyReq, TransmitOptions
        from zigpy_znp.config import CONFIG_SCHEMA
        import zigpy_znp.types as t

        znp = ZNP(
            CONFIG_SCHEMA(
                {
                    "device": {"path": SLZB},
                    "znp_config": {"sync_request_timeout": 5},
                }
            )
        )
        await znp.connect()
        await znp.load_network_info()
        try:
            await znp.request(
                AF.Register.Req(
                    Endpoint=1,
                    ProfileId=0x0104,
                    DeviceId=0x0000,
                    DeviceVersion=0,
                    LatencyReq=LatencyReq.NoLatencyReqs,
                    InputClusters=[],
                    OutputClusters=[0x0006],
                )
            )
        except Exception as e:
            reg_note = str(e)
        else:
            reg_note = None
        out = []
        for i in range(n):
            tsn = (tsn_base + i) & 0xFF
            payload = bytes([0x01, 0x00, tsn, 0xA1, 0x34])
            t0 = time.time()
            try:
                rsp = await znp.request(
                    AF.DataRequest.Req(
                        DstAddr=t.NWK(0xFFFF),
                        DstEndpoint=0xFF,
                        SrcEndpoint=1,
                        ClusterId=t.ClusterId(0x0006),
                        TSN=tsn,
                        Options=TransmitOptions.NONE,
                        Radius=3,
                        Data=payload,
                    )
                )
                status = str(getattr(rsp, "Status", rsp))
                err = None
            except Exception as e:
                status = "ERROR"
                err = f"{type(e).__name__}: {e}"
            out.append(
                {
                    "tsn": tsn,
                    "payload_len": len(payload),
                    "dst": "0xFFFF",
                    "dst_ep": 0xFF,
                    "src_ep": 1,
                    "cluster": "0x0006",
                    "options": "NONE",
                    "radius": 3,
                    "status": status,
                    "error": err,
                    "wall_s": time.time() - t0,
                    "register_note": reg_note,
                }
            )
        await znp.disconnect()
        return out

    async def close(self):
        return None


def run_coro(coro):
    return asyncio.run(coro)


def capture_unsat(rx: SerialLabRx, tag: str, cycle: int, idx: int, subdir: str) -> dict | None:
    last = None
    for attempt in range(MAX_UNSAT_TRIES):
        ts = utc_now()
        t0 = time.time()
        cap = capture_cap16(port=RX_PORT, samples=N_RX, rate_code=RATE, lo_mhz=LO_MHZ, rx=rx)
        dt = time.time() - t0
        z = np.asarray(cap.z)
        m = analyze_capture(z, cap.sample_rate_hz)
        stem = f"{tag}_c{cycle:02d}_{idx:02d}_a{attempt}_{ts}"
        iq_path = OUT / subdir / f"{stem}.f32iq"
        plot_stem = OUT / "plots" / stem
        meta = {
            "tag": tag,
            "cycle": cycle,
            "index": idx,
            "attempt": attempt,
            "timestamp_utc": ts,
            "lo_mhz_configured": LO_MHZ,
            "lo_note": "configured nominal center only; not absolute RF",
            "rate_code": RATE,
            "samples": N_RX,
            "sample_rate_hz": cap.sample_rate_hz,
            "capture_wall_s": dt,
            "metrics": m,
            "geometry": GEOMETRY,
        }
        save_iq(iq_path, z, meta)
        # Plots only for unsaturated windows (saturated flatlines burned Phase-2 wall time)
        if not m["saturated"]:
            plots = plot_bundle(plot_stem, z, cap.sample_rate_hz, stem, m)
            meta["plots"] = plots
        else:
            meta["plots"] = {}
        meta["iq_path"] = str(iq_path.relative_to(ROOT))
        last = meta
        print(
            f"  {tag} c{cycle}#{idx}/a{attempt} rms={m['rms']:.2f} peak={m['peak_env']:.2f} "
            f"bandP={m['band_power_pm2mhz']:.3e} sat={m['saturated']} burst_s={m['burst_duration_s']}"
        )
        if not m["saturated"]:
            return meta
    return last


GEOMETRY = {
    "slzb_position": "desk lab — SLZB-06 Ethernet/PoE unit at 192.168.178.133 (fixed shelf/desk placement)",
    "esp_iq_position": "ESP32-S3 .88 USB SerialLab on same lab desk (/dev/ttyACM0)",
    "esp89_position": "ESP32-S3 .89 NCO-IQ-TX (/dev/ttyACM2); idle except optional CW control",
    "distance": "UNKNOWN_NUMERIC — same-desk near-field; not surveyed with tape this run",
    "orientation": "antennas as previously used in Phase-17B/Phase-1 (no intentional re-aim this run)",
    "rx_lo_mhz_configured": LO_MHZ,
    "sample_rate": "16e6 (rate_code=6)",
    "capture_length_samples": N_RX,
    "gain": "ESP-IQ default SerialLab path (no explicit dB gain API used)",
    "environment": "indoor 2.4 GHz lab with ambient Wi-Fi; Phase-1 noted saturation at LO 2405",
    "mitigations": [
        "reject RMS>=170 windows",
        "A/B/A idle contrast",
        "single AF.DataRequest per TX event",
        "TransmitOptions.NONE to avoid APS ACK retries",
    ],
}


def pct(xs, p):
    return float(np.percentile(xs, p)) if xs else None


def summarize_phase(rows: list[dict]) -> dict:
    ok = [r for r in rows if not r["metrics"]["saturated"]]
    def vals(key):
        return [r["metrics"][key] for r in ok]

    return {
        "n_all": len(rows),
        "n_unsat": len(ok),
        "rms_med": pct(vals("rms"), 50),
        "rms_p95": pct(vals("rms"), 95),
        "peak_med": pct(vals("peak_env"), 50),
        "peak_p95": pct(vals("peak_env"), 95),
        "band_med": pct(vals("band_power_pm2mhz"), 50),
        "band_p95": pct(vals("band_power_pm2mhz"), 95),
        "rms_peak_slide_p95": pct(vals("rms_peak_slide64"), 95),
    }


def attribution_decision(idle_a, tx, idle_b) -> dict:
    gates = {
        "enough_idle_unsat": (idle_a["n_unsat"] + idle_b["n_unsat"]) >= MIN_IDLE_UNSAT,
        "enough_tx_unsat": tx["n_unsat"] >= MIN_TX_UNSAT,
    }
    idle_rms = np.nanmax([idle_a["rms_p95"] or 0, idle_b["rms_p95"] or 0])
    idle_peak = np.nanmax([idle_a["peak_p95"] or 0, idle_b["peak_p95"] or 0])
    idle_band = np.nanmax([idle_a["band_p95"] or 0, idle_b["band_p95"] or 0])
    ratios = {
        "rms_p95_vs_idle": (tx["rms_p95"] / idle_rms) if idle_rms else None,
        "peak_p95_vs_idle": (tx["peak_p95"] / idle_peak) if idle_peak else None,
        "band_p95_vs_idle": (tx["band_p95"] / idle_band) if idle_band else None,
    }
    gates["rms_shift"] = bool(ratios["rms_p95_vs_idle"] and ratios["rms_p95_vs_idle"] >= RMS_P95_RATIO_MIN)
    gates["peak_shift"] = bool(ratios["peak_p95_vs_idle"] and ratios["peak_p95_vs_idle"] >= PEAK_P95_RATIO_MIN)
    gates["band_shift"] = bool(ratios["band_p95_vs_idle"] and ratios["band_p95_vs_idle"] >= BAND_P95_RATIO_MIN)
    # require at least 2 of 3 energy shifts + sample counts
    energy_hits = sum(gates[k] for k in ("rms_shift", "peak_shift", "band_shift"))
    gates["energy_shift_2of3"] = energy_hits >= 2
    # A vs after-A consistency: idle phases should not themselves look like TX
    gates["idle_stable"] = True
    if idle_a["rms_p95"] and idle_b["rms_p95"] and idle_a["rms_p95"] > 0:
        # after baseline should not exceed pre by huge factor alone
        gates["idle_stable"] = (idle_b["rms_p95"] / idle_a["rms_p95"]) < 2.0

    proven = all(
        gates[k]
        for k in (
            "enough_idle_unsat",
            "enough_tx_unsat",
            "energy_shift_2of3",
            "idle_stable",
        )
    )
    # PARTIAL: some TX elevation but incomplete
    partial = (not proven) and gates["enough_tx_unsat"] and energy_hits >= 1 and gates["enough_idle_unsat"]

    if proven:
        verdict = "PASS"
        attr = "PROVEN"
    elif partial:
        verdict = "PARTIAL"
        attr = "NOT PROVEN"
    else:
        verdict = "FAIL"
        attr = "NOT PROVEN"

    # 802.15.4-likeness (qualitative, not decode)
    likeness = "INCONCLUSIVE"
    if proven and tx.get("band_p95"):
        likeness = "OBSERVED"  # still not decode; means RF event in expected band proxy
    elif partial:
        likeness = "INCONCLUSIVE"
    else:
        likeness = "NOT OBSERVED"

    return {
        "gates": gates,
        "ratios": ratios,
        "energy_hits": energy_hits,
        "VERDICT": verdict,
        "SLZB_attributed_RF_burst": attr,
        "ieee802154_like_RF_structure": likeness,
        "PHY_decode": "NOT ATTEMPTED",
    }


def main() -> int:
    summary = {
        "audit_id": "A-2026-134",
        "phase": 2,
        "title": "Minimal SLZB TX A/B/A attribution",
        "started_utc": utc_now(),
        "geometry": GEOMETRY,
        "tx_method": {
            "stack": "zigpy-znp AF.DataRequest",
            "requests_per_event": TX_REQUESTS_PER_EVENT,
            "dst": "0xFFFF broadcast",
            "cluster": "0x0006",
            "payload_len": 5,
            "options": "TransmitOptions.NONE (no APS ACK)",
            "expected": "One MAC/NWK data frame attempt per request; no APS retry storm",
            "note": "MAC-layer CSMA may still defer; Status.SUCCESS is ZNP accept, not RF sniffer proof",
        },
        "rx": {
            "lo_mhz_configured": LO_MHZ,
            "rate_code": RATE,
            "n": N_RX,
            "sat_rms": SAT_RMS,
        },
        "design": {
            "aba_cycles": ABA_CYCLES,
            "caps_per_phase": CAPS_PER_PHASE,
            "pattern": "A idle → B single TX + caps → A idle",
        },
    }

    znp = ZnpOneShot()
    summary["slzb_network"] = run_coro(znp.probe_network())
    print("ZNP", summary["slzb_network"])

    rx = SerialLabRx(RX_PORT, boot_timeout=60)
    rows_a, rows_tx, rows_b = [], [], []
    tx_log = []
    tsn = 0
    try:
        for c in range(ABA_CYCLES):
            print(f"=== cycle {c} A (idle) ===")
            for i in range(CAPS_PER_PHASE):
                r = capture_unsat(rx, "baseline", c, i, "baseline")
                if r:
                    rows_a.append(r)

            print(f"=== cycle {c} B (≤{TX_REQUESTS_PER_EVENT} DataRequest overlapped per CAP16) ===")
            for i in range(CAPS_PER_PHASE):
                box: dict = {}

                def _tx(box=box, tsn_base=tsn):
                    try:
                        box["requests"] = run_coro(znp.tx_event(TX_REQUESTS_PER_EVENT, tsn_base))
                    except Exception as e:
                        box["error"] = f"{type(e).__name__}: {e}"

                th = threading.Thread(target=_tx, daemon=True)
                th.start()
                time.sleep(0.02)
                r = capture_unsat(rx, "tx", c, i, "tx")
                th.join(timeout=30)
                tsn += TX_REQUESTS_PER_EVENT
                tx_log.append({"cycle": c, "cap_index": i, "tx": box, "t_utc": utc_now()})
                print("  TX", box)
                if r:
                    r["tx_event"] = box
                    rows_tx.append(r)

            print(f"=== cycle {c} A2 (idle after) ===")
            for i in range(CAPS_PER_PHASE):
                r = capture_unsat(rx, "baseline_after", c, i, "baseline_after")
                if r:
                    rows_b.append(r)

        # Optional .89 CW control (pipeline check only)
        print("=== CW .89 control ===")
        cw_rows = []
        try:
            tx = NcoIqTx(TX_PORT)
            try:
                tx.stop()
            except Exception:
                pass
            rep = tx.cmd("FREQ 2405", prefixes=("OK", "ERR"))
            method = {"FREQ_2405": rep}
            if not str(rep).startswith("OK"):
                method["CH1"] = tx.cmd("CH 1", prefixes=("OK", "ERR", "NCO-IQ-TX"))
            wf = make_cw(f_bb_hz=1e6, n=8192, amp=0.5, amp_scale=120)
            tx.load_iq10(wf.iq10)
            tx.nco(True)
            for i in range(CW_CAPS):
                box = {}

                def _h():
                    try:
                        box["r"] = tx.hold(1000)
                    except Exception as e:
                        box["e"] = str(e)

                th = threading.Thread(target=_h, daemon=True)
                th.start()
                time.sleep(0.12)
                r = capture_unsat(rx, "cw89", 0, i, "cw89")
                th.join(5)
                if r:
                    r["hold"] = box
                    r["tx_method"] = method
                    cw_rows.append(r)
            try:
                tx.stop()
            except Exception:
                pass
            tx.close()
            summary["cw89"] = {"ok": True, "captures": cw_rows, "method": method}
        except Exception as e:
            summary["cw89"] = {"ok": False, "error": str(e)}

        sa, stx, sb = summarize_phase(rows_a), summarize_phase(rows_tx), summarize_phase(rows_b)
        decision = attribution_decision(sa, stx, sb)
        summary.update(
            {
                "baseline_summary": sa,
                "tx_summary": stx,
                "baseline_after_summary": sb,
                "tx_log": tx_log,
                "n_tx_requests_total": sum(
                    len((x.get("tx") or {}).get("requests") or []) for x in tx_log
                ),
                "captures": {
                    "baseline": rows_a,
                    "tx": rows_tx,
                    "baseline_after": rows_b,
                },
                "decision": decision,
                "FACT": [
                    f"SLZB network {znp.network}",
                    f"TX events={len(tx_log)} × {TX_REQUESTS_PER_EVENT} AF.DataRequest (total {summary['n_tx_requests_total']})",
                    f"CAP16 LO_cfg={LO_MHZ} rate_code={RATE} N={N_RX}",
                    f"Unsat counts idleA={sa['n_unsat']} tx={stx['n_unsat']} idleB={sb['n_unsat']}",
                    f"idleA rms_p95={sa['rms_p95']} tx rms_p95={stx['rms_p95']} idleB rms_p95={sb['rms_p95']}",
                ],
                "INFERENCE": [
                    "A/B/A contrast uses distributional p95 shifts, not single FFT aesthetics",
                ],
                "HYPOTHESIS": [
                    "Successful DataRequest implies on-air 802.15.4 activity on ch11 when RF path is clear",
                ],
                "UNKNOWN": [
                    "Absolute RF Hz/dBm",
                    "PDU contents / O-QPSK decode",
                    "Exact desk distance",
                ],
                "REJECTED": [
                    "Phase-1 style multi-k frame floods as attribution method",
                    "PASS from a single pretty spectrum plot",
                    "Zigbee decode",
                ],
                "ended_utc": utc_now(),
                "VERDICT": decision["VERDICT"],
                "SLZB_attributed_RF_burst": decision["SLZB_attributed_RF_burst"],
                "ieee802154_like_RF_structure": decision["ieee802154_like_RF_structure"],
                "PHY_decode": "NOT ATTEMPTED",
            }
        )
        if decision["VERDICT"] == "PASS":
            summary["INFERENCE"].append(
                "TX-phase energy distributions exceed both idle phases → SLZB-attributed RF burst"
            )
        elif decision["VERDICT"] == "PARTIAL":
            summary["INFERENCE"].append("Some TX-linked elevation seen but attribution incomplete")
        else:
            summary["INFERENCE"].append("No reliable TX-vs-idle separation under this geometry/LO")

        (OUT / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
        print(json.dumps({k: summary[k] for k in ("VERDICT", "SLZB_attributed_RF_burst", "ieee802154_like_RF_structure", "n_tx_requests_total", "decision")}, indent=2))
        return 0
    finally:
        try:
            run_coro(znp.close())
        except Exception:
            pass
        rx.close()


if __name__ == "__main__":
    raise SystemExit(main())
