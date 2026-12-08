#!/usr/bin/env python3
"""PLLSTATE on .89 after the regi2c mask-hook repair.

Opens the ACM node whose USB serial is 54CE025095. Refuses 54CE026242.
Does not open the softap dongle. The first tune is CHAN 2412. Later tunes
run only when that trace shows abi_match=1 and complete mask fields.
"""
from __future__ import annotations

import json
import sys
import time
import traceback
import zlib
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import serial

RX_SERIAL = "54CE025095"
OTHER_SERIAL = "54CE026242"
N = 16380
ROM = {
    "fn188": "400357f8",
    "fn190": "40035880",
    "fn194": "4003589c",
    "fn198": "400358d8",
}
CHANNELS = [2400, 2405, 2410, 2412, 2437, 2452, 2457, 2467, 2472]
FS_BY_RATE = {0: 80_000_000, 1: 40_000_000, 6: 16_000_000}


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def usb_serial(port: str) -> str:
    cur = (Path("/sys/class/tty") / Path(port).name).resolve()
    for _ in range(10):
        serial_path = cur / "serial"
        if serial_path.is_file():
            text = serial_path.read_text().strip()
            if text and not text.startswith("0000:"):
                return text
        if cur.parent == cur:
            break
        cur = cur.parent
    raise SystemExit(f"no USB serial for {port}")


def find_port(want: str) -> str:
    nodes = sorted(Path("/dev").glob("ttyACM*"))
    found = []
    for node in nodes:
        try:
            serial_text = usb_serial(str(node))
        except SystemExit:
            continue
        found.append((str(node), serial_text))
        if serial_text == want:
            return str(node)
    raise SystemExit(f"{want} not found in {found}")


def open_port(port: str) -> serial.Serial:
    ser = serial.Serial()
    ser.port = port
    ser.baudrate = 115200
    ser.timeout = 0.2
    ser.write_timeout = 30
    ser.dsrdtr = False
    ser.rtscts = False
    ser.dtr = False
    ser.rts = False
    ser.open()
    try:
        ser.setDTR(False)
        ser.setRTS(False)
    except Exception:
        pass
    return ser


def read_line(ser: serial.Serial, timeout: float) -> str:
    raw = b""
    t0 = time.time()
    while time.time() - t0 < timeout:
        c = ser.read(1)
        if not c:
            continue
        if c == b"\n":
            return raw.decode("utf-8", "replace").strip()
        if c != b"\r":
            raw += c
    return ""


def parse_kv(line: str) -> dict:
    out = {}
    for tok in line.split()[1:]:
        if "=" not in tok:
            continue
        k, v = tok.split("=", 1)
        out[k] = v
    return out


def read_payload(ser: serial.Serial, header: str) -> tuple[bytes, str]:
    parts = header.split()
    need = int(parts[1]) * 2
    payload = b""
    deadline = time.time() + 30
    while len(payload) < need and time.time() < deadline:
        payload += ser.read(need - len(payload))
    if len(payload) != need:
        return payload, f"short {len(payload)}/{need}"
    got = f"{zlib.crc32(payload) & 0xFFFFFFFF:08x}"
    if got != parts[2]:
        return payload, f"crc {got} != {parts[2]}"
    return payload, ""


def wait_ready(ser: serial.Serial, timeout: float = 25.0) -> list[str]:
    lines = []
    t0 = time.time()
    ready = False
    while time.time() - t0 < timeout:
        line = read_line(ser, 1.0)
        if not line:
            continue
        lines.append(line)
        if "state=ready" in line:
            ready = True
            break
    if not ready:
        raise SystemExit("no state=ready")
    return lines


