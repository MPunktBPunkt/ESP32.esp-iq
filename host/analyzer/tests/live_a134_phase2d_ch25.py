#!/usr/bin/env python3
"""A-2026-134 Phase 2d — CH11 vs CH25 RF baseline + armed WXKG single-press.

Reuses Phase 2c CAP16 / ioBroker / analysis helpers. Does NOT open SLZB :6638
for RF TX (no AF.DataRequest). Channel change uses ioBroker admin socket only.

Modes:
  ch11-baseline       idle CAP16 @ LO label 2405 (Zigbee CH11 center nominal)
  ch25-baseline       idle CAP16 @ LO label 2475 (Zigbee CH25 center nominal)
  verify-channel      read zigbee.0 native.channel via admin :8082
  set-channel-25      set native.channel=25 + bounce zigbee.0
  permit-join         open network briefly via pairingMode if available / note
  single-armed        continuous CAP16 during ARM+PRESS (capture before press)
  single-series       N armed singles (only after single-armed looks usable)
"""
from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "host/analyzer"), str(ROOT / "host/analyzer/sources")]

import importlib.util

import numpy as np

_spec = importlib.util.spec_from_file_location(
    "a134_phase2c", ROOT / "host/analyzer/tests/live_a134_phase2c_aqara.py"
)
p2c = importlib.util.module_from_spec(_spec)
assert _spec.loader is not None
_spec.loader.exec_module(p2c)

OUT = ROOT / "docs/evidence/phase18-a134-slzb-iq/phase2d"
IOB = p2c.IOB
ADMIN = "http://192.168.178.113:8082"
SW_IEEE = p2c.SW_IEEE
SW_PREFIX = p2c.SW_PREFIX
RX_PORT = p2c.RX_PORT
SAT_RMS = p2c.SAT_RMS
DEFAULT_N = 2048
DEFAULT_RATE = 6


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S.%fZ")


def ensure_dirs() -> None:
    for sub in (
        "ch11-baseline",
        "ch25-baseline",
        "ch25-single-press",
        "captures",
        "spectra",
        "waterfalls",
        "timing",
        "summaries",
    ):
        (OUT / sub).mkdir(parents=True, exist_ok=True)


def iob_get(path: str) -> dict:
    return p2c.iob_get(path)


def robust_stats(vals: list[float]) -> dict:
    if not vals:
        return {"n": 0}
    a = np.asarray(vals, dtype=float)
    med = float(np.median(a))
    mad = float(np.median(np.abs(a - med)))
    return {
        "n": int(len(a)),
        "median": med,
        "mad": mad,
        "p05": float(np.percentile(a, 5)),
        "p95": float(np.percentile(a, 95)),
        "mean": float(np.mean(a)),
    }


def admin_get_zigbee_native() -> dict:
    import socketio

    sio = socketio.Client(logger=False, engineio_logger=False)
    box: dict = {"v": None}

    @sio.event
    def connect():
        pass

    sio.connect(ADMIN, transports=["websocket", "polling"], wait_timeout=10)

    def cb(err, obj=None):
        box["v"] = (err, obj)

    sio.emit("getObject", "system.adapter.zigbee.0", callback=cb)
    t0 = time.time()
    while box["v"] is None and time.time() - t0 < 8:
        time.sleep(0.05)
    sio.disconnect()
    err, obj = box["v"] if box["v"] else (RuntimeError("timeout"), None)
    if err:
        raise RuntimeError(f"getObject failed: {err}")
    native = obj.get("native") or {}
    return {
        "channel": native.get("channel"),
        "panID": native.get("panID"),
        "extPanID": native.get("extPanID"),
        "port": native.get("port"),
        "wall_host_s": time.time(),
        "raw_native_subset": {
            k: native.get(k)
            for k in (
                "channel",
                "panID",
                "extPanID",
                "port",
                "adapterType",
                "transmitPower",
                "disableLed",
            )
            if k in native
        },
    }


