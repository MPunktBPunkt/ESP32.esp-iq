/**
 * @file IqModule.cpp
 * @brief Phase 0/1 stub: status + UI tab shell. No CAP16 dump path yet.
 */

#include "IqModule.h"
#include "../../ProjectConfig.h"

#if ESPHUB_IQ_HAS_BASEMODULE

void IqModule::begin() {
    capturing_ = false;
}

void IqModule::loop() {
    // Phase 2: capture state machine / transport pump
}

void IqModule::uiTab(UiTab& out) {
    out.id = "iq";
    out.title = "IQ";
    out.order = 50;
}

void IqModule::registerRoutes(WebServer& server) {
    server.on("/api/iq/status", HTTP_GET, [this]() {
        String body = "{";
        body += "\"module\":\"iq\",";
        body += "\"enabled\":true,";
        body += "\"targetSupported\":";
        body += ESPHUB_IQ_TARGET_SUPPORTED ? "true" : "false";
        body += ",\"capturing\":";
        body += capturing_ ? "true" : "false";
        body += ",\"phase\":\"0-scaffold\",";
        body += "\"fw\":\"";
        body += FW_VERSION;
        body += "\"}";
        // WebSend helpers come with vendored core — keep minimal for stub.
        server.send(200, "application/json", body);
    });
}

void IqModule::appendStatusJson(String& json) {
    json += ",\"iq\":{";
    json += "\"enabled\":true,";
    json += "\"targetSupported\":";
    json += ESPHUB_IQ_TARGET_SUPPORTED ? "true" : "false";
    json += ",\"capturing\":";
    json += capturing_ ? "true" : "false";
    json += "}";
}

#endif