def stats(payload: bytes, fs: int) -> dict:
    if len(payload) != N * 2:
        return {"payload_error": f"len {len(payload)}"}
    raw = np.frombuffer(payload, dtype=np.int8).astype(np.float64)
    i = raw[0::2]
    q = -raw[1::2]
    vi = float(np.var(i))
    vq = float(np.var(q))
    rms = float(np.sqrt(np.mean(i * i + q * q)))
    win = np.hanning(N)
    spec = np.fft.fftshift(np.fft.fft(win * (i + 1j * q)))
    mag = np.abs(spec)
    freqs = np.fft.fftshift(np.fft.fftfreq(N, d=1.0 / fs))
    # Ignore the three bins around DC when naming the strongest other line.
    dc = N // 2
    mag_off = mag.copy()
    mag_off[max(0, dc - 2) : dc + 3] = 0
    peak = int(np.argmax(mag_off))
    order = np.argsort(mag_off)[::-1][:8]
    peaks = []
    for b in order:
        if mag_off[b] <= 0:
            break
        peaks.append({"hz": round(float(freqs[b]), 3), "bin": int(b - dc), "mag": round(float(mag_off[b]), 3)})
    return {
        "rms": round(rms, 3),
        "var_i": round(vi, 3),
        "var_q": round(vq, 3),
        "var_ratio_i_over_q": None if vq == 0 else round(vi / vq, 3),
        "dc_mag": round(float(mag[dc]), 3),
        "peak_hz": round(float(freqs[peak]), 3),
        "peak_bin": int(peak - dc),
        "peak_mag": round(float(mag_off[peak]), 3),
        "peaks": peaks,
        "bin_hz": fs / N,
        "fs_hz": fs,
    }


def run_cmd(ser: serial.Serial, cmd: str, timeout: float = 180.0) -> dict:
    ser.write((cmd + "\n").encode())
    ser.flush()
    lines: list[str] = []
    i2c: list[dict] = []
    snaps: list[dict] = []
    mmio: list[dict] = []
    steps: list[dict] = []
    cap: dict = {}
    payload = b""
    payload_error = ""
    meta: dict = {}
    end = ""
    t0 = time.time()
    while time.time() - t0 < timeout:
        line = read_line(ser, 2.0)
        if not line:
            continue
        if line.startswith("DATA "):
            payload, payload_error = read_payload(ser, line)
            continue
        lines.append(line)
        if line.startswith("ERR "):
            return {"error": line, "cmd": cmd, "lines": lines}
        if line.startswith("PLLMETA "):
            meta = parse_kv(line)
        elif line.startswith("PLLSTATESNAP "):
            snaps.append(parse_kv(line))
        elif line.startswith("PLLMMIO "):
            mmio.append(parse_kv(line))
        elif line.startswith("PLLSTEP "):
            steps.append(parse_kv(line))
        elif line.startswith("PLLI2C "):
            i2c.append(parse_kv(line))
        elif line.startswith("PLLCAP "):
            cap = parse_kv(line)
        elif line.startswith("PLLGAP "):
            cap["gap"] = line
        elif line.startswith("PLLSTATEEND"):
            end = line
            break
    result = {
        "cmd": cmd,
        "meta": meta,
        "snaps": snaps,
        "mmio": mmio,
        "steps": steps,
        "i2c": i2c,
        "cap": cap,
        "end": end,
        "payload": payload,
        "payload_error": payload_error,
        "host_s": round(time.time() - t0, 3),
        "stray_n": len(lines),
    }
    if payload and payload_error == "":
        rate = int(cap.get("rate", "6"))
        result["spectrum"] = stats(payload, FS_BY_RATE.get(rate, 16_000_000))
    elif payload_error:
        result["spectrum"] = {"payload_error": payload_error}
    return result