def admin_set_channel(channel: int) -> dict:
    """Set zigbee.0 native.channel and bounce the instance (enable false→true)."""
    import socketio

    sio = socketio.Client(logger=False, engineio_logger=False)
    box: dict = {}

    def wait_cb(key: str, timeout: float = 10.0):
        t0 = time.time()
        while key not in box and time.time() - t0 < timeout:
            time.sleep(0.05)
        if key not in box:
            raise RuntimeError(f"callback timeout {key}")
        return box[key]

    sio.connect(ADMIN, transports=["websocket", "polling"], wait_timeout=10)

    def get_cb(err, obj=None):
        box["get"] = (err, obj)

    sio.emit("getObject", "system.adapter.zigbee.0", callback=get_cb)
    err, obj = wait_cb("get")
    if err:
        sio.disconnect()
        raise RuntimeError(err)
    before = {
        "channel": obj["native"].get("channel"),
        "panID": obj["native"].get("panID"),
        "extPanID": obj["native"].get("extPanID"),
        "enabled": obj["common"].get("enabled"),
    }
    obj = json.loads(json.dumps(obj))  # deep copy via json
    obj["native"]["channel"] = str(int(channel))
    # keep pan / extPan

    def set_cb(err=None, *a):
        box["set"] = err

    # python-socketio: multiple payload args must be a tuple (else 3rd arg = namespace)
    sio.emit("setObject", ("system.adapter.zigbee.0", obj), callback=set_cb)
    set_err = wait_cb("set")
    if set_err:
        sio.disconnect()
        raise RuntimeError(f"setObject failed: {set_err}")

    # bounce instance
    def bounce(enabled: bool, tag: str):
        def gcb(err, o=None):
            box[tag + "_g"] = (err, o)

        sio.emit("getObject", "system.adapter.zigbee.0", callback=gcb)
        e, o = wait_cb(tag + "_g")
        if e:
            raise RuntimeError(e)
        o = json.loads(json.dumps(o))
        o["common"]["enabled"] = enabled

        def scb(err=None, *a):
            box[tag + "_s"] = err

        sio.emit("setObject", ("system.adapter.zigbee.0", o), callback=scb)
        se = wait_cb(tag + "_s")
        if se:
            raise RuntimeError(se)

    bounce(False, "off")
    time.sleep(3.0)
    bounce(True, "on")
    sio.disconnect()

    # wait connection
    t0 = time.time()
    conn = None
    while time.time() - t0 < 90:
        try:
            conn = iob_get("zigbee.0.info.connection").get("val")
        except Exception:
            conn = None
        if conn is True:
            break
        time.sleep(1.0)
    after = admin_get_zigbee_native()
    return {
        "before": before,
        "after": after,
        "connection_after": conn,
        "elapsed_s": time.time() - t0,
    }


def permit_join(seconds: int = 120) -> dict:
    """Best-effort: many zigbee.0 builds expose pairing via setState pairingMode.

    If write fails, returns instruction for manual Admin permit-join.
    """
    out = {"requested_s": seconds, "method": None, "ok": False}
    # try common states
    for path, val in (
        ("zigbee.0.info.pairingMode", True),
        ("zigbee.0.pairing", seconds),
        ("zigbee.0.permit_join", True),
    ):
        try:
            url = f"{IOB}/set/{path}?value={urllib.request.quote(str(val))}"
            with urllib.request.urlopen(url, timeout=5) as r:
                body = r.read().decode()
            out["method"] = path
            out["response"] = body[:300]
            out["ok"] = True
            break
        except Exception as e:
            out.setdefault("errors", []).append({path: str(e)})
    # admin extendObject join time if present
    if not out["ok"]:
        try:
            import socketio

            sio = socketio.Client(logger=False, engineio_logger=False)
            box: dict = {}
            sio.connect(ADMIN, transports=["websocket", "polling"], wait_timeout=10)

            def gcb(err, obj=None):
                box["g"] = (err, obj)

            sio.emit("getObject", "system.adapter.zigbee.0", callback=gcb)
            t0 = time.time()
            while "g" not in box and time.time() - t0 < 8:
                time.sleep(0.05)
            err, obj = box["g"]
            if not err and obj:
                o = json.loads(json.dumps(obj))
                # herdsman-style: countDown / disableJoinTimeout variants vary
                for k in ("countDown", "countdown", "joinTimeout"):
                    if k in o.get("native", {}):
                        o["native"][k] = int(seconds)
                # sendTo instance
                def scb(*a):
                    box["s"] = a

                sio.emit(
                    "sendTo",
                    "zigbee.0",
                    "permitJoin",
                    seconds,
                    callback=scb,
                )
                time.sleep(1.0)
                out["method"] = "sendTo zigbee.0 permitJoin"
                out["sendTo_cb"] = str(box.get("s"))[:300]
                out["ok"] = True
            sio.disconnect()
        except Exception as e:
            out.setdefault("errors", []).append({"sendTo": str(e)})
    return out


