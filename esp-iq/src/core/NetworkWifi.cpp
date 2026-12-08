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

#include <ESPmDNS.h>
#include <WiFi.h>

#include <esp_netif.h>
#include <esp_wifi.h>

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

static NetworkWifi* s_live;
static bool s_holdReconnect;
static char s_restoreErr[144];

static const char* restoreFail(unsigned ssidLen) {
    wifi_ap_record_t ap = {};
    const int haveAp = esp_wifi_sta_get_ap_info(&ap) == ESP_OK;
    esp_netif_ip_info_t info = {};
    esp_netif_t* netif = esp_netif_get_handle_from_ifkey("WIFI_STA_DEF");
    uint32_t addr = 0;
    esp_netif_dhcp_status_t dhcp = ESP_NETIF_DHCP_INIT;
    if (netif) {
        if (esp_netif_get_ip_info(netif, &info) == ESP_OK) addr = info.ip.addr;
        (void)esp_netif_dhcpc_get_status(netif, &dhcp);
    }
    const IPAddress lip = WiFi.localIP();
    snprintf(s_restoreErr, sizeof(s_restoreErr),
             "wifi_restore sta=%d mode=%d ap=%d dhcp=%d ip=%u.%u.%u.%u lip=%u.%u.%u.%u ssid=%u",
             (int)WiFi.status(), (int)WiFi.getMode(), haveAp, (int)dhcp, (unsigned)(addr & 255u),
             (unsigned)((addr >> 8) & 255u), (unsigned)((addr >> 16) & 255u),
             (unsigned)((addr >> 24) & 255u), (unsigned)lip[0], (unsigned)lip[1],
             (unsigned)lip[2], (unsigned)lip[3], ssidLen);
    return s_restoreErr;
}

void NetworkWifi::announceMdns() {
    String mdns = "esphub-" + WiFi.macAddress();
    mdns.replace(":", "");
    mdns.toUpperCase();
    if (mdns.length() <= 6) return;
    mdns = "esphub-" + mdns.substring(6);
    MDNS.end();
    if (MDNS.begin(mdns.c_str())) {
        Serial.println("[mDNS] " + mdns + ".local");
    }
}

bool NetworkWifi::restoreSta(const char** err) {
    if (WiFi.status() == WL_CONNECTED && WiFi.localIP() != IPAddress(0, 0, 0, 0)) {
        (void)WiFi.setSleep(false);
        s_holdReconnect = false;
        announceMdns();
        *err = "ok";
        return true;
    }
    /* WiFi.mode(WIFI_OFF) deinits the driver and destroys the STA netif.
     * WiFi.begin() with no arguments only calls esp_wifi_connect() on the
     * driver config, which is empty after that deinit, so status stays IDLE.
     * Boot connects with the SSID and password WiFiManager stored. */
    if (!savedSsid_.length()) {
        *err = restoreFail(0);
        return false;
    }
    if (!WiFi.mode(WIFI_STA)) {
        *err = restoreFail(savedSsid_.length());
        return false;
    }
    delay(500);
    /* Default modem sleep drops the first data frames while the heap is tight. */
    (void)WiFi.setSleep(false);
    WiFi.persistent(true);
    WiFi.begin(savedSsid_.c_str(), savedPass_.c_str());
    WiFi.persistent(false);
    (void)WiFi.setSleep(false);
    esp_netif_t* netif = esp_netif_get_handle_from_ifkey("WIFI_STA_DEF");
    if (netif) {
        esp_netif_dhcp_status_t dhcp = ESP_NETIF_DHCP_INIT;
        if (esp_netif_dhcpc_get_status(netif, &dhcp) != ESP_OK || dhcp != ESP_NETIF_DHCP_STARTED) {
            (void)esp_netif_dhcpc_start(netif);
        }
    }
    const uint32_t t0 = millis();
    while ((WiFi.status() != WL_CONNECTED || WiFi.localIP() == IPAddress(0, 0, 0, 0)) &&
           (millis() - t0) < 15000UL) {
        delay(50);
    }
    if (WiFi.status() != WL_CONNECTED || WiFi.localIP() == IPAddress(0, 0, 0, 0)) {
        *err = restoreFail(savedSsid_.length());
        return false;
    }
    s_holdReconnect = false;
    announceMdns();
    *err = "ok";
    return true;
}

bool networkWifiRestoreSta(const char** err) {
    if (!s_live) {
        *err = "wifi_restore";
        return false;
    }
    return s_live->restoreSta(err);
}

void NetworkWifi::begin(String& deviceName, String& hubHost, int& hubPort) {
    s_live = this;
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
    (void)WiFi.setSleep(false);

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
    savedSsid_ = wifiManager_.getWiFiSSID(true);
    savedPass_ = wifiManager_.getWiFiPass(true);

    Serial.println("[WiFi] IP: " + WiFi.localIP().toString() +
                   " Name: " + deviceName + " Hub: " + hubHost + ":" + String(hubPort));
}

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
