"""Live ESP32 SerialLab CAP16 → Capture (reuse existing transport)."""
from __future__ import annotations

import sys
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from nco_iq_loopback import SerialLabRx  # noqa: E402
from iqviz import decode_cap16  # noqa: E402

from a127_sot import SOT  # noqa: E402
from capture import Capture, FrequencyField, Knowledge, new_capture_id, sha256_bytes, utc_now  # noqa: E402


def capture_cap16(
    *,
    port: str = "/dev/ttyACM0",
    samples: int = 4096,
    rate_code: int = 0,
    lo_mhz: int | None = None,
    boot_timeout: float = 60.0,
    rx: SerialLabRx | None = None,
) -> Capture:
    """One CAP16 burst. Does not claim continuous streaming."""
    own = rx is None
    if own:
        rx = SerialLabRx(port, boot_timeout=boot_timeout)
    try:
        fs = SOT.sample_rates_hz.get(rate_code)
        if fs is None:
            raise ValueError(f"unsupported rate_code={rate_code}; A-127 rates={SOT.sample_rates_hz}")
        if lo_mhz is not None:
            cfg = rx.cfg(samples, rate_code, lo_mhz)
        else:
            cfg = None
        header, payload = rx.cap16(samples, rate_code)
        i_vals, q_vals, z = decode_cap16(payload)
        crc = f"{zlib.crc32(payload) & 0xFFFFFFFF:08x}"
        center = FrequencyField(
            value_hz=None,
            knowledge=Knowledge.UNKNOWN,
            reference="absolute_rf",
            note=(
                f"LO programmed={lo_mhz} MHz is a command label only; "
                "absolute RF Hz UNKNOWN (A-127 C-RX-010)"
                if lo_mhz is not None
                else "No LO programmed; absolute RF UNKNOWN"
            ),
        )
        return Capture(
            capture_id=new_capture_id(),
            timestamp_utc=utc_now(),
            sample_rate_hz=int(fs),
            sample_count=len(z),
            wire_payload=payload,
            i=i_vals,
            q=q_vals,
            z=list(z),
            center_frequency=center,
            source="serial_cap16",
            source_device=port,
            source_firmware="esp-iq SerialLab",
            rate_code=rate_code,
            lo_programmed_mhz=lo_mhz,
            payload_sha256=sha256_bytes(payload),
            payload_crc32=crc,
            metadata={"cap_header": header, "cfg": cfg},
            valid=len(payload) == samples * 2,
        )
    finally:
        if own and rx is not None:
            try:
                rx.close()
            except Exception:
                pass