def run_baseline(tag: str, lo_mhz: int, reps: int, n: int, rate: int) -> dict:
    ensure_dirs()
    dest = OUT / ("ch11-baseline" if "ch11" in tag else "ch25-baseline")
    dest.mkdir(parents=True, exist_ok=True)
    rx = p2c.Cap16Rx(RX_PORT)
    rows = []
    try:
        for i in range(reps):
            cap = p2c.cap16_stamped(rx, n, rate, lo_mhz)
            z = cap.pop("z")
            m = cap["metrics"]
            cap_id = f"{tag}_{i:02d}_lo{lo_mhz}_{utc_now()}"
            cap["cap_id"] = cap_id
            cap["phase"] = "2d-" + tag
            # save iq + plots for unsaturated or first few
            iq_path = dest / f"{cap_id}.f32iq"
            p2c.save_iq(iq_path, z, {k: v for k, v in cap.items() if k != "z"})
            plots = {}
            if m["spectrum_trust"] or i < 2:
                try:
                    plots = p2c.plot_bundle(dest / cap_id, z, cap["sample_rate_hz"], cap_id, m)
                    # also copy-ish refs under spectra/waterfalls indexes via paths
                except Exception as e:
                    plots = {"plot_error": str(e)}
            cap["plots"] = plots
            rows.append(cap)
            print(
                f"  [{tag} {i}] LO={lo_mhz} rms={m['rms']:.1f} sat={m['saturated']} "
                f"trust={m['spectrum_trust']} bandP={m['band_power_pm2mhz']:.3e} "
                f"clip={m['clip_frac_mag_ge_120']:.3f} dc={m['dc_abs']:.1f}"
            )
    finally:
        rx.close()

    trust = [r for r in rows if r["metrics"]["spectrum_trust"]]
    sat_n = sum(1 for r in rows if r["metrics"]["saturated"])
    summary = {
        "phase": "2d-" + tag,
        "lo_mhz_configured": lo_mhz,
        "n": n,
        "rate": rate,
        "reps": reps,
        "n_sat": sat_n,
        "n_trust": len(trust),
        "sat_frac": sat_n / max(len(rows), 1),
        "rms": robust_stats([r["metrics"]["rms"] for r in rows]),
        "rms_trust": robust_stats([r["metrics"]["rms"] for r in trust]),
        "peak_env": robust_stats([r["metrics"]["peak_env"] for r in rows]),
        "noise_floor_proxy_median_mag": robust_stats(
            [r["metrics"]["noise_floor_proxy_median_mag"] for r in rows]
        ),
        "band_power_pm2mhz": robust_stats([r["metrics"]["band_power_pm2mhz"] for r in rows]),
        "band_power_pm2mhz_trust": robust_stats(
            [r["metrics"]["band_power_pm2mhz"] for r in trust]
        ),
        "dc_abs": robust_stats([r["metrics"]["dc_abs"] for r in rows]),
        "clip_frac_mag_ge_120": robust_stats(
            [r["metrics"]["clip_frac_mag_ge_120"] for r in rows]
        ),
        "rows": [{k: v for k, v in r.items() if k != "z"} for r in rows],
        "NOTE": [
            "lo_mhz_configured is SerialLab IQ CFG label — NOT absolute RF proof",
            "Compare CH11 vs CH25 baselines via sat_frac / trust / band energy",
        ],
    }
    path = OUT / "summaries" / f"{tag}_summary.json"
    path.write_text(json.dumps(summary, indent=2) + "\n")
    print(f"Wrote {path}")
    return summary


def band_energy_contrast(caps: list[dict]) -> dict:
    def vals(tag: str):
        return [
            c["metrics"]["band_power_pm2mhz"]
            for c in caps
            if c.get("tag") == tag and c["metrics"]["spectrum_trust"]
        ]

    idle = vals("arm") + vals("pre") + vals("post")
    # prefer arm+post as idle-like; press separate
    press = vals("press")
    arm = vals("arm")
    post = vals("post")
    out = {
        "arm_trust": robust_stats(arm),
        "press_trust": robust_stats(press),
        "post_trust": robust_stats(post),
        "idleish_trust": robust_stats(arm + post),
    }
    if out["press_trust"].get("n") and out["idleish_trust"].get("n"):
        out["press_over_idle_median"] = out["press_trust"]["median"] / max(
            out["idleish_trust"]["median"], 1e-30
        )
    return out


