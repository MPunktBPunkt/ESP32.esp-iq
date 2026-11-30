#!/usr/bin/env python3
"""Phase 13E–J — Blind ambient CAP16 collection + AA/PDU/whitening/CRCInit search.

TX is STOP'd. Decoder receives no payload/CRC/whitening/CRCInit ground truth.
Advertising AA 0x8E89BED6 is a protocol constant (allowed).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import time
from datetime import datetime, timezone
from pathlib import Path

from paths import EVIDENCE, ensure_paths

ensure_paths()
from nco_iq_loopback import NcoIqTx, SerialLabRx  # noqa: E402
from txcap import CAP_HZ, CAP_N, CAP_RATE  # noqa: E402
from blind_decode import blind_decode_cap16, peak_rms  # noqa: E402
from demod_rf import gfsk_energy_stats  # noqa: E402

# BLE ADV channels → nominal centre MHz (relative LO programming; absolute Hz UNKNOWN)
ADV_TUNES = (
    (37, 2402),
    (38, 2426),
    (39, 2480),
)


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tx-port", default="/dev/ttyACM2")
    ap.add_argument("--rx-port", default="/dev/ttyACM0")
    ap.add_argument("--per-channel", type=int, default=40, help="Captures per ADV channel")
    ap.add_argument("--out", type=Path, default=None)
    ap.add_argument("--no-tx-stop", action="store_true")
    args = ap.parse_args()

    stamp = utc_now()
    out = args.out or (EVIDENCE / "ambient" / f"collect_{stamp}")
    for sub in ("captures", "summary"):
        (out / sub).mkdir(parents=True, exist_ok=True)

    tx = None
    if not args.no_tx_stop:
        try:
            tx = NcoIqTx(args.tx_port)
            print("TX STOP", tx.stop())
        except Exception as e:
            print("TX stop skipped:", e)
            tx = None

    rx = SerialLabRx(args.rx_port, boot_timeout=60.0)
    rows = []
    try:
        for ch, mhz in ADV_TUNES:
            print(f"=== ambient ch{ch} @{mhz} (LO programmed; absolute Hz UNKNOWN) ===")
            print("CFG", rx.cfg(CAP_N, CAP_RATE, mhz))
            time.sleep(0.2)
            for i in range(args.per_channel):
                header, payload = rx.cap16(CAP_N, CAP_RATE)
                energy = gfsk_energy_stats(payload, CAP_HZ)
                peaks = peak_rms(payload)
                dec = blind_decode_cap16(payload, CAP_HZ)
                row = {
                    "tag": f"A_ch{ch}_{mhz}_i{i:03d}",
                    "source": "ambient_unknown_ble_advertising",
                    "source_note": (
                        "Live RF at programmed LO near BLE ADV channel; "
                        "payload/CRC/whitening/CRCInit unknown to decoder"
                    ),
                    "adv_channel_tune": ch,
                    "rx_mhz_programmed": mhz,
                    "cap_header": header,
                    "sha256": hashlib.sha256(payload).hexdigest(),
                    "rms": energy["complex_rms"],
                    "peak": peaks["peak"],
                    "gfsk_like": energy["looks_gfsk_like"],
                    "aa_found": dec.aa_found,
                    "aa": dec.access_address,
                    "n_aa_candidates": dec.n_aa_candidates,
                    "crc_ok": dec.crc_ok,
                    "whitening_status": dec.whitening_status,
                    "crcinit_status": dec.crcinit_status,
                    "channel_index_decoded": dec.channel_index,
                    "crc_init": None if dec.crc_init is None else f"0x{dec.crc_init:06X}",
                    "payload_hex": dec.payload_hex,
                    "pdu_and_crc_hex": dec.pdu_and_crc_hex,
                    "best_aa": None if dec.best_aa is None else {
                        "sample_offset": dec.best_aa.sample_offset,
                        "confidence": dec.best_aa.confidence,
                        "cfo_est_hz": dec.best_aa.cfo_est_hz,
                        "cfo_try_hz": dec.best_aa.cfo_try_hz,
                        "polarity_conjugate": dec.best_aa.conjugate,
                        "aa_offset_bits": dec.best_aa.aa_offset_bits,
                    },
                    "note": dec.note,
                    "failure_class": dec.failure_class,
                }
                # Save energetic / AA / CRC captures
                if energy["complex_rms"] >= 0.02 or dec.aa_found or dec.crc_ok:
                    (out / "captures" / f"{row['tag']}.cap16").write_bytes(payload)
                    (out / "captures" / f"{row['tag']}.json").write_text(
                        json.dumps(row, indent=2) + "\n"
                    )
                rows.append(row)
                if dec.aa_found or dec.crc_ok or (i % 10 == 0):
                    print(
                        f"  {row['tag']}: rms={row['rms']:.3f} aa={row['aa_found']} "
                        f"crc={row['crc_ok']} w={row['whitening_status']} {row['note']}"
                    )
    finally:
        try:
            rx.close()
        except Exception:
            pass
        if tx is not None:
            try:
                tx.close()
            except Exception:
                pass

    aa_hits = [r for r in rows if r["aa_found"]]
    crc_hits = [r for r in rows if r["crc_ok"] and r["whitening_status"] == "UNIQUE"]
    report = {
        "phase": "13E_J",
        "started": stamp,
        "n_captures": len(rows),
        "per_channel": args.per_channel,
        "tunes": [{"ch": c, "mhz": m} for c, m in ADV_TUNES],
        "n_aa": len(aa_hits),
        "n_crc_unique": len(crc_hits),
        "aa_tags": [r["tag"] for r in aa_hits],
        "crc_tags": [r["tag"] for r in crc_hits],
        "gate_13E": {"pass": len(rows) >= 30, "n": len(rows)},
        "gate_13F_AA": {"pass": len(aa_hits) >= 1, "n_aa": len(aa_hits)},
        "gate_13_FINAL_blind_crc": {
            "pass": len(crc_hits) >= 1,
            "n_crc_unique": len(crc_hits),
            "note": (
                "CRC from CAP16-only blind whitening+CRCInit search; "
                "external sniffer confirmation is optional post-hoc"
            ),
        },
        "rows": rows,
    }
    (out / "summary" / "AMBIENT.json").write_text(json.dumps(report, indent=2) + "\n")
    print(
        f"ambient n={len(rows)} aa={len(aa_hits)} crc_unique={len(crc_hits)} "
        f"FINAL={report['gate_13_FINAL_blind_crc']['pass']}"
    )
    print("Evidence:", out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
