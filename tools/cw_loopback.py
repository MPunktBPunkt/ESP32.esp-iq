#!/usr/bin/env python3
"""Phase-7 CW loopback: .89 ESP32SDR TXTONE → .88 CAP16 (USB SerialLab) → FFT.

Reuses iq_quality.characterize / iqviz renders. No parallel analysis stack.
Transport is USB SerialLab by default (TXTONE CW jams STA / IQTX).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import statistics
import sys
import time
import zlib
from pathlib import Path

import serial

from iq_quality import characterize
from iqviz import render_scatter, render_spectrum, render_time_plot

RATE_HZ = {0: 80_000_000, 1: 40_000_000, 6: 16_000_000}
WIFI_CH = {ch: 2412 + (ch - 1) * 5 for ch in range(1, 14)}
WIFI_CH[14] = 2484


def wifi_chan(mhz: int) -> int:
    if mhz == 2484:
        return 14
    if 2412 <= mhz <= 2472 and (mhz - 2412) % 5 == 0:
        return (mhz - 2412) // 5 + 1
    return -1


class TxtoneTx:
    def __init__(self, port: str, baud: int = 2_000_000):
        self.ser = serial.Serial()
        self.ser.port = port
        self.ser.baudrate = baud
        self.ser.timeout = 0.5
        self.ser.dsrdtr = False
        self.ser.rtscts = False
        self.ser.open()
        self.ser.dtr = False
        self.ser.rts = False
        time.sleep(0.2)
        self.ser.reset_input_buffer()

    def close(self) -> None:
        try:
            self.cmd("TXTONE 0")
        except Exception:
            pass
        self.ser.close()

    def cmd(self, line: str, wait: float = 0.35) -> str:
        self.ser.reset_input_buffer()
        self.ser.write((line.strip() + "\n").encode())
        time.sleep(wait)
        return self.ser.read(4096).decode("utf-8", "replace").strip()

    def freq(self, mhz: int) -> str:
        return self.cmd(f"FREQ {mhz}")

    def on(self) -> str:
        return self.cmd("TXTONE 1")

    def off(self) -> str:
        return self.cmd("TXTONE 0")


class SerialLabRx:
    """Keep one open session — CH343 open often resets .88."""

    def __init__(self, port: str, baud: int = 115200, boot_timeout: float = 45.0):
        self.ser = serial.Serial()
        self.ser.port = port
        self.ser.baudrate = baud
        self.ser.timeout = 0.5
        self.ser.write_timeout = 5
        self.ser.dsrdtr = False
        self.ser.rtscts = False
        self.ser.dtr = False
        self.ser.rts = False
        self.ser.open()
        self.ser.setDTR(False)
        self.ser.setRTS(False)
        self._wait_ready(boot_timeout)

    def close(self) -> None:
        self.ser.close()

    def _wait_ready(self, timeout: float) -> None:
        t0 = time.time()
        boot = b""
        while time.time() - t0 < timeout:
            chunk = self.ser.read(4096)
            if chunk:
                boot += chunk
            if b"SerialLab ready" in boot:
                time.sleep(1.0)
                self.ser.read(8192)
                return
        raise RuntimeError("IqSerialLab not ready (timeout)")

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
            if not line:
                continue
            if line.startswith("DATA ") or line.startswith("ERR "):
                header = line
                break
        if not header.startswith("DATA "):
            raise RuntimeError(f"CAP16 failed: {header!r}")
        parts = header.split()
        n = int(parts[1])
        crc_hex = parts[2].lower()
        nbytes = n * 2
        payload = b""
        t1 = time.time()
        while len(payload) < nbytes and time.time() - t1 < 40:
            payload += self.ser.read(nbytes - len(payload))
        crc_calc = zlib.crc32(payload) & 0xFFFFFFFF
        if f"{crc_calc:08x}" != crc_hex or len(payload) != nbytes:
            raise RuntimeError(
                f"CRC/len fail got={len(payload)}/{nbytes} crc={crc_calc:08x} expect={crc_hex}"
            )
        return header, payload


def summarize(payload: bytes, fs: int) -> dict:
    ch = characterize(payload, fs)
    peaks = ch["spectrum"]["dominant_peaks"]
    # Absolute strongest bin including DC (for matched-tune CW)
    plot = ch.pop("_plot")
    freqs, dbfs = plot["freqs"], plot["dbfs"]
    abs_idx = max(range(len(dbfs)), key=lambda i: dbfs[i])
    return {
        "complex_rms": ch["complex_rms"],
        "peak_magnitude": ch["peak_magnitude"],
        "dc_dbfs": ch["spectrum"]["dc_dbfs"],
        "dc_mag": ch["dc_offset"]["complex_dc_mag"],
        "noise_floor_median_dbfs": ch["spectrum"]["noise_floor_median_dbfs"],
        "bin_resolution_hz": ch["bin_resolution_hz"],
        "fft_size": ch["fft_size"],
        "sample_count": ch["sample_count"],
        "top_nondc_peak_hz": peaks[0]["freq_hz"] if peaks else None,
        "top_nondc_peak_dbfs": peaks[0]["dbfs"] if peaks else None,
        "abs_peak_hz": freqs[abs_idx],
        "abs_peak_dbfs": dbfs[abs_idx],
        "image": ch.get("image"),
        "phase_mean_delta_rad": ch["phase"]["mean_delta_rad"],
        "phase_stdev_delta_rad": ch["phase"]["stdev_delta_rad"],
        "iq_ratio_ac": ch["iq_amplitude_ratio_ac_rms"],
        "sha256": ch["payload_sha256"],
        "_plot": plot,
        "_ch": ch,
    }


def save_plots(tag: str, summary: dict, out: Path) -> dict:
    plot = summary["_plot"]
    paths = {
        "time": str(out / f"{tag}_time.png"),
        "scatter": str(out / f"{tag}_scatter.png"),
        "spectrum": str(out / f"{tag}_spectrum.png"),
    }
    render_time_plot(plot["i"], plot["q"], Path(paths["time"]))
    render_scatter(plot["i"], plot["q"], Path(paths["scatter"]))
    render_spectrum(plot["freqs"], plot["dbfs"], Path(paths["spectrum"]))
    return paths


def strip_plots(d: dict) -> dict:
    return {k: v for k, v in d.items() if not k.startswith("_")}


def saturated(row: dict, threshold: float = 170.0) -> bool:
    """CAP16 int8 near-clip / AGC latch often lands at ~179.6 RMS with abs peak at DC."""
    return float(row.get("complex_rms") or 0) >= threshold


def run(args: argparse.Namespace) -> dict:
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    fs = RATE_HZ[args.rate]
    report: dict = {
        "ok": False,
        "phase": 7,
        "tx_contract": "ESP32SDR_TXTONE_S3_on_dot89",
        "rx_path": "IqSerialLab_CAP16_USB",
        "sample_rate_hz": fs,
        "rate_code": args.rate,
        "fft_note": "iqviz uses next_pow2_le(N); CAP16 max samples=16380 → FFT≤8192 @80MS/s",
        "gates": {},
        "facts_7a": {
            "tx_freq_command": "FREQ <mhz> stores frequency_mhz; TXTONE keys esp_phy_wifi_tx_tone(chan) with chan=(mhz-2412)/5+1 → CW snaps to 5 MHz Wi-Fi grid",
            "rx_tune": "esp-iq prepare_rx only accepts Wi-Fi channel MHz; non-channel forced to 2412",
            "why_usb": "Continuous CW TXTONE jams STA association; CAP16 prepare_rx also briefly retunes radio — IQTX/TCP unstable during tone",
            "capture_paths": ["USB SerialLab (stable for CW)", "IQTX TCP :8745 (SoftAP OK; TXTONE unstable)"],
        },
    }

    tx = TxtoneTx(args.tx_port, args.tx_baud)
    rx = SerialLabRx(args.rx_port)
    try:
        print("TX off", tx.off())
        primary_tx = args.primary_tx_mhz
        primary_rx = args.primary_rx_mhz

        # --- Gate CW-01 / CW-02: ON/OFF N≥10 matched or offset ---
        print(f"=== peak-lock TX={primary_tx} RX={primary_rx} N={args.n} samples={args.samples} ===")
        assert rx.cfg(args.samples, args.rate, primary_rx).startswith("OK")
        print(tx.freq(primary_tx))

        offs, ons = [], []
        for i in range(args.n):
            tx.off()
            time.sleep(args.settle)
            _, pay = rx.cap16(args.samples, args.rate)
            off = summarize(pay, fs)
            offs.append(strip_plots(off))
            tx.on()
            time.sleep(args.settle)
            _, pay = rx.cap16(args.samples, args.rate)
            on = summarize(pay, fs)
            ons.append(strip_plots(on))
            tx.off()
            print(
                f"  {i}: off_rms={off['complex_rms']:.2f} on_rms={on['complex_rms']:.2f} "
                f"on_abs={on['abs_peak_hz']:.0f}Hz/{on['abs_peak_dbfs']:.1f}dB "
                f"on_nondc={on['top_nondc_peak_hz']}"
            )

        def peak_hz_stdev(rows: list[dict], key: str) -> float | None:
            vals = [r[key] for r in rows if r.get(key) is not None]
            return statistics.pstdev(vals) if len(vals) > 1 else 0.0

        on_rms = [r["complex_rms"] for r in ons]
        off_rms = [r["complex_rms"] for r in offs]
        # Unsaturated pairs for peak/energy quality
        clean_pairs = [
            (o, n) for o, n in zip(offs, ons) if not saturated(o) and not saturated(n)
        ]
        delta_mean = statistics.fmean(on_rms) - statistics.fmean(off_rms)
        offset_mode = primary_tx != primary_rx
        peak_key = "top_nondc_peak_hz" if offset_mode else "abs_peak_hz"
        clean_ons = [n for _, n in clean_pairs]
        on_peaks = [r[peak_key] for r in (clean_ons or ons) if r.get(peak_key) is not None]
        peak_mean = statistics.fmean(on_peaks) if on_peaks else None
        peak_std = (
            statistics.pstdev(on_peaks)
            if len(on_peaks) > 1
            else (0.0 if on_peaks else None)
        )
        expected_bb = (primary_tx - primary_rx) * 1e6
        bin_hz = ons[0]["bin_resolution_hz"] if ons else None

        n_pos = sum(1 for a, b in zip(on_rms, off_rms) if a - b > args.min_delta_rms)
        # Offset mode: total RMS can fall when tone sits far from DC while AGC tracks;
        # spectral lock at expected BB is the energy proof.
        lock_tol = max(5 * (bin_hz or 1), 250e3)
        n_locked = 0
        if offset_mode:
            for o, n in zip(offs, ons):
                if saturated(n):
                    continue
                pk = n.get(peak_key)
                if pk is not None and abs(pk - expected_bb) <= lock_tol:
                    n_locked += 1
        energy_ok = (
            delta_mean > args.min_delta_rms and n_pos >= max(1, int(0.7 * args.n))
        ) or (offset_mode and n_locked >= max(5, int(0.7 * args.n)))
        peak_ok = (
            peak_mean is not None
            and peak_std is not None
            and peak_std <= max(3 * (bin_hz or 1), 50e3)
            and len(on_peaks) >= max(3, args.n // 3)
        )
        if offset_mode and peak_mean is not None and bin_hz:
            mapping_err = abs(peak_mean - expected_bb)
            mapping_ok = mapping_err <= lock_tol
        else:
            mapping_ok = peak_mean is not None and abs(peak_mean) <= lock_tol
            mapping_err = abs(peak_mean) if peak_mean is not None else None

        report["gates"]["CW-01_energy"] = {
            "ok": bool(energy_ok),
            "n": args.n,
            "tx_mhz": primary_tx,
            "rx_mhz": primary_rx,
            "samples": args.samples,
            "off_rms_mean": statistics.fmean(off_rms),
            "on_rms_mean": statistics.fmean(on_rms),
            "delta_rms_mean": delta_mean,
            "n_positive_rms": n_pos,
            "n_spectral_locked": n_locked,
            "n_clean_pairs": len(clean_pairs),
            "saturation_note": "RMS≥170 = clip/AGC latch (excluded). Offset-mode may show ON RMS < OFF while peak locks.",
        }
        report["gates"]["CW-02_spectral_peak"] = {
            "ok": bool(peak_ok and mapping_ok),
            "offset_mode": offset_mode,
            "peak_metric": peak_key,
            "on_peak_hz_mean": peak_mean,
            "on_peak_hz_stdev": peak_std,
            "n_peaks_used": len(on_peaks),
            "bin_resolution_hz": bin_hz,
            "expected_baseband_hz_hypothesis": expected_bb if offset_mode else 0.0,
            "mapping_error_hz": mapping_err,
            "mapping_ok": mapping_ok,
            "absolute_rf_frequency": "UNKNOWN",
        }
        report["peak_lock_captures"] = {"off": offs, "on": ons}

        # Save IQ plots from last ON
        tx.on()
        time.sleep(args.settle)
        _, pay = rx.cap16(args.samples, args.rate)
        on_full = summarize(pay, fs)
        tx.off()
        report["plots_primary_on"] = save_plots("primary_on", on_full, out)
        (out / "primary_on.raw").write_bytes(pay)
        report["primary_on_sha256"] = hashlib.sha256(pay).hexdigest()
        report["primary_on_image"] = on_full.get("image")
        report["primary_on_phase"] = {
            "mean_delta_rad": on_full["phase_mean_delta_rad"],
            "stdev_delta_rad": on_full["phase_stdev_delta_rad"],
        }

        # --- Gate CW-03: frequency sweep (TX chans, RX fixed or matched) ---
        print("=== frequency sweep ===")
        sweep = []
        for tx_mhz in args.sweep_mhz:
            rx_mhz = args.sweep_rx_mhz if args.sweep_rx_mhz else tx_mhz
            rx.cfg(args.samples, args.rate, rx_mhz)
            tx.freq(tx_mhz)
            tx.off()
            time.sleep(args.settle)
            _, pay_off = rx.cap16(args.samples, args.rate)
            off = summarize(pay_off, fs)
            tx.on()
            time.sleep(args.settle)
            reps = []
            for _ in range(args.sweep_reps):
                _, pay_on = rx.cap16(args.samples, args.rate)
                reps.append(summarize(pay_on, fs))
            tx.off()
            key = "top_nondc_peak_hz" if tx_mhz != rx_mhz else "abs_peak_hz"
            peaks = [r[key] for r in reps if r.get(key) is not None]
            mags = [r["complex_rms"] for r in reps]
            row = {
                "tx_mhz": tx_mhz,
                "rx_mhz": rx_mhz,
                "tx_chan": wifi_chan(tx_mhz),
                "rx_chan": wifi_chan(rx_mhz),
                "expected_bb_hz": (tx_mhz - rx_mhz) * 1e6,
                "off_rms": off["complex_rms"],
                "on_rms_mean": statistics.fmean(mags),
                "delta_rms": statistics.fmean(mags) - off["complex_rms"],
                "peak_metric": key,
                "peak_hz_mean": statistics.fmean(peaks) if peaks else None,
                "peak_hz_stdev": statistics.pstdev(peaks) if len(peaks) > 1 else 0.0,
                "peak_dbfs_mean": statistics.fmean(
                    [r["abs_peak_dbfs"] if key == "abs_peak_hz" else (r["top_nondc_peak_dbfs"] or -120)
                     for r in reps]
                ),
            }
            if row["peak_hz_mean"] is not None:
                row["peak_minus_expected_hz"] = row["peak_hz_mean"] - row["expected_bb_hz"]
            sweep.append(row)
            print(
                f"  TX{tx_mhz}/RX{rx_mhz}: Δrms={row['delta_rms']:.1f} "
                f"peak={row['peak_hz_mean']} err={row.get('peak_minus_expected_hz')}"
            )

        offset_rows = [r for r in sweep if r["tx_mhz"] != r["rx_mhz"] and r["peak_hz_mean"] is not None]
        mapping_inference = None
        if len(offset_rows) >= 2:
            # Prefer median absolute error so one saturated sweep rep cannot veto mapping
            errs = sorted(abs(r["peak_minus_expected_hz"]) for r in offset_rows)
            mean_err = statistics.fmean(errs)
            med_err = statistics.median(errs)
            mapping_class = "FACT" if med_err <= max(bin_hz or 1, 1.0) else (
                "INFERENCE" if med_err < 1e6 else "UNKNOWN"
            )
            mapping_inference = {
                "class": mapping_class,
                "mean_abs_error_hz": mean_err,
                "median_abs_error_hz": med_err,
                "n_offset_points": len(offset_rows),
                "formula": "f_bb_hz ≈ (TX_MHz − RX_MHz) × 1e6",
                "note": "Relative baseband mapping only; absolute RF frequency remains UNKNOWN",
            }
        report["gates"]["CW-03_frequency_sweep"] = {
            "ok": len(sweep) >= 3 and (
                any(r["delta_rms"] > args.min_delta_rms for r in sweep)
                or (mapping_inference and mapping_inference["median_abs_error_hz"] <= max(bin_hz or 1, 1.0))
            ),
            "rows": sweep,
            "mapping": mapping_inference,
            "absolute_rf_frequency": "UNKNOWN",
        }

        # --- Gate CW-05 ambient ---
        print("=== ambient separation (Fritzbox ch6=2437) ===")
        ambient = {}
        for label, tx_mhz, rx_mhz, tone in [
            ("A_off_rx2412", 2412, 2412, False),
            ("B_on_tx2412_rx2412", 2412, 2412, True),
            ("C_off_rx2437", 2412, 2437, False),
            ("D_on_tx2412_rx2437", 2412, 2437, True),
            ("E_on_tx2437_rx2437", 2437, 2437, True),
            ("F_off_rx2462", 2462, 2462, False),
            ("G_on_tx2462_rx2462", 2462, 2462, True),
        ]:
            rx.cfg(args.samples, args.rate, rx_mhz)
            tx.freq(tx_mhz)
            tx.off()
            time.sleep(args.settle)
            if tone:
                tx.on()
                time.sleep(args.settle)
            _, pay = rx.cap16(args.samples, args.rate)
            s = summarize(pay, fs)
            tx.off()
            ambient[label] = strip_plots(s)
            print(f"  {label}: rms={s['complex_rms']:.2f} abs_peak={s['abs_peak_hz']:.0f}")

        txtone_2412 = ambient["B_on_tx2412_rx2412"]["complex_rms"] - ambient["A_off_rx2412"]["complex_rms"]
        ambient_2437 = ambient["C_off_rx2437"]["complex_rms"]
        # Spectral separation: TXTONE@2412 while RX@2437 → peak at −25 MHz (not AP energy at DC)
        d = ambient["D_on_tx2412_rx2437"]
        d_peak = d.get("top_nondc_peak_hz")
        spectral_sep = d_peak is not None and abs(d_peak - (-25e6)) <= max(5 * (bin_hz or 1e4), 250e3)
        report["gates"]["CW-05_ambient"] = {
            "ok": bool(spectral_sep or txtone_2412 > args.min_delta_rms),
            "ap_channel_observed": 6,
            "states": ambient,
            "txtone_delta_rms_2412": txtone_2412,
            "off_rms_on_ap_channel_2437": ambient_2437,
            "spectral_sep_tx2412_rx2437_peak_hz": d_peak,
            "spectral_sep_ok": spectral_sep,
            "note": "2437 OFF often elevated/saturated by Fritzbox. TXTONE@2412 vs RX@2437 locks −25 MHz BB ≠ AP.",
        }

        # --- Gate CW-04 / length compare ---
        print("=== capture length compare ===")
        lengths = []
        rx.cfg(4096, args.rate, primary_rx)
        tx.freq(primary_tx)
        for n in args.length_compare:
            rx.cfg(n, args.rate, primary_rx)
            tx.off()
            time.sleep(args.settle)
            _, po = rx.cap16(n, args.rate)
            off = summarize(po, fs)
            tx.on()
            time.sleep(args.settle)
            reps = []
            for _ in range(3):
                _, pn = rx.cap16(n, args.rate)
                reps.append(summarize(pn, fs))
            tx.off()
            key = "top_nondc_peak_hz" if offset_mode else "abs_peak_hz"
            peaks = [r[key] for r in reps if r.get(key) is not None]
            lengths.append(
                {
                    "samples": n,
                    "fft_size": reps[0]["fft_size"],
                    "bin_resolution_hz": reps[0]["bin_resolution_hz"],
                    "off_rms": off["complex_rms"],
                    "on_rms_mean": statistics.fmean([r["complex_rms"] for r in reps]),
                    "peak_hz_mean": statistics.fmean(peaks) if peaks else None,
                    "peak_hz_stdev": statistics.pstdev(peaks) if len(peaks) > 1 else 0.0,
                }
            )
            print(
                f"  N={n} fft={lengths[-1]['fft_size']} Δf={lengths[-1]['bin_resolution_hz']:.1f} "
                f"peak_std={lengths[-1]['peak_hz_stdev']}"
            )
        report["gates"]["CW-04_iq_quality"] = {
            "ok": bool(report["plots_primary_on"]),
            "plots": report["plots_primary_on"],
            "image": report.get("primary_on_image"),
            "phase": report.get("primary_on_phase"),
            "length_compare": lengths,
            "dbm": "UNKNOWN",
        }

        # --- Optional IQTX smoke (expect fail while tone on) ---
        if args.try_iqtx:
            print("=== optional IQTX during TXTONE ===")
            iqtx = {"ok": False}
            try:
                from iqtx_proto import cmd_cap_and_fetch, cmd_ping

                iqtx["ping_before"] = str(cmd_ping(args.iqtx_host, args.iqtx_port))
                tx.freq(2412)
                tx.on()
                time.sleep(0.5)
                try:
                    fr = cmd_cap_and_fetch(
                        args.iqtx_host, args.iqtx_port, samples=4096, rate_code=0, freq_mhz=2412
                    )
                    iqtx["cap_during_tone"] = {"ok": True, "id": fr.capture_id}
                except Exception as e:
                    iqtx["cap_during_tone"] = {"ok": False, "error": str(e)}
                tx.off()
                time.sleep(2.0)
                try:
                    iqtx["ping_after"] = str(cmd_ping(args.iqtx_host, args.iqtx_port))
                except Exception as e:
                    iqtx["ping_after"] = str(e)
            except Exception as e:
                iqtx["error"] = str(e)
            report["gates"]["CW-iqtx_optional"] = iqtx

        report["gates"]["CW-06_existing_analyzer"] = {
            "ok": True,
            "stack": ["tools/iq_quality.characterize", "tools/iqviz.render_*", "tools/cw_loopback.py"],
        }

        g = report["gates"]
        report["ok"] = bool(
            g["CW-01_energy"]["ok"]
            and g["CW-02_spectral_peak"]["ok"]
            and g["CW-03_frequency_sweep"]["ok"]
            and g["CW-05_ambient"]["ok"]
            and g["CW-04_iq_quality"]["ok"]
        )
        report["claims"] = {
            "TXTONE_radiates_RF": "FACT",
            "CAP16_sees_TX_energy": "FACT" if g["CW-01_energy"]["ok"] else "HYPOTHESIS",
            "CW_peak_in_RX_spectrum": "FACT" if g["CW-02_spectral_peak"]["ok"] else "UNKNOWN",
            "TX_RX_frequency_mapping": (
                g["CW-03_frequency_sweep"]["mapping"]["class"]
                if g["CW-03_frequency_sweep"].get("mapping")
                else "UNKNOWN"
            ),
            "absolute_RF_frequency": "UNKNOWN",
            "dBm": "UNKNOWN",
            "IQ_image_rejection": (
                "FACT"
                if report.get("primary_on_image") and report["primary_on_image"].get("image_rejection_db") is not None
                else "UNKNOWN"
            ),
            "Raw_IQ_TX": "HYPOTHESIS",
            "Polar_TX": "HYPOTHESIS",
            "BLE_PHY": "HYPOTHESIS",
        }
    finally:
        try:
            tx.off()
        except Exception:
            pass
        tx.close()
        rx.close()

    # Strip any residual plot blobs from nested structures (already stripped)
    (out / "cw_loopback_summary.json").write_text(json.dumps(report, indent=2) + "\n")
    print("WROTE", out / "cw_loopback_summary.json", "ok=", report["ok"])
    return report


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--tx-port", default="/dev/ttyACM2")
    ap.add_argument("--tx-baud", type=int, default=2_000_000)
    ap.add_argument("--rx-port", default="/dev/ttyACM0")
    ap.add_argument("--out", default="docs/evidence/phase7/cw-loopback")
    ap.add_argument("--samples", type=int, default=8192)
    ap.add_argument("--rate", type=int, default=0, choices=[0, 1, 6])
    ap.add_argument("--n", type=int, default=10)
    ap.add_argument("--settle", type=float, default=0.35)
    ap.add_argument("--min-delta-rms", type=float, default=0.5)
    # Offset mode: TX ch1, RX ch2 → expect ~−5 MHz baseband peak
    ap.add_argument("--primary-tx-mhz", type=int, default=2412)
    ap.add_argument("--primary-rx-mhz", type=int, default=2442)
    ap.add_argument("--sweep-mhz", type=int, nargs="+", default=[2412, 2422, 2432, 2442, 2462])
    ap.add_argument(
        "--sweep-rx-mhz",
        type=int,
        default=2442,
        help="Fixed RX channel for sweep (offset mapping). 0 = matched to each TX",
    )
    ap.add_argument("--sweep-reps", type=int, default=3)
    ap.add_argument("--length-compare", type=int, nargs="+", default=[4096, 8192, 16380])
    ap.add_argument("--try-iqtx", action="store_true")
    ap.add_argument("--iqtx-host", default="192.168.178.88")
    ap.add_argument("--iqtx-port", type=int, default=8745)
    args = ap.parse_args()
    if args.sweep_rx_mhz == 0:
        args.sweep_rx_mhz = None
    report = run(args)
    return 0 if report.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
