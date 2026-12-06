/**
 * @file IqModule.cpp
 */

#include "../core/EspHubConfig.h"

#if ESPHUB_ENABLE_IQ_MODULE

#include "IqModule.h"
#include "IqSerialLab.h"
#include "../core/DiagLog.h"

static const char PANEL_HTML[] PROGMEM =
    "<div class=\"card\"><h3>IQ Module</h3>"
    "<p>Phase 5 — CAP16 snapshot + remote IQTX TCP (no bulk HTTP IQ).</p>"
    "<table>"
    "<tr><td>Supported</td><td id=\"iq-tgt\">-</td></tr>"
    "<tr><td>Last CRC</td><td class=\"mono\" id=\"iq-crc\">-</td></tr>"
    "<tr><td>Valid</td><td id=\"iq-ok\">-</td></tr>"
    "<tr><td>Samples</td><td id=\"iq-n\">-</td></tr>"
    "<tr><td>Error</td><td id=\"iq-err\">-</td></tr>"
    "</table>"
    "<div class=\"btnrow\"><button type=\"button\" class=\"btn row\" id=\"iq-cap\">Capture"
    "</button></div>"
    "<div class=\"msg\" id=\"iq-msg\"></div></div>";

static const char PANEL_JS[] PROGMEM =
    "(function(){"
    "window.__esphubTabHooks=window.__esphubTabHooks||{};"
    "window.__esphubTabHooks.iq={"
    "onStatus:function(s){"
    "var set=function(id,v){var e=document.getElementById(id); if(e) e.textContent=v;};"
    "set('iq-tgt',s.iqTargetSupported?'YES':'NO');"
    "set('iq-crc',s.iqCrc||'-');"
    "set('iq-ok',s.iqCrcValid?'YES':'NO');"
    "set('iq-n',(s.iqSamples!=null)?s.iqSamples:'-');"
    "set('iq-err',s.iqError||'-');"
    "}"
    "};"
    "var b=document.getElementById('iq-cap');"
    "if(b) b.onclick=function(){"
    "fetch('/api/iq/capture',{method:'POST'}).then(function(r){return r.json();})"
    ".then(function(j){var m=document.getElementById('iq-msg');"
    "if(m) m.textContent=j.ok?('CRC '+j.crc+' valid'):('ERR '+j.error);});"
    "};"
    "})();";

void IqModule::begin() {
    begun_ = true;
    ctrl_.begin();
    IqSerialLab::begin(&ctrl_);
    remote_.begin(&ctrl_, IqRemoteTcp::kDefaultPort);
    DiagLog::printf("[IQ] module enabled\n");
    DiagLog::printf("[IQ] module initialized (phase5, CAP16+IQTX)\n");
    DiagLog::printf("[IQ] targetSupported=%d\n", ESPHUB_IQ_TARGET_SUPPORTED ? 1 : 0);
}

void IqModule::loop() {
    IqSerialLab::loop();
    remote_.loop();
}

void IqModule::appendStatusJson(String& json) {
    const IqCaptureResult& r = ctrl_.last();
    char crcHex[12];
    snprintf(crcHex, sizeof(crcHex), "%08lx", (unsigned long)r.crc32);
    json += ",\"iqEnabled\":true";
    json += ",\"iqTargetSupported\":";
    json += ctrl_.supported() ? "true" : "false";
    json += ",\"iqCapturing\":";
    json += ctrl_.busy() ? "true" : "false";
    json += ",\"iqPhase\":\"5-remote-iqtx\"";
    json += ",\"iqBegun\":";
    json += begun_ ? "true" : "false";
    json += ",\"iqSamples\":";
    json += String(r.samples);
    json += ",\"iqCrc\":\"";
    json += crcHex;
    json += "\",\"iqCrcValid\":";
    json += r.crcValid ? "true" : "false";
    json += ",\"iqError\":\"";
    json += iqErrorName(r.error);
    json += "\",\"iqCaptureId\":";
    json += String(r.captureId);
    json += ",\"iqPin\":\"";
    json += EspSdrCaptureAdapter::upstreamPin();
    json += "\",\"iqRemoteTcpPort\":";
    json += String(remote_.port());
    json += ",\"iqRemoteListening\":";
    json += remote_.listening() ? "true" : "false";
    json += ",\"iqRemoteFramesSent\":";
    json += String(remote_.framesSent());
}

