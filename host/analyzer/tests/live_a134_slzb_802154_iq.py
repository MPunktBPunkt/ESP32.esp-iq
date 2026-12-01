#!/usr/bin/env python3
"""A-2026-134 Phase 1 — SLZB-06 → esp-iq first real 802.15.4 IQ capture.

Controlled TX: zigpy-znp AF.DataRequest broadcast flood on Ch.11
RX: .88 SerialLab CAP16 @ nominal LO 2405 MHz

Does NOT claim Zigbee decode, absolute RF/Hz, or dBm.
"""
from __future__ import annotations

import asyncio
import json
import math
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "host/analyzer"), str(ROOT / "host/analyzer/sources")]

from cap16_source import capture_cap16  # noqa: E402
from iqviz import spectrum  # noqa: E402
from nco_iq_loopback import NcoIqTx, SerialLabRx  # noqa: E402
from waveforms.cw import make_cw  # noqa: E402

OUT = ROOT / "docs/evidence/phase18-a134-slzb-iq"
CAP_DIR = OUT / "captures"
SPEC_DIR = OUT / "spectrum"
CAP_DIR.mkdir(parents=True, exist_ok=True)
SPEC_DIR.mkdir(parents=True, exist_ok=True)

RX_PORT = "/dev/ttyACM0"
TX_PORT = "/dev/ttyACM2"  # .89 optional CW control
SLZB = "socket://192.168.178.133:6638"

LO_MHZ = 2405  # nominal config only — NOT absolute RF claim
RATE = 6  # 16 MS/s
N_RX = 16380
BASELINE_N = 10
TX_CAPTURE_N = 24
CW_CAPTURE_N = 3
MAX_TRIES_PER_POINT = 8
SAT_RMS = 170.0  # A-127: RMS≥170 → spectrum_trust=false

# Burst gate vs unsaturated baseline medians (CAP16 units / band power)
RMS_RATIO_MIN = 1.35
PEAK_ENV_RATIO_MIN = 1.8
BAND_POWER_RATIO_MIN = 1.5
BAND_HZ = 2.0e6  # expected ~2 MHz 802.15.4 occupancy window around DC @ LO=2405


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S.%fZ")


def analyze_z(z: np.ndarray, fs: float) -> dict:
    z = np.asarray(z, dtype=np.complex128)
    mag = np.abs(z)
    rms = float(np.sqrt(np.mean(mag**2)))
    peak_env = float(np.max(mag))
    saturated = rms >= SAT_RMS
    # envelope runs above max(4*median, 0.35*peak) when not flat-saturated
    med = float(np.median(mag))
    thr = max(4.0 * med, 0.35 * peak_env) if med > 0 else peak_env
    above = mag >= thr
    best = cur = 0
    start = best_s = 0
    for i, a in enumerate(above):
        if a:
            if cur == 0:
                start = i
            cur += 1
            if cur > best:
                best = cur
                best_s = start
        else:
            cur = 0
    burst_dur_s = best / fs if fs else None
    sp = spectrum(z, fs)
    freqs = np.asarray(sp["freqs_hz"])
    dbfs = np.asarray(sp["dbfs"])
    # relative linear power in ±BAND_HZ (exclude |f|<50 kHz DC spur)
    # reconstruct approx power from dbfs: p ∝ 10^(db/10)
    p = 10.0 ** (dbfs / 10.0)
    band = (np.abs(freqs) <= BAND_HZ) & (np.abs(freqs) >= 50e3)
    band_power = float(np.sum(p[band])) if band.any() else 0.0
    pk = int(np.argmax(dbfs))
    # occupied width around peak excluding exact DC-only peaks when possible
    mask = dbfs >= (dbfs[pk] - 6.0)
    if mask.any():
        f_hi = float(freqs[mask].max())
        f_lo = float(freqs[mask].min())
        occ = f_hi - f_lo
    else:
        f_lo = f_hi = occ = None
    return {
        "n": int(len(z)),
        "fs_hz": float(fs),
        "rms": rms,
        "peak_env": peak_env,
        "saturated": saturated,
        "spectrum_trust": (not saturated),
        "burst_samples": int(best),
        "burst_start_sample": int(best_s),
        "burst_duration_s": burst_dur_s,
        "band_power_pm2mhz": band_power,
        "spectrum_peak_bb_hz": float(sp["peak_freq_hz"]),
        "spectrum_peak_dbfs": float(sp["peak_dbfs"]),
        "occ6db_lo_hz": f_lo,
        "occ6db_hi_hz": f_hi,
        "occ6db_width_hz": occ,
    }


