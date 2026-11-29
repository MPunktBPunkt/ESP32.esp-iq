#pragma once

/**
 * @file EventCounters.h
 * @brief Lightweight runtime counters + WiFi status for /api/status.
 *
 * Base repository (keep when forking/copying):
 * https://github.com/MPunktBPunkt/ESP32.esp-hub
 */

#include <Arduino.h>

/**
 * @brief Boot-scoped counters for Hub/WLAN/OTA/WDT triage (additive status keys).
 *
 * Not persisted across reset — pair with PanicTail/Recovery for post-mortem.
 */
class EventCounters {
public:
    /** @brief WiFi edge observed by pollWifi(). */
    enum class WifiEdge : uint8_t { None = 0, Lost = 1, Reconnected = 2 };

    /**
     * @brief Snapshot WiFi.status(); bump lost/reconnect on edges.
     * @return Edge since previous sample (None on first call).
     */
    static WifiEdge pollWifi();

    static void noteHbOk();
    static void noteHbFail();
    static void noteOtaAttempt();
    static void noteWdtFire();

    /** @brief Stable name for WiFi.status() (e.g. connected, disconnected). */
    static const char* wifiStatus();

    static uint32_t hbOk() { return hbOk_; }
    static uint32_t hbFail() { return hbFail_; }
    static uint32_t wifiLost() { return wifiLost_; }
    static uint32_t wifiReconnect() { return wifiReconnect_; }
    static uint32_t otaAttempts() { return otaAttempts_; }
    static uint32_t wdtFire() { return wdtFire_; }

    /**
     * @brief Additive JSON: wifiStatus, wifiLost, wifiReconnect,
     *        hbOk, hbFail, otaAttempts, wdtFire.
     */
    static void appendStatusFields(String& json);

private:
    EventCounters() = delete;

    static const char* statusName(int st);

    static bool haveWifiSample_;
    static bool wasConnected_;
    static int lastStatus_;

    static uint32_t hbOk_;
    static uint32_t hbFail_;
    static uint32_t wifiLost_;
    static uint32_t wifiReconnect_;
    static uint32_t otaAttempts_;
    static uint32_t wdtFire_;
};
