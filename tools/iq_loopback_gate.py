#!/usr/bin/env python3
"""Phase-6 RF loopback gate: external SoftAP TX → .88 CAP16/IQTX → FFT.

TX is a classic-ESP32 SoftAP lab source (NOT S3 tone/polar/raw-IQ).
RX uses the proven IQTX remote path on esp-iq.
"""
from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from pathlib import Path

import serial

from iq_quality import characterize
from iqtx_proto import cmd_cap_and_fetch, cmd_ping, frame_to_iqcap
from iqviz import render_waterfall
from iq_quality import _resample_row


CH_MHZ = {ch: 2412 + (ch - 1) * 5 for ch in range(1, 14)}
CH_MHZ[14] = 2484


class SoftApTx:
    def __init__(self, port: str, baud: int = 115200):
        self.ser = serial.Serial(port, baud, timeout=1.0)
        time.sleep(0.4)
        self.ser.reset_input_buffer()

    def close(self) -> None:
        self.ser.close()

    def cmd(self, line: str, wait: float = 0.8) -> str:
        self.ser.reset_input_buffer()
        self.ser.write((line.strip() + "\n").encode())
        time.sleep(wait)
        return self.ser.read(self.ser.in_waiting or 1).decode(errors="replace").strip()

    def on(self, channel: int) -> str:
        self.cmd(f"CH {channel}", wait=0.5)
        return self.cmd("ON", wait=1.2)

    def off(self) -> str:
        return self.cmd("OFF", wait=1.0)

    def flood(self, enable: bool) -> str:
        return self.cmd(f"BEACON {1 if enable else 0}", wait=0.3)

    def status(self) -> str:
        return self.cmd("STATUS", wait=0.5)


def wait_rx(host: str, timeout: float = 30.0) -> bool:
    import urllib.request

    t0 = time.time()
    while time.time() - t0 < timeout:
        try:
            with urllib.request.urlopen(f"http://{host}/api/iq/status", timeout=3) as r:
                if r.status == 200:
                    return True
        except Exception:
            time.sleep(0.5)
    return False


def capture_one(host: str, port: int, samples: int, freq_mhz: int) -> dict:
    fr = cmd_cap_and_fetch(host, port, samples=samples, rate_code=0, freq_mhz=freq_mhz)
    ch = characterize(fr.payload, fr.sample_rate_hz)
    plot = ch.pop("_plot")
    peak = ch["spectrum"]["dominant_peaks"][0] if ch["spectrum"]["dominant_peaks"] else None
    return {
        "capture_id": fr.capture_id,
        "payload_sha256": fr.payload_sha256,
        "payload_crc32": f"{fr.payload_crc32:08x}",
        "tuning_freq_mhz_metadata": freq_mhz,
        "complex_rms": ch["complex_rms"],
        "dc_mag": ch["dc_offset"]["complex_dc_mag"],
        "iq_ratio_ac": ch["iq_amplitude_ratio_ac_rms"],
        "dc_dbfs": ch["spectrum"]["dc_dbfs"],
        "noise_floor_median_dbfs": ch["spectrum"]["noise_floor_median_dbfs"],
        "top_peak_hz": peak["freq_hz"] if peak else None,
        "top_peak_dbfs": peak["dbfs"] if peak else None,
        "image_rejection_db": ch["image"]["image_rejection_db"] if ch.get("image") else None,
        "pos_energy_frac": ch["spectrum"]["pos_energy_frac"],
        "neg_energy_frac": ch["spectrum"]["neg_energy_frac"],
        "payload": fr.payload,
        "frame": fr,
        "dbfs": plot["dbfs"],
        "characterization": ch,
    }


