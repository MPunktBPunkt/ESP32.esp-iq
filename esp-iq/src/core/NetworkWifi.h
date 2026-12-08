#pragma once

/**
 * @file NetworkWifi.h
 * @brief WiFiManager portal, NVS hub settings, BOOT reset gesture, extra STA.
 *
 * Base repository (keep when forking/copying):
 * https://github.com/MPunktBPunkt/ESP32.esp-hub
 */

#include <Arduino.h>
#include <Preferences.h>
#include <WiFiManager.h>
#include <WiFiMulti.h>
#include "EspHubConfig.h"

/**
 * @brief WiFiManager portal, NVS name/hub settings, and BOOT reset gesture.
 *
 * Optional second STA (e.g. travel hotspot) is stored in NVS and joined via
 * WiFiMulti without replacing the primary WiFiManager credentials.
 */
/** While set, maintain() does not reconnect. Playback needs the radio. */
void networkWifiHoldReconnect(bool hold);
bool networkWifiReconnectHeld();

/**
 * Bring the station back after a radio handoff.
 * Clears the hold only after the STA is associated.
 * A second call while already associated is a no-op success.
 */
bool networkWifiRestoreSta(const char** err);

class NetworkWifi {
public:
    void checkResetButton();
    void begin(String& deviceName, String& hubHost, int& hubPort);
    void maintain();  // reconnect helper (WiFiMulti when extra network set)
    bool restoreSta(const char** err);

    WiFiManager& manager() { return wifiManager_; }

    /** @brief Persist secondary STA; empty ssid clears. Password never exported. */
    bool setExtraNetwork(const String& ssid, const String& password);
    bool hasExtraNetwork() const { return extraSsid_.length() > 0; }
    String extraSsid() const { return extraSsid_; }

private:
    void loadExtraNetwork();
    void rebuildMulti();
    void announceMdns();

    Preferences prefs_;
    WiFiManager wifiManager_;
    WiFiMulti wifiMulti_;
    String extraSsid_;
    String extraPass_;
    String savedSsid_;
    String savedPass_;
    bool multiReady_ = false;
    uint32_t lastMultiAttemptMs_ = 0;
};
