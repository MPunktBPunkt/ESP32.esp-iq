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

    /**
     * Read RFPLL / CKGEN / BBTOP after one tune, then restore WiFi.
     * path 0: product prepare_rx (set_chanfreq only).
     * path 1: esp-sdr off-grid (set_chanfreq(2412) + set_rf_freq_offset) when mhz is not a Wi-Fi channel.
     * Does not change the CAP16 path.
     */
    bool probePll(uint8_t path, uint16_t freqMhz, IqPllSnap* out);

    /**
     * One CAP16 dump after the selected tune path. path 0 is the product path
     * (same radio sequence as capture). path 1 is the esp-sdr offset path.
     */
    IqCaptureError captureVia(uint8_t path, const IqCaptureConfig& cfg, uint8_t* outPayload,
                              uint32_t* crc32, uint32_t* durationUs, IqPllSnap* snap = nullptr);

    /**
     * Tune once, then dump `count` times without set_chanfreq or set_rf_freq_offset.
     * WiFi is restored once after the series, not between dumps.
     * outPayload holds count packed CAP16 frames, each samples*2 bytes.
     * Does not change the CAP16 path.
     */
    IqCaptureError captureHold(uint8_t path, const IqCaptureConfig& cfg, uint16_t count,
                               uint8_t* outPayload, IqPllSnap* snap, IqHoldDump* dumps);

    /**
     * Lab-only trace of one set_chanfreq(2412, 0) then one set_rf_freq_offset(0, 2405, 0).
     * Neither call is repeated. CAP16 product path is not used.
     * outPayload holds two CAP16 frames of samples*2 bytes.
     * writes holds the first IQ_TRACE_MAX_WRITES table calls. tail holds the last
     * IQ_TRACE_TAIL calls, including those that did not fit in writes.
     */
    IqCaptureError tuneTrace(const IqCaptureConfig& cfg, uint8_t* outPayload, IqTraceSnap* snaps,
                             IqTraceWrite* writes, IqTraceWrite* tail, IqHoldDump* caps,
                             IqTraceMeta* meta);

    /**
     * Lab trace with the full rom_i2c_*_Mask ABI. mode 1 hooks set_chanfreq(mhz).
     * mode 2 does an unhooked set_chanfreq(2412) and then hooks set_rf_freq_offset.
     * Neither mode clears CKGEN or writes MMIO. The CAP16 product path is not used.
     * If the PHY table pointers are not the rev0 ROM bodies, nothing is tuned.
     */
    IqCaptureError tuneState(uint16_t mhz, uint8_t mode, const IqCaptureConfig& cfg,
                             uint8_t* outPayload, IqStateSnap* snaps, IqTraceWrite* writes,
                             IqTraceWrite* tail, IqHoldDump* cap, IqTraceMeta* meta);

    /** Last product-path register sample. Invalid until capture() tunes. */
    const IqFreqBaseline& freqBaseline() const { return baseline_; }

    /** Provenance string for status / VERSION. */
    static const char* upstreamPin() {
        return "ESPARGOS/esp-sdr@3ab3b65bb62f2d9427ee33c2c3b627427e729294";
    }

private:
    bool begun_ = false;
    IqFreqBaseline baseline_{};
};