def gate(run: dict) -> list[str]:
    """Return reasons the 2412 trace cannot be used. Empty means the instrument passed."""
    bad = []
    if run.get("error"):
        return [run["error"]]
    if run.get("end") != "PLLSTATEEND hook=1":
        bad.append(f"end={run.get('end')!r}")
    meta = run.get("meta") or {}
    if meta.get("abi") != "2":
        bad.append(f"abi={meta.get('abi')}")
    if meta.get("abi_match") != "1":
        bad.append(f"abi_match={meta.get('abi_match')}")
    if meta.get("hook") != "1":
        bad.append(f"hook={meta.get('hook')}")
    for key, addr in ROM.items():
        got = (meta.get(key) or "").lower()
        if got != addr:
            bad.append(f"{key}={got}")
    i2c = run.get("i2c") or []
    if not i2c:
        bad.append("no PLLI2C lines")
    for rec in i2c:
        op = rec.get("op")
        if op in ("READ_MASK", "WRITE_MASK"):
            if rec.get("msb") in (None, "-") or rec.get("lsb") in (None, "-"):
                bad.append(f"mask field missing {rec.get('op')} reg={rec.get('reg')}")
                break
        if op in ("WRITE", "WRITE_MASK") and rec.get("data") in (None, "-"):
            bad.append(f"write data missing reg={rec.get('reg')}")
            break
        if op in ("READ", "READ_MASK") and rec.get("value") in (None, "-"):
            bad.append(f"read value missing reg={rec.get('reg')}")
            break
    return bad


def hex_byte(text: str | None) -> int | None:
    if text in (None, "-", ""):
        return None
    try:
        return int(text, 16)
    except ValueError:
        return None


def accesses(i2c: list[dict], blk: str, reg: str) -> list[dict]:
    blk = blk.lower().replace("0x", "")
    reg = reg.lower().replace("0x", "")
    out = []
    for rec in i2c:
        if rec.get("blk", "").lower() == blk and rec.get("reg", "").lower() == reg:
            out.append(rec)
    return out


def cap_walk(i2c: list[dict]) -> dict:
    """Full-byte writes of 0x62:01 during the offset phase, plus the following 0x62:12 read."""
    writes = []
    for rec in i2c:
        if rec.get("phase") != "offset":
            continue
        if rec.get("blk", "").lower() == "62" and rec.get("reg", "").lower() in ("01", "1"):
            if rec.get("op") == "WRITE":
                writes.append({"t_us": int(rec.get("t_us", "0")), "data": rec.get("data"), "op": "WRITE"})
            elif rec.get("op") == "WRITE_MASK":
                writes.append({
                    "t_us": int(rec.get("t_us", "0")),
                    "data": rec.get("data"),
                    "msb": rec.get("msb"),
                    "lsb": rec.get("lsb"),
                    "op": "WRITE_MASK",
                })
    reads12 = []
    for rec in i2c:
        if rec.get("phase") != "offset":
            continue
        if rec.get("blk", "").lower() == "62" and rec.get("reg", "").lower() in ("0c", "12"):
            if rec.get("op") in ("READ", "READ_MASK"):
                reads12.append({"t_us": int(rec.get("t_us", "0")), "value": rec.get("value"), "op": rec.get("op"),
                                 "msb": rec.get("msb"), "lsb": rec.get("lsb")})
    return {"r62_01_writes": writes, "r62_12_reads": reads12}


def poll_07(i2c: list[dict], phase: str) -> dict:
    rows = []
    for rec in i2c:
        if rec.get("phase") != phase:
            continue
        if rec.get("blk", "").lower() != "62":
            continue
        if rec.get("reg", "").lower() not in ("07", "7"):
            continue
        rows.append({
            "t_us": int(rec.get("t_us", "0")),
            "op": rec.get("op"),
            "msb": rec.get("msb"),
            "lsb": rec.get("lsb"),
            "value": rec.get("value"),
            "data": rec.get("data"),
            "ret": rec.get("ret"),
        })
    return {"n": len(rows), "rows": rows}


def snap_by_id(run: dict, sid: str) -> dict | None:
    for sn in run.get("snaps") or []:
        if sn.get("id") == sid:
            return sn
    return None


def word(sn: dict | None) -> str | None:
    if not sn:
        return None
    return sn.get("w")


def diff_snaps(a: dict | None, b: dict | None) -> list[str]:
    if not a or not b:
        return ["missing snap"]
    keys = [k for k in a.keys() if k not in ("id", "t_us")]
    out = []
    for k in keys:
        if a.get(k) != b.get(k):
            out.append(f"{k}: {a.get(k)} -> {b.get(k)}")
    return out


