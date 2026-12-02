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
     * cfg.restoreWifi=false skips WiFi teardown (Phase 2g cadence).
     */
    IqCaptureError capture(const IqCaptureConfig& cfg, uint8_t* outPayload, uint32_t* crc32,
                           uint32_t* durationUs);

    /**
     * Phase 2g: prepare once, dump `count` times without WiFi cycle between dumps,
     * then restore WiFi. Optional energy trigger (mult_x100 / 100 vs first OK baseline).
     * On trigger, last OK packed payload remains in outPayload.
     */
    IqCaptureError cadence(const IqCaptureConfig& cfg, uint16_t count, uint16_t energyMultX100,
                           uint8_t* outPayload, uint32_t* crc32, uint32_t* durationUs,
                           IqCadenceStats* stats);

    /** Provenance string for status / VERSION. */
    static const char* upstreamPin() {
        return "ESPARGOS/esp-sdr@3ab3b65bb62f2d9427ee33c2c3b627427e729294";
    }

private:
    bool begun_ = false;
};
