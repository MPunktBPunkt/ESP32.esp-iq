/**
 * @file IqCaptureController.cpp
 */

#include "../core/EspHubConfig.h"

#if ESPHUB_ENABLE_IQ_MODULE

#include "IqCaptureController.h"
#include "IqTxPlayer.h"

#include "../core/DiagLog.h"

#include <esp_heap_caps.h>
#include <esp_rom_crc.h>
#include <stdio.h>
#include <string.h>
#include <strings.h>

void IqCaptureController::begin() {
    adapter_.begin();
    begun_ = true;
    last_ = IqCaptureResult{};
    last_.error = IQ_ERR_NOT_READY;
    cadenceStats_ = IqCadenceStats{};
    DiagLog::printf("[IQ] CaptureController ready supported=%d\n", adapter_.supported() ? 1 : 0);
}

void IqCaptureController::configure(const IqCaptureConfig& cfg) {
    cfg_ = cfg;
}

bool IqCaptureController::ensurePayload(size_t need) {
    if (payloadBuf_ && payloadCap_ >= need) return true;
    if (payloadBuf_) {
        free(payloadBuf_);
        payloadBuf_ = nullptr;
        payloadCap_ = 0;
    }
    payloadBuf_ = (uint8_t*)heap_caps_malloc(need, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
    if (!payloadBuf_) payloadBuf_ = (uint8_t*)heap_caps_malloc(need, MALLOC_CAP_8BIT);
    if (!payloadBuf_) return false;
    payloadCap_ = need;
    return true;
}

IqCaptureError IqCaptureController::capture() {
    if (!begun_) return IQ_ERR_NOT_READY;
    if (iqTxPlaybackRunning()) return IQ_ERR_RADIO;
    if (busy_) return IQ_ERR_BUSY;
    if (!adapter_.supported()) {
        last_.error = IQ_ERR_UNSUPPORTED_TARGET;
        return last_.error;
    }
    if (cfg_.samples < 256 || cfg_.samples > IQ_CAP16_MAX_SAMPLES) {
        last_.error = IQ_ERR_BAD_SAMPLES;
        return last_.error;
    }
    if (iqRateCodeToHz(cfg_.rateCode) == 0) {
        last_.error = IQ_ERR_BAD_RATE;
        return last_.error;
    }

    const size_t need = (size_t)cfg_.samples * 2u;
    if (!ensurePayload(need)) {
        last_.error = IQ_ERR_NO_MEM;
        return last_.error;
    }

    busy_ = true;
    uint32_t crc = 0;
    uint32_t us = 0;
    IqCaptureError err = adapter_.capture(cfg_, payloadBuf_, &crc, &us);

    last_ = IqCaptureResult{};
    last_.captureId = nextId_++;
    last_.samples = cfg_.samples;
    last_.rateCode = cfg_.rateCode;
    last_.sampleRateHz = iqRateCodeToHz(cfg_.rateCode);
    last_.freqMhz = cfg_.freqMhz;
    last_.payloadBytes = (uint32_t)need;
    last_.durationUs = us;
    last_.error = err;
    if (err == IQ_OK) {
        last_.crc32 = crc;
        uint32_t check = esp_rom_crc32_le(0, payloadBuf_, need);
        last_.crcValid = (check == crc);
        if (!last_.crcValid) {
            last_.error = IQ_ERR_CRC;
            err = IQ_ERR_CRC;
        } else {
            last_.payload = payloadBuf_;
        }
    } else {
        last_.crcValid = false;
        last_.payload = nullptr;
    }

    DiagLog::printf(
        "[IQ] capture id=%lu n=%u rate=%u freq=%u us=%lu crc=%08lx valid=%d err=%s nw=%d\n",
        (unsigned long)last_.captureId, (unsigned)last_.samples, (unsigned)last_.rateCode,
        (unsigned)last_.freqMhz, (unsigned long)last_.durationUs, (unsigned long)last_.crc32,
        last_.crcValid ? 1 : 0, iqErrorName(last_.error), cfg_.restoreWifi ? 0 : 1);

    const IqFreqBaseline& b = adapter_.freqBaseline();
    if (b.valid) {
        const unsigned w = ((unsigned)b.r63_3_h1 << 16) | ((unsigned)b.r63_4_h1 << 8) |
                           (unsigned)b.r63_5_h1;
        const unsigned pack0 = ((unsigned)b.r67_4_h0 << 8) | (unsigned)b.r67_5_h0;
        const unsigned pack1 = ((unsigned)b.r67_4_h1 << 8) | (unsigned)b.r67_5_h1;
        char line[360];
        snprintf(line, sizeof(line),
                 "RFBASE capture_id=%lu requested_freq_mhz=%u selected_channel_mhz=%u W=%06x "
                 "sample_rate=%lu RFPLL_62=r7:%02x,r12:%02x SIGMA_63=r0:%02x,r3:%02x,r4:%02x,r5:%02x "
                 "CKGEN_65_0=%02x CKGEN_65_0_BIT4=%u "
                 "BBTOP_67_4=h0:%02x,h1:%02x BBTOP_67_5=h0:%02x,h1:%02x "
                 "BBTOP_67_PACK=h0:%04x,h1:%04x\n",
                 (unsigned long)last_.captureId, (unsigned)b.requestedMhz, (unsigned)b.selectedMhz, w,
                 (unsigned long)b.sampleRateHz, b.r62_7_h1, b.r62_12_h1, b.r63_0_h1, b.r63_3_h1,
                 b.r63_4_h1, b.r63_5_h1, b.r65_0_h1, (b.r65_0_h1 & 0x10) ? 1u : 0u, b.r67_4_h0,
                 b.r67_4_h1, b.r67_5_h0, b.r67_5_h1, pack0, pack1);
        Serial.print(line);
    }

    busy_ = false;
    return err;
}

IqCaptureError IqCaptureController::cadence(uint16_t count, uint16_t energyMultX100) {
    if (!begun_) return IQ_ERR_NOT_READY;
    if (iqTxPlaybackRunning()) return IQ_ERR_RADIO;
    if (busy_) return IQ_ERR_BUSY;
    if (!adapter_.supported()) {
        last_.error = IQ_ERR_UNSUPPORTED_TARGET;
        return last_.error;
    }
    if (cfg_.samples < 256 || cfg_.samples > IQ_CAP16_MAX_SAMPLES) {
        last_.error = IQ_ERR_BAD_SAMPLES;
        return last_.error;
    }
    if (iqRateCodeToHz(cfg_.rateCode) == 0) {
        last_.error = IQ_ERR_BAD_RATE;
        return last_.error;
    }

    const size_t need = (size_t)cfg_.samples * 2u;
    if (!ensurePayload(need)) {
        last_.error = IQ_ERR_NO_MEM;
        return last_.error;
    }

    busy_ = true;
    uint32_t crc = 0;
    uint32_t us = 0;
    cadenceStats_ = IqCadenceStats{};
    IqCaptureError err =
        adapter_.cadence(cfg_, count, energyMultX100, payloadBuf_, &crc, &us, &cadenceStats_);

    last_ = IqCaptureResult{};
    last_.captureId = nextId_++;
    last_.samples = cfg_.samples;
    last_.rateCode = cfg_.rateCode;
    last_.sampleRateHz = iqRateCodeToHz(cfg_.rateCode);
    last_.freqMhz = cfg_.freqMhz;
    last_.payloadBytes = (uint32_t)need;
    last_.durationUs = us;
    last_.error = err;
    if (err == IQ_OK && cadenceStats_.ok > 0) {
        last_.crc32 = crc;
        uint32_t check = esp_rom_crc32_le(0, payloadBuf_, need);
        last_.crcValid = (check == crc);
        if (!last_.crcValid) {
            last_.error = IQ_ERR_CRC;
            err = IQ_ERR_CRC;
            last_.payload = nullptr;
        } else {
            last_.payload = payloadBuf_;
        }
    } else {
        last_.crcValid = false;
        last_.payload = nullptr;
    }

    DiagLog::printf(
        "[IQ] cadence dumps=%u ok=%u rail=%u inc=%u to=%u first_rail=%d trig=%d idx=%d ms=%lu\n",
        (unsigned)cadenceStats_.dumps, (unsigned)cadenceStats_.ok, (unsigned)cadenceStats_.rail,
        (unsigned)cadenceStats_.incomplete, (unsigned)cadenceStats_.timeout,
        (int)cadenceStats_.first_rail_dump, cadenceStats_.triggered ? 1 : 0,
        (int)cadenceStats_.trigger_dump, (unsigned long)cadenceStats_.elapsed_ms);

    busy_ = false;
    return err;
}

namespace {

uint16_t softwareTriggerDefault(uint8_t mode) {
    switch (mode) {
        case 1:
            return 40; /* POWER: host PowerTrigger relative complex RMS */
        case 2:
            return 15; /* PEAK: host PeakTrigger min_rms */
        case 3:
            return 60; /* IQ: host IqTrigger magnitude */
        default:
            return 0;
    }
}

bool triggerModeToken(const char* mode, uint8_t* out) {
    if (!mode || !out) return false;
    if (strcasecmp(mode, "OFF") == 0) {
        *out = 0;
        return true;
    }
    if (strcasecmp(mode, "POWER") == 0) {
        *out = 1;
        return true;
    }
    if (strcasecmp(mode, "PEAK") == 0) {
        *out = 2;
        return true;
    }
    if (strcasecmp(mode, "IQ") == 0) {
        *out = 3;
        return true;
    }
    return false;
}

}  // namespace

bool IqCaptureController::setProductTrigger(const char* mode, long threshold, bool hasThreshold) {
    uint8_t parsed = 0;
    if (!triggerModeToken(mode, &parsed)) return false;
    if (parsed == 0) {
        if (hasThreshold) return false;
        triggerMode_ = 0;
        triggerThreshold_ = 0;
        triggerSource_ = 0;
        return true;
    }
    if (hasThreshold) {
        if (threshold < 0 || threshold > 10000) return false;
        triggerThreshold_ = (uint16_t)threshold;
        triggerSource_ = 2;
    } else {
        triggerThreshold_ = softwareTriggerDefault(parsed);
        triggerSource_ = 1;
    }
    triggerMode_ = parsed;
    return true;
}

const char* IqCaptureController::productTriggerMode() const {
    switch (triggerMode_) {
        case 1:
            return "POWER";
        case 2:
            return "PEAK";
        case 3:
            return "IQ";
        default:
            return "off";
    }
}

const char* IqCaptureController::productTriggerSource() const {
    switch (triggerSource_) {
        case 1:
            return "software_default";
        case 2:
            return "set";
        default:
            return "none";
    }
}

int IqCaptureController::productTriggerThreshold() const {
    if (triggerMode_ == 0) return -1;
    return (int)triggerThreshold_;
}

#endif /* ESPHUB_ENABLE_IQ_MODULE */
