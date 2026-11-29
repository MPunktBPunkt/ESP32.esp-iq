#pragma once

/**
 * @file EspSdrCaptureAdapter.h
 * @brief Minimal ESP32-S3 modem dump → CAP16 adapter (logic from ESPARGOS/esp-sdr@3ab3b65).
 *
 * Does NOT vendor the full esp-sdr firmware. Ports only the S3 snapshot dump
 * register sequence + pack_iq8 + zlib CRC32 used by CAP16.
 */

#include "IqCaptureTypes.h"

class EspSdrCaptureAdapter {
public:
    /** One-shot init: reserve dump SRAM aperture from heap (S3 only). */
    void begin();

    /** True when running on ESP32-S3 with adapter available. */
    bool supported() const;

    /**
     * Run one CAP16 snapshot into outPayload (must hold samples*2 bytes).
     * On success fills crc32, durationUs; returns IQ_OK.
     */
    IqCaptureError capture(const IqCaptureConfig& cfg, uint8_t* outPayload, uint32_t* crc32,
                           uint32_t* durationUs);

    /** Provenance string for status / VERSION. */
    static const char* upstreamPin() {
        return "ESPARGOS/esp-sdr@3ab3b65bb62f2d9427ee33c2c3b627427e729294";
    }

private:
    bool begun_ = false;
};
