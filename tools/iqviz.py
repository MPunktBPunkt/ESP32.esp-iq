#!/usr/bin/env python3
"""Offline IQ visualizer for IQCAP / CAP16 wire bytes.

Outputs deterministic JSON stats and simple PNG plots:
- I/Q time-domain
- complex IQ scatter
- relative dBFS spectrum
- burst waterfall from multiple IQCAP files
- synthetic tone FFT validation
"""
from __future__ import annotations

import argparse
import cmath
import hashlib
import json
import math
import statistics
import zlib
from pathlib import Path

from PIL import Image, ImageDraw

from iqcap_tool import read_iqcap, write_iqcap


def int8(b: int) -> int:
    return b if b < 128 else b - 256


def decode_cap16(payload: bytes) -> tuple[list[int], list[int], list[complex]]:
    i_vals = []
    q_vals = []
    z = []
    for i_b, q_wire_b in zip(payload[0::2], payload[1::2]):
        i_s = int8(i_b)
        q_wire = int8(q_wire_b)
        q = -q_wire
        i_vals.append(i_s)
        q_vals.append(q)
        z.append(complex(i_s, q))
    return i_vals, q_vals, z


def rms(xs: list[float]) -> float:
    return math.sqrt(sum(x * x for x in xs) / len(xs)) if xs else 0.0


def magnitude(z: complex) -> float:
    return math.sqrt(z.real * z.real + z.imag * z.imag)


def next_pow2_le(n: int) -> int:
    p = 1
    while p * 2 <= n:
        p *= 2
    return p


def hann(n: int) -> list[float]:
    if n <= 1:
        return [1.0] * n
    return [0.5 - 0.5 * math.cos(2.0 * math.pi * k / (n - 1)) for k in range(n)]


def fft_radix2(xs: list[complex]) -> list[complex]:
    n = len(xs)
    if n == 0 or (n & (n - 1)) != 0:
        raise ValueError("fft_radix2 requires power-of-two length")
    a = xs[:]
    j = 0
    for i in range(1, n):
        bit = n >> 1
        while j & bit:
            j ^= bit
            bit >>= 1
        j ^= bit
        if i < j:
            a[i], a[j] = a[j], a[i]
    size = 2
    while size <= n:
        half = size // 2
        w_step = cmath.exp(complex(0.0, -2.0 * math.pi / size))
        for start in range(0, n, size):
            w = 1.0 + 0.0j
            for k in range(start, start + half):
                u = a[k]
                t = w * a[k + half]
                a[k] = u + t
                a[k + half] = u - t
                w *= w_step
        size *= 2
    return a


def fftshift(xs: list[float]) -> list[float]:
    half = len(xs) // 2
    return xs[half:] + xs[:half]


def spectrum(samples: list[complex], sample_rate_hz: int, fft_size: int | None = None) -> dict:
    n = fft_size or next_pow2_le(len(samples))
    xs = samples[:n]
    win = hann(n)
    xw = [xs[k] * win[k] for k in range(n)]
    X = fft_radix2(xw)
    mags = [abs(x) for x in X]
    max_mag = max(mags) if mags else 1.0
    db = [20.0 * math.log10(max(m / max_mag, 1e-12)) for m in mags]
    db = fftshift(db)
    # Linear bin power, same shift as dbfs. Trace averaging uses this, not the dB values.
    power = fftshift([m * m for m in mags])
    freqs = [((k - n / 2) * sample_rate_hz / n) for k in range(n)]
    peak_idx = max(range(n), key=lambda idx: mags[idx])
    peak_freq_hz = (peak_idx if peak_idx < n / 2 else peak_idx - n) * sample_rate_hz / n
    return {
        "fft_size": n,
        "window": "hann",
        "freqs_hz": freqs,
        "dbfs": db,
        "power": power,
        "peak_bin_unshifted": peak_idx,
        "peak_freq_hz": peak_freq_hz,
        "peak_dbfs": max(db) if db else -120.0,
    }


def render_time_plot(i_vals: list[int], q_vals: list[int], out_path: Path, points: int = 512) -> None:
    width, height = 1200, 500
    img = Image.new("RGB", (width, height), "white")
    draw = ImageDraw.Draw(img)
    mid = height // 2
    scale_y = (height * 0.42) / 128.0
    n = min(points, len(i_vals))
    if n < 2:
        img.save(out_path)
        return
    draw.line((50, mid, width - 20, mid), fill=(180, 180, 180), width=1)
    prev_i = prev_q = None
    for idx in range(n):
        x = 50 + idx * (width - 70) / (n - 1)
        yi = mid - i_vals[idx] * scale_y
        yq = mid - q_vals[idx] * scale_y
        if prev_i is not None:
            draw.line((prev_i[0], prev_i[1], x, yi), fill=(0, 90, 220), width=2)
            draw.line((prev_q[0], prev_q[1], x, yq), fill=(220, 70, 70), width=2)
        prev_i = (x, yi)
        prev_q = (x, yq)
    draw.text((10, 10), f"I/Q time domain ({n} samples shown)", fill="black")
    draw.text((10, 30), "I=blue, Q=red", fill="black")
    img.save(out_path)


