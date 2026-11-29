#!/usr/bin/env bash
# Build ESP32.esp-iq (Phase 1+). Phase 0: core not vendored — compile will fail until sync.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SKETCH="$ROOT/esp-iq"
VER=$(grep -E '^#define[[:space:]]+FW_VERSION' "$SKETCH/ProjectConfig.h" | head -1 | sed -E 's/.*"([^"]+)".*/\1/')
if [[ -z "$VER" || "$VER" == *FW_VERSION* ]]; then
  echo "ERROR: could not parse FW_VERSION from ProjectConfig.h" >&2
  exit 1
fi
echo "FW_VERSION=$VER"

if [[ ! -f "$SKETCH/src/core/AppCore.h" ]]; then
  echo "ERROR: esp-hub-base core not vendored (missing src/core/AppCore.h)." >&2
  echo "Phase 1: sync from ESP32.esp-hub before building." >&2
  exit 1
fi

build_one() {
  local fqbn="$1" outname="$2" buildpath="$3"
  echo "==> $outname ($fqbn)"
  arduino-cli compile --fqbn "$fqbn" \
    --build-path "$buildpath" \
    "$SKETCH"
  cp -a "$buildpath"/*.ino.bin "$ROOT/$outname"
  ls -la "$ROOT/$outname"
}

mkdir -p "$SKETCH/build"
case "${1:-esp32s3}" in
  esp32)
    echo "WARN: Classic ESP32 IQ support is UNKNOWN/unsupported — build may lack dump path." >&2
    build_one 'esp32:esp32:esp32:PartitionScheme=min_spiffs' \
      "iq.${VER}.esp32.bin" "$SKETCH/build/esp32.esp32.esp32"
    ;;
  esp32s3)
    build_one 'esp32:esp32:esp32s3:PSRAM=enabled,FlashSize=8M,PartitionScheme=min_spiffs' \
      "iq.${VER}.esp32s3.bin" "$SKETCH/build/esp32.esp32.esp32s3"
    ;;
  all)
    "$0" esp32s3
    "$0" esp32
    ;;
  *)
    echo "usage: $0 [esp32s3|esp32|all]"; exit 2
    ;;
esac
