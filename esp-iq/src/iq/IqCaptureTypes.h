#pragma once

/**
 * @file IqCaptureTypes.h
 * @brief CAP16 capture config / result types (ESP-SDR protocol contract @ 3ab3b65).
 */

#include <Arduino.h>

/** Max snapshot words on ESP32-S3 dump aperture (esp-sdr IQ_WORDS). */
static constexpr uint16_t IQ_CAP16_MAX_SAMPLES = 16380;
/** One tune, then this many dumps, with no set_chanfreq between them. */
static constexpr uint16_t IQ_HOLD_MAX_DUMPS = 8;
/** Calls logged through the PHY function table while a hooked tune runs. */
static constexpr uint16_t IQ_TRACE_MAX_WRITES = 8192;
static constexpr uint8_t IQ_TRACE_TAIL = 32;
static constexpr uint8_t IQ_TRACE_SNAPS = 11;
/** PLLSTATE snapshots: before, optional grid prep, after the hooked call, after the RX tail, after CAP16. */
static constexpr uint8_t IQ_STATE_SNAPS = 5;
/** Printed as abi= on PLLMETA. 2 is the full rom_i2c_*_Mask signature. */
static constexpr uint8_t IQ_TRACE_ABI = 2;
static constexpr uint8_t IQ_OP_READ = 1;
static constexpr uint8_t IQ_OP_WRITE = 2;
static constexpr uint8_t IQ_OP_READ_MASK = 3;
static constexpr uint8_t IQ_OP_WRITE_MASK = 4;
/** IqTraceWrite::hasField bits. Absent fields are printed as "-", never as 0xFF. */
static constexpr uint8_t IQ_FIELD_MASK = 1;
static constexpr uint8_t IQ_FIELD_DATA = 2;
/** Default first lab gate (A-2026-121). */
static constexpr uint16_t IQ_CAP16_DEFAULT_SAMPLES = 4096;

/** ESP-SDR rate codes accepted by S3 burst CAP16. */
enum IqRateCode : uint8_t {
    IQ_RATE_80MS = 0,  // 80 MS/s
    IQ_RATE_40MS = 1,  // 40 MS/s
    IQ_RATE_16MS = 6,  // 16 MS/s
};

enum IqCaptureError : uint8_t {
    IQ_OK = 0,
    IQ_ERR_UNSUPPORTED_TARGET,
    IQ_ERR_DISABLED,
    IQ_ERR_BUSY,
    IQ_ERR_BAD_SAMPLES,
    IQ_ERR_BAD_RATE,
    IQ_ERR_NO_MEM,
    IQ_ERR_TIMEOUT,
    IQ_ERR_INCOMPLETE,  // marker remained in buffer
    IQ_ERR_CRC,         // internal CRC self-check failed (should not happen)
    IQ_ERR_NOT_READY,
    IQ_ERR_RADIO,  // playback owns the radio; capture is refused
};

/** A-2026-135 live read after one tune. Bytes are raw regi2c values. */
struct IqPllSnap {
    uint8_t path = 0; /* 0 product set_chanfreq, 1 esp-sdr offset path */
    uint16_t requestedMhz = 0;
    uint16_t chanfreqMhz = 0;
    uint8_t offsetCalled = 0;
    uint8_t r63_0_h1 = 0;
    uint8_t r63_3_h1 = 0;
    uint8_t r63_4_h1 = 0;
    uint8_t r63_5_h1 = 0;
    uint8_t r63_3_h0 = 0;
    uint8_t r63_4_h0 = 0;
    uint8_t r63_5_h0 = 0;
    uint8_t r62_7_h1 = 0;
    uint8_t r62_12_h1 = 0;
    /* Raw 0x62 bytes after pbus. eSpDR uses :1 and :2[4] as a capacitor code and :11[6] as manual hold. */
    uint8_t r62_0_h1 = 0;
    uint8_t r62_1_h1 = 0;
    uint8_t r62_2_h1 = 0;
    uint8_t r62_11_h1 = 0;
    uint8_t r65_0_h1 = 0;
    uint8_t r67_4_h0 = 0;
    uint8_t r67_5_h0 = 0;
    uint8_t r67_4_h1 = 0;
    uint8_t r67_5_h1 = 0;
    /* Immediate edges of the one set_rf_freq_offset call. 0 when that call is skipped.
     * baseValid means the pre_* bytes were read after set_chanfreq. post_* stays unread when edgeValid is 0. */
    uint8_t edgeValid = 0;
    uint8_t baseValid = 0;
    uint8_t pre_r62_0 = 0;
    uint8_t pre_r62_1 = 0;
    uint8_t pre_r62_2 = 0;
    uint8_t pre_r62_7 = 0;
    uint8_t pre_r62_11 = 0;
    uint8_t pre_r62_12 = 0;
    uint8_t pre_r63_0 = 0;
    uint8_t pre_r63_3 = 0;
    uint8_t pre_r63_4 = 0;
    uint8_t pre_r63_5 = 0;
    uint8_t pre_r65_0 = 0;
    uint8_t pre_r67_4_h0 = 0;
    uint8_t pre_r67_5_h0 = 0;
    uint8_t pre_r67_4_h1 = 0;
    uint8_t pre_r67_5_h1 = 0;
    uint8_t post_r62_0 = 0;
    uint8_t post_r62_1 = 0;
    uint8_t post_r62_2 = 0;
    uint8_t post_r62_7 = 0;
    uint8_t post_r62_11 = 0;
    uint8_t post_r62_12 = 0;
    uint8_t post_r63_0 = 0;
    uint8_t post_r63_3 = 0;
    uint8_t post_r63_4 = 0;
    uint8_t post_r63_5 = 0;
    uint8_t post_r65_0 = 0;
    uint8_t post_r67_4_h0 = 0;
    uint8_t post_r67_5_h0 = 0;
    uint8_t post_r67_4_h1 = 0;
    uint8_t post_r67_5_h1 = 0;
};

