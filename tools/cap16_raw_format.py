#!/usr/bin/env python3
"""CAP16 RAW wire/format contract for esp-iq evidence sidecars.

Self-describing ``format`` + ``format_check`` blocks so dumps remain
interpretable without reading RAW-PIPELINE-AUDIT. Used by Phase-3+ captures.

Wire FACT (A-2026-134 / RAW-PIPELINE-AUDIT):
  bytes: I_int8, Q_wire_int8, interleaved
  Q_math = -Q_wire
  scale: ADC counts (packed from 10-bit PHY words >> 2)
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
from pathlib import Path
from typing import Any

from iqviz import decode_cap16, make_synthetic_tone, next_pow2_le, spectrum

FORMAT_SCHEMA = "esp-iq.cap16_raw_format.v1"

RATE_HZ = {0: 80_000_000, 1: 40_000_000, 6: 16_000_000}

# Documented metric units for NEW sidecars (Phase 3+).
METRIC_UNITS = {
    "E_total": "mean(|z|^2) over samples; z=I+jQ after decode; unit=adc_counts^2",
    "E_band": "sum(|X[k]|^2) in band / sum(|X|^2) over all bins; Hann-windowed FFT; unit=fraction",
    "peak_db_fs": "20*log10(|X_peak| / (127 * sum(hann))); coherent full-scale ref; unit=dBFS_fs",
    "peak_dbfs_peaknorm": "iqviz.spectrum peak-normalized dBFS (max bin = 0 dB); relative only",
    "rms": "sqrt(E_total); unit=adc_counts",
    "clip_frac": "fraction of samples with |I|>=126 or |Q|>=126",
    "legacy_windows_energy": "PRE-FORMAT sidecars: energy/peak_db UNSPECIFIED — do not use for slopes",
}


def sample_rate_hz(rate_code: int) -> int:
    if rate_code not in RATE_HZ:
        raise ValueError(f"unsupported rate code {rate_code}; expected one of {sorted(RATE_HZ)}")
    return RATE_HZ[rate_code]


def aperture_s(sample_count: int, rate_code: int) -> float:
    return float(sample_count) / float(sample_rate_hz(rate_code))


def format_block(
    *,
    sample_count: int,
    rate_code: int,
    device: str,
    device_port: str | None = None,
    fft_n: int | None = None,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build the sidecar ``format`` object."""
    fs = sample_rate_hz(rate_code)
    nfft = int(fft_n) if fft_n else next_pow2_le(int(sample_count))
    out: dict[str, Any] = {
        "schema": FORMAT_SCHEMA,
        "layout": "iq_interleaved",
        "dtype": "int8_signed",
        "q_convention": "Q_wire = -Q",
        "byte_order": "I then Q_wire",
        "bytes_per_iq_pair": 2,
        "scale": "adc_counts",
        "sample_count": int(sample_count),
        "rate_code": int(rate_code),
        "sample_rate_hz": int(fs),
        "aperture_s": aperture_s(sample_count, rate_code),
        "device": device,
        "device_port": device_port,
        "decode": {
            "host": "tools/iqviz.py::decode_cap16",
            "I": "int8(b0)",
            "Q": "-int8(b1)",
            "z": "I + jQ",
        },
        "fft": {
            "nfft_default": int(nfft),
            "window": "hann",
            "peak_axis": "unshifted_bin_to_signed_hz",
            "dbfs_mode_default": "peak_normalized (iqviz.spectrum)",
            "energy_norm": METRIC_UNITS["E_band"],
            "peak_db_fs_norm": METRIC_UNITS["peak_db_fs"],
        },
        "metric_units": METRIC_UNITS,
        "contract_ref": "docs/CAP16-RAW-FORMAT.md",
        "pipeline_audit_ref": "docs/evidence/phase18-a134-slzb-iq/phase2i/RAW-PIPELINE-AUDIT-REPORT.md",
    }
    if extra:
        out.update(extra)
    return out


def inventory_format_block() -> dict[str, Any]:
    """Top-level format stamp for raw_inventory.json."""
    return {
        "schema": FORMAT_SCHEMA,
        "layout": "iq_interleaved",
        "dtype": "int8_signed",
        "q_convention": "Q_wire = -Q",
        "bytes_per_iq_pair": 2,
        "scale": "adc_counts",
        "contract_ref": "docs/CAP16-RAW-FORMAT.md",
        "note": "Per-file aperture/device live in sidecars; inventory lists identity only.",
    }


