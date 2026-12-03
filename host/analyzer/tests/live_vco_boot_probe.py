#!/usr/bin/env python3
"""Boot-wise PLLPROBE of the RFPLL capacitor bytes on .89 only.

One PLLPROBE per port-open. Opening the port resets the board, so each
call is the first lab command of that boot. Eight offset-2405 boots, then
one product-2412 boot.

A priori, before looking at the bytes:

- A readable offset boot has edge=1, base=1, pre_w=306666, post_w=302aaa,
  pre 0x63:0=0x17, and the SDM/CKGEN bytes are not the all-zero blank.
- PROVEN_UNCHANGED requires at least 5 such boots, every one of them with
  identical pre/post bytes at 0x62:0, :1, :2, :7, :11 and :12.
- PROVEN_CHANGED requires at least 5 readable boots and the same register
  bit changing in every one of them.
- Fewer than 5 readable boots is NOT_READABLE for the capacitor result.
  The blank itself is RFPLL_STATE_READBACK = UNKNOWN, not a failed PLL.

.88 (USB serial 54CE026242, ttyACM0) is never opened.
"""
from __future__ import annotations

import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import serial

EXPECT_SERIAL = "54CE025095"
FORBIDDEN_SERIAL = "54CE026242"
FW_NEEDLE = "ESP-Hub v0.3.5"


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def usb_serial(port: str) -> str:
    # /sys/class/tty/ttyACM1 -> device -> interface -> usb device serial
    node = Path("/sys/class/tty") / Path(port).name
    dev = node.resolve()
    cur = dev
    for _ in range(8):
        serial_path = cur / "serial"
        if serial_path.is_file():
            return serial_path.read_text().strip()
        if cur.parent == cur:
            break
        cur = cur.parent
    raise SystemExit(f"no USB serial for {port}")


def parse_line(line: str) -> dict:
    out = {"raw": line}
    for tok in line.split():
        if "=" not in tok:
            continue
        k, v = tok.split("=", 1)
        out[k] = v
    return out


def blank_sdm(fields: dict) -> bool:
    """Old blank: 0x62:7/:12, 0x63 and 0x65 are 00 while the line still arrived."""
    if fields.get("base") != "1":
        return False
    pre63 = fields.get("pre_s63", "")
    pre62 = fields.get("pre_r62", "")
    return pre63 == "00,00,00,00" and pre62 == "00,00" and fields.get("pre_ck") == "00"


def one_boot(port: str, command: str) -> dict:
    ser = serial.Serial()
    ser.port = port
    ser.baudrate = 115200
    ser.timeout = 0.2
    ser.write_timeout = 5
    ser.dsrdtr = False
    ser.rtscts = False
    ser.dtr = False
    ser.rts = False
    opened = now_iso()
    ser.open()
    try:
        ser.setDTR(False)
        ser.setRTS(False)
    except Exception:
        pass
    ser.reset_input_buffer()
    boot = []
    t0 = time.time()
    buf = b""
    saw_fw = False
    while time.time() - t0 < 12:
        chunk = ser.read(256)
        if not chunk:
            continue
        buf += chunk
        while b"\n" in buf:
            raw, buf = buf.split(b"\n", 1)
            text = raw.decode("utf-8", "replace").strip()
            if not text:
                continue
            boot.append(text)
            if FW_NEEDLE in text:
                saw_fw = True
                break
        if saw_fw:
            break
    if not saw_fw:
        ser.close()
        return {
            "opened": opened,
            "command": command,
            "error": "no boot banner",
            "boot_tail": boot[-12:],
        }
    ser.write((command + "\n").encode())
    ser.flush()
    line = ""
    t1 = time.time()
    buf = b""
    while time.time() - t1 < 25:
        chunk = ser.read(256)
        if not chunk:
            continue
        buf += chunk
        while b"\n" in buf:
            raw, buf = buf.split(b"\n", 1)
            text = raw.decode("utf-8", "replace").strip()
            if text.startswith("PLLPROBE ") or text.startswith("ERR "):
                line = text
                break
        if line:
            break
    ser.close()
    fields = parse_line(line) if line else {}
    return {
        "opened": opened,
        "command": command,
        "fw_seen": True,
        "boot_tail": [x for x in boot if "rst:" in x or FW_NEEDLE in x][-6:],
        "line": line,
        "fields": fields,
        "blank": blank_sdm(fields) if fields else None,
    }


def main() -> int:
    port = sys.argv[1] if len(sys.argv) > 1 else "/dev/ttyACM1"
    if Path(port).name == "ttyACM0":
        raise SystemExit("refusing ttyACM0")
    serial_id = usb_serial(port)
    if serial_id == FORBIDDEN_SERIAL:
        raise SystemExit(f"refusing .88 serial {serial_id} on {port}")
    if serial_id != EXPECT_SERIAL:
        raise SystemExit(f"{port} serial {serial_id} is not .89 ({EXPECT_SERIAL})")

    plan = [("offset", "PLLPROBE offset 2405")] * 8 + [("product", "PLLPROBE product 2412")]
    boots = []
    for kind, cmd in plan:
        item = one_boot(port, cmd)
        item["kind"] = kind
        boots.append(item)
        print(kind, item.get("line") or item.get("error"), flush=True)
        time.sleep(1.2)

    out = {
        "started": boots[0]["opened"] if boots else now_iso(),
        "port": port,
        "usb_serial": serial_id,
        "device": ".89",
        "firmware": "0.3.5",
        "untouched": ".88 /dev/ttyACM0 serial 54CE026242",
        "gate": {
            "readable_need": 5,
            "readable_of": 8,
            "pre_w": "306666",
            "post_w": "302aaa",
            "blank_is": "RFPLL_STATE_READBACK_UNKNOWN",
        },
        "boots": boots,
    }
    dest = Path(sys.argv[2]) if len(sys.argv) > 2 else Path(
        "docs/evidence/phase18-a134-slzb-iq/rfpll-vco-calibration/probe.json"
    )
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(out, indent=2) + "\n")
    print(f"wrote {dest}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