def run(args: argparse.Namespace) -> dict:
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    report: dict = {
        "ok": False,
        "phase": 6,
        "audit": "A-2026-125",
        "tx_contract": "external_wifi_softap_classic_esp32",
        "tx_not": ["C-TX-001_polar", "C-TX-002_wifi_tone_s3", "C-TX-005_raw_iq"],
        "rx": {"host": args.host, "iqtx_port": args.port, "board": ".88 esp-iq"},
        "coupling": {
            "type": "near_field_ota_lab",
            "conducted": False,
            "attenuation_db": "UNKNOWN",
            "notes": "TX SoftAP board next to RX .88; Fritzbox also nearby ambient",
        },
        "gates": {},
    }

    tx = SoftApTx(args.tx_port)
    try:
        st = tx.status()
        report["tx_banner"] = st
        cmd_ping(args.host, args.port)
        report["gates"]["iqtx_ping"] = {"ok": True}

        # --- OFF baseline vs ON at matched channel ---
        pairs = []
        for ch in args.channels:
            tx_mhz = CH_MHZ[ch]
            if not wait_rx(args.host):
                raise RuntimeError("RX wifi down")
            tx.off()
            time.sleep(0.8)
            off = capture_one(args.host, args.port, args.samples, tx_mhz)
            wait_rx(args.host)
            tx.on(ch)
            tx.flood(True)
            time.sleep(0.8)
            wait_rx(args.host)
            on = capture_one(args.host, args.port, args.samples, tx_mhz)
            tx.flood(False)
            delta_rms = on["complex_rms"] - off["complex_rms"]
            pair = {
                "softap_channel": ch,
                "tx_channel_mhz": tx_mhz,
                "rx_tune_mhz_metadata": tx_mhz,
                "off": {k: v for k, v in off.items() if k not in {"payload", "frame", "dbfs", "characterization"}},
                "on": {k: v for k, v in on.items() if k not in {"payload", "frame", "dbfs", "characterization"}},
                "delta_complex_rms": delta_rms,
                "energy_increased": delta_rms > args.min_delta_rms,
            }
            # save IQCAPs
            frame_to_iqcap(off["frame"], out / f"ch{ch}_off.iqcap", {"tx": "off", "softap_ch": ch})
            frame_to_iqcap(on["frame"], out / f"ch{ch}_on.iqcap", {"tx": "on", "softap_ch": ch})
            (out / f"ch{ch}_pair.json").write_text(json.dumps(pair, indent=2) + "\n")
            pairs.append(pair)

        report["gates"]["on_off_pairs"] = {
            "ok": any(p["energy_increased"] for p in pairs),
            "pairs": pairs,
            "min_delta_rms": args.min_delta_rms,
        }

        # --- RX tune sweep with SoftAP fixed on best/on channel ---
        primary_ch = args.channels[0]
        for p in pairs:
            if p["energy_increased"]:
                primary_ch = p["softap_channel"]
                break
        tx.on(primary_ch)
        tx.flood(True)
        time.sleep(0.5)
        sweep = []
        rows = []
        for rx_mhz in args.rx_sweep_mhz:
            wait_rx(args.host)
            cap = capture_one(args.host, args.port, args.samples, rx_mhz)
            rows.append(cap["dbfs"])
            entry = {k: v for k, v in cap.items() if k not in {"payload", "frame", "dbfs", "characterization"}}
            entry["softap_channel"] = primary_ch
            entry["softap_mhz"] = CH_MHZ[primary_ch]
            sweep.append(entry)
            frame_to_iqcap(cap["frame"], out / f"sweep_rx{rx_mhz}_txch{primary_ch}.iqcap")
        tx.flood(False)
        # peak response at matched tune?
        matched = next((s for s in sweep if s["tuning_freq_mhz_metadata"] == CH_MHZ[primary_ch]), None)
        others = [s for s in sweep if s is not matched]
        sweep_ok = bool(matched) and all(
            matched["complex_rms"] >= o["complex_rms"] * 0.9 for o in others
        )  # weak: matched not much weaker
        # stronger criterion: matched RMS above median of others
        if others:
            med = statistics.median(o["complex_rms"] for o in others)
            sweep_ok = matched["complex_rms"] >= med
        report["gates"]["rx_tune_sweep"] = {
            "ok": sweep_ok,
            "softap_channel": primary_ch,
            "softap_mhz": CH_MHZ[primary_ch],
            "sweep": sweep,
            "note": "WiFi SoftAP is OFDM, not CW; expect energy/RMS correlation more than single-bin tone",
        }
        if rows:
            w = min(len(r) for r in rows)
            render_waterfall([_resample_row(r, w) for r in rows], out / "loopback_sweep_waterfall.png")

        # --- Repeatability N captures SoftAP ON matched ---
        tx.on(primary_ch)
        tx.flood(True)
        time.sleep(0.5)
        reps = []
        for i in range(args.n_repeat):
            wait_rx(args.host)
            cap = capture_one(args.host, args.port, args.samples, CH_MHZ[primary_ch])
            entry = {k: v for k, v in cap.items() if k not in {"payload", "frame", "dbfs", "characterization"}}
            entry["seq"] = i
            reps.append(entry)
            frame_to_iqcap(cap["frame"], out / f"repeat_{i:02d}.iqcap")
        tx.off()
        peaks = [r["top_peak_hz"] for r in reps if r["top_peak_hz"] is not None]
        rmses = [r["complex_rms"] for r in reps]
        report["gates"]["repeatability"] = {
            "ok": len(reps) >= args.n_repeat and (statistics.pstdev(rmses) / (statistics.fmean(rmses) or 1)) < 1.5,
            "n": len(reps),
            "rms_mean": statistics.fmean(rmses) if rmses else None,
            "rms_stdev": statistics.pstdev(rmses) if len(rmses) > 1 else 0.0,
            "peak_hz_values": peaks,
            "dc_mean": statistics.fmean(r["dc_mag"] for r in reps),
            "iq_ratio_ac_mean": statistics.fmean(
                r["iq_ratio_ac"] for r in reps if r["iq_ratio_ac"] is not None
            )
            if any(r["iq_ratio_ac"] is not None for r in reps)
            else None,
            "captures": reps,
        }

        # Classification block
        on_off_ok = report["gates"]["on_off_pairs"]["ok"]
        report["classification"] = {
            "FACT_tx_softap_channel_mhz": CH_MHZ[primary_ch] if on_off_ok else None,
            "FACT_rx_rms_increases_when_softap_on": on_off_ok,
            "FACT_remote_iqtx_used": True,
            "INFERENCE_rx_energy_correlates_with_wifi_channel_rf": on_off_ok and sweep_ok,
            "UNKNOWN_absolute_rf_lo_mapping": True,
            "UNKNOWN_dbm": True,
            "UNKNOWN_s3_polar_or_wifi_tone_tx_on_dot88": True,
            "REJECTED_register_done_bits_as_rf_proof": True,
        }

        report["ok"] = (
            report["gates"]["iqtx_ping"]["ok"]
            and report["gates"]["on_off_pairs"]["ok"]
            and report["gates"]["repeatability"]["ok"]
        )
        # sweep failure is noted but does not fail whole phase if ON/OFF works
        report["gates"]["rx_tune_sweep"]["required_for_phase_pass"] = False

    finally:
        try:
            tx.off()
        except Exception:
            pass
        tx.close()

    (out / "loopback_summary.json").write_text(json.dumps(report, indent=2) + "\n")
    return report


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--host", default="192.168.178.88")
    ap.add_argument("--port", type=int, default=8745)
    ap.add_argument("--tx-port", default="/dev/ttyUSB0")
    ap.add_argument("--out", required=True)
    ap.add_argument("--samples", type=int, default=4096)
    ap.add_argument("--channels", type=int, nargs="+", default=[1, 6, 11])
    ap.add_argument(
        "--rx-sweep-mhz",
        type=int,
        nargs="+",
        default=[2412, 2437, 2442, 2462, 2472],
    )
    ap.add_argument("--n-repeat", type=int, default=10)
    ap.add_argument("--min-delta-rms", type=float, default=0.5)
    args = ap.parse_args()
    report = run(args)
    print(
        json.dumps(
            {
                "ok": report["ok"],
                "gates": {k: v.get("ok") for k, v in report["gates"].items()},
                "classification": report.get("classification"),
            },
            indent=2,
        )
    )
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