def _is_rail(payload: bytes) -> bool:
    if len(payload) < 4:
        return True
    i0, q0 = payload[0], payload[1]
    n = len(payload) // 2
    return all(payload[2 * j] == i0 and payload[2 * j + 1] == q0 for j in range(n))


def format_check(payload: bytes, *, sample_count: int | None = None) -> dict[str, Any]:
    """Offline sanity: size, rail, I/Q stats, conjugate-trap vector roundtrip."""
    nbytes = len(payload)
    expected_n = sample_count if sample_count is not None else nbytes // 2
    expected_bytes = expected_n * 2
    size_ok = nbytes == expected_bytes and nbytes % 2 == 0

    rail = _is_rail(payload) if size_ok and nbytes else True
    i_vals: list[int] = []
    q_vals: list[int] = []
    asym_ok = False
    i_mean = q_mean = None
    i_std = q_std = None
    corr = None
    clip_frac = None
    unique_i = unique_q = 0

    if size_ok and nbytes:
        i_vals, q_vals, _z = decode_cap16(payload)
        n = len(i_vals)
        i_mean = sum(i_vals) / n
        q_mean = sum(q_vals) / n
        i_std = math.sqrt(sum((x - i_mean) ** 2 for x in i_vals) / n)
        q_std = math.sqrt(sum((x - q_mean) ** 2 for x in q_vals) / n)
        # Pearson-ish on I vs Q (detect identical channels / swap pathologies)
        if i_std > 1e-9 and q_std > 1e-9:
            corr = sum((i_vals[k] - i_mean) * (q_vals[k] - q_mean) for k in range(n)) / (
                n * i_std * q_std
            )
        unique_i = len(set(i_vals))
        unique_q = len(set(q_vals))
        clip_frac = sum(1 for a, b in zip(i_vals, q_vals) if abs(a) >= 126 or abs(b) >= 126) / n
        # Expected: live RF dumps are not perfectly I==Q; antisym rail pairs are rare.
        asym_ok = (unique_i > 4 or unique_q > 4) and not (
            all(i_vals[k] == q_vals[k] for k in range(n))
        )

    # Synthetic asymmetric vector + conjugate trap (decoder contract)
    vec = [(127, -50), (3, 5), (0, 0), (-7, 20), (-100, 40), (10, -3)]
    wire = bytearray()
    for i_s, q_s in vec:
        wire.append(i_s & 0xFF)
        wire.append((-q_s) & 0xFF)
    di, dq, _ = decode_cap16(bytes(wire))
    vector_ok = di == [v[0] for v in vec] and dq == [v[1] for v in vec]

    # Conjugate trap on synthetic +1 MHz @ 16 MS/s
    tone = make_synthetic_tone(16_000_000, 4096, 1_000_000.0, 0.7)
    _i, _q, z_ok = decode_cap16(tone)
    peak_ok = float(spectrum(z_ok, 16_000_000)["peak_freq_hz"])
    # Broken decode without Q negation
    z_bad = []
    for i_b, q_b in zip(tone[0::2], tone[1::2]):
        i_s = i_b if i_b < 128 else i_b - 256
        q_wire = q_b if q_b < 128 else q_b - 256
        z_bad.append(complex(i_s, q_wire))  # missing negation
    peak_bad = float(spectrum(z_bad, 16_000_000)["peak_freq_hz"])
    conjugate_trap_ok = peak_ok > 0 and peak_bad < 0 and abs(abs(peak_ok) - abs(peak_bad)) < 50e3

    ok = bool(
        size_ok
        and (not rail)
        and asym_ok
        and vector_ok
        and conjugate_trap_ok
    )
    return {
        "schema": FORMAT_SCHEMA,
        "ok": ok,
        "size_ok": size_ok,
        "nbytes": nbytes,
        "expected_bytes": expected_bytes,
        "sample_count": expected_n,
        "rail": rail,
        "asym_ok": asym_ok,
        "unique_I": unique_i,
        "unique_Q": unique_q,
        "I_mean": i_mean,
        "Q_mean": q_mean,
        "I_std": i_std,
        "Q_std": q_std,
        "IQ_corr": corr,
        "clip_frac": clip_frac,
        "vector_roundtrip_ok": vector_ok,
        "conjugate_trap_ok": conjugate_trap_ok,
        "conjugate_trap": {
            "peak_hz_correct_decode": peak_ok,
            "peak_hz_missing_q_negation": peak_bad,
            "note": "missing Q negation flips tone sign (RAW-PIPELINE-AUDIT conjugate trap)",
        },
    }