/**
 * Raw regi2c bytes sampled after the product prepare_rx (set_chanfreq path)
 * and before the CAP16 dump. Names are register labels, not physical claims.
 * Host 1 is the host the existing reader uses for 0x62/0x63/0x65.
 * 0x67 is reported for host 0 and host 1 because those readers disagree.
 */
struct IqFreqBaseline {
    bool valid = false;
    uint16_t requestedMhz = 0;
    /** Megahertz argument passed to set_chanfreq. Not a measured LO. */
    uint16_t selectedMhz = 0;
    uint32_t sampleRateHz = 0;
    uint8_t r62_7_h1 = 0;
    uint8_t r62_12_h1 = 0;
    uint8_t r63_0_h1 = 0;
    uint8_t r63_3_h1 = 0;
    uint8_t r63_4_h1 = 0;
    uint8_t r63_5_h1 = 0;
    uint8_t r65_0_h1 = 0;
    uint8_t r67_4_h0 = 0;
    uint8_t r67_5_h0 = 0;
    uint8_t r67_4_h1 = 0;
    uint8_t r67_5_h1 = 0;
};

/** One dump inside a held tune. Registers are a read after that dump, not a new tune. */
struct IqHoldDump {
    IqCaptureError error = IQ_ERR_NOT_READY;
    uint8_t rail = 0;
    uint32_t crc32 = 0;
    uint32_t durationUs = 0;
    uint8_t r63_0_h1 = 0;
    uint8_t r63_3_h1 = 0;
    uint8_t r63_4_h1 = 0;
    uint8_t r63_5_h1 = 0;
    uint8_t r62_1_h1 = 0;
    uint8_t r62_2_h1 = 0;
    uint8_t r62_7_h1 = 0;
    uint8_t r62_12_h1 = 0;
};

/** One regi2c snapshot. tUs is microseconds after the S0 sample. */
struct IqTraceSnap {
    char id[6];
    uint32_t tUs = 0;
    uint8_t r62[13] = {};
    uint8_t r63[6] = {};
    uint8_t r65_0 = 0;
    uint8_t r67_4_h0 = 0;
    uint8_t r67_5_h0 = 0;
    uint8_t r67_4_h1 = 0;
    uint8_t r67_5_h1 = 0;
};

/**
 * One hooked regi2c call.
 * op selects which of msb, lsb, and data are meaningful (see IQ_FIELD_*).
 * ret is the original function's return value. data is the written argument
 * of a write, never a reconstructed field.
 */
struct IqTraceWrite {
    uint32_t tUs = 0;
    uint16_t slot = 0;
    uint8_t op = 0;
    uint8_t phase = 0;
    uint8_t blk = 0;
    uint8_t host = 0;
    uint8_t reg = 0;
    uint8_t msb = 0;
    uint8_t lsb = 0;
    uint8_t hasField = 0;
    uint32_t data = 0;
    uint32_t ret = 0;
    uint32_t retAddr = 0;
};

/**
 * Read-only regi2c and MMIO sample around one PLLSTATE tune.
 * MMIO words are the addresses set_chan_freq_sw_start touches. This struct
 * only stores reads.
 */
