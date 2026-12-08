#pragma once

/**
 * @file IqRemoteTcp.h
 * @brief Minimal IQTX TCP server: serve completed CAP16 bursts over WiFi.
 *
 * Capture physics stay independent of the network. After dump, WiFi is
 * restarted by the adapter; clients reconnect and use LAST to fetch the
 * finished buffer. No continuous IQ streaming. No HTTP bulk IQ.
 */

#include "IqCaptureController.h"

#include <WiFi.h>

class IqRemoteTcp {
public:
    static constexpr uint16_t kDefaultPort = 8745;

    void begin(IqCaptureController* ctrl, uint16_t port = kDefaultPort);
    void loop();
    /** Close the listen socket before the station driver is destroyed. */
    void suspend();
    static void suspendLive();

    uint16_t port() const { return port_; }
    bool listening() const { return listening_; }
    uint32_t framesSent() const { return framesSent_; }
    uint32_t rejects() const { return rejects_; }

private:
    void ensureListening();
    void handleClient(WiFiClient& client);
    bool sendIqtx(WiFiClient& client, const IqCaptureResult& r);
    void sendErr(WiFiClient& client, const char* code);

    IqCaptureController* ctrl_ = nullptr;
    WiFiServer server_{kDefaultPort};
    uint16_t port_ = kDefaultPort;
    bool begun_ = false;
    bool listening_ = false;
    uint32_t framesSent_ = 0;
    uint32_t rejects_ = 0;
    wl_status_t lastWifi_ = WL_IDLE_STATUS;
};