def attach_format_to_sidecar(
    meta: dict[str, Any],
    payload: bytes,
    *,
    sample_count: int,
    rate_code: int,
    device: str,
    device_port: str | None = None,
) -> dict[str, Any]:
    """Return meta copy with format + format_check filled."""
    out = dict(meta)
    out["format"] = format_block(
        sample_count=sample_count,
        rate_code=rate_code,
        device=device,
        device_port=device_port,
    )
    out["format_check"] = format_check(payload, sample_count=sample_count)
    # Prefer explicit aperture even if older fields exist
    out.setdefault("sample_count", sample_count)
    out.setdefault("rate", rate_code)
    out.setdefault("sample_rate_hz", sample_rate_hz(rate_code))
    out.setdefault("aperture_s", aperture_s(sample_count, rate_code))
    if device_port and "device_port" not in out:
        out["device_port"] = device_port
    return out


def time_domain_metrics(payload: bytes) -> dict[str, Any]:
    """Explicit Phase-3 metrics (adc_counts²) — prefer over legacy window energy."""
    i_vals, q_vals, z = decode_cap16(payload)
    n = len(z)
    if n == 0:
        return {"E_total": 0.0, "rms": 0.0, "clip_frac": 0.0}
    e = sum(abs(c) ** 2 for c in z) / n
    clip = sum(1 for a, b in zip(i_vals, q_vals) if abs(a) >= 126 or abs(b) >= 126) / n
    return {
        "E_total": e,
        "rms": math.sqrt(e),
        "clip_frac": clip,
        "max_abs_I": max(abs(v) for v in i_vals),
        "max_abs_Q": max(abs(v) for v in q_vals),
        "units": {
            "E_total": METRIC_UNITS["E_total"],
            "rms": METRIC_UNITS["rms"],
            "clip_frac": METRIC_UNITS["clip_frac"],
        },
    }


def write_raw_pair(
    out_bin: Path,
    payload: bytes,
    meta: dict[str, Any],
    *,
    sample_count: int,
    rate_code: int,
    device: str,
    device_port: str | None = None,
) -> dict[str, Any]:
    """Write .bin + .json sidecar with format/format_check."""
    out_bin = Path(out_bin)
    out_bin.parent.mkdir(parents=True, exist_ok=True)
    out_bin.write_bytes(payload)
    sha = hashlib.sha256(payload).hexdigest()
    meta = dict(meta)
    meta["raw_sha256"] = sha
    meta["file"] = out_bin.name
    meta = attach_format_to_sidecar(
        meta,
        payload,
        sample_count=sample_count,
        rate_code=rate_code,
        device=device,
        device_port=device_port,
    )
    out_bin.with_suffix(".json").write_text(json.dumps(meta, indent=2) + "\n")
    return meta


def check_path(path: Path) -> dict[str, Any]:
    path = Path(path)
    raw = path.read_bytes()
    meta_path = path.with_suffix(".json")
    sample_count = None
    rate_code = None
    device = None
    if meta_path.is_file():
        meta = json.loads(meta_path.read_text())
        sample_count = meta.get("sample_count") or meta.get("n")
        rate_code = meta.get("rate") or meta.get("rate_code")
        device = meta.get("device")
    fc = format_check(raw, sample_count=int(sample_count) if sample_count else None)
    return {
        "path": str(path),
        "sha256": hashlib.sha256(raw).hexdigest(),
        "sidecar_sample_count": sample_count,
        "sidecar_rate": rate_code,
        "sidecar_device": device,
        "sidecar_has_format": bool(meta_path.is_file() and "format" in json.loads(meta_path.read_text())),
        "format_check": fc,
        "time_domain": time_domain_metrics(raw) if fc.get("size_ok") else None,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="CAP16 RAW format check / contract helper")
    ap.add_argument("paths", nargs="+", type=Path, help=".bin RAW paths")
    ap.add_argument("--json", action="store_true", help="emit JSON report")
    args = ap.parse_args(argv)
    rows = [check_path(p) for p in args.paths]
    if args.json:
        print(json.dumps({"schema": FORMAT_SCHEMA, "results": rows}, indent=2))
    else:
        for r in rows:
            fc = r["format_check"]
            print(
                f"{r['path']}: ok={fc['ok']} size={fc['size_ok']} rail={fc['rail']} "
                f"asym={fc['asym_ok']} trap={fc['conjugate_trap_ok']} "
                f"clip={fc.get('clip_frac')} device={r.get('sidecar_device')}"
            )
    return 0 if all(r["format_check"]["ok"] for r in rows) else 1


if __name__ == "__main__":
    sys.exit(main())
