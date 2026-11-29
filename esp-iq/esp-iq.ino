/**
 * @file esp-iq.ino
 * @brief Sketch entry: IQ instrument on esp-hub-base 1.12.0.
 *
 * Repository: https://github.com/MPunktBPunkt/ESP32.esp-iq
 * Base: https://github.com/MPunktBPunkt/ESP32.esp-hub (1.12.0 @ 8201975)
 *
 * Phase 2: CAP16 snapshot capture via EspSdrCaptureAdapter (esp-sdr@3ab3b65).
 */

#include "ProjectConfig.h"

#include "src/core/IoTypes.h"
#include "src/core/AppCore.h"

#if ESPHUB_ENABLE_IQ_MODULE
#include "src/iq/IqModule.h"
static IqModule gIq;
#endif

static AppCore app;

IoValue ioTable[] = {
#if ESPHUB_ENABLE_IQ_MODULE
    { "iq_enabled", "sensor", 1.0, "" },
    { "iq_supported", "sensor", 0.0, "" },
    { "iq_capturing", "sensor", 0.0, "" },
#endif
};

const int IO_COUNT = sizeof(ioTable) / sizeof(ioTable[0]);

void updateIoValues() {
#if ESPHUB_ENABLE_IQ_MODULE
    ioTable[0].value = 1.0f;
    ioTable[1].value = ESPHUB_IQ_TARGET_SUPPORTED ? 1.0f : 0.0f;
    ioTable[2].value = gIq.capturing() ? 1.0f : 0.0f;
#endif
}

void setup() {
#if ESPHUB_ENABLE_IQ_MODULE
    app.modules().add(&gIq);
#endif
    app.begin();
}

void loop() {
    app.loop();
}