void IqModule::registerRoutes(WebServer& server) {
    server_ = &server;
    server.on("/ui/tab/iq", HTTP_GET, [this]() { handlePanel(); });
    server.on("/ui/tab/iq.js", HTTP_GET, [this]() { handleScript(); });
    server.on("/api/iq/status", HTTP_GET, [this]() { handleApiStatus(); });
    server.on("/api/iq/capture", HTTP_POST, [this]() { handleApiCapture(); });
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
    const IqCaptureResult& r = ctrl_.last();
    const IqCaptureConfig& c = ctrl_.config();
    char crcHex[12];
    snprintf(crcHex, sizeof(crcHex), "%08lx", (unsigned long)r.crc32);
    String body = "{";
    body += "\"module\":\"iq\",";
    body += "\"enabled\":true,";
    body += "\"targetSupported\":";
    body += ctrl_.supported() ? "true" : "false";
    body += ",\"phase\":\"5-remote-iqtx\",";
    body += "\"begun\":";
    body += begun_ ? "true" : "false";
    body += ",\"cfgSamples\":";
    body += String(c.samples);
    body += ",\"cfgRate\":";
    body += String(c.rateCode);
    body += ",\"cfgFreqMhz\":";
    body += String(c.freqMhz);
    body += ",\"freqAbs\":\"UNKNOWN\"";
    body += ",\"triggerMode\":\"";
    body += ctrl_.productTriggerMode();
    body += "\",\"triggerSource\":\"";
    body += ctrl_.productTriggerSource();
    body += "\",\"triggerEval\":\"host\"";
    body += ",\"triggerThreshold\":";
    body += String(ctrl_.productTriggerThreshold());
    body += ",\"lastId\":";
    body += String(r.captureId);
    body += ",\"samples\":";
    body += String(r.samples);
    body += ",\"crc\":\"";
    body += crcHex;
    body += "\",\"crcValid\":";
    body += r.crcValid ? "true" : "false";
    body += ",\"durationUs\":";
    body += String(r.durationUs);
    body += ",\"error\":\"";
    body += iqErrorName(r.error);
    body += "\",\"pin\":\"";
    body += EspSdrCaptureAdapter::upstreamPin();
    body += "\",\"fw\":\"";
    body += FW_VERSION;
    body += "\",\"remoteTcpPort\":";
    body += String(remote_.port());
    body += ",\"remoteListening\":";
    body += remote_.listening() ? "true" : "false";
    body += ",\"remoteFramesSent\":";
    body += String(remote_.framesSent());
    body += ",\"remoteRejects\":";
    body += String(remote_.rejects());
    body += "}";
    server_->sendHeader(F("Access-Control-Allow-Origin"), F("*"));
    server_->send(200, F("application/json"), body);
}

void IqModule::handleApiCapture() {
    if (!server_) return;
    /* Metadata-only HTTP path — no bulk IQ over HTTP (Phase 0 REJECTED).
     * Uses the current IQ CFG. The button does not override rate or length. */
    IqCaptureError e = ctrl_.capture();
    const IqCaptureResult& r = ctrl_.last();
    char crcHex[12];
    snprintf(crcHex, sizeof(crcHex), "%08lx", (unsigned long)r.crc32);
    String body = "{";
    body += "\"ok\":";
    body += (e == IQ_OK && r.crcValid) ? "true" : "false";
    body += ",\"error\":\"";
    body += iqErrorName(e);
    body += "\",\"id\":";
    body += String(r.captureId);
    body += ",\"samples\":";
    body += String(r.samples);
    body += ",\"rate\":";
    body += String(r.rateCode);
    body += ",\"freqLabel\":";
    body += String(r.freqMhz);
    body += ",\"freqAbs\":\"UNKNOWN\"";
    body += ",\"crc\":\"";
    body += crcHex;
    body += "\",\"crcValid\":";
    body += r.crcValid ? "true" : "false";
    body += ",\"durationUs\":";
    body += String(r.durationUs);
    body += ",\"payloadBytes\":";
    body += String(r.payloadBytes);
    body += "}";
    server_->sendHeader(F("Access-Control-Allow-Origin"), F("*"));
    server_->send(e == IQ_OK ? 200 : 500, F("application/json"), body);
}

#endif  // ESPHUB_ENABLE_IQ_MODULE
