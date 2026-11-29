#pragma once

/**
 * @file IqModule.h
 * @brief Optional BaseModule for IQ instrumentation (Phase 1: gate + status only).
 *
 * Enable with ESPHUB_ENABLE_IQ_MODULE=1 (default in ProjectConfig for this product).
 * Sketch must not reference this TU when the define is 0 (see TestUiModule pattern).
 *
 * Phase 2 may add IqCaptureController / backend adapter under src/iq/ — not here yet.
 */

#include "../core/BaseModule.h"
#include "../core/WebSend.h"

class IqModule : public BaseModule {
public:
    const char* name() const override { return "iq"; }

    void begin() override;
    void loop() override;

    bool uiTab(UiTab& out) const override {
        out.id = "iq";
        out.title = "IQ";
        out.order = 50;
        return true;
    }

    void appendStatusJson(String& json) override;
    void registerRoutes(WebServer& server) override;

    bool capturing() const { return capturing_; }

private:
    void handlePanel();
    void handleScript();
    void handleApiStatus();

    WebServer* server_ = nullptr;
    bool capturing_ = false;
    bool begun_ = false;
};