def save_iqcap(path: Path, z, meta: dict) -> None:
    """Minimal IQCAP-like sidecar: int16 IQ interleaved + JSON meta."""
    z = np.asarray(z)
    # CAP16 typically already near int16 scale; store float32 complex raw + meta
    raw = np.empty((len(z), 2), dtype=np.float32)
    raw[:, 0] = np.real(z)
    raw[:, 1] = np.imag(z)
    path.write_bytes(raw.tobytes())
    path.with_suffix(".json").write_text(json.dumps(meta, indent=2) + "\n")


def plot_spectrum(path: Path, z, fs: float, title: str) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    sp = spectrum(z, fs)
    fig, ax = plt.subplots(figsize=(8, 3.2))
    ax.plot(np.asarray(sp["freqs_hz"]) / 1e6, sp["dbfs"], lw=0.8)
    ax.set_xlabel("BB frequency (MHz) vs configured LO")
    ax.set_ylabel("dBFS (relative)")
    ax.set_title(title)
    ax.grid(True, alpha=0.3)
    fig.tight_layout()
    fig.savefig(path, dpi=120)
    plt.close(fig)


async def znp_tx_worker(stop_evt: asyncio.Event, stats: dict) -> None:
    from zigpy_znp.api import ZNP
    from zigpy_znp.commands.af import AF, LatencyReq, TransmitOptions
    from zigpy_znp.config import CONFIG_SCHEMA
    import zigpy_znp.types as t

    znp = ZNP(CONFIG_SCHEMA({"device": {"path": SLZB}}))
    await znp.connect()
    await znp.load_network_info()
    stats["network"] = {
        "channel": int(znp.network_info.channel),
        "pan_id": int(znp.network_info.pan_id),
        "ext_pan_id": str(znp.network_info.extended_pan_id),
        "ieee": str(znp.node_info.ieee),
        "model": znp.node_info.model,
        "manufacturer": znp.node_info.manufacturer,
        "version": znp.node_info.version,
        "nominal_center_mhz_ieee": 2405 + 5 * (int(znp.network_info.channel) - 11),
    }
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
        stats["register_note"] = str(e)

    stats["tx_ok"] = 0
    stats["tx_fail"] = 0
    i = 0
    while not stop_evt.is_set():
        try:
            await znp.request(
                AF.DataRequest.Req(
                    DstAddr=t.NWK(0xFFFF),
                    DstEndpoint=0xFF,
                    SrcEndpoint=1,
                    ClusterId=t.ClusterId(0x0006),
                    TSN=i & 0xFF,
                    Options=TransmitOptions.NONE,
                    Radius=3,
                    Data=bytes([0x01, 0x00, i & 0xFF, 0xAA, 0x55, 0xA1, 0x34]),
                )
            )
            stats["tx_ok"] += 1
        except Exception:
            stats["tx_fail"] += 1
        i += 1
        # small yield; keep RF busy for CAP16 coincidence
        await asyncio.sleep(0)
    await znp.disconnect()


def run_tx_thread(stop_flag: threading.Event, stats: dict) -> None:
    loop = asyncio.new_event_loop()
    stop_evt = asyncio.Event()

    async def runner():
        task = asyncio.create_task(znp_tx_worker(stop_evt, stats))
        while not stop_flag.is_set():
            await asyncio.sleep(0.05)
        stop_evt.set()
        await task

    loop.run_until_complete(runner())
    loop.close()