def write_key(rec: dict) -> tuple:
    return (
        rec.get("phase"),
        rec.get("op"),
        rec.get("blk"),
        rec.get("reg"),
        rec.get("msb"),
        rec.get("lsb"),
        rec.get("data") if rec.get("op") in ("WRITE", "WRITE_MASK") else rec.get("value"),
    )


def delta_writes(left: list[dict], right: list[dict]) -> dict:
    ls = set(write_key(r) for r in left)
    rs = set(write_key(r) for r in right)
    only_l = sorted(repr(x) for x in ls - rs)
    only_r = sorted(repr(x) for x in rs - ls)
    return {"only_left": only_l, "only_right": only_r, "left_n": len(left), "right_n": len(right)}


def slim(run: dict) -> dict:
    payload = run.get("payload") or b""
    out = {k: v for k, v in run.items() if k != "payload"}
    out["payload_len"] = len(payload)
    return out


def main() -> int:
    dest = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("docs/evidence/pllstate-abi-2026-12")
    dest.mkdir(parents=True, exist_ok=True)
    port = find_port(RX_SERIAL)
    if usb_serial(port) != RX_SERIAL:
        raise SystemExit(f"refusing {port}")
    mapping = []
    for node in sorted(Path("/dev").glob("ttyACM*")):
        try:
            mapping.append({"port": str(node), "serial": usb_serial(str(node))})
        except SystemExit:
            mapping.append({"port": str(node), "serial": ""})
    if any(m["serial"] == OTHER_SERIAL and m["port"] == port for m in mapping):
        raise SystemExit("resolved port is .88")

    started = now_iso()
    ser = open_port(port)
    boot: list[str] = []
    runs: dict[str, dict] = {}
    error = ""
    try:
        boot = wait_ready(ser)
        ser.write(b"IQ HELP\n")
        ser.flush()
        help_lines = []
        t0 = time.time()
        while time.time() - t0 < 3:
            line = read_line(ser, 0.4)
            if not line:
                if help_lines:
                    break
                continue
            help_lines.append(line)
        help_text = "\n".join(help_lines)
        if "PLLSTATE" not in help_text:
            raise SystemExit(f"HELP has no PLLSTATE: {help_text!r}")
        gate_run = run_cmd(ser, "PLLSTATE CHAN 2412 6")
        runs["chan-2412-r6"] = gate_run
        reasons = gate(gate_run)
        (dest / "gate-2412.json").write_text(json.dumps(slim(gate_run), indent=2) + "\n")
        if gate_run.get("payload"):
            (dest / "chan-2412-r6.bin").write_bytes(gate_run["payload"])
        if reasons:
            error = "gate failed: " + "; ".join(reasons)
            print(error, flush=True)
        else:
            print("gate pass", gate_run["meta"].get("writes"), "i2c", len(gate_run["i2c"]), flush=True)
            plan = [("off-2405-r6", "PLLSTATE OFF 2405 6")]
            for mhz in CHANNELS:
                if mhz == 2412:
                    continue
                plan.append((f"chan-{mhz}-r6", f"PLLSTATE CHAN {mhz} 6"))
            plan.append(("chan-2405-r1", "PLLSTATE CHAN 2405 1"))
            plan.append(("chan-2405-r0", "PLLSTATE CHAN 2405 0"))
            plan.append(("chan-2412-r1", "PLLSTATE CHAN 2412 1"))
            plan.append(("chan-2412-r0", "PLLSTATE CHAN 2412 0"))
            for name, cmd in plan:
                print("run", cmd, flush=True)
                run = run_cmd(ser, cmd)
                runs[name] = run
                if run.get("payload"):
                    (dest / f"{name}.bin").write_bytes(run["payload"])
                if run.get("error") or not str(run.get("end", "")).startswith("PLLSTATEEND"):
                    error = f"{name} failed: {run.get('error') or run.get('end')}"
                    print(error, flush=True)
                    break
                print("  i2c", len(run.get("i2c") or []), "w", (snap_by_id(run, "TUNE") or snap_by_id(run, "OFF") or {}).get("w"),
                      "rms", (run.get("spectrum") or {}).get("rms"), flush=True)
    except Exception:
        error = traceback.format_exc()
        print(error, flush=True)
    finally:
        ser.close()

    def grab(name: str) -> dict:
        return runs.get(name) or {}

    g = grab("chan-2412-r6")
    off = grab("off-2405-r6")
    report = {
        "started": started,
        "when": now_iso(),
        "port": port,
        "serial": RX_SERIAL,
        "mapping": mapping,
        "boot": boot[-30:],
        "error": error,
        "gate_reasons": gate(g) if g else ["no gate run"],
        "chan_2412_poll07_tune": poll_07(g.get("i2c") or [], "tune"),
        "chan_2412_poll07_tail": poll_07(g.get("i2c") or [], "tail"),
        "off_2405_cap_walk": cap_walk(off.get("i2c") or []),
        "off_2405_poll07": poll_07(off.get("i2c") or [], "offset"),
        "blocks_2412": sorted({(r.get("blk"), r.get("op")) for r in (g.get("i2c") or [])}),
    }
    # Drop the long poll rows from the compact report; keep them in the run json.
    report["chan_2412_poll07_tune"] = {
        "n": report["chan_2412_poll07_tune"]["n"],
        "first": (report["chan_2412_poll07_tune"]["rows"][:8]),
        "last": (report["chan_2412_poll07_tune"]["rows"][-4:]),
    }
    report["chan_2412_poll07_tail"] = {"n": report["chan_2412_poll07_tail"]["n"]}
    report["off_2405_poll07"] = {
        "n": report["off_2405_poll07"]["n"],
        "first": report["off_2405_poll07"]["rows"][:8],
        "last": report["off_2405_poll07"]["rows"][-4:],
    }

    compare = {}
    base = grab("chan-2412-r6")
    for mhz in (2405, 2410, 2400, 2437, 2452, 2457, 2467, 2472):
        run = grab(f"chan-{mhz}-r6")
        if not run:
            continue
        compare[str(mhz)] = {
            "w_before": word(snap_by_id(run, "BEFORE")),
            "w_tune": word(snap_by_id(run, "TUNE")),
            "w_tail": word(snap_by_id(run, "TAIL")),
            "w_2412_tune": word(snap_by_id(base, "TUNE")),
            "snap_tune_vs_2412": diff_snaps(snap_by_id(run, "TUNE"), snap_by_id(base, "TUNE")),
            "snap_tail_vs_2412": diff_snaps(snap_by_id(run, "TAIL"), snap_by_id(base, "TAIL")),
            "writes_vs_2412": delta_writes(run.get("i2c") or [], base.get("i2c") or []),
            "spectrum": run.get("spectrum"),
            "r65": (snap_by_id(run, "TUNE") or {}).get("r65"),
            "r66": (snap_by_id(run, "TUNE") or {}).get("r66"),
            "r62_05": (snap_by_id(run, "TUNE") or {}).get("r62_05"),
            "r62_07": (snap_by_id(run, "TUNE") or {}).get("r62_07"),
            "r62_12": (snap_by_id(run, "TUNE") or {}).get("r62_12"),
        }
    report["compare_to_2412"] = compare
    report["spectra"] = {
        name: (run.get("spectrum") or {})
        for name, run in runs.items()
    }
    report["snaps"] = {
        name: run.get("snaps")
        for name, run in runs.items()
    }
    report["mmio"] = {name: run.get("mmio") for name, run in runs.items()}
    report["meta"] = {name: run.get("meta") for name, run in runs.items()}

    # Full i2c is large. Store one file per run.
    for name, run in runs.items():
        (dest / f"{name}.json").write_text(json.dumps(slim(run), indent=2) + "\n")
    (dest / "summary.json").write_text(json.dumps(report, indent=2) + "\n")
    print("wrote", dest / "summary.json", "error", error or "none", flush=True)
    return 1 if error else 0


if __name__ == "__main__":
    sys.exit(main())
