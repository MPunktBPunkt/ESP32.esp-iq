/**
 * @file EventCounters.cpp
 * @brief Runtime event counters and WiFi status export.
 *
 * Base repository (keep when forking/copying):
 * https://github.com/MPunktBPunkt/ESP32.esp-hub
 */

#include "EventCounters.h"

#include <WiFi.h>

bool EventCounters::haveWifiSample_ = false;
bool EventCounters::wasConnected_ = false;
int EventCounters::lastStatus_ = WL_IDLE_STATUS;

uint32_t EventCounters::hbOk_ = 0;
uint32_t EventCounters::hbFail_ = 0;
uint32_t EventCounters::wifiLost_ = 0;
uint32_t EventCounters::wifiReconnect_ = 0;
uint32_t EventCounters::otaAttempts_ = 0;
uint32_t EventCounters::wdtFire_ = 0;

const char* EventCounters::statusName(int st) {
    switch (st) {
        case WL_IDLE_STATUS: return "idle";
        case WL_NO_SSID_AVAIL: return "no_ssid";
        case WL_SCAN_COMPLETED: return "scan";
        case WL_CONNECTED: return "connected";
        case WL_CONNECT_FAILED: return "connect_fail";
        case WL_CONNECTION_LOST: return "lost";
        case WL_DISCONNECTED: return "disconnected";
        default: return "unknown";
    }
}

EventCounters::WifiEdge EventCounters::pollWifi() {
    const int st = WiFi.status();
    const bool connected = (st == WL_CONNECTED);
    lastStatus_ = st;

    if (!haveWifiSample_) {
        haveWifiSample_ = true;
        wasConnected_ = connected;
        return WifiEdge::None;
    }

    WifiEdge edge = WifiEdge::None;
    if (wasConnected_ && !connected) {
        if (wifiLost_ < 0xFFFFFFFFu) wifiLost_++;
        edge = WifiEdge::Lost;
    } else if (!wasConnected_ && connected) {
        if (wifiReconnect_ < 0xFFFFFFFFu) wifiReconnect_++;
        edge = WifiEdge::Reconnected;
    }
    wasConnected_ = connected;
    return edge;
}

const char* EventCounters::wifiStatus() { return statusName(lastStatus_); }

void EventCounters::noteHbOk() {
    if (hbOk_ < 0xFFFFFFFFu) hbOk_++;
}

void EventCounters::noteHbFail() {
    if (hbFail_ < 0xFFFFFFFFu) hbFail_++;
}

void EventCounters::noteOtaAttempt() {
    if (otaAttempts_ < 0xFFFFFFFFu) otaAttempts_++;
}

void EventCounters::noteWdtFire() {
    if (wdtFire_ < 0xFFFFFFFFu) wdtFire_++;
}

void EventCounters::appendStatusFields(String& json) {
    // Refresh status string even if pollWifi was not called this tick.
    lastStatus_ = WiFi.status();
    json += ",\"wifiStatus\":\"";
    json += statusName(lastStatus_);
    json += "\",\"wifiLost\":";
    json += String(wifiLost_);
    json += ",\"wifiReconnect\":";
    json += String(wifiReconnect_);
    json += ",\"hbOk\":";
    json += String(hbOk_);
    json += ",\"hbFail\":";
    json += String(hbFail_);
    json += ",\"otaAttempts\":";
    json += String(otaAttempts_);
    json += ",\"wdtFire\":";
    json += String(wdtFire_);
}