async def znp_sync_burst(n_frames: int = 40) -> dict:
    """Short exclusive-ish burst of AF.DataRequest frames (uses shared SLZB TCP)."""
    from zigpy_znp.api import ZNP
    from zigpy_znp.commands.af import AF, LatencyReq, TransmitOptions
    from zigpy_znp.config import CONFIG_SCHEMA
    import zigpy_znp.types as t

    # If background worker holds the socket, this will fail — caller may ignore.
    znp = ZNP(CONFIG_SCHEMA({"device": {"path": SLZB}}))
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
    except Exception:
        pass
    ok = fail = 0
    for i in range(n_frames):
        try:
            await znp.request(
                AF.DataRequest.Req(
                    DstAddr=t.NWK(0xFFFF),
                    DstEndpoint=0xFF,
                    SrcEndpoint=1,
                    ClusterId=t.ClusterId(0x0006),
                    TSN=i & 0xFF,
                    Options=TransmitOptions.NONE,
                    Radius=3,
                    Data=bytes([0x01, 0x00, i & 0xFF, 0xA1, 0x34, 0x01]),
                )
            )
            ok += 1
        except Exception:
            fail += 1
    await znp.disconnect()
    return {"ok": ok, "fail": fail}


def capture_one_unsaturated(rx: SerialLabRx, tag: str, index: int) -> dict | None:
    last = None
    for attempt in range(MAX_TRIES_PER_POINT):
        ts = utc_now()
        t0 = time.time()
        cap = capture_cap16(port=RX_PORT, samples=N_RX, rate_code=RATE, lo_mhz=LO_MHZ, rx=rx)
        dt = time.time() - t0
        z = np.asarray(cap.z)
        m = analyze_z(z, cap.sample_rate_hz)
        stem = f"{tag}_{index:02d}_a{attempt}_{ts}"
        iq_path = CAP_DIR / f"{stem}.f32iq"
        sp_path = SPEC_DIR / f"{stem}_spectrum.png"
        meta = {
            "tag": tag,
            "index": index,
            "attempt": attempt,
            "timestamp_utc": ts,
            "lo_mhz_configured": LO_MHZ,
            "lo_note": "configured nominal center only; not absolute RF measurement",
            "rate_code": RATE,
            "samples": N_RX,
            "sample_rate_hz": cap.sample_rate_hz,
            "capture_wall_s": dt,
            "metrics": m,
            "ieee802154_channel_expected": 11,
            "ieee802154_fc_mhz_nominal": 2405,
            "iq_path": str(iq_path.relative_to(ROOT)),
            "spectrum_path": str(sp_path.relative_to(ROOT)),
        }
        save_iqcap(iq_path, z, meta)
        plot_spectrum(
            sp_path,
            z,
            cap.sample_rate_hz,
            f"{tag}#{index} a{attempt} LO={LO_MHZ} sat={m['saturated']}",
        )
        last = meta
        print(
            f"  {tag}#{index}/a{attempt} rms={m['rms']:.2f} peak_env={m['peak_env']:.2f} "
            f"bandP={m['band_power_pm2mhz']:.3e} sat={m['saturated']} peak_bb={m['spectrum_peak_bb_hz']:.0f}"
        )
        if not m["saturated"]:
            return meta
    return last


def capture_series(rx: SerialLabRx, tag: str, n: int) -> list[dict]:
    rows = []
    for i in range(n):
        row = capture_one_unsaturated(rx, tag, i)
        if row is not None:
            rows.append(row)
    return rows