def render_scatter(i_vals: list[int], q_vals: list[int], out_path: Path, max_points: int = 4000) -> None:
    width = height = 700
    img = Image.new("RGB", (width, height), "white")
    draw = ImageDraw.Draw(img)
    cx, cy = width // 2, height // 2
    scale = (width * 0.42) / 128.0
    draw.line((0, cy, width, cy), fill=(180, 180, 180))
    draw.line((cx, 0, cx, height), fill=(180, 180, 180))
    step = max(1, len(i_vals) // max_points)
    for i, q in zip(i_vals[::step], q_vals[::step]):
        x = int(cx + i * scale)
        y = int(cy - q * scale)
        draw.ellipse((x - 1, y - 1, x + 1, y + 1), fill=(20, 20, 20))
    draw.text((10, 10), "Complex IQ scatter", fill="black")
    img.save(out_path)


def render_spectrum(freqs_hz: list[float], dbfs: list[float], out_path: Path) -> None:
    width, height = 1200, 500
    img = Image.new("RGB", (width, height), "white")
    draw = ImageDraw.Draw(img)
    left, top, right, bottom = 60, 20, width - 20, height - 40
    draw.rectangle((left, top, right, bottom), outline=(0, 0, 0))
    y_min, y_max = -120.0, 0.0
    for idx in range(1, len(dbfs)):
        x0 = left + (idx - 1) * (right - left) / (len(dbfs) - 1)
        x1 = left + idx * (right - left) / (len(dbfs) - 1)
        y0 = bottom - (max(y_min, min(y_max, dbfs[idx - 1])) - y_min) * (bottom - top) / (y_max - y_min)
        y1 = bottom - (max(y_min, min(y_max, dbfs[idx])) - y_min) * (bottom - top) / (y_max - y_min)
        draw.line((x0, y0, x1, y1), fill=(0, 100, 200), width=2)
    draw.text((10, 10), "Relative spectrum (dBFS, baseband)", fill="black")
    draw.text((10, height - 25), f"{freqs_hz[0]/1e6:.1f} MHz .. 0 .. {freqs_hz[-1]/1e6:.1f} MHz", fill="black")
    img.save(out_path)


def render_waterfall(rows: list[list[float]], out_path: Path) -> None:
    if not rows:
        Image.new("RGB", (32, 32), "white").save(out_path)
        return
    h = len(rows)
    w = len(rows[0])
    img = Image.new("RGB", (w, h), "black")
    flat = [v for row in rows for v in row]
    lo, hi = min(flat), max(flat)
    span = max(hi - lo, 1e-9)
    for y, row in enumerate(rows):
        for x, v in enumerate(row):
            t = (v - lo) / span
            # simple blue->cyan->yellow ramp
            r = int(255 * min(1.0, max(0.0, (t - 0.4) / 0.6)))
            g = int(255 * min(1.0, max(0.0, t)))
            b = int(255 * min(1.0, max(0.0, 1.0 - t * 0.9)))
            img.putpixel((x, y), (r, g, b))
    img = img.resize((max(600, w), max(200, h * 40)), Image.Resampling.NEAREST)
    img.save(out_path)


def analyze_iqcap(path: Path, out_dir: Path) -> dict:
    header, payload, iqcap_info = read_iqcap(path)
    i_vals, q_vals, z = decode_cap16(payload)
    mags = [magnitude(v) for v in z]
    spec = spectrum(z, int(header["sample_rate_hz"]))
    stats = {
        "sample_count": len(i_vals),
        "wire_payload_sha256": hashlib.sha256(payload).hexdigest(),
        "i": {
            "min": min(i_vals),
            "max": max(i_vals),
            "mean": statistics.fmean(i_vals),
            "rms": rms(i_vals),
        },
        "q": {
            "min": min(q_vals),
            "max": max(q_vals),
            "mean": statistics.fmean(q_vals),
            "rms": rms(q_vals),
        },
        "complex_rms": rms(mags),
        "peak_magnitude": max(mags),
        "fft_peak_bin": spec["peak_bin_unshifted"],
        "fft_peak_freq_hz": spec["peak_freq_hz"],
        "fft_size": spec["fft_size"],
        "window": spec["window"],
        "baseband_axis_hz": [spec["freqs_hz"][0], 0.0, spec["freqs_hz"][-1]],
        "header": header,
        "iqcap_info": iqcap_info,
    }
    stem = path.stem
    render_time_plot(i_vals, q_vals, out_dir / f"{stem}.time.png")
    render_scatter(i_vals, q_vals, out_dir / f"{stem}.scatter.png")
    render_spectrum(spec["freqs_hz"], spec["dbfs"], out_dir / f"{stem}.spectrum.png")
    (out_dir / f"{stem}.analysis.json").write_text(json.dumps(stats, indent=2) + "\n")
    return {
        "stats": stats,
        "spectrum_dbfs": spec["dbfs"],
        "freqs_hz": spec["freqs_hz"],
    }


def make_synthetic_tone(sample_rate_hz: int, sample_count: int, tone_hz: float, amplitude: float = 0.7) -> bytes:
    payload = bytearray()
    for n in range(sample_count):
        phase = 2.0 * math.pi * tone_hz * n / sample_rate_hz
        i = int(max(-127, min(127, round(127.0 * amplitude * math.cos(phase)))))
        q = int(max(-127, min(127, round(127.0 * amplitude * math.sin(phase)))))
        q_wire = -q
        payload.append(i & 0xFF)
        payload.append(q_wire & 0xFF)
    return bytes(payload)


def cmd_convert(args: argparse.Namespace) -> int:
    from iqcap_tool import main as _
    raise SystemExit("use iqcap_tool.py for container conversion")


def cmd_analyze(args: argparse.Namespace) -> int:
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    all_reports = []
    for p in args.inputs:
        report = analyze_iqcap(Path(p), out)
        all_reports.append({"iqcap": str(p), **report["stats"]})
    (out / "analysis_summary.json").write_text(json.dumps(all_reports, indent=2) + "\n")
    return 0


def cmd_waterfall(args: argparse.Namespace) -> int:
    rows = []
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    for p in args.inputs:
        header, payload, _ = read_iqcap(Path(p))
        _, _, z = decode_cap16(payload)
        spec = spectrum(z, int(header["sample_rate_hz"]), fft_size=args.fft_size)
        rows.append(spec["dbfs"])
    render_waterfall(rows, out)
    return 0


def cmd_synth(args: argparse.Namespace) -> int:
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    payload = make_synthetic_tone(args.sample_rate_hz, args.sample_count, args.tone_hz, args.amplitude)
    header = {
        "format": "iqcap",
        "version": 1,
        "sample_rate_hz": args.sample_rate_hz,
        "sample_count": args.sample_count,
        "capture_us": int(args.sample_count * 1_000_000 / args.sample_rate_hz),
        "wire_format": "cap16_i_negq_int8",
        "q_negated_on_wire": True,
        "payload_length": len(payload),
        "payload_crc32": f"{zlib.crc32(payload) & 0xFFFFFFFF:08x}",
        "payload_sha256": hashlib.sha256(payload).hexdigest(),
        "center_frequency_hz": "UNKNOWN",
        "source": {"project": "synthetic", "audit": "A-2026-125", "device_mac": "UNKNOWN"},
        "capture_timestamp_utc": "UNKNOWN",
        "tone_hz": args.tone_hz,
    }
    write_iqcap(out, header, payload)
    report = analyze_iqcap(out, out.parent)
    peak = report["stats"]["fft_peak_freq_hz"]
    ok = abs(abs(peak) - args.tone_hz) <= args.sample_rate_hz / report["stats"]["fft_size"]
    summary = {
        "ok": ok,
        "expected_tone_hz": args.tone_hz,
        "observed_peak_hz": peak,
        "fft_size": report["stats"]["fft_size"],
        "sample_rate_hz": args.sample_rate_hz,
    }
    (out.parent / f"{out.stem}.synthetic.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps(summary, indent=2))
    return 0 if ok else 1


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("analyze", help="analyze IQCAP files into stats + png")
    p.add_argument("--inputs", nargs="+", required=True)
    p.add_argument("--out", required=True)
    p.set_defaults(func=cmd_analyze)

    p = sub.add_parser("waterfall", help="build burst waterfall from IQCAPs")
    p.add_argument("--inputs", nargs="+", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--fft-size", type=int, default=4096)
    p.set_defaults(func=cmd_waterfall)

    p = sub.add_parser("synthetic-tone", help="create synthetic tone IQCAP and validate FFT peak")
    p.add_argument("--out", required=True)
    p.add_argument("--sample-rate-hz", type=int, default=80_000_000)
    p.add_argument("--sample-count", type=int, default=4096)
    p.add_argument("--tone-hz", type=float, default=10_000_000.0)
    p.add_argument("--amplitude", type=float, default=0.7)
    p.set_defaults(func=cmd_synth)

    args = ap.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
