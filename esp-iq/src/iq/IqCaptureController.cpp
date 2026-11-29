/**
 * @file IqCaptureController.cpp
 */

#include "../core/EspHubConfig.h"

#if ESPHUB_ENABLE_IQ_MODULE

#include "IqCaptureController.h"

#include "../core/DiagLog.h"

#include <esp_heap_caps.h>
#include <esp_rom_crc.h>
#include <string.h>

void IqCaptureController::begin() {
    adapter_.begin();
    begun_ = true;
    last_ = IqCaptureResult{};
    last_.error = IQ_ERR_NOT_READY;
    DiagLog::printf("[IQ] CaptureController ready supported=%d\n", adapter_.supported() ? 1 : 0);
}

void IqCaptureController::configure(const IqCaptureConfig& cfg) {
    cfg_ = cfg;
}

IqCaptureError IqCaptureController::capture() {
    if (!begun_) return IQ_ERR_NOT_READY;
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
    if (!payloadBuf_ || payloadCap_ < need) {
        if (payloadBuf_) {
            free(payloadBuf_);
            payloadBuf_ = nullptr;
            payloadCap_ = 0;
        }
        /* Prefer PSRAM for larger captures; fall back to internal. */
        payloadBuf_ = (uint8_t*)heap_caps_malloc(need, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
        if (!payloadBuf_) payloadBuf_ = (uint8_t*)heap_caps_malloc(need, MALLOC_CAP_8BIT);
        if (!payloadBuf_) {
            last_.error = IQ_ERR_NO_MEM;
            return last_.error;
        }
        payloadCap_ = need;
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
        /* Self-validate: recompute CRC over stored payload. */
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
        "[IQ] capture id=%lu n=%u rate=%u freq=%u us=%lu crc=%08lx valid=%d err=%s\n",
        (unsigned long)last_.captureId, (unsigned)last_.samples, (unsigned)last_.rateCode,
        (unsigned)last_.freqMhz, (unsigned long)last_.durationUs, (unsigned long)last_.crc32,
        last_.crcValid ? 1 : 0, iqErrorName(last_.error));

    busy_ = false;
    return err;
}

#endif /* ESPHUB_ENABLE_IQ_MODULE */
