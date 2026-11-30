"""Shared paths for Phase 13 — reuse A-122 + Phase-12 decoder cores (no reimplementation)."""
from __future__ import annotations

import sys
from pathlib import Path

A122_TOOLS = Path(
    "/home/martin/projects/technology-audit/audits/"
    "esp32-raw-iq-ble-phy-2026-11/lab/2026-11-29-synthetic/tools"
)
A122_REAL_RF = Path(
    "/home/martin/projects/technology-audit/audits/"
    "esp32-raw-iq-ble-phy-2026-11/lab/2026-11-29-real-rf"
)

ESP_IQ_ROOT = Path(__file__).resolve().parents[2]
TOOLS = ESP_IQ_ROOT / "tools"
PHASE12 = TOOLS / "phase12"
EVIDENCE = ESP_IQ_ROOT / "docs" / "evidence" / "phase13"
PHASE12_PRIMARY = (
    ESP_IQ_ROOT / "docs" / "evidence" / "phase12" / "e2e_20261129T230057Z"
)


def ensure_paths() -> Path:
    """Put A-122 + tools + phase12 on path.

    Note: this package's directory is also named paths.py; Phase-12 modules
    import ``ensure_a122_on_path`` from ``paths``. Keep that alias here so
    phase13/paths does not break phase12 imports when both dirs are on sys.path.
    """
    for p in (str(A122_TOOLS), str(TOOLS), str(PHASE12)):
        if p not in sys.path:
            sys.path.insert(0, p)
    return A122_TOOLS


# Alias for Phase-12 modules (demod_rf, gfsk_iq10, offline_12a, …)
ensure_a122_on_path = ensure_paths
