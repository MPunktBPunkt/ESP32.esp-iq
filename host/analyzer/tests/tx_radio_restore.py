#!/usr/bin/env python3
"""Serial contract for TX RADIO restore. One open session. No USB close until the end.

The port argument is a tty node. The report records the USB serial from sysfs.
Closing the port at the end resets the board; HTTP is checked before that close.
"""
from __future__ import annotations

import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "host" / "analyzer-web"))
from product_serial import ProductSerial, parse_kv, tone_iq10  # noqa: E402


def usb_serial(port: str) -> str:
    base = os.path.realpath(f"/sys/class/tty/{os.path.basename(port)}/device")
    for _ in range(6):
        candidate = os.path.join(base, "serial")
        if os.path.isfile(candidate):
            return Path(candidate).read_text().strip()
        parent = os.path.dirname(base)
        if parent == base:
            break
        base = parent
    return ""


def http_status(ip: str, path: str = "/", wait_s: float = 18.0) -> int:
    """200 only when the response body actually arrived.

    The page is a 4776-byte gzip payload. Reading a few dozen bytes and
    closing makes urllib report 200 from the headers while the device is
    still sending, which is not a reachable WebUI.
    """
    if not ip or ip in ("not reported", "0.0.0.0"):
        return 0
    deadline = time.time() + wait_s
    while True:
        try:
            with urllib.request.urlopen(f"http://{ip}{path}", timeout=8) as resp:
                body = resp.read()
                status = int(resp.status)
            if status == 200 and body and (path != "/" or len(body) >= 4000):
                return 200
        except urllib.error.HTTPError as exc:
            return int(exc.code)
        except Exception:
            if time.time() >= deadline:
                return 0
            time.sleep(0.5)


