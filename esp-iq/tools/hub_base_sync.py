#!/usr/bin/env python3
"""Wrapper: esp-hub-base vendor check/sync for ESP32.esp-iq."""
from __future__ import annotations

import runpy
import sys
from pathlib import Path

NODE = Path(__file__).resolve().parents[1]
MANIFEST = NODE / "hub-base.manifest.json"
HUB_TOOL_CANDIDATES = [
    Path(__file__).resolve().parents[3] / "esphub" / "ESP32.esp-hub" / "tools" / "hub_base_vendor_sync.py",
    Path(__file__).resolve().parents[3] / "ESP32.esp-hub" / "tools" / "hub_base_vendor_sync.py",
    Path("/home/martin/projects/esphub/ESP32.esp-hub/tools/hub_base_vendor_sync.py"),
]


def main() -> int:
    tool = next((c for c in HUB_TOOL_CANDIDATES if c.is_file()), None)
    if tool is None:
        print("ERROR: SOURCE_UNAVAILABLE: hub_base_vendor_sync.py not found", file=sys.stderr)
        return 2
    argv = sys.argv[1:]
    if not argv or argv[0] not in ("check", "sync"):
        print(
            f"Usage: {Path(__file__).name} check|sync [--dry-run]\n"
            f"Manifest: {MANIFEST}\nTool: {tool}",
            file=sys.stderr,
        )
        return 2
    sys.argv = [str(tool), argv[0], "--manifest", str(MANIFEST), *argv[1:]]
    try:
        runpy.run_path(str(tool), run_name="__main__")
    except SystemExit as e:
        code = e.code
        if code is None:
            return 0
        return code if isinstance(code, int) else 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
