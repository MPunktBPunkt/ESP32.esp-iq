#pragma once

/**
 * @file WebUi.h
 * @brief Embedded status/SSE/OTA web server.
 *
 * Base repository (keep when forking/copying):
 * https://github.com/MPunktBPunkt/ESP32.esp-hub
 */

#include <Arduino.h>
#include <WiFi.h>
#include <WebServer.h>
#include <ESPmDNS.h>
#include "EspHubConfig.h"
#include "HardwareInfo.h"

class OtaService;
class ModuleManager;
class NetworkWifi;

/** WebServer whose socket writes give up instead of holding the loop. */
class BoundedWebServer : public WebServer {
public:
    explicit BoundedWebServer(int port);
protected:
    size_t _currentClientWrite(const char* b, size_t l) override;
    size_t _currentClientWrite_P(PGM_P b, size_t l) override;
};

/**
 * @brief Status/OTA SPA (gzip PROGMEM from web/index.html), SSE, APIs.
 */
class WebUi {
public:
    void setHardware(const HardwareInfo* hw) { hw_ = hw; }
    void setOta(OtaService* ota) { ota_ = ota; }
    void setModules(ModuleManager* modules) { modules_ = modules; }
    void setNetworkWifi(NetworkWifi* net) { net_ = net; }

    void begin(const String& deviceName, const String& hubHost, int hubPort,
               unsigned long heartbeatIntervalMs);
    void updateConfig(const String& deviceName, const String& hubHost, int hubPort,
                      unsigned long heartbeatIntervalMs);
    void handleClient();
    void pushSseIfDue(unsigned long nowMs);

    /** @brief Pump the active instance (used as OTA yield). */
    static void pumpActiveClient();

    /** Drop port 80 before the station driver is destroyed. */
    static void suspend();
    /** Bind port 80 again. Does not register routes a second time. */
    static void listenAgain();

    WebServer& server() { return webServer_; }

    String buildStatusJson() const;

private:
    void registerRoutes();
    void handleRoot();
    void handleStatus();
    void handleEvents();
    void handleOtaPage();
    void handleOtaUpload();
    void handleOtaUploadFinish();
    void handleWifiExtraGet();
    void handleWifiExtraPut();
    void handleNotFound();
    void sseSend(const String& data);

    BoundedWebServer webServer_{80};
    WiFiClient sseClient_;
    const HardwareInfo* hw_ = nullptr;
    OtaService* ota_ = nullptr;
    ModuleManager* modules_ = nullptr;
    NetworkWifi* net_ = nullptr;

    String deviceName_ = DEVICE_NAME;
    String hubHost_ = HUB_HOST;
    int hubPort_ = HUB_PORT;
    unsigned long heartbeatIntervalMs_ = (unsigned long)DEFAULT_INTERVAL_S * 1000UL;
    unsigned long lastSseSend_ = 0;

    static WebUi* active_;
};