def main() -> int:
    if len(sys.argv) != 3:
        print("usage: tx_radio_restore.py PORT OUT.json", file=sys.stderr)
        return 2
    port, out = sys.argv[1], Path(sys.argv[2])
    failures: list[str] = []
    record: dict = {
        "when": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "port": port,
        "usb_serial": usb_serial(port),
        "failures": failures,
    }

    def need(name: str, ok: bool, detail: str) -> None:
        record[name] = detail
        if not ok:
            failures.append(f"{name}: {detail}")

    dev = ProductSerial(port)
    try:
        record["boot"] = dev.identity
        ip = str(dev.identity.get("ip") or "")
        page = http_status(ip, "/")
        api = http_status(ip, "/api/status")
        need("http_before", page == 200 and api == 200, f"{ip} page={page} api={api}")
        stops = [dev.command("TX STOP") for _ in range(3)]
        record["stop_x3"] = stops
        need(
            "stop_x3",
            all(line.startswith("STOPPED ") and "running=0" in line and "radio_owner=hub" in line for line in stops),
            str(stops),
        )
        page = http_status(ip, "/")
        need("http_after_stop", page == 200, f"{ip} {page}")
        wifich = dev.command("WIFICH")
        need("wifich_before", wifich.startswith("WIFICH ") and parse_kv(wifich).get("ok") == "1", wifich)

        cfg_keep = dev.command("TX CONFIG 1 40")
        raw, _crc = tone_iq10()
        loaded_keep = dev.load_iq10(raw)
        kept = dev.command("TX RADIO release keep")
        page = http_status(ip, "/")
        api = http_status(ip, "/api/status")
        started = dev.command("TX START", 20.0)
        stopped = dev.command("TX STOP")
        need(
            "policy_keep",
            cfg_keep.startswith("OK ")
            and any(line.startswith("LOADED ") for line in loaded_keep)
            and kept.startswith("OK ")
            and "policy=keep" in kept
            and "wifi=up" in kept
            and page == 200
            and api == 200
            and started.startswith("ERR wifi_shared")
            and stopped.startswith("STOPPED ")
            and "radio_owner=hub" in stopped,
            f"{cfg_keep} | {loaded_keep} | {kept} | http={page}/{api} | {started} | {stopped}",
        )

        released = dev.command("TX RADIO release")
        stopped = dev.command("TX STOP", 25.0)
        skv = parse_kv(stopped)
        page = http_status(ip, "/")
        api = http_status(ip, "/api/status")
        need(
            "release_then_stop",
            released.startswith("OK ")
            and "radio_owner=released" in released
            and "policy=free" in released
            and stopped.startswith("STOPPED ")
            and skv.get("running") == "0"
            and skv.get("radio_owner") == "hub"
            and page == 200
            and api == 200,
            f"{released} | {stopped} | http={page}/{api}",
        )
        ip = str(dev.identity.get("ip") or ip)

        stopped_again = dev.command("TX STOP")
        need(
            "stop_again",
            stopped_again.startswith("STOPPED ") and "running=0" in stopped_again and "radio_owner=hub" in stopped_again,
            stopped_again,
        )

        pair = []
        for _ in (1, 2):
            rel = dev.command("TX RADIO release free")
            back = dev.command("TX STOP", 25.0)
            pair.append({"release": rel, "stop": back, "http": http_status(ip, "/api/status")})
        need(
            "release_stop_twice",
            all(
                row["release"].startswith("OK ")
                and "policy=free" in row["release"]
                and row["stop"].startswith("STOPPED ")
                and "radio_owner=hub" in row["stop"]
                and row["http"] == 200
                for row in pair
            ),
            json.dumps(pair),
        )

        cycles = []
        for n in (1, 2):
            cfg = dev.command("TX CONFIG 1 40")
            loaded = dev.load_iq10(raw)
            rel = dev.command("TX RADIO release free")
            started = dev.command("TX START", 45.0)
            stopped = dev.command("TX STOP", 25.0)
            stopped2 = dev.command("TX STOP", 25.0)
            status = dev.command("TX STATUS")
            back = dev.command("TX RADIO restore", 25.0)
            bkv = parse_kv(back)
            wifi = dev.command("WIFICH")
            ip = bkv.get("ip") or ip
            page = http_status(ip, "/")
            api = http_status(ip, "/api/status")
            row = {
                "config": cfg,
                "load": loaded,
                "release": rel,
                "start": started,
                "stop": stopped,
                "stop2": stopped2,
                "status": status,
                "restore": back,
                "wifich": wifi,
                "http": page,
                "api": api,
            }
            cycles.append(row)
            ok = (
                cfg.startswith("OK ")
                and any(line.startswith("LOADED ") for line in loaded)
                and rel.startswith("OK ")
                and "policy=free" in rel
                and started.startswith("STARTED ")
                and stopped.startswith("STOPPED ")
                and "running=0" in stopped
                and "radio_owner=hub" in stopped
                and stopped2.startswith("STOPPED ")
                and "running=0" in stopped2
                and "running=0" in status
                and "radio_owner=hub" in status
                and back.startswith("OK ")
                and bkv.get("radio_owner") == "hub"
                and bkv.get("wifi") == "up"
                and parse_kv(wifi).get("ok") == "1"
                and page == 200
                and api == 200
            )
            need(f"cycle_{n}", ok, json.dumps(row))
        record["cycles"] = cycles

        again = dev.command("TX RADIO restore", 25.0)
        akv = parse_kv(again)
        need(
            "restore_when_up",
            again.startswith("OK ") and akv.get("radio_owner") == "hub" and akv.get("wifi") == "up",
            again,
        )
        ip = akv.get("ip") or ip

        try:
            header, payload = dev.cap16(16380, 6)
            cap_ok = header.startswith("DATA ") and len(payload) == 16380 * 2
            record["cap16"] = {"header": header, "nbytes": len(payload)}
        except Exception as exc:  # noqa: BLE001
            cap_ok = False
            record["cap16"] = {"error": str(exc)}
        need("cap16_after_restore", cap_ok, json.dumps(record["cap16"]))
        time.sleep(2.0)
        wifich = dev.command("WIFICH")
        http = http_status(ip)
        need(
            "http_after_cap16",
            wifich.startswith("WIFICH ") and parse_kv(wifich).get("ok") == "1" and http == 200,
            f"{wifich} http={http}",
        )
        record["http_before_close"] = http
    except Exception as exc:
        failures.append(f"exception: {exc}")
    finally:
        record["pass"] = not failures
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(record, indent=2) + "\n")
        dev.close()
    print("PASS" if record["pass"] else "FAIL")
    for item in failures:
        print(item)
    return 0 if record["pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
