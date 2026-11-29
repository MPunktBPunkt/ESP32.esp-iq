#!/usr/bin/env python3
"""Phase 12B–G — BLE 1M GFSK IQ10 → .89 Raw-IQ TX → RF → .88 CAP16 → demod/CRC.

Uses proven Phase-11 path: grant/OWNER → PHY bring-up → NCO-clear → PLAY → HOLD/re-HOLD.
NCO is cleared only (not used for GFSK modulation).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parent))

from paths import EVIDENCE, ensure_a122_on_path  # noqa: E402
from gfsk_iq10 import build_tx_vector, vector_meta  # noqa: E402
from demod_rf import decode_cap16_ble1m, gfsk_energy_stats  # noqa: E402
from nco_iq_loopback import NcoIqTx, SerialLabRx  # noqa: E402

ensure_a122_on_path()

DAC_FS = 40_000_000
CAP_RATE = 6  # 16 MS/s
CAP_HZ = 16_000_000
CAP_N = 16380  # ~1.026 ms


PAYLOADS = {
    "P0": bytes.fromhex("020106"),
    "P1": bytes.fromhex("02010603094142"),
    "P2": bytes.fromhex("02011a03ffabcd"),
}


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def hold_and_cap(
    tx: NcoIqTx, rx: SerialLabRx, hold_ms: int, samples: int, rate: int, delay_s: float
) -> tuple[str, bytes, str]:
    """HOLD on TX thread; CAP16 after delay. Does not depend on Phase-9 RATE_HZ map."""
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
    return box.get("reply") or f"err:{box.get('err')}", payload, header


def save_capture(out: Path, name: str, payload: bytes, meta: dict) -> dict:
    raw_path = out / f"{name}.cap16"
    raw_path.write_bytes(payload)
    meta = dict(meta)
    meta["sha256"] = hashlib.sha256(payload).hexdigest()
    meta["nbytes"] = len(payload)
    meta["raw"] = str(raw_path)
    (out / f"{name}.json").write_text(json.dumps(meta, indent=2) + "\n")
    return meta


def run_one(
    tx: NcoIqTx,
    rx: SerialLabRx,
    out: Path,
    *,
    run_id: str,
    payload_key: str,
    amp: int,
    cfo_hz: float,
    hold_ms: int,
    delay_s: float,
    rx_mhz: int,
    conjugate_tx: bool = False,
    reload: bool = True,
    tv_cache: dict | None = None,
) -> dict:
    adv_data = PAYLOADS[payload_key]
    cache_key = f"{payload_key}_amp{amp}_cfo{int(cfo_hz)}_conj{int(conjugate_tx)}"
    vid = f"{run_id}_{cache_key}"
    if tv_cache is not None and cache_key in tv_cache:
        tv = tv_cache[cache_key]
    else:
        tv = build_tx_vector(
            vector_id=cache_key,
            adv_a=bytes.fromhex("ffeeddccbbaa"),
            adv_data=adv_data,
            channel_index=37,
            amp=amp,
            cfo_hz=cfo_hz,
            conjugate=conjugate_tx,
            n_tx=12288,
            pad_pre_us=50.0,
            pad_post_us=50.0,
        )
        if tv_cache is not None:
            tv_cache[cache_key] = tv
        (out / "tx_vectors" / f"{cache_key}.iq10").write_bytes(tv.iq10)
        (out / "tx_vectors" / f"{cache_key}.json").write_text(
            json.dumps(vector_meta(tv), indent=2) + "\n"
        )

    if reload:
        try:
            tx.stop()
        except Exception:
            pass
        time.sleep(0.15)
        load = tx.load_iq10(tv.iq10)
        time.sleep(0.1)
    else:
        load = {"n": tv.n_tx_samples, "crc32": tv.iq10_crc32, "reused": True}

    nco = tx.nco(True)
    peek = tx.peek_nco()

    # Retry HOLD+CAP when capture is empty (known flaky bring-up / timing)
    best = None
    attempts = []
    for attempt in range(1, 7):
        dly = delay_s if attempt == 1 else max(0.05, delay_s + 0.02 * ((attempt % 3) - 1))
        reply, payload, header = hold_and_cap(tx, rx, hold_ms, CAP_N, CAP_RATE, dly)
        energy = gfsk_energy_stats(payload, CAP_HZ)
        attempts.append(
            {
                "attempt": attempt,
                "delay_s": dly,
                "hold_reply": reply,
                "rms": energy["complex_rms"],
                "gfsk": energy["looks_gfsk_like"],
            }
        )
        if energy["complex_rms"] >= 0.05:
            best = (reply, payload, header, energy)
            break
        time.sleep(0.05)
    if best is None:
        reply, payload, header = hold_and_cap(tx, rx, hold_ms, CAP_N, CAP_RATE, delay_s)
        energy = gfsk_energy_stats(payload, CAP_HZ)
        best = (reply, payload, header, energy)
    reply, payload, header, energy = best
    dec = decode_cap16_ble1m(payload, CAP_HZ, channel_index=37, try_conjugate=True)

    cap_meta = save_capture(
        out / "captures",
        vid,
        payload,
        {
            "run_id": run_id,
            "payload_key": payload_key,
            "hold_reply": reply,
            "cap_header": header,
            "sample_rate_hz": CAP_HZ,
            "samples": CAP_N,
            "rate_code": CAP_RATE,
            "rx_mhz": rx_mhz,
            "nco": nco,
            "peek_nco": peek,
            "load": load,
            "tx_vector_id": tv.vector_id,
            "tx_iq10_sha256": tv.iq10_sha256,
            "tx_pdu_and_crc_hex": tv.pdu_and_crc_hex,
            "tx_payload_hex": tv.payload_hex,
            "tx_crc_hex": tv.crc_hex,
            "amp_iq10": amp,
            "cfo_hz_tx": cfo_hz,
            "conjugate_tx": conjugate_tx,
            "energy": energy,
            "capture_attempts": attempts,
            "decode": dec.to_dict(),
            "payload_match": bool(
                dec.pdu_and_crc is not None and dec.pdu_and_crc.hex() == tv.pdu_and_crc_hex
            ),
        },
    )

    result = {
        "run_id": run_id,
        "vector_id": tv.vector_id,
        "payload_key": payload_key,
        "amp": amp,
        "cfo_hz": cfo_hz,
        "hold_reply": reply,
        "nco": nco,
        "peek_nco": peek,
        "tx_iq10_sha256": tv.iq10_sha256,
        "capture_sha256": cap_meta["sha256"],
        "energy": energy,
        "aa_found": dec.access_address is not None,
        "aa": None if dec.access_address is None else f"0x{dec.access_address:08X}",
        "aa_offset_bits": dec.aa_offset_bits,
        "crc_ok": dec.crc_ok,
        "payload_match": cap_meta["payload_match"],
        "decoded_payload_hex": dec.payload_hex,
        "decoded_crc_hex": dec.crc_hex,
        "expected_payload_hex": tv.payload_hex,
        "expected_crc_hex": tv.crc_hex,
        "decode_note": dec.note,
        "sample_offset": dec.sample_offset,
        "conjugate_rx": dec.conjugate,
        "cfo_hz_est": dec.cfo_hz_est,
        "gate12b_energy": bool(energy.get("looks_gfsk_like")),
    }
    print(
        f"  {vid}: energy_gfsk={result['gate12b_energy']} aa={result['aa']} "
        f"crc={result['crc_ok']} match={result['payload_match']} "
        f"rms={energy['complex_rms']:.3f} fstd={energy['freq_hz_std']:.0f} note={dec.note}"
    )
    return result


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tx-port", default="/dev/ttyACM2")
    ap.add_argument("--rx-port", default="/dev/ttyACM0")
    ap.add_argument("--rx-mhz", type=int, default=2412)
    ap.add_argument("--hold-ms", type=int, default=600)
    ap.add_argument("--delay-s", type=float, default=0.10)
    ap.add_argument("--out", type=Path, default=None)
    ap.add_argument("--quick", action="store_true", help="Fewer RF trials")
    args = ap.parse_args()

    stamp = utc_now()
    out = args.out or (EVIDENCE / f"e2e_{stamp}")
    for sub in ("tx_vectors", "captures", "summary"):
        (out / sub).mkdir(parents=True, exist_ok=True)

    report: dict = {
        "phase": 12,
        "started": stamp,
        "tx_port": args.tx_port,
        "rx_port": args.rx_port,
        "rx_mhz": args.rx_mhz,
        "cap": {"rate_code": CAP_RATE, "sample_rate_hz": CAP_HZ, "samples": CAP_N},
        "packet_duration_us_nominal": 152.0,
        "gates": {},
        "runs": [],
    }

    tx = NcoIqTx(args.tx_port)
    rx = SerialLabRx(args.rx_port, boot_timeout=60.0)
    try:
        info = tx.info()
        print("TX INFO", info)
        print("RX CFG", rx.cfg(CAP_N, CAP_RATE, args.rx_mhz))
        tx.stop()
        time.sleep(0.2)

        # OFF baseline
        _, off_pay = rx.cap16(CAP_N, CAP_RATE)
        off_e = gfsk_energy_stats(off_pay, CAP_HZ)
        save_capture(out / "captures", "OFF_baseline", off_pay, {"energy": off_e, "tx": "off"})
        report["off_baseline"] = off_e
        print(f"OFF rms={off_e['complex_rms']:.4f} fstd={off_e['freq_hz_std']:.0f}")

        tv_cache: dict = {}

        # --- 12B: energy / GFSK-like ---
        print("=== 12B GFSK energy ===")
        b_runs = []
        for i in range(2 if args.quick else 3):
            r = run_one(
                tx, rx, out,
                run_id=f"B{i}",
                payload_key="P0",
                amp=400,
                cfo_hz=0.0,
                hold_ms=args.hold_ms,
                delay_s=args.delay_s,
                rx_mhz=args.rx_mhz,
                tv_cache=tv_cache,
            )
            b_runs.append(r)
            report["runs"].append(r)
        n_gfsk = sum(1 for r in b_runs if r["gate12b_energy"])
        gate12b = n_gfsk >= max(2, (len(b_runs) + 1) // 2) and all(
            not r["energy"]["looks_cw_like"] for r in b_runs if r["gate12b_energy"]
        )
        report["gates"]["12B"] = {"pass": gate12b, "n": len(b_runs), "n_gfsk": n_gfsk}

        # --- 12C timing: vary delay (same TX vector, re-HOLD) ---
        print("=== 12C capture timing ===")
        c_runs = []
        delays = [0.08, 0.12, 0.20] if not args.quick else [0.12]
        # Load once, then re-HOLD only
        _ = run_one(
            tx, rx, out,
            run_id="C_load",
            payload_key="P0",
            amp=400,
            cfo_hz=0.0,
            hold_ms=args.hold_ms,
            delay_s=args.delay_s,
            rx_mhz=args.rx_mhz,
            reload=True,
            tv_cache=tv_cache,
        )
        for d in delays:
            r = run_one(
                tx, rx, out,
                run_id=f"C_d{int(d * 1000)}",
                payload_key="P0",
                amp=400,
                cfo_hz=0.0,
                hold_ms=args.hold_ms,
                delay_s=d,
                rx_mhz=args.rx_mhz,
                reload=False,
                tv_cache=tv_cache,
            )
            c_runs.append(r)
            report["runs"].append(r)
        gate12c = any(r["gate12b_energy"] for r in c_runs)
        # full packet in capture if AA found later; for 12C energy is enough + duration note
        report["gates"]["12C"] = {
            "pass": gate12c,
            "capture_us": CAP_N / CAP_HZ * 1e6,
            "packet_us": b_runs[0].get("vector_id") and 152.0,
            "delays_s": delays,
            "note": "16380@16Msps≈1.026ms >> ~152µs BLE ADV_IND; looped HOLD buffer",
        }

        # --- 12D–G matrix ---
        print("=== 12D–G AA/PDU/CRC matrix ===")
        matrix = []
        trials = []
        if args.quick:
            trials = [
                ("P0", 400, 0.0, False),
                ("P0", 400, 0.0, False),
                ("P1", 400, 0.0, False),
            ]
        else:
            trials = [
                ("P0", 400, 0.0, False),
                ("P0", 400, 0.0, False),
                ("P0", 400, 0.0, False),
                ("P0", 300, 0.0, False),
                ("P0", 500, 0.0, False),
                ("P0", 400, 5e3, False),
                ("P0", 400, -5e3, False),
                ("P1", 400, 0.0, False),
                ("P1", 400, 0.0, False),
                ("P2", 400, 0.0, False),
                ("P0", 400, 0.0, True),  # TX conjugate
            ]
        for i, (pk, amp, cfo, conj) in enumerate(trials):
            r = run_one(
                tx, rx, out,
                run_id=f"G{i}",
                payload_key=pk,
                amp=amp,
                cfo_hz=cfo,
                hold_ms=args.hold_ms,
                delay_s=args.delay_s,
                rx_mhz=args.rx_mhz,
                conjugate_tx=conj,
                tv_cache=tv_cache,
            )
            matrix.append(r)
            report["runs"].append(r)

        aa_hits = [r for r in matrix if r["aa_found"] and r["aa"] == "0x8E89BED6"]
        crc_hits = [r for r in matrix if r["crc_ok"] and r["payload_match"]]
        payloads_ok = {r["payload_key"] for r in crc_hits}

        report["gates"]["12E_AA"] = {
            "pass": len(aa_hits) >= (2 if args.quick else 3),
            "aa_hits": len(aa_hits),
            "n": len(matrix),
        }
        report["gates"]["12F_PDU"] = {
            "pass": any(r["payload_match"] for r in matrix),
            "n_match": sum(1 for r in matrix if r["payload_match"]),
        }
        report["gates"]["12G_CRC"] = {
            "pass": len(crc_hits) >= (2 if args.quick else 3) and len(payloads_ok) >= (1 if args.quick else 2),
            "crc_hits": len(crc_hits),
            "payloads_ok": sorted(payloads_ok),
            "n": len(matrix),
        }

        # Levels
        levels = {
            1: any(r["gate12b_energy"] for r in report["runs"]),
            2: len(aa_hits) > 0,
            3: any(r.get("decoded_payload_hex") for r in aa_hits),
            4: len(crc_hits) > 0,
            5: any(r["payload_match"] for r in crc_hits),
            6: len(payloads_ok) >= 2,
        }
        report["levels"] = {f"L{k}": v for k, v in levels.items()}
        report["highest_level"] = max((k for k, v in levels.items() if v), default=0)

        final = (
            report["gates"]["12B"]["pass"]
            and report["gates"]["12E_AA"]["pass"]
            and report["gates"]["12G_CRC"]["pass"]
        )
        report["gates"]["12_FINAL"] = {"pass": final}
        report["verdict"] = "PASS" if final else "PARTIAL" if levels[1] or levels[2] else "FAIL"

        tx.stop()
    finally:
        try:
            tx.close()
        except Exception:
            pass
        try:
            rx.close()
        except Exception:
            pass

    (out / "summary" / "PHASE12-E2E.json").write_text(json.dumps(report, indent=2) + "\n")
    print("\nGates:", json.dumps(report["gates"], indent=2))
    print("Levels:", report["levels"], "highest=L" + str(report["highest_level"]))
    print("Verdict:", report["verdict"])
    print("Evidence:", out)
    return 0 if report["verdict"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
