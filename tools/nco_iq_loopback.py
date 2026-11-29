#!/usr/bin/env python3
"""Phase-9 NCO-clear / research-iq-tx discrimination vs .88 CAP16.

TX: lab/nco_iq_tx_idf (esp32-iq-tx dactrig PLAY@0x60033D64 + bank2 + grant + NCO A/B)
RX: .88 esp-iq CAP16 via USB SerialLab (unchanged)

Gate: does IQ content move the observed RF peak? TXTONE control first.
Packing (iq_tx.h FACT): word = I10[9:0] | Q10[19:10]<<10; upper12=0.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import struct
import sys
import threading
import time
import zlib
from pathlib import Path

import serial

from iq_quality import characterize
from iqviz import render_scatter, render_spectrum, render_time_plot

RATE_HZ = {0: 80_000_000}
DAC_FS = 40_000_000  # iq_tx default 40 Msps (RATE 40)


def pack_iq10(i: int, q: int) -> int:
    return (i & 1023) | ((q & 1023) << 10)


def tone_iq10(n: int, f_hz: float, amp: int, phase_rad: float = 0.0, fs: float = DAC_FS) -> bytes:
    """Packed uint32 LE IQ10 words (research/iq-tx / iq_tx_pack)."""
    out = bytearray()
    for k in range(n):
        th = 2.0 * math.pi * f_hz * k / fs + phase_rad
        si = max(-512, min(511, int(round(amp * math.cos(th)))))
        sq = max(-512, min(511, int(round(amp * math.sin(th)))))
        out += struct.pack("<I", pack_iq10(si, sq))
    return bytes(out)


def zeros_iq10(n: int) -> bytes:
    return b"\x00\x00\x00\x00" * n


def summarize(payload: bytes, fs: int) -> dict:
    ch = characterize(payload, fs)
    plot = ch.pop("_plot")
    peaks = ch["spectrum"]["dominant_peaks"]
    freqs, dbfs = plot["freqs"], plot["dbfs"]
    abs_idx = max(range(len(dbfs)), key=lambda i: dbfs[i])
    return {
        "complex_rms": ch["complex_rms"],
        "dc_dbfs": ch["spectrum"]["dc_dbfs"],
        "dc_mag": ch["dc_offset"]["complex_dc_mag"],
        "bin_resolution_hz": ch["bin_resolution_hz"],
        "fft_size": ch["fft_size"],
        "top_nondc_peak_hz": peaks[0]["freq_hz"] if peaks else None,
        "top_nondc_peak_dbfs": peaks[0]["dbfs"] if peaks else None,
        "abs_peak_hz": freqs[abs_idx],
        "abs_peak_dbfs": dbfs[abs_idx],
        "image": ch.get("image"),
        "sha256": ch["payload_sha256"],
        "_plot": plot,
    }


def strip(d: dict) -> dict:
    return {k: v for k, v in d.items() if not k.startswith("_")}


class NcoIqTx:
    """UART harness for lab/nco_iq_tx_idf."""

    def __init__(self, port: str, baud: int = 2_000_000):
        self.ser = serial.Serial()
        self.ser.port = port
        self.ser.baudrate = baud
        self.ser.timeout = 0.5
        self.ser.write_timeout = 15
        self.ser.dsrdtr = False
        self.ser.rtscts = False
        self.ser.open()
        self.ser.setDTR(False)
        self.ser.setRTS(False)
        time.sleep(0.5)
        # Drain boot/log noise; wait until INFO responds.
        self.ser.reset_input_buffer()
        self._lock = threading.Lock()
        for _ in range(30):
            self.ser.reset_input_buffer()
            self.ser.write(b"INFO\n")
            line = self._readline_match(("NCO-IQ-TX", "READY", "ERR"), 1.0)
            if line.startswith("NCO-IQ-TX"):
                break
            time.sleep(0.5)

    def close(self) -> None:
        try:
            self.cmd("STOP")
        except Exception:
            pass
        self.ser.close()

    @staticmethod
    def _clean(s: str) -> str:
        # Drop NULs / ANSI noise from shared UART console logs.
        s = s.replace("\x00", "")
        while "\x1b[" in s:
            i = s.find("\x1b[")
            j = i + 2
            while j < len(s) and s[j] not in "mABCDEFGHJKSTfu":
                j += 1
            s = s[:i] + s[j + 1 :] if j < len(s) else s[:i]
        return s.strip()

    def _readline_match(self, prefixes: tuple[str, ...], timeout: float = 8.0) -> str:
        raw = b""
        t0 = time.time()
        while time.time() - t0 < timeout:
            c = self.ser.read(1)
            if not c:
                continue
            if c == b"\x00":
                continue
            raw += c
            if not raw.endswith(b"\n"):
                continue
            line = self._clean(raw.decode("utf-8", "replace"))
            raw = b""
            if not line:
                continue
            if any(line.startswith(p) for p in prefixes):
                return line
        return ""

    def cmd(self, line: str, prefixes: tuple[str, ...] | None = None, timeout: float = 3.0) -> str:
        with self._lock:
            self.ser.reset_input_buffer()
            self.ser.write((line.strip() + "\n").encode())
            if prefixes is None:
                time.sleep(0.25)
                return self._clean(self.ser.read(4096).decode("utf-8", "replace"))
            return self._readline_match(prefixes, timeout=timeout)

    def info(self) -> str:
        return self.cmd("INFO", prefixes=("NCO-IQ-TX", "ERR"))

    def nco(self, enable_clear: bool) -> str:
        return self.cmd(f"NCO {1 if enable_clear else 0}", prefixes=("OK", "ERR"))

    def peek_nco(self) -> str:
        return self.cmd("PEEKNCO", prefixes=("NCO ", "ERR"))

    def stop(self) -> str:
        return self.cmd("STOP", prefixes=("STOPPED", "ERR"))

    def load_iq10(self, words: bytes) -> dict:
        if len(words) % 4:
            raise ValueError("iq10 words must be multiple of 4 bytes")
        n = len(words) // 4
        crc = zlib.crc32(words) & 0xFFFFFFFF
        with self._lock:
            self.ser.reset_input_buffer()
            self.ser.write(f"LOAD {n} {crc:08x}\n".encode())
            ready = self._readline_match(("READY", "ERR"), 5.0)
            if not ready.startswith("READY"):
                raise RuntimeError(f"LOAD not READY: {ready!r}")
            self.ser.write(words)
            self.ser.flush()
            done = self._readline_match(("LOADED", "ERR"), 15.0)
            if not done.startswith("LOADED"):
                raise RuntimeError(f"LOAD failed: {done!r}")
        return {"n": n, "crc32": f"{crc:08x}", "reply": done, "ready": ready}

    def hold(self, hold_ms: int) -> str:
        with self._lock:
            self.ser.reset_input_buffer()
            self.ser.write(f"HOLD {hold_ms}\n".encode())
            return self._readline_match(
                ("HOLD ", "ERR"), max(8.0, hold_ms / 1000.0 + 5.0)
            )


class SerialLabRx:
    def __init__(self, port: str, boot_timeout: float = 45.0):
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
        self.ser.setDTR(False)
        self.ser.setRTS(False)
        t0 = time.time()
        boot = b""
        while time.time() - t0 < boot_timeout:
            chunk = self.ser.read(4096)
            if chunk:
                boot += chunk
            if b"SerialLab ready" in boot:
                time.sleep(1.0)
                self.ser.read(8192)
                return
        raise RuntimeError("IqSerialLab not ready")

    def close(self) -> None:
        self.ser.close()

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


def is_cw_contaminated(row: dict, bin_hz: float) -> bool:
    """Full-scale DC-dominant captures during tone-prep bleed (not IQ sideband)."""
    peak = row.get("abs_peak_hz")
    rms = row.get("complex_rms") or 0.0
    if peak is None:
        return False
    return rms >= 150.0 and abs(peak) <= max(5 * bin_hz, 250e3)


def capture_during_hold(
    tx: NcoIqTx, rx: SerialLabRx, hold_ms: int, samples: int, rate: int, delay_s: float = 0.12
) -> tuple[str, dict]:
    box: dict = {"reply": None, "err": None}

    def _hold():
        try:
            box["reply"] = tx.hold(hold_ms)
        except Exception as e:
            box["err"] = str(e)

    th = threading.Thread(target=_hold, daemon=True)
    th.start()
    time.sleep(delay_s)
    header, payload = rx.cap16(samples, rate)
    th.join(timeout=hold_ms / 1000.0 + 8.0)
    return box.get("reply") or f"err:{box.get('err')}", summarize(payload, RATE_HZ[rate]) | {
        "cap_header": header,
        "payload_sha256": hashlib.sha256(payload).hexdigest(),
        "_payload": payload,
    }


def peak_near(row: dict, f_hz: float, tol: float) -> bool:
    for key in ("top_nondc_peak_hz", "abs_peak_hz"):
        v = row.get(key)
        if v is not None and abs(v - f_hz) <= tol:
            return True
    return False


def run(args: argparse.Namespace) -> dict:
    out = Path(args.out)
    for sub in (
        "source_forensics",
        "tx_vectors",
        "nco_off",
        "nco_on",
        "rx_captures",
        "fft",
        "summary",
        "txtone_control",
    ):
        (out / sub).mkdir(parents=True, exist_ok=True)

    fs = RATE_HZ[args.rate]
    report: dict = {
        "ok": False,
        "phase": 9,
        "verdict": "FAIL",
        "tx_firmware": "lab/nco_iq_tx_idf (esp32-iq-tx research/iq-tx NCO path)",
        "prior_phase8": {
            "ESP32SDR_TXDMA_iq_accepted": "FACT",
            "ESP32SDR_TXDMA_playback": "FACT",
            "ESP32SDR_RF_energy": "FACT",
            "ESP32SDR_iq_dependent_RF": "NOT OBSERVED",
        },
        "gates": {},
        "tests": {},
    }

    # TXTONE control needs ESP32SDR still on .89 — optional separate port/mode
    # Phase-9 TX firmware has no TXTONE; control is a pre-flash step unless
    # --skip-txtone-control. Documented as control point only.
    tx = NcoIqTx(args.tx_port)
    rx = SerialLabRx(args.rx_port)
    try:
        info = tx.info()
        print("INFO", info)
        print("RX CFG", rx.cfg(args.samples, args.rate, args.rx_mhz))
        tx.stop()
        time.sleep(0.2)

        # --- vectors A/B/C (f0, f0+df, f0-df) ---
        f0 = args.f0_hz
        df = args.df_hz
        vectors = {
            "A_f0": {"f_hz": f0, "desc": f"complex tone f0={f0}"},
            "B_f0_plus": {"f_hz": f0 + df, "desc": f"complex tone f0+df={f0 + df}"},
            "C_f0_minus": {"f_hz": f0 - df, "desc": f"complex tone f0-df={f0 - df}"},
            "Z_zero": {"f_hz": 0.0, "desc": "all-zero IQ control"},
        }
        for name, v in vectors.items():
            if name == "Z_zero":
                raw = zeros_iq10(args.n_tx)
                amp = 0
            else:
                raw = tone_iq10(args.n_tx, v["f_hz"], args.amp, fs=DAC_FS)
                amp = args.amp
            v.update(
                {
                    "iq": raw,
                    "amp": amp,
                    "phase": 0.0,
                    "n": args.n_tx,
                    "packing": "IQ10 I[9:0]|Q[19:10]<<10 LE uint32",
                    "dac_fs_hz": DAC_FS,
                    "sha256": hashlib.sha256(raw).hexdigest(),
                    "crc32": f"{zlib.crc32(raw) & 0xFFFFFFFF:08x}",
                }
            )
            meta = {k: v[k] for k in ("sha256", "crc32", "n", "f_hz", "amp", "phase", "desc", "packing", "dac_fs_hz")}
            (out / "tx_vectors" / f"tx_{name}.iq10").write_bytes(raw)
            (out / "tx_vectors" / f"tx_{name}.json").write_text(json.dumps(meta, indent=2) + "\n")

        # --- OFF baseline ---
        print("=== OFF baseline ===")
        _, pay = rx.cap16(args.samples, args.rate)
        baselines = {"off": strip(summarize(pay, fs))}
        print("  off", baselines["off"]["complex_rms"], baselines["off"].get("abs_peak_hz"))

        if not args.skip_txtone_control:
            report["gates"]["TXTONE_control"] = {
                "ok": None,
                "note": (
                    "TXTONE control requires ESP32SDR on .89 before this flash. "
                    "If already measured in Phase 7/8 for this antenna setup, treat as control point. "
                    "Use --txtone-rms / --txtone-peak-hz to record prior control values."
                ),
                "prior_txtone_rms": args.txtone_rms,
                "prior_txtone_peak_hz": args.txtone_peak_hz,
            }
            (out / "txtone_control" / "note.json").write_text(
                json.dumps(report["gates"]["TXTONE_control"], indent=2) + "\n"
            )

        bin_hz = baselines["off"].get("bin_resolution_hz") or (fs / 8192)
        tol = max(3 * bin_hz, 50e3)

        def run_nco_block(nco_clear: bool, tag: str) -> dict:
            block_dir = out / ("nco_on" if nco_clear else "nco_off")
            print(f"=== NCO clear={nco_clear} ({tag}) ===")
            print("  NCO cmd", tx.nco(nco_clear))
            print("  PEEKNCO before play", tx.peek_nco())
            block: dict = {"nco_clear": nco_clear, "vectors": {}, "peek_before": tx.peek_nco()}

            # accept gate on A
            load_a = tx.load_iq10(vectors["A_f0"]["iq"])
            block["load_A"] = load_a
            print("  LOAD A", load_a)

            for vname in ("A_f0", "B_f0_plus", "C_f0_minus", "Z_zero"):
                v = vectors[vname]
                tx.load_iq10(v["iq"])
                reps = []
                n_rep = args.n_rep if vname != "Z_zero" else min(3, args.n_rep)
                for i in range(n_rep):
                    reply, cap = capture_during_hold(tx, rx, args.hold_ms, args.samples, args.rate)
                    row = strip(cap) | {"hold_reply": reply, "i": i, "peek_after": tx.peek_nco()}
                    reps.append(row)
                    print(
                        f"  {vname} {i}: rms={row['complex_rms']:.2f} "
                        f"nondc={row['top_nondc_peak_hz']} abs={row['abs_peak_hz']} "
                        f"reply={str(reply)[:48]!r}"
                    )
                    time.sleep(0.12)
                exp = v["f_hz"]
                if vname == "Z_zero":
                    n_lock = None  # zero IQ: no digital-tone expectation
                    n_lock_clean = None
                    n_clean = None
                else:
                    n_lock = sum(
                        1 for r in reps if peak_near(r, exp, tol) or peak_near(r, -exp, tol)
                    )
                    clean = [r for r in reps if not is_cw_contaminated(r, bin_hz)]
                    n_clean = len(clean)
                    n_lock_clean = sum(
                        1 for r in clean if peak_near(r, exp, tol) or peak_near(r, -exp, tol)
                    )
                n_energy = sum(
                    1 for r in reps if r["complex_rms"] > baselines["off"]["complex_rms"] + args.min_delta_rms
                )
                # carrier/DC-like (TXTONE-like)
                n_carrier = sum(
                    1
                    for r in reps
                    if r.get("abs_peak_hz") is not None
                    and abs(r["abs_peak_hz"]) <= max(5 * bin_hz, 250e3)
                    and r["complex_rms"] > baselines["off"]["complex_rms"] + args.min_delta_rms
                )
                n_cw_contam = sum(1 for r in reps if is_cw_contaminated(r, bin_hz))
                entry = {
                    "vector": vname,
                    "vector_sha256": v["sha256"],
                    "expected_bb_hz": exp,
                    "n_lock_expected": n_lock,
                    "n_clean": n_clean,
                    "n_lock_clean": n_lock_clean,
                    "n_cw_contaminated": n_cw_contam,
                    "n_energy_vs_off": n_energy,
                    "n_carrier_dc_like": n_carrier,
                    "reps": reps,
                }
                block["vectors"][vname] = entry
                (block_dir / f"{vname}_reps.json").write_text(json.dumps(entry, indent=2) + "\n")

            # plots from last A rep
            tx.load_iq10(vectors["A_f0"]["iq"])
            reply, cap = capture_during_hold(tx, rx, args.hold_ms, args.samples, args.rate)
            plot = cap["_plot"]
            render_time_plot(plot["i"], plot["q"], out / "fft" / f"{tag}_A_time.png")
            render_scatter(plot["i"], plot["q"], out / "fft" / f"{tag}_A_scatter.png")
            render_spectrum(plot["freqs"], plot["dbfs"], out / "fft" / f"{tag}_A_spectrum.png")
            (out / "rx_captures" / f"{tag}_A.raw").write_bytes(cap["_payload"])
            block["A_plot_hold_reply"] = reply
            block["peek_idle"] = tx.peek_nco()
            tx.stop()
            (block_dir / "block_summary.json").write_text(json.dumps({k: v for k, v in block.items() if k != "peek_before"}, indent=2) + "\n")
            return block

        # NCO-OFF then NCO-ON (causal A/B)
        nco_off = run_nco_block(False, "nco_off")
        nco_on = run_nco_block(True, "nco_on")
        report["tests"]["nco_off"] = nco_off
        report["tests"]["nco_on"] = nco_on
        report["baselines"] = baselines

        def digital_ok(block: dict) -> bool:
            # Prefer clean-frame lock (≥60% of non-CW-contaminated reps, ≥3 clean).
            # Fallback: raw lock ≥60% of all reps.
            need_raw = max(5, int(0.6 * args.n_rep))
            for key in ("A_f0", "B_f0_plus", "C_f0_minus"):
                v = block["vectors"][key]
                lc, nc = v.get("n_lock_clean"), v.get("n_clean")
                if lc is not None and nc is not None and nc >= 3:
                    if lc < max(2, int(0.6 * nc)):
                        return False
                elif v.get("n_lock_expected") is None or v["n_lock_expected"] < need_raw:
                    return False
            return True

        def energy_ok(block: dict) -> bool:
            need = max(5, int(0.6 * args.n_rep))
            return block["vectors"]["A_f0"]["n_energy_vs_off"] >= need

        def all_carrier_same(block: dict) -> bool:
            """All tone vectors look like DC carrier (Phase-8 TXTONE-like)."""
            need = max(5, int(0.6 * args.n_rep))
            return all(
                block["vectors"][k]["n_carrier_dc_like"] >= need and block["vectors"][k]["n_lock_expected"] == 0
                for k in ("A_f0", "B_f0_plus", "C_f0_minus")
            )

        dig_on = digital_ok(nco_on)
        dig_off = digital_ok(nco_off)
        en_on = energy_ok(nco_on)
        en_off = energy_ok(nco_off)
        car_on = all_carrier_same(nco_on)
        car_off = all_carrier_same(nco_off)

        # Compare NCO as causal variable (same IQ A)
        a_on_peaks = [r.get("abs_peak_hz") for r in nco_on["vectors"]["A_f0"]["reps"]]
        a_off_peaks = [r.get("abs_peak_hz") for r in nco_off["vectors"]["A_f0"]["reps"]]
        a_on_rms = [r["complex_rms"] for r in nco_on["vectors"]["A_f0"]["reps"]]
        a_off_rms = [r["complex_rms"] for r in nco_off["vectors"]["A_f0"]["reps"]]
        nco_differs = abs(sum(a_on_rms) / len(a_on_rms) - sum(a_off_rms) / len(a_off_rms)) > args.min_delta_rms or (
            a_on_peaks and a_off_peaks and abs((a_on_peaks[0] or 0) - (a_off_peaks[0] or 0)) > tol
        )

        report["gates"]["NCO-IQ-01_accept"] = {
            "ok": nco_on.get("load_A", {}).get("reply", "").startswith("LOADED"),
            "load": nco_on.get("load_A"),
        }
        report["gates"]["NCO-IQ-02_discrimination"] = {
            "digital_ok_nco_on": dig_on,
            "digital_ok_nco_off": dig_off,
            "energy_nco_on": en_on,
            "energy_nco_off": en_off,
            "carrier_like_nco_on": car_on,
            "carrier_like_nco_off": car_off,
            "nco_causal_diff_observed": nco_differs,
            "tolerance_hz": tol,
            "a_on_peaks": a_on_peaks,
            "a_off_peaks": a_off_peaks,
            "a_on_rms_mean": sum(a_on_rms) / len(a_on_rms) if a_on_rms else None,
            "a_off_rms_mean": sum(a_off_rms) / len(a_off_rms) if a_off_rms else None,
        }

        if dig_on:
            verdict = "PASS"
            note = "IQ-dependent RF peak with NCO-clear path (A/B/C discrimination)."
        elif nco_differs and en_on and not dig_on:
            verdict = "PARTIAL"
            note = "NCO-clear changes RF measurably, but IQ vector does not produce expected A/B/C peaks."
        elif (en_on or en_off) and (car_on or car_off) and not dig_on:
            verdict = "PARTIAL/UNKNOWN"
            note = (
                "Path produces RF energy but IQ content shows no discriminatory spectral effect "
                "(carrier-like, Phase-8-similar)."
            )
        elif not en_on and not en_off:
            verdict = "FAIL"
            note = "No reproducible RF energy above OFF on NCO path."
        else:
            verdict = "PARTIAL/UNKNOWN"
            note = "No clean A/B/C discrimination; see gates."

        report["verdict"] = verdict
        report["verdict_note"] = note
        report["ok"] = verdict == "PASS"
        report["claims"] = {
            "C-TX-005_raw_iq_rf": "FACT" if dig_on else "HYPOTHESIS",
            "C-TX-013_txdma_carrier_like": {
                "status": "INFERENCE",
                "statement": (
                    "Observed TXDMA RF on ESP32SDR path sits at TXTONE-like carrier/PA-keying level; "
                    "digital IQ did not produce observable carrier offset (Phase 8)."
                ),
                "evidence": "docs/evidence/phase8/raw-iq-loopback/",
            },
            "NCO_clear_causal": "FACT" if nco_differs else ("UNKNOWN" if not (en_on or en_off) else "NOT OBSERVED"),
            "phase8_preserved": True,
        }
        print("VERDICT", verdict, note)
    finally:
        try:
            tx.stop()
        except Exception:
            pass
        tx.close()
        rx.close()

    # strip nested heavy
    slim = json.loads(json.dumps(report, default=str))
    (out / "summary" / "nco_iq_loopback_summary.json").write_text(json.dumps(slim, indent=2) + "\n")
    (out / "nco_iq_loopback_summary.json").write_text(json.dumps(slim, indent=2) + "\n")
    print(
        "WROTE",
        out / "summary" / "nco_iq_loopback_summary.json",
        "verdict=",
        report.get("verdict"),
    )
    return report


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--tx-port", default="/dev/ttyACM2")
    ap.add_argument("--rx-port", default="/dev/ttyACM0")
    ap.add_argument("--out", default="docs/evidence/phase9")
    ap.add_argument("--rx-mhz", type=int, default=2412)
    ap.add_argument("--samples", type=int, default=8192)
    ap.add_argument("--rate", type=int, default=0)
    ap.add_argument("--n-tx", type=int, default=4096)
    ap.add_argument("--n-rep", type=int, default=10)
    ap.add_argument("--hold-ms", type=int, default=280)
    ap.add_argument("--amp", type=int, default=400, help="IQ10 amplitude (signed 10-bit peak ~511)")
    ap.add_argument("--f0-hz", type=float, default=2e6)
    ap.add_argument("--df-hz", type=float, default=1e6)
    ap.add_argument("--min-delta-rms", type=float, default=0.5)
    ap.add_argument("--skip-txtone-control", action="store_true")
    ap.add_argument("--txtone-rms", type=float, default=None)
    ap.add_argument("--txtone-peak-hz", type=float, default=None)
    args = ap.parse_args()
    report = run(args)
    return 0 if report["gates"].get("NCO-IQ-01_accept", {}).get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
