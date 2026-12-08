#!/usr/bin/env bash
# Build ESP32.esp-iq for esp32s3 (primary). Classic = unsupported for IQ capture.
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
  exit 1
fi

# Optional: IQ=0|1 and LAB=0|1 override ProjectConfig defaults via -D.
# One extra_flags property, so the two switches combine instead of replacing each other.
IQ_OVERRIDE="${IQ:-}"
LAB_OVERRIDE="${LAB:-}"
EXTRA_FLAGS=()
SUFFIX=""
CPP_FLAGS=""
if [[ -n "$IQ_OVERRIDE" ]]; then
  CPP_FLAGS+=" -DESPHUB_ENABLE_IQ_MODULE=${IQ_OVERRIDE}"
  SUFFIX+=".iq${IQ_OVERRIDE}"
  echo "ESPHUB_ENABLE_IQ_MODULE override=$IQ_OVERRIDE"
fi
if [[ -n "$LAB_OVERRIDE" ]]; then
  CPP_FLAGS+=" -DESPHUB_IQ_LAB=${LAB_OVERRIDE}"
  SUFFIX+=".lab${LAB_OVERRIDE}"
  echo "ESPHUB_IQ_LAB override=$LAB_OVERRIDE"
fi
if [[ -n "$CPP_FLAGS" ]]; then
  EXTRA_FLAGS+=(--build-property "compiler.cpp.extra_flags=${CPP_FLAGS}")
  EXTRA_FLAGS+=(--build-property "compiler.c.extra_flags=${CPP_FLAGS}")
fi
# rftest entry points called by the vendored S3 playback file. Arduino's
# libesp_phy does not ship them. The archive is the ESP-IDF v5.5.5 pin.
EXTRA_FLAGS+=(--build-property "build.extra_libs=${SKETCH}/src/iq/tx/librftest.a ${SKETCH}/src/iq/tx/libbttestmode.a")
# WifiBudget.c clamps the station buffer pool. See that file.
EXTRA_FLAGS+=(--build-property "compiler.c.elf.extra_flags=-Wl,--wrap=esp_wifi_init")

build_one() {
  local fqbn="$1" outname="$2" buildpath="$3"
  echo "==> $outname ($fqbn)"
  mkdir -p "$(dirname "$buildpath")"
  arduino-cli compile --fqbn "$fqbn" \
    --build-path "$buildpath" \
    "${EXTRA_FLAGS[@]+"${EXTRA_FLAGS[@]}"}" \
    "$SKETCH"
  cp -a "$buildpath"/*.ino.bin "$ROOT/$outname"
  ls -la "$ROOT/$outname"
}

mkdir -p "$SKETCH/build"
case "${1:-esp32s3}" in
  esp32)
    echo "WARN: Classic ESP32 IQ capture unsupported — build is compile-only smoke." >&2
    build_one 'esp32:esp32:esp32:PartitionScheme=min_spiffs' \
      "iq.${VER}${SUFFIX}.esp32.bin" "$SKETCH/build/esp32.esp32.esp32${SUFFIX}"
    ;;
  esp32s3)
    build_one 'esp32:esp32:esp32s3:PSRAM=enabled,FlashSize=8M,PartitionScheme=min_spiffs' \
      "iq.${VER}${SUFFIX}.esp32s3.bin" "$SKETCH/build/esp32.esp32.esp32s3${SUFFIX}"
    ;;
  all)
    "$0" esp32s3
    "$0" esp32
    ;;
  *)
    echo "usage: IQ=0|1 $0 [esp32s3|esp32|all]"; exit 2
    ;;
esac
