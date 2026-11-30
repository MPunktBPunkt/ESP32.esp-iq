"""Shared .89 TX / .88 CAP helpers for Phase 13 RF tracks."""
from __future__ import annotations

import hashlib
import json
import threading
import time
from pathlib import Path

from paths import ensure_paths

ensure_paths()
from demod_rf import gfsk_energy_stats  # noqa: E402
from gfsk_iq10 import build_tx_vector, vector_meta  # noqa: E402
from nco_iq_loopback import NcoIqTx, SerialLabRx  # noqa: E402

from blind_decode import blind_decode_cap16, peak_rms

CAP_RATE = 6
CAP_HZ = 16_000_000
CAP_N = 16380

PAYLOADS = {
    "P0": bytes.fromhex("020106"),
    "P1": bytes.fromhex("02010603094142"),
    "P2": bytes.fromhex("02011a03ffabcd"),
}


def hold_and_cap(
    tx: NcoIqTx, rx: SerialLabRx, hold_ms: int, samples: int, rate: int, delay_s: float
) -> tuple[str, bytes, str]:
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


def classify_capture(
    energy: dict, aa_found: bool, crc_ok: bool, *, empty_rms: float = 0.05
) -> str:
    """Separate error classes — empty ≠ AA miss."""
    if energy["complex_rms"] < empty_rms:
        return "empty_capture"
    if not aa_found:
        return "aa_miss"
    if not crc_ok:
        return "aa_hit_crc_fail"
    return "crc_pass"


def get_or_build_vector(
    out: Path,
    tv_cache: dict,
    *,
    payload_key: str = "P0",
    amp: int = 400,
    cfo_hz: float = 0.0,
    conjugate: bool = False,
) -> object:
    cache_key = f"{payload_key}_amp{amp}_cfo{int(cfo_hz)}_conj{int(conjugate)}"
    if cache_key in tv_cache:
        return tv_cache[cache_key]
    tv = build_tx_vector(
        vector_id=cache_key,
        adv_a=bytes.fromhex("ffeeddccbbaa"),
        adv_data=PAYLOADS[payload_key],
        channel_index=37,
        amp=amp,
        cfo_hz=cfo_hz,
        conjugate=conjugate,
        n_tx=12288,
        pad_pre_us=50.0,
        pad_post_us=50.0,
    )
    tv_cache[cache_key] = tv
    tv_dir = out / "tx_vectors"
    tv_dir.mkdir(parents=True, exist_ok=True)
    (tv_dir / f"{cache_key}.iq10").write_bytes(tv.iq10)
    (tv_dir / f"{cache_key}.json").write_text(json.dumps(vector_meta(tv), indent=2) + "\n")
    return tv


def load_vector(tx: NcoIqTx, tv) -> dict:
    try:
        tx.stop()
    except Exception:
        pass
    time.sleep(0.15)
    load = tx.load_iq10(tv.iq10)
    time.sleep(0.1)
    nco = tx.nco(True)
    peek = tx.peek_nco()
    return {"load": load, "nco": nco, "peek_nco": peek}


def capture_once(
    tx: NcoIqTx,
    rx: SerialLabRx,
    *,
    hold_ms: int,
    delay_s: float,
    retries: int = 1,
    min_rms: float = 0.0,
) -> dict:
    """Single or few HOLD/CAP attempts. retries=1 means no energy retry (for 13C stats)."""
    attempts = []
    best = None
    for attempt in range(1, retries + 1):
        dly = delay_s if attempt == 1 else max(0.05, delay_s + 0.02 * ((attempt % 3) - 1))
        reply, payload, header = hold_and_cap(tx, rx, hold_ms, CAP_N, CAP_RATE, dly)
        energy = gfsk_energy_stats(payload, CAP_HZ)
        peaks = peak_rms(payload)
        attempts.append(
            {
                "attempt": attempt,
                "delay_s": dly,
                "hold_reply": reply,
                "rms": energy["complex_rms"],
                "peak": peaks["peak"],
                "gfsk": energy["looks_gfsk_like"],
            }
        )
        best = (reply, payload, header, energy, peaks)
        if energy["complex_rms"] >= min_rms:
            break
        time.sleep(0.05)
    reply, payload, header, energy, peaks = best
    return {
        "hold_reply": reply,
        "cap_header": header,
        "payload": payload,
        "energy": energy,
        "peaks": peaks,
        "attempts": attempts,
        "sha256": hashlib.sha256(payload).hexdigest(),
    }


def decode_blind_and_compare(payload: bytes, tv=None) -> dict:
    dec = blind_decode_cap16(payload, CAP_HZ)
    d = dec.to_dict()
    payload_match = None
    if tv is not None and dec.crc_ok and dec.payload_hex is not None:
        payload_match = dec.payload_hex == tv.payload_hex
    d["payload_match"] = payload_match
    d["error_class"] = classify_capture(
        {"complex_rms": peak_rms(payload)["complex_rms"]},
        dec.aa_found,
        dec.crc_ok,
    )
    # refine empty using energy from caller preferably; keep here as fallback
    return d
