#pragma once

/**
 * @file IqCaptureController.h
 * @brief High-level CAP16 capture API hiding dump registers from callers.
 */

#include "EspSdrCaptureAdapter.h"
#include "IqCaptureTypes.h"

class IqCaptureController {
public:
    void begin();

    void configure(const IqCaptureConfig& cfg);
    const IqCaptureConfig& config() const { return cfg_; }

    /** Run one capture; stores packed CAP16 + metadata in last_. */
    IqCaptureError capture();

    /** Phase 2g dense dumps; last_ holds latched payload if triggered or last OK. */
    IqCaptureError cadence(uint16_t count, uint16_t energyMultX100);

    const IqCaptureResult& last() const { return last_; }
    const IqCadenceStats& cadenceStats() const { return cadenceStats_; }
    bool busy() const { return busy_; }
    bool supported() const { return adapter_.supported(); }

    EspSdrCaptureAdapter& adapter() { return adapter_; }

private:
    bool ensurePayload(size_t need);

    EspSdrCaptureAdapter adapter_;
    IqCaptureConfig cfg_{};
    IqCaptureResult last_{};
    IqCadenceStats cadenceStats_{};
    uint8_t* payloadBuf_ = nullptr;
    size_t payloadCap_ = 0;
    bool busy_ = false;
    bool begun_ = false;
    uint32_t nextId_ = 1;
};
