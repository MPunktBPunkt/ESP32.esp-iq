"""A-2026-127 Measurement Trust SoT — values cited, not invented physics constants.

Primary SoT files (technology-audit):
  audits/esp32-rx-capability-2026-11/claims.yaml          (C-RX-005/006/007/010/011)
  audits/esp32-rx-capability-2026-11/lab/.../A127_VERDICT.json
  audits/esp32-iq-measurement-model-2026-11/MEASUREMENT-MODEL.md
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path

A127_VERDICT = Path(
    "/home/martin/projects/technology-audit/audits/"
    "esp32-rx-capability-2026-11/lab/2026-11-30-span/A127_VERDICT.json"
)

# Fallback mirrors A127_VERDICT / C-RX-* if the audit file is unavailable offline.
_FALLBACK = {
    "trusted_bb_hz": 5_000_000.0,
    "saturation_rms": 170.0,
    "sample_rates_hz": {0: 80_000_000, 1: 40_000_000, 6: 16_000_000},
    "citations": {
        "trusted_span": "A-2026-127 C-RX-005 / A127_VERDICT.trusted_analysis_span",
        "saturation": "A-2026-127 C-RX-007 (Phase-7 methodology threshold)",
        "near_dc": "A-2026-127 C-RX-006 (matched TX≈RX contaminated at 0 Hz offset)",
        "abs_rf": "A-2026-127 C-RX-010 UNKNOWN",
        "full_nyquist_trusted": "A-2026-127 C-RX-011 REJECTED",
        "continuous_stream": "A-2026-127 C-RX-009 REJECTED",
    },
}


@dataclass(frozen=True)
class A127TrustSoT:
    trusted_bb_hz: float
    saturation_rms: float
    sample_rates_hz: dict[int, int]
    citations: dict[str, str]
    source_path: str

    def to_dict(self) -> dict:
        d = asdict(self)
        d["sample_rates_hz"] = {str(k): v for k, v in self.sample_rates_hz.items()}
        return d


def load_a127_sot() -> A127TrustSoT:
    if A127_VERDICT.exists():
        v = json.loads(A127_VERDICT.read_text())
        trusted = float(v["layers"]["trusted_analysis_span"]["core_pm_mhz"]) * 1e6
        rates = {
            0: int(v["layers"]["nominal_sample_rate_hz"]["rate0"]),
            1: int(v["layers"]["nominal_sample_rate_hz"]["rate1"]),
            6: int(v["layers"]["nominal_sample_rate_hz"]["rate6"]),
        }
        return A127TrustSoT(
            trusted_bb_hz=trusted,
            saturation_rms=float(_FALLBACK["saturation_rms"]),
            sample_rates_hz=rates,
            citations=dict(_FALLBACK["citations"]),
            source_path=str(A127_VERDICT),
        )
    return A127TrustSoT(
        trusted_bb_hz=float(_FALLBACK["trusted_bb_hz"]),
        saturation_rms=float(_FALLBACK["saturation_rms"]),
        sample_rates_hz=dict(_FALLBACK["sample_rates_hz"]),
        citations=dict(_FALLBACK["citations"]),
        source_path="builtin_fallback_mirrors_A127",
    )


SOT = load_a127_sot()
