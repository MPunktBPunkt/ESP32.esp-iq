#!/usr/bin/env python3
"""A-2026-134 External-RF LO channel scan (WLAN + BT Classic + BLE freqs).

Captures unique LO = RF centers 2402..2480 MHz @ CAP16 N=16380 rate6,
format-gated RAWs under docs/evidence/.../lo-channel-scan/.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "host/analyzer/tests")]

from cap16_raw_format import write_raw_pair, aperture_s  # noqa: E402
from live_a134_phase2i_slzb_stimulus import LabRx  # noqa: E402

OUT = ROOT / "docs/evidence/phase18-a134-slzb-iq/lo-channel-scan"
WLAN = {ch: 2407 + 5 * ch for ch in range(1, 14)}  # ch1=2412 … ch13=2472
# BLE: advertising + data (2 MHz spacing)
BLE_ADV = {37: 2402, 38: 2426, 39: 2480}
BLE_DATA = {i: 2404 + 2 * i for i in range(37)}  # BLE data ch 0..36 → 2404..2476


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S.%fZ")


def unique_los() -> list[int]:
    # Classic 0..78 covers 2402..2480; WLAN/BLE subset thereof
    return list(range(2402, 2481))


def tags_for_lo(lo: int) -> dict:
    tags = {"wlan_channels": [], "bt_classic_channels": [], "ble_channels": []}
    for ch, mhz in WLAN.items():
        if mhz == lo:
            tags["wlan_channels"].append(ch)
    if 2402 <= lo <= 2480:
        tags["bt_classic_channels"].append(lo - 2402)
    for ch, mhz in {**BLE_DATA, **BLE_ADV}.items():
        if mhz == lo:
            tags["ble_channels"].append(ch)
    return tags


def capture_one(rx: LabRx, lo: int, n: int, rate: int, wifich: dict | None) -> dict:
    tags = tags_for_lo(lo)
    kind = "LOSCAN"
    header, payload, stamps = rx.cap16(n, rate, lo)
    if not header.startswith("DATA ") or len(payload) != n * 2:
        raise RuntimeError(f"bad CAP16 LO{lo}: {header!r} len={len(payload)}")
    ts = utc_now()
    # primary store by LO
    rel = OUT / "by_lo" / f"lo{lo}"
    rel.mkdir(parents=True, exist_ok=True)
    name = f"LOSCAN_LO{lo}_RATE{rate}_n{n}_{ts}.bin"
    path = rel / name
    meta = write_raw_pair(
        path,
        payload,
        {
            "capture_type": kind,
            "phase": "lo-channel-scan",
            "audit_id": "A-2026-134",
            "lo_mhz": lo,
            "nominal_rf_mhz": lo,
            "expected_bb_hz": 0.0,
            "header": header,
            "timestamp": ts,
            "source": "serial_cap16",
            "device": "esp32s3-88",
            "device_port": rx.ser.port,
            "stamps": stamps,
            "channel_tags": tags,
            "wifich_at_scan": wifich,
            "EXACT_EXTERNAL_RF": "UNKNOWN_UNTIL_ANALYSIS",
        },
        sample_count=n,
        rate_code=rate,
        device="esp32s3-88",
        device_port=rx.ser.port,
    )
    if not meta["format_check"]["ok"]:
        raise RuntimeError(f"format_check fail LO{lo}: {meta['format_check']}")
    # index stubs for WLAN / BT / BLE folders (metadata pointers, no duplicate bins)
    for ch in tags["wlan_channels"]:
        d = OUT / "wlan" / f"ch{ch:02d}"
        d.mkdir(parents=True, exist_ok=True)
        (d / "pointer.json").write_text(
            json.dumps(
                {
                    "wlan_channel": ch,
                    "nominal_rf_mhz": lo,
                    "lo_mhz": lo,
                    "raw_rel": str(path.relative_to(OUT)),
                    "sidecar_rel": str(path.with_suffix(".json").relative_to(OUT)),
                },
                indent=2,
            )
            + "\n"
        )
    for ch in tags["bt_classic_channels"]:
        d = OUT / "bluetooth" / "classic" / f"ch{ch:02d}"
        d.mkdir(parents=True, exist_ok=True)
        (d / "pointer.json").write_text(
            json.dumps(
                {
                    "bt_classic_channel": ch,
                    "nominal_rf_mhz": lo,
                    "lo_mhz": lo,
                    "raw_rel": str(path.relative_to(OUT)),
                },
                indent=2,
            )
            + "\n"
        )
    for ch in tags["ble_channels"]:
        sub = "adv" if ch in BLE_ADV else "data"
        d = OUT / "bluetooth" / "ble" / sub / f"ch{ch:02d}"
        d.mkdir(parents=True, exist_ok=True)
        (d / "pointer.json").write_text(
            json.dumps(
                {
                    "ble_channel": ch,
                    "ble_kind": sub,
                    "nominal_rf_mhz": lo,
                    "lo_mhz": lo,
                    "raw_rel": str(path.relative_to(OUT)),
                },
                indent=2,
            )
            + "\n"
        )
    return {
        "lo_mhz": lo,
        "file": str(path.relative_to(ROOT)),
        "sha256": meta.get("raw_sha256"),
        "format_ok": True,
        "rail": meta["format_check"]["rail"],
        "aperture_s": aperture_s(n, rate),
        "tags": tags,
        "header": header,
        "timestamp": ts,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rx", default="/dev/ttyACM0")
    ap.add_argument("--n", type=int, default=16380)
    ap.add_argument("--rate", type=int, default=6)
    ap.add_argument("--lo-min", type=int, default=2402)
    ap.add_argument("--lo-max", type=int, default=2480)
    ap.add_argument("--step", type=int, default=1)
    ap.add_argument("--only-wlan", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    if args.n > 16380:
        print(json.dumps({"error": "N>16380 forbidden"}))
        return 2

    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "by_lo").mkdir(exist_ok=True)
    (OUT / "summaries").mkdir(exist_ok=True)
    (OUT / "logs").mkdir(exist_ok=True)
    (OUT / "plots").mkdir(exist_ok=True)

    if args.only_wlan:
        los = sorted(WLAN.values())
    else:
        los = list(range(args.lo_min, args.lo_max + 1, args.step))

    plan = {
        "phase": "lo-channel-scan",
        "n": args.n,
        "rate": args.rate,
        "los": los,
        "n_los": len(los),
        "wlan_map": WLAN,
        "ble_adv": BLE_ADV,
        "note": "Unique LO=RF centers; WLAN/BT/BLE are views/tags on the same LO grid",
    }
    (OUT / "summaries" / "scan_plan.json").write_text(json.dumps(plan, indent=2) + "\n")
    if args.dry_run:
        print(json.dumps(plan, indent=2))
        return 0

    rx = LabRx(args.rx, boot_timeout=90)
    rows = []
    wifich = None
    try:
        line = rx.cmd_line("IQ WIFICH", prefixes=("WIFICH", "ERR"), timeout=5)
        print("WIFICH", line, flush=True)
        # parse WIFICH ok=1 chan=11 mhz=2462 …
        parts = dict(
            p.split("=", 1) for p in line.split()[1:] if "=" in p
        ) if line.startswith("WIFICH") else {}
        wifich = {
            "raw": line,
            "ok": parts.get("ok") == "1",
            "chan": int(parts["chan"]) if "chan" in parts else None,
            "mhz": int(parts["mhz"]) if "mhz" in parts else None,
        }
        t0 = time.time()
        for i, lo in enumerate(los):
            row = capture_one(rx, lo, args.n, args.rate, wifich)
            rows.append(row)
            print(
                f"[{i+1}/{len(los)}] LO={lo} format_ok={row['format_ok']} "
                f"wlan={row['tags']['wlan_channels']} ble={row['tags']['ble_channels']}",
                flush=True,
            )
        elapsed = time.time() - t0
    finally:
        rx.close()

    summary = {
        "utc": utc_now(),
        "wifich": wifich,
        "plan": plan,
        "elapsed_s": elapsed,
        "captures": rows,
        "format_ok_frac": sum(1 for r in rows if r["format_ok"]) / max(len(rows), 1),
    }
    outp = OUT / "summaries" / "scan_live_latest.json"
    outp.write_text(json.dumps(summary, indent=2) + "\n")
    print("wrote", outp, "n=", len(rows), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