def run_single_armed(
    *,
    lo_mhz: int,
    n: int,
    rate: int,
    arm_s: float,
    post_caps: int,
    countdown_s: float,
    series_idx: int | None = None,
) -> dict:
    """CAPTURE ARM (continuous CAP16) → PRESS NOW → keep capturing → post."""
    ensure_dirs()
    dest = OUT / "ch25-single-press"
    dest.mkdir(parents=True, exist_ok=True)
    test_id = f"P2D_{utc_now()}" if series_idx is None else f"P2D_S{series_idx:02d}_{utc_now()}"

    # wxkg state snapshot
    wxkg = {
        "available": iob_get(f"{SW_PREFIX}.available").get("val"),
        "link_quality": iob_get(f"{SW_PREFIX}.link_quality").get("val"),
        "action": iob_get(f"{SW_PREFIX}.action").get("val"),
    }
    ch = admin_get_zigbee_native()

    poller = p2c.EventPoller(p2c.sw_event_ids(), period_s=0.05)
    poller.start()
    rx = p2c.Cap16Rx(RX_PORT)
    caps_meta: list[dict] = []
    t_press_manual = None

    def one(tag: str, idx: int) -> dict:
        cap = p2c.cap16_stamped(rx, n, rate, lo_mhz)
        z = cap.pop("z")
        cap_id = f"{test_id}_{tag}_{idx:03d}_lo{lo_mhz}_{utc_now()}"
        cap.update(
            {
                "cap_id": cap_id,
                "tag": tag,
                "test_id": test_id,
                "device_ieee": f"0x{SW_IEEE}",
                "phase": "2d-single-armed",
            }
        )
        p2c.save_iq(dest / f"{cap_id}.f32iq", z, {k: v for k, v in cap.items() if k != "z"})
        if cap["metrics"]["spectrum_trust"] or tag == "press":
            try:
                cap["plots"] = p2c.plot_bundle(
                    dest / cap_id, z, cap["sample_rate_hz"], f"{test_id} {tag}{idx}", cap["metrics"]
                )
            except Exception as e:
                cap["plots"] = {"plot_error": str(e)}
        caps_meta.append(cap)
        m = cap["metrics"]
        print(
            f"  [{tag} {idx}] rms={m['rms']:.1f} sat={m['saturated']} trust={m['spectrum_trust']} "
            f"bandP={m['band_power_pm2mhz']:.3e}"
        )
        return cap

    try:
        print(f"\n=== {test_id} ARM ({arm_s:.1f}s continuous CAP16 @ LO {lo_mhz}) ===")
        t_arm0 = time.time()
        i = 0
        while time.time() - t_arm0 < arm_s:
            one("arm", i)
            i += 1

        print("\n" + "!" * 60)
        print("PRESS NOW — einmal kurz drücken (single)")
        print("!" * 60 + "\n")
        sys.stdout.flush()
        t_announce = time.time()
        # keep capturing during countdown (armed through press)
        t_cd0 = time.time()
        j = 0
        while time.time() - t_cd0 < countdown_s:
            one("press", j)
            j += 1
        t_press_manual = time.time()  # end of countdown cue window (operator should have pressed)

        # continue denser press window until event seen or min caps
        min_after = 4
        k0 = j
        while True:
            one("press", j)
            j += 1
            wanted = [
                e
                for e in poller.events
                if e["id"].endswith(".action") and e.get("val") == "single"
            ]
            if wanted and (j - k0) >= min_after:
                break
            if j - k0 >= 12:
                break

        print(f"=== {test_id} post ({post_caps} caps) ===")
        for i in range(post_caps):
            one("post", i)
    finally:
        time.sleep(0.2)
        poller.stop()
        rx.close()

    ev = p2c.classify_press_events(poller.events)
    corr = p2c.correlate_caps(caps_meta, ev["event_timestamp_iob_s"])
    contrast = {
        "arm": _tag_stats(caps_meta, "arm"),
        "press": _tag_stats(caps_meta, "press"),
        "post": _tag_stats(caps_meta, "post"),
    }
    band = band_energy_contrast(caps_meta)

    # timing analysis
    t_coord = ev["event_timestamp_iob_s"]
    nearest = None
    if t_coord is not None and caps_meta:
        ncap = min(caps_meta, key=lambda c: abs(c["t_cmd"] - t_coord))
        nearest = {
            "cap_id": ncap["cap_id"],
            "tag": ncap["tag"],
            "dt_cmd_minus_event_s": ncap["t_cmd"] - t_coord,
            "dt_event_minus_t_cmd_s": t_coord - ncap["t_cmd"],
            "trust": ncap["metrics"]["spectrum_trust"],
            "sat": ncap["metrics"]["saturated"],
            "rms": ncap["metrics"]["rms"],
            "band_power_pm2mhz": ncap["metrics"]["band_power_pm2mhz"],
        }

    timing = {
        "t_arm_start_host_s": t_arm0,
        "t_announce_host_s": t_announce,
        "t_countdown_end_host_s": t_press_manual,
        "t_coordinator_event_iob_s": t_coord,
        "event_timestamp_source": ev["event_timestamp_source"],
        "dt_announce_to_coord_s": (None if t_coord is None else t_coord - t_announce),
        "dt_countdown_end_to_coord_s": (
            None if t_coord is None else t_coord - t_press_manual
        ),
        "nearest_cap": nearest,
        "NOTE": [
            "t_press absolute unknown; countdown end is cue proxy only",
            "dt_event_minus_t_cmd mirrors Phase2c ~0.93s class measurement when positive",
            "Do NOT interpret host/iob deltas as RF air latency",
        ],
    }

    trial = {
        "phase": "2d-single-armed",
        "test_id": test_id,
        "coordinator": ch,
        "wxkg": wxkg,
        "rx": {"n": n, "rate": rate, "lo_mhz_configured": lo_mhz, "port": RX_PORT},
        "coordinator_event": bool(ev["event_type"]),
        "event_type_observed": ev["event_type"],
        "events": ev,
        "iq_capture_count": len(caps_meta),
        "contrast": contrast,
        "band_energy": band,
        "timing": timing,
        "correlation": corr,
        "captures": [{k: v for k, v in c.items() if k != "z"} for c in caps_meta],
    }
    tpath = dest / f"{test_id}_trial.json"
    tpath.write_text(json.dumps(trial, indent=2) + "\n")
    (OUT / "timing" / f"{test_id}_timing.json").write_text(json.dumps(timing, indent=2) + "\n")
    print(
        f"TRIAL {test_id}: coord_event={trial['coordinator_event']} observed={ev['event_type']} "
        f"n_caps={len(caps_meta)} nearest_dt="
        f"{None if not nearest else round(nearest['dt_event_minus_t_cmd_s'], 3)} "
        f"band_ratio={band.get('press_over_idle_median')}"
    )
    print(f"Wrote {tpath}")
    return trial


