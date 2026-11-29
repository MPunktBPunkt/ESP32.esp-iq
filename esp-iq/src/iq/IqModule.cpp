/**
 * @file IqModule.cpp
 * @brief IqModule bodies — empty when ESPHUB_ENABLE_IQ_MODULE=0 (Arduino compiles all TUs).
 */

#include "../core/EspHubConfig.h"

#if ESPHUB_ENABLE_IQ_MODULE

#include "IqModule.h"
#include "../core/DiagLog.h"

static const char PANEL_HTML[] PROGMEM =
    "<div class=\"card\"><h3>IQ Module</h3>"
    "<p>Phase 1 scaffold — CAP16 capture comes in Phase 2.</p>"
    "<table>"
    "<tr><td>Enabled</td><td>YES</td></tr>"
    "<tr><td>Target supported</td><td id=\"iq-tgt\">-</td></tr>"
    "<tr><td>Capturing</td><td id=\"iq-cap\">-</td></tr>"
    "<tr><td>Phase</td><td>1-build</td></tr>"
    "</table>"
    "<div class=\"msg\" id=\"iq-msg\"></div></div>";

static const char PANEL_JS[] PROGMEM =
    "(function(){"
    "window.__esphubTabHooks=window.__esphubTabHooks||{};"
    "window.__esphubTabHooks.iq={"
    "onStatus:function(s){"
    "var set=function(id,v){var e=document.getElementById(id); if(e) e.textContent=v;};"
    "set('iq-tgt',s.iqTargetSupported?'YES':'NO');"
    "set('iq-cap',s.iqCapturing?'YES':'NO');"
    "}"
    "};"
    "})();";

void IqModule::begin() {
    capturing_ = false;
    begun_ = true;
    DiagLog::printf("[IQ] module enabled\n");
    DiagLog::printf("[IQ] module initialized (phase1, capture=deferred)\n");
    DiagLog::printf("[IQ] targetSupported=%d\n", ESPHUB_IQ_TARGET_SUPPORTED ? 1 : 0);
}

void IqModule::loop() {
    // Phase 2: capture state machine / transport pump
}

void IqModule::appendStatusJson(String& json) {
    json += ",\"iqEnabled\":true";
    json += ",\"iqTargetSupported\":";
    json += ESPHUB_IQ_TARGET_SUPPORTED ? "true" : "false";
    json += ",\"iqCapturing\":";
    json += capturing_ ? "true" : "false";
    json += ",\"iqPhase\":\"1-build\"";
    json += ",\"iqBegun\":";
    json += begun_ ? "true" : "false";
}

void IqModule::registerRoutes(WebServer& server) {
    server_ = &server;
    server.on("/ui/tab/iq", HTTP_GET, [this]() { handlePanel(); });
    server.on("/ui/tab/iq.js", HTTP_GET, [this]() { handleScript(); });
    server.on("/api/iq/status", HTTP_GET, [this]() { handleApiStatus(); });
}

void IqModule::handlePanel() {
    if (!server_) return;
    WebSend::htmlP(*server_, PANEL_HTML);
}

void IqModule::handleScript() {
    if (!server_) return;
    WebSend::jsP(*server_, PANEL_JS);
}

void IqModule::handleApiStatus() {
    if (!server_) return;
    String body = "{";
    body += "\"module\":\"iq\",";
    body += "\"enabled\":true,";
    body += "\"targetSupported\":";
    body += ESPHUB_IQ_TARGET_SUPPORTED ? "true" : "false";
    body += ",\"capturing\":";
    body += capturing_ ? "true" : "false";
    body += ",\"phase\":\"1-build\",";
    body += "\"begun\":";
    body += begun_ ? "true" : "false";
    body += ",\"fw\":\"";
    body += FW_VERSION;
    body += "\"}";
    server_->sendHeader(F("Access-Control-Allow-Origin"), F("*"));
    server_->send(200, F("application/json"), body);
}

#endif  // ESPHUB_ENABLE_IQ_MODULE
