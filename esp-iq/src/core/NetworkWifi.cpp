/**
 * @file NetworkWifi.cpp
 * @brief WiFi setup, reconnect maintain, portal reset, optional extra STA.
 *
 * Base repository (keep when forking/copying):
 * https://github.com/MPunktBPunkt/ESP32.esp-hub
 */

#include "NetworkWifi.h"
#include "EventCounters.h"
#include "Lifecycle.h"
#include "PanicTail.h"
#include "Recovery.h"

void NetworkWifi::checkResetButton() {
    pinMode(RESET_BUTTON_PIN, INPUT_PULLUP);
    if (digitalRead(RESET_BUTTON_PIN) == HIGH) return;
    Serial.println("[RESET] Halte " + String(RESET_HOLD_SEC) + "s...");
    unsigned long t = millis();
    while (digitalRead(RESET_BUTTON_PIN) == LOW) {
        if (millis() - t > (unsigned long)RESET_HOLD_SEC * 1000UL) {
            Serial.println("[RESET] Geloescht! Neustart...");
            PanicTail::breadcrumb(PanicTail::ResetButton);
            wifiManager_.resetSettings();
            prefs_.begin("esphub", false);
            prefs_.clear();
            prefs_.end();
            Recovery::requestRestart(Recovery::WifiReset, "boot_button");
        }
        delay(100);
    }
}

void NetworkWifi::loadExtraNetwork() {
    prefs_.begin("esphub", true);
    extraSsid_ = prefs_.getString("wifi2_ssid", "");
    extraPass_ = prefs_.getString("wifi2_pass", "");
    prefs_.end();
}

void NetworkWifi::rebuildMulti() {
    wifiMulti_ = WiFiMulti();
    multiReady_ = false;
    const String ssid = wifiManager_.getWiFiSSID(true);
    const String pass = wifiManager_.getWiFiPass(true);
    if (ssid.length()) {
        wifiMulti_.addAP(ssid.c_str(), pass.c_str());
        multiReady_ = true;
    }
    if (extraSsid_.length()) {
        wifiMulti_.addAP(extraSsid_.c_str(), extraPass_.c_str());
        multiReady_ = true;
        Serial.println("[WiFi] extra STA: " + extraSsid_);
    }
}

bool NetworkWifi::setExtraNetwork(const String& ssid, const String& password) {
    String s = ssid;
    s.trim();
    if (s.length() > 32) return false;
    prefs_.begin("esphub", false);
    if (s.length() == 0) {
        prefs_.remove("wifi2_ssid");
        prefs_.remove("wifi2_pass");
        extraSsid_ = "";
        extraPass_ = "";
    } else {
        prefs_.putString("wifi2_ssid", s);
        prefs_.putString("wifi2_pass", password);
        extraSsid_ = s;
        extraPass_ = password;
    }
    prefs_.end();
    rebuildMulti();
    return true;
}

void NetworkWifi::begin(String& deviceName, String& hubHost, int& hubPort) {
    prefs_.begin("esphub", false);
    String sName = prefs_.getString("name", deviceName);
    String sHost = prefs_.getString("hub_host", hubHost);
    int    sPort = prefs_.getInt("hub_port", hubPort);
    prefs_.end();
    deviceName = sName;
    hubHost = sHost;
    hubPort = sPort;

    WiFiManagerParameter pName("name", "Geraetename", deviceName.c_str(), 32);
    WiFiManagerParameter pHost("hub_host", "ESP-Hub IP", hubHost.c_str(), 40);
    WiFiManagerParameter pPort("hub_port", "Port", String(hubPort).c_str(), 6);
    wifiManager_.addParameter(&pName);
    wifiManager_.addParameter(&pHost);
    wifiManager_.addParameter(&pPort);
    wifiManager_.setConfigPortalTimeout(WIFI_PORTAL_TIMEOUT_S);
    wifiManager_.setAPCallback([](WiFiManager*) {
        Serial.println("[WiFi] Portal: " WIFI_AP_NAME);
        Lifecycle::set(SystemState::WifiPortal);
    });
    if (!wifiManager_.autoConnect(WIFI_AP_NAME)) {
        Recovery::requestRestart(Recovery::WifiPortalTimeout, "autoConnect_fail");
    }

    prefs_.begin("esphub", false);
    prefs_.putString("name", String(pName.getValue()));
    prefs_.putString("hub_host", String(pHost.getValue()));
    prefs_.putInt("hub_port", String(pPort.getValue()).toInt());
    prefs_.end();
    deviceName = String(pName.getValue());
    hubHost = String(pHost.getValue());
    hubPort = String(pPort.getValue()).toInt();

    loadExtraNetwork();
    rebuildMulti();

    Serial.println("[WiFi] IP: " + WiFi.localIP().toString() +
                   " Name: " + deviceName + " Hub: " + hubHost + ":" + String(hubPort));
}

static bool s_holdReconnect;

void networkWifiHoldReconnect(bool hold) {
    s_holdReconnect = hold;
}

bool networkWifiReconnectHeld() {
    return s_holdReconnect;
}

void NetworkWifi::maintain() {
    if (s_holdReconnect) return;
    if (EventCounters::pollWifi() == EventCounters::WifiEdge::Lost) {
        PanicTail::breadcrumb(PanicTail::WifiLost);
    }
    if (WiFi.status() == WL_CONNECTED) return;

    if (Lifecycle::state() == SystemState::Ready) {
        Lifecycle::set(SystemState::Degraded);
    }

    const uint32_t now = millis();
    if (now - lastMultiAttemptMs_ < 5000UL) return;
    lastMultiAttemptMs_ = now;

    if (multiReady_) {
        // Bounded attempt — do not block the AppCore loop for tens of seconds.
        wifiMulti_.run(3000);
    } else {
        WiFi.reconnect();
    }
    EventCounters::pollWifi();
}
