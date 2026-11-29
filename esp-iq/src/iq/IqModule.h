#pragma once

/**
 * @file IqModule.h
 * @brief BaseModule for IQ instrumentation (Phase 2: CAP16 capture + status).
 */

#include "../core/BaseModule.h"
#include "../core/WebSend.h"
#include "IqCaptureController.h"
#include "IqRemoteTcp.h"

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

    bool capturing() const { return ctrl_.busy(); }
    IqCaptureController& controller() { return ctrl_; }

private:
    void handlePanel();
    void handleScript();
    void handleApiStatus();
    void handleApiCapture();

    WebServer* server_ = nullptr;
    IqCaptureController ctrl_;
    IqRemoteTcp remote_;
    bool begun_ = false;
};
