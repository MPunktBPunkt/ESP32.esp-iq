/**
 * @file esp-iq.ino
 * @brief Sketch entry: IQ capture instrument on esp-hub-base.
 *
 * Repository: https://github.com/MPunktBPunkt/ESP32.esp-iq
 * Base: https://github.com/MPunktBPunkt/ESP32.esp-hub
 *
 * Phase 0/1: module gate + stub only. CAP16 dump adapter comes in Phase 2.
 * Core (`src/core/`) must be vendored before this sketch builds.
 */

#include "ProjectConfig.h"

#if __has_include("src/core/AppCore.h")
#include "src/core/IoTypes.h"
#include "src/core/AppCore.h"
#define ESPHUB_IQ_HAS_CORE 1
#else
#define ESPHUB_IQ_HAS_CORE 0
#warning "esp-hub-base core not vendored yet — run Phase 1 hub_base sync"
#endif

#if ESPHUB_ENABLE_IQ_MODULE
#include "src/iq/IqModule.h"
#endif

#if ESPHUB_IQ_HAS_CORE

#if ESPHUB_ENABLE_IQ_MODULE
static IqModule gIq;
#endif
static AppCore app;

IoValue ioTable[] = {
#if ESPHUB_ENABLE_IQ_MODULE
    { "iq_enabled", "sensor", 0.0, "" },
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

#else

void setup() {
    Serial.begin(115200);
    delay(500);
    Serial.println(F("ESP32.esp-iq: esp-hub-base core missing (Phase 0 scaffold)"));
}

void loop() {
    delay(1000);
}

#endif