def _tag_stats(caps: list[dict], tag: str) -> dict:
    rows = [c for c in caps if c.get("tag") == tag and c["metrics"]["spectrum_trust"]]
    if not rows:
        return {"n_trust": 0}
    return {
        "n_trust": len(rows),
        "rms_med": float(np.median([c["metrics"]["rms"] for c in rows])),
        "rms_p95": float(np.percentile([c["metrics"]["rms"] for c in rows], 95)),
        "band_med": float(np.median([c["metrics"]["band_power_pm2mhz"] for c in rows])),
        "band_p95": float(np.percentile([c["metrics"]["band_power_pm2mhz"] for c in rows], 95)),
        "peak_p95": float(np.percentile([c["metrics"]["peak_env"] for c in rows], 95)),
    }


def compare_baselines() -> dict:
    p11 = OUT / "summaries" / "ch11-baseline_summary.json"
    p25 = OUT / "summaries" / "ch25-baseline_summary.json"
    if not p11.exists() or not p25.exists():
        return {"ok": False, "reason": "missing baseline summaries"}
    a = json.loads(p11.read_text())
    b = json.loads(p25.read_text())
    cmp = {
        "ch11_sat_frac": a["sat_frac"],
        "ch25_sat_frac": b["sat_frac"],
        "ch11_n_trust": a["n_trust"],
        "ch25_n_trust": b["n_trust"],
        "ch11_rms_med_all": a["rms"]["median"] if a["rms"].get("n") else None,
        "ch25_rms_med_all": b["rms"]["median"] if b["rms"].get("n") else None,
        "ch11_band_med_trust": (a["band_power_pm2mhz_trust"] or {}).get("median"),
        "ch25_band_med_trust": (b["band_power_pm2mhz_trust"] or {}).get("median"),
    }
    # IMPROVED if sat_frac drops materially or trust rises
    if b["sat_frac"] + 0.15 < a["sat_frac"] or b["n_trust"] > a["n_trust"] + 1:
        cmp["CH25_RF_environment"] = "IMPROVED"
    elif abs(b["sat_frac"] - a["sat_frac"]) <= 0.15 and b["n_trust"] == a["n_trust"]:
        cmp["CH25_RF_environment"] = "NOT IMPROVED"
    else:
        # mixed
        if b["sat_frac"] < a["sat_frac"]:
            cmp["CH25_RF_environment"] = "IMPROVED"
        else:
            cmp["CH25_RF_environment"] = "INCONCLUSIVE"
    path = OUT / "summaries" / "baseline_compare.json"
    path.write_text(json.dumps(cmp, indent=2) + "\n")
    print(json.dumps(cmp, indent=2))
    return cmp


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "mode",
        choices=[
            "ch11-baseline",
            "ch25-baseline",
            "verify-channel",
            "set-channel-25",
            "permit-join",
            "single-armed",
            "single-series",
            "compare-baselines",
            "wxkg-status",
        ],
    )
    ap.add_argument("--n", type=int, default=DEFAULT_N)
    ap.add_argument("--rate", type=int, default=DEFAULT_RATE)
    ap.add_argument("--reps", type=int, default=8)
    ap.add_argument("--arm-s", type=float, default=6.0)
    ap.add_argument("--countdown", type=float, default=3.0)
    ap.add_argument("--post", type=int, default=4)
    ap.add_argument("--series", type=int, default=5)
    ap.add_argument("--lo", type=int, default=0, help="override LO MHz label")
    args = ap.parse_args()
    ensure_dirs()

    if args.mode == "verify-channel":
        info = admin_get_zigbee_native()
        conn = iob_get("zigbee.0.info.connection").get("val")
        wx = {
            "available": iob_get(f"{SW_PREFIX}.available").get("val"),
            "lqi": iob_get(f"{SW_PREFIX}.link_quality").get("val"),
        }
        out = {"coordinator": info, "connection": conn, "wxkg": wx}
        (OUT / "summaries" / "channel_verify.json").write_text(json.dumps(out, indent=2) + "\n")
        print(json.dumps(out, indent=2))
        return 0

    if args.mode == "set-channel-25":
        out = admin_set_channel(25)
        (OUT / "summaries" / "channel_change.json").write_text(json.dumps(out, indent=2) + "\n")
        print(json.dumps(out, indent=2))
        return 0

    if args.mode == "permit-join":
        out = permit_join(180)
        (OUT / "summaries" / "permit_join.json").write_text(json.dumps(out, indent=2) + "\n")
        print(json.dumps(out, indent=2))
        return 0

    if args.mode == "wxkg-status":
        out = {
            "available": iob_get(f"{SW_PREFIX}.available").get("val"),
            "lqi": iob_get(f"{SW_PREFIX}.link_quality").get("val"),
            "action": iob_get(f"{SW_PREFIX}.action").get("val"),
            "channel": admin_get_zigbee_native(),
        }
        print(json.dumps(out, indent=2))
        return 0

    if args.mode == "ch11-baseline":
        run_baseline("ch11-baseline", args.lo or 2405, args.reps, args.n, args.rate)
        return 0

    if args.mode == "ch25-baseline":
        run_baseline("ch25-baseline", args.lo or 2475, args.reps, args.n, args.rate)
        return 0

    if args.mode == "compare-baselines":
        compare_baselines()
        return 0

    if args.mode == "single-armed":
        lo = args.lo or 2475
        run_single_armed(
            lo_mhz=lo,
            n=args.n,
            rate=args.rate,
            arm_s=args.arm_s,
            post_caps=args.post,
            countdown_s=args.countdown,
        )
        return 0

    if args.mode == "single-series":
        lo = args.lo or 2475
        trials = []
        for i in range(1, args.series + 1):
            print(f"\n######## SERIES {i}/{args.series} ########")
            tr = run_single_armed(
                lo_mhz=lo,
                n=args.n,
                rate=args.rate,
                arm_s=args.arm_s,
                post_caps=args.post,
                countdown_s=args.countdown,
                series_idx=i,
            )
            trials.append(
                {
                    "test_id": tr["test_id"],
                    "coordinator_event": tr["coordinator_event"],
                    "observed": tr["event_type_observed"],
                    "nearest": tr["timing"].get("nearest_cap"),
                    "band_energy": tr["band_energy"],
                    "contrast": tr["contrast"],
                }
            )
            time.sleep(2.0)
        summary = {"phase": "2d-single-series", "trials": trials}
        path = OUT / "summaries" / "single_series_summary.json"
        path.write_text(json.dumps(summary, indent=2) + "\n")
        print(f"Wrote {path}")
        return 0

    return 2


if __name__ == "__main__":
    raise SystemExit(main())
