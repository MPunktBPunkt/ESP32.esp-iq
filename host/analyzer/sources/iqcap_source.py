"""IQCAP → Capture."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from iqcap_tool import read_iqcap  # noqa: E402
from iqviz import decode_cap16  # noqa: E402

from capture import Capture, FrequencyField, Knowledge, new_capture_id, sha256_bytes, utc_now  # noqa: E402


def load_iqcap(path: Path | str) -> Capture:
    path = Path(path)
    header, payload, info = read_iqcap(path)
    i_vals, q_vals, z = decode_cap16(payload)
    cf_raw = header.get("center_frequency_hz")
    if isinstance(cf_raw, (int, float)) and cf_raw > 0:
        # Programmed/labelled centre in header — NOT absolute RF FACT
        center = FrequencyField(
            value_hz=None,
            knowledge=Knowledge.UNKNOWN,
            reference="absolute_rf",
            note=(
                f"IQCAP header center_frequency_hz={cf_raw} treated as label only; "
                "absolute RF UNKNOWN (A-127 C-RX-010)"
            ),
        )
        lo_mhz = int(round(float(cf_raw) / 1e6)) if float(cf_raw) > 1e6 else None
    else:
        center = FrequencyField(
            value_hz=None,
            knowledge=Knowledge.UNKNOWN,
            reference="absolute_rf",
            note="No calibrated absolute RF reference",
        )
        lo_mhz = None
        if isinstance(cf_raw, str) and cf_raw.upper() == "UNKNOWN":
            lo_mhz = None

    # If header had MHz-scale number, keep as programmed label
    if isinstance(cf_raw, (int, float)) and cf_raw >= 1e8:
        lo_mhz = int(round(cf_raw / 1e6))

    return Capture(
        capture_id=new_capture_id(),
        timestamp_utc=header.get("capture_timestamp_utc") or utc_now(),
        sample_rate_hz=int(header["sample_rate_hz"]),
        sample_count=int(header.get("sample_count") or len(z)),
        wire_payload=payload,
        i=i_vals,
        q=q_vals,
        z=list(z),
        center_frequency=center,
        source="iqcap",
        source_device=str(header.get("source", {}).get("device_mac") or path.name),
        source_firmware=str(header.get("fw") or header.get("source")),
        lo_programmed_mhz=lo_mhz,
        payload_sha256=info.get("payload_sha256") or sha256_bytes(payload),
        payload_crc32=header.get("payload_crc32"),
        metadata={"iqcap_path": str(path), "header": header},
        valid=True,
    )
