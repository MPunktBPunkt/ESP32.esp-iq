"""Shared paths: reuse A-2026-122 synthetic BLE 1M tools (do not reimplement)."""
from __future__ import annotations

import sys
from pathlib import Path

A122_TOOLS = Path(
    "/home/martin/projects/technology-audit/audits/"
    "esp32-raw-iq-ble-phy-2026-11/lab/2026-11-29-synthetic/tools"
)
A122_ROOT = A122_TOOLS.parent
A122_PARAMS = A122_ROOT / "params.json"

ESP_IQ_ROOT = Path(__file__).resolve().parents[2]
TOOLS = ESP_IQ_ROOT / "tools"
EVIDENCE = ESP_IQ_ROOT / "docs" / "evidence" / "phase12"


def ensure_a122_on_path() -> Path:
    p = str(A122_TOOLS)
    if p not in sys.path:
        sys.path.insert(0, p)
    t = str(TOOLS)
    if t not in sys.path:
        sys.path.insert(0, t)
    return A122_TOOLS