struct IqStateSnap {
    char id[8];
    uint32_t tUs = 0;
    uint8_t r62[13] = {};
    uint8_t r63[6] = {};
    uint8_t r65_0 = 0;
    uint8_t r66_2 = 0;
    uint8_t r66_3 = 0;
    uint8_t r66_4 = 0;
    uint8_t r66_8 = 0;
    uint8_t r67_4_h0 = 0;
    uint8_t r67_5_h0 = 0;
    uint8_t r67_4_h1 = 0;
    uint8_t r67_5_h1 = 0;
    uint32_t mmioE0c4 = 0;
    uint32_t mmioE150 = 0;
    uint32_t mmioE170 = 0;
    uint32_t mmioC130 = 0;
};

/**
 * Bookkeeping for one PLLTRACE or PLLSTATE run. fn* are the function
 * pointers that were in the PHY table. abiMatch is 1 only when those
 * pointers are the rev0 ROM bodies this image's hooks were built for.
 */
struct IqTraceMeta {
    uint8_t hookOk = 0;
    uint8_t tailHooked = 0;
    uint8_t ckgenWrote = 0;
    uint8_t abi = 0;
    uint8_t abiMatch = 0;
    uint8_t stateMode = 0;
    uint8_t snapCount = 0;
    uint16_t stateMhz = 0;
    uint32_t writeTotal = 0;
    uint16_t writeStored = 0;
    uint8_t tailCount = 0;
    uint32_t table = 0;
    uint32_t fn188 = 0;
    uint32_t fn190 = 0;
    uint32_t fn194 = 0;
    uint32_t fn198 = 0;
    uint32_t t0AbsUs = 0;
    uint32_t s1Us = 0;
    uint32_t s1DoneUs = 0;
    uint32_t s3Us = 0;
    uint32_t s3DoneUs = 0;
    uint32_t ownerBefore[2] = {};
    uint8_t doneBit[2] = {};
};

struct IqCaptureConfig {
    uint16_t samples = IQ_CAP16_DEFAULT_SAMPLES;
    uint8_t rateCode = IQ_RATE_80MS;  // ESP-SDR rate argument
    uint16_t freqMhz = 2442;          // lab default from A-2026-121
    /** Phase 2g: when false, skip WiFi disconnect/stop/start after dump (cadence experiment). */
    bool restoreWifi = true;
};

/** Phase 2g cadence / sentinel telemetry (no absolute dBm). */
struct IqCadenceStats {
    uint16_t dumps = 0;
    uint16_t ok = 0;
    uint16_t rail = 0;
    uint16_t incomplete = 0;
    uint16_t timeout = 0;
    int16_t first_rail_dump = -1;  // 0-based; -1 = none
    uint32_t elapsed_ms = 0;
    uint32_t energy_sum_ok = 0;  // sum of mean I²+Q² over OK dumps (relative)
    uint32_t energy_last = 0;
    uint32_t energy_baseline = 0;  // first-OK mean energy (sentinel)
    int16_t trigger_dump = -1;
    bool triggered = false;
};

struct IqCaptureResult {
    uint32_t captureId = 0;
    uint16_t samples = 0;
    uint8_t rateCode = 0;
    uint32_t sampleRateHz = 0;
    uint16_t freqMhz = 0;
    uint32_t payloadBytes = 0;
    uint32_t crc32 = 0;
    bool crcValid = false;
    uint32_t durationUs = 0;
    IqCaptureError error = IQ_ERR_NOT_READY;
    /** Packed CAP16 bytes (I, upper-Q-as-wire); owned by controller until next capture. */
    const uint8_t* payload = nullptr;
};

inline uint32_t iqRateCodeToHz(uint8_t rateCode) {
    switch (rateCode) {
        case IQ_RATE_80MS:
            return 80000000u;
        case IQ_RATE_40MS:
            return 40000000u;
        case IQ_RATE_16MS:
            return 16000000u;
        default:
            return 0;
    }
}

inline const char* iqErrorName(IqCaptureError e) {
    switch (e) {
        case IQ_OK:
            return "ok";
        case IQ_ERR_UNSUPPORTED_TARGET:
            return "unsupported_target";
        case IQ_ERR_DISABLED:
            return "disabled";
        case IQ_ERR_BUSY:
            return "busy";
        case IQ_ERR_BAD_SAMPLES:
            return "bad_samples";
        case IQ_ERR_BAD_RATE:
            return "bad_rate";
        case IQ_ERR_NO_MEM:
            return "no_mem";
        case IQ_ERR_TIMEOUT:
            return "timeout";
        case IQ_ERR_INCOMPLETE:
            return "incomplete";
        case IQ_ERR_CRC:
            return "crc";
        case IQ_ERR_NOT_READY:
            return "not_ready";
        case IQ_ERR_RADIO:
            return "radio_busy";
        default:
            return "unknown";
    }
}
