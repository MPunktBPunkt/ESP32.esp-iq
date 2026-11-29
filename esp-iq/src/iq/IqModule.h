#pragma once

/**
 * @file IqModule.h
 * @brief BaseModule stub for ESP32.esp-iq (Phase 0/1 — no dump engine yet).
 */

#include <Arduino.h>

#if __has_include("../core/BaseModule.h")
#include "../core/BaseModule.h"
#include "../core/UiTab.h"
#define ESPHUB_IQ_HAS_BASEMODULE 1
#else
#define ESPHUB_IQ_HAS_BASEMODULE 0
#endif

#if ESPHUB_IQ_HAS_BASEMODULE

class IqModule : public BaseModule {
public:
    const char* name() const override { return "iq"; }

    void begin() override;
    void loop() override;

    void uiTab(UiTab& out) override;
    void registerRoutes(WebServer& server) override;
    void appendStatusJson(String& json) override;

    bool capturing() const { return capturing_; }

private:
    bool capturing_ = false;
};

#else

/** Scaffold fallback when core is not vendored yet. */
class IqModule {
public:
    const char* name() const { return "iq"; }
    void begin() {}
    void loop() {}
    bool capturing() const { return false; }
};

#endif