def main() -> int:
    summary: dict = {
        "audit_id": "A-2026-134",
        "phase": "1-slzb-source-characterization-first-iq",
        "started_utc": utc_now(),
        "geometry": {
            "tx": "SLZB-06 192.168.178.133:6638 AF.DataRequest broadcast flood",
            "rx": "ESP32-S3 .88 CAP16 SerialLab",
            "lo_mhz_configured": LO_MHZ,
            "absolute_rf": "UNKNOWN",
            "absolute_dbm": "UNKNOWN",
        },
        "limits": {
            "no_zigbee_decode": True,
            "trust_span_mhz": 5,
            "claim": "RF burst presence vs baseline only",
        },
    }

    rx = SerialLabRx(RX_PORT, boot_timeout=60)
    try:
        print("=== baseline (TX off) ===")
        baseline = capture_series(rx, "baseline", BASELINE_N)
        base_ok = [r for r in baseline if not r["metrics"]["saturated"]]
        if len(base_ok) < 3:
            raise RuntimeError(f"insufficient unsaturated baseline captures: {len(base_ok)}")
        b_rms = [r["metrics"]["rms"] for r in base_ok]
        b_peak = [r["metrics"]["peak_env"] for r in base_ok]
        b_band = [r["metrics"]["band_power_pm2mhz"] for r in base_ok]
        base_rms_med = float(np.median(b_rms))
        base_peak_med = float(np.median(b_peak))
        base_band_med = float(np.median(b_band))
        summary["baseline"] = {
            "captures": baseline,
            "unsaturated_n": len(base_ok),
            "rms_median_unsat": base_rms_med,
            "peak_env_median_unsat": base_peak_med,
            "band_power_median_unsat": base_band_med,
        }

        print("=== SLZB AF.DataRequest TX + CAP16 (synced bursts) ===")
        # Document network once
        net_info: dict = {}
        try:
            net_info = asyncio.run(znp_sync_burst(5))
        except Exception as e:
            net_info = {"probe_error": str(e)}
        # Re-read network via short connect
        async def _net():
            from zigpy_znp.api import ZNP
            from zigpy_znp.config import CONFIG_SCHEMA

            znp = ZNP(CONFIG_SCHEMA({"device": {"path": SLZB}}))
            await znp.connect()
            await znp.load_network_info()
            info = {
                "channel": int(znp.network_info.channel),
                "pan_id": int(znp.network_info.pan_id),
                "ext_pan_id": str(znp.network_info.extended_pan_id),
                "ieee": str(znp.node_info.ieee),
                "model": znp.node_info.model,
                "manufacturer": znp.node_info.manufacturer,
                "version": znp.node_info.version,
                "nominal_center_mhz_ieee": 2405 + 5 * (int(znp.network_info.channel) - 11),
            }
            await znp.disconnect()
            return info

        network = asyncio.run(_net())
        tx_caps = []
        tx_ok_total = tx_fail_total = 0
        for i in range(TX_CAPTURE_N):
            stop = threading.Event()
            box: dict = {"tx_ok": 0, "tx_fail": 0}

            def _tx(stop=stop, box=box):
                try:
                    # reuse continuous worker for this capture window
                    run_tx_thread(stop, box)
                except Exception as e:
                    box["err"] = str(e)

            th = threading.Thread(target=_tx, daemon=True)
            th.start()
            time.sleep(0.15)
            row = capture_one_unsaturated(rx, "slzb_tx", i)
            stop.set()
            th.join(timeout=30)
            if row is not None:
                row["tx_worker"] = {
                    "tx_ok": box.get("tx_ok"),
                    "tx_fail": box.get("tx_fail"),
                    "err": box.get("err"),
                    "network": box.get("network"),
                }
                tx_caps.append(row)
            tx_ok_total += int(box.get("tx_ok") or 0)
            tx_fail_total += int(box.get("tx_fail") or 0)
            print(f"    tx_worker ok={box.get('tx_ok')} fail={box.get('tx_fail')} err={box.get('err')}")
        stats = {
            "network": network,
            "tx_ok": tx_ok_total,
            "tx_fail": tx_fail_total,
            "probe": net_info,
            "mode": "per_capture_continuous_AF_DataRequest_worker",
        }
        summary["slzb_tx"] = {
            "znp_stats": stats,
            "captures": tx_caps,
        }

        detections = []
        for r in tx_caps:
            m = r["metrics"]
            if m["saturated"]:
                detections.append({"index": r["index"], "hit": False, "reason": "saturated"})
                continue
            rms_ratio = m["rms"] / base_rms_med if base_rms_med else 0.0
            peak_ratio = m["peak_env"] / base_peak_med if base_peak_med else 0.0
            band_ratio = m["band_power_pm2mhz"] / base_band_med if base_band_med else 0.0
            hit = (
                rms_ratio >= RMS_RATIO_MIN
                or peak_ratio >= PEAK_ENV_RATIO_MIN
                or band_ratio >= BAND_POWER_RATIO_MIN
            )
            detections.append(
                {
                    "index": r["index"],
                    "hit": hit,
                    "rms_ratio": rms_ratio,
                    "peak_ratio": peak_ratio,
                    "band_power_ratio": band_ratio,
                    "burst_duration_s": m["burst_duration_s"],
                    "occ6db_width_hz": m["occ6db_width_hz"],
                    "spectrum_peak_bb_hz": m["spectrum_peak_bb_hz"],
                }
            )
        n_hit = sum(1 for d in detections if d["hit"])
        n_unsat_tx = sum(1 for r in tx_caps if not r["metrics"]["saturated"])
        summary["burst_detection"] = {
            "rms_ratio_min": RMS_RATIO_MIN,
            "peak_env_ratio_min": PEAK_ENV_RATIO_MIN,
            "band_power_ratio_min": BAND_POWER_RATIO_MIN,
            "detections": detections,
            "hits": n_hit,
            "unsaturated_tx_captures": n_unsat_tx,
            "total": len(detections),
            "hit_rate_vs_all": n_hit / len(detections) if detections else 0.0,
            "hit_rate_vs_unsat": n_hit / n_unsat_tx if n_unsat_tx else 0.0,
        }

        # Optional .89 CW control near 2405
        print("=== optional .89 CW control ===")
        cw_rows = []
        try:
            tx = NcoIqTx(TX_PORT)
            try:
                tx.stop()
            except Exception:
                pass
            # Prefer FREQ 2405 experimental; fall back CH1
            rep = tx.cmd("FREQ 2405", prefixes=("OK", "ERR"))
            cw_method = {"FREQ_2405": rep}
            if not str(rep).startswith("OK"):
                rep2 = tx.cmd("CH 1", prefixes=("OK", "ERR", "NCO-IQ-TX"))
                cw_method["CH_1_fallback"] = rep2
            wf = make_cw(f_bb_hz=1.0e6, n=8192, amp=0.5, amp_scale=120.0)
            tx.load_iq10(wf.iq10)
            tx.nco(True)
            for i in range(CW_CAPTURE_N):
                box = {}

                def _h():
                    try:
                        box["reply"] = tx.hold(1200)
                    except Exception as e:
                        box["err"] = str(e)

                th2 = threading.Thread(target=_h, daemon=True)
                th2.start()
                time.sleep(0.15)
                ts = utc_now()
                cap = capture_cap16(port=RX_PORT, samples=N_RX, rate_code=RATE, lo_mhz=LO_MHZ, rx=rx)
                th2.join(5)
                z = np.asarray(cap.z)
                m = analyze_z(z, cap.sample_rate_hz)
                stem = f"cw89_{i:02d}_{ts}"
                iq_path = CAP_DIR / f"{stem}.f32iq"
                sp_path = SPEC_DIR / f"{stem}_spectrum.png"
                meta = {
                    "tag": "cw89",
                    "index": i,
                    "timestamp_utc": ts,
                    "lo_mhz_configured": LO_MHZ,
                    "tx_method": cw_method,
                    "metrics": m,
                    "note": "instrument control only; not SLZB calibration",
                }
                save_iqcap(iq_path, z, meta)
                plot_spectrum(sp_path, z, cap.sample_rate_hz, f"cw89#{i}")
                cw_rows.append({**meta, "iq_path": str(iq_path.relative_to(ROOT)), "hold": box})
                print(f"  cw89#{i} rms={m['rms']:.2f} peak_bb={m['spectrum_peak_bb_hz']:.0f}")
            try:
                tx.stop()
            except Exception:
                pass
            tx.close()
            summary["cw89_control"] = {"ok": True, "captures": cw_rows, "method": cw_method}
        except Exception as e:
            summary["cw89_control"] = {"ok": False, "error": str(e)}

        # Classification
        summary["FACT"] = [
            f"SLZB ZNP network channel={stats.get('network',{}).get('channel')} pan_id={stats.get('network',{}).get('pan_id')} ieee={stats.get('network',{}).get('ieee')}",
            f"AF.DataRequest flood tx_ok={stats.get('tx_ok')} tx_fail={stats.get('tx_fail')}",
            f"ESP-IQ configured LO={LO_MHZ} MHz rate_code={RATE} N={N_RX} fs={baseline[0]['sample_rate_hz']}",
            f"Unsaturated baseline n={len(base_ok)} median RMS={base_rms_med:.3f} peak_env={base_peak_med:.3f} bandP={base_band_med:.3e}",
            f"SLZB-TX unsaturated burst-gate hits {n_hit}/{n_unsat_tx} (all attempts {n_hit}/{len(detections)})",
            "Raw float32 IQ + spectrum PNGs stored under docs/evidence/phase18-a134-slzb-iq/",
        ]
        summary["INFERENCE"] = []
        if n_hit >= 3:
            summary["INFERENCE"].append(
                "Elevated RMS/envelope vs baseline during AF.DataRequest flood indicates RF energy from SLZB path coincident with CAP16 windows."
            )
            durs = [d["burst_duration_s"] for d in detections if d["hit"] and d["burst_duration_s"]]
            if durs:
                summary["INFERENCE"].append(
                    f"Observed contiguous envelope runs ~{min(durs)*1e6:.0f}…{max(durs)*1e6:.0f} µs (CAP16-limited, not PHY timing claim)."
                )
        summary["HYPOTHESIS"] = [
            "AF.DataRequest broadcasts are emitted as IEEE 802.15.4 O-QPSK DSSS frames on channel 11 (~2405 MHz nominal).",
            "Captured bursts correspond to those frames (not Wi-Fi/BLE coincidence).",
        ]
        summary["UNKNOWN"] = [
            "Absolute RF carrier frequency (Hz)",
            "Absolute TX power (dBm)",
            "O-QPSK/DSSS/Zigbee decode validity",
            "Whether EspSdr LO exactly equals 2405 MHz physically",
        ]
        summary["REJECTED"] = [
            "Claim that LO configuration alone proves absolute 2405 MHz measurement",
            "Claim that a visible IQ burst equals a decoded Zigbee packet",
        ]

        gates = {
            "slzb_state_documented": bool(stats.get("network")),
            "controlled_tx_identified": True,
            "esp_iq_configured": True,
            "real_rf_burst_detected": n_hit >= 3,
            "burst_captured_repeatedly": n_hit >= 3,
            "raw_iq_preserved": True,
            "spectrum_derived": True,
            "evidence_stored": True,
            "classification_documented": True,
            "optional_cw89": bool(summary.get("cw89_control", {}).get("ok")),
        }
        summary["gates"] = gates
        summary["PASS"] = all(
            gates[k]
            for k in (
                "slzb_state_documented",
                "controlled_tx_identified",
                "esp_iq_configured",
                "real_rf_burst_detected",
                "burst_captured_repeatedly",
                "raw_iq_preserved",
                "spectrum_derived",
                "evidence_stored",
                "classification_documented",
            )
        )
        summary["ended_utc"] = utc_now()
        (OUT / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
        print(json.dumps({"PASS": summary["PASS"], "gates": gates, "hits": f"{n_hit}/{len(detections)}"}, indent=2))
        return 0 if summary["PASS"] else 2
    finally:
        rx.close()


if __name__ == "__main__":
    raise SystemExit(main())
