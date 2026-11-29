/**
 * @file AppCore.cpp
 * @brief AppCore lifecycle implementation wiring core services.
 *
 * Base repository (keep when forking/copying):
 * https://github.com/MPunktBPunkt/ESP32.esp-hub
 */

#include "AppCore.h"
#include "BootContext.h"
#include "Checkpoint.h"
#include "CpuLoad.h"
#include "DiagLog.h"
#include "DiagSaved.h"
#include "EventCounters.h"
#include "Lifecycle.h"
#include "PanicTail.h"
#include "ProgressWatch.h"
#include "Recovery.h"

#include <ESPmDNS.h>
#include <WiFi.h>

void AppCore::begin() {
    Serial.begin(115200);
    delay(500);
    Serial.println("\n=== ESP-Hub v" FW_VERSION " ===");

    BootContext::begin();
    Lifecycle::begin();
    ProgressWatch::begin();
    CpuLoad::begin();

    hw_.probe();
    hw_.logToSerial();
    DiagSaved::persistBootSnapshot(&hw_);
    DiagLog::persist("hw", false);
    hub_.setHardware(&hw_);
    web_.setHardware(&hw_);
    web_.setOta(&ota_);
    web_.setModules(&modules_);
    web_.setNetworkWifi(&net_);

    net_.checkResetButton();

    Checkpoint::enter(Checkpoint::Wifi);
    Lifecycle::set(SystemState::WifiConnecting);
    net_.begin(deviceName_, hubHost_, hubPort_);
    Checkpoint::leave(Checkpoint::Wifi);
    Lifecycle::set(SystemState::WifiUp);
    PanicTail::breadcrumb(PanicTail::WifiUp);
    ProgressWatch::note(ProgressWatch::Idle);

    hub_.configure(deviceName_, hubHost_, hubPort_);

    String mdns = "esphub-" + WiFi.macAddress();
    mdns.replace(":", "");
    mdns.toUpperCase();
    mdns = "esphub-" + mdns.substring(6);
    if (MDNS.begin(mdns.c_str())) Serial.println("[mDNS] " + mdns + ".local");

    Checkpoint::enter(Checkpoint::Web);
    web_.begin(deviceName_, hubHost_, hubPort_, heartbeatIntervalMs_);
    Checkpoint::leave(Checkpoint::Web);
    PanicTail::breadcrumb(PanicTail::WebUp);
    Lifecycle::set(SystemState::ServicesUp);

    // Pump web clients during Hub OTA download so SSE/status stay observable.
    ota_.setYield(+[]() {
        // No capture — WebUi exposes a static pump from the live instance.
        WebUi::pumpActiveClient();
    });

    modules_.beginAll();

    lastSuccess_ = millis();
    EventCounters::pollWifi();
    Checkpoint::enter(Checkpoint::Hub);
    bool nameChanged = false;
    if (hub_.sendHeartbeat(deviceName_, lastSuccess_, heartbeatIntervalMs_, otaPending_, otaUrl_,
                           &nameChanged)) {
        Checkpoint::leave(Checkpoint::Hub);
        EventCounters::noteHbOk();
        PanicTail::breadcrumb(PanicTail::HubOk);
        ProgressWatch::note(ProgressWatch::Heartbeat);
    } else {
        Checkpoint::leave(Checkpoint::Hub);
        EventCounters::noteHbFail();
    }
    ProgressWatch::note(ProgressWatch::Idle);
    web_.updateConfig(deviceName_, hubHost_, hubPort_, heartbeatIntervalMs_);
    lastHeartbeat_ = millis();
    Lifecycle::set(SystemState::Ready);
}

void AppCore::loop() {
    web_.handleClient();
    modules_.loopAll();
    unsigned long now = millis();
    ProgressWatch::note(ProgressWatch::Idle);
    web_.pushSseIfDue(now);

    if (now - lastHeartbeat_ >= heartbeatIntervalMs_) {
        lastHeartbeat_ = now;
        Checkpoint::enter(Checkpoint::Hub);
        bool nameChanged = false;
        if (hub_.sendHeartbeat(deviceName_, lastSuccess_, heartbeatIntervalMs_, otaPending_, otaUrl_,
                               &nameChanged)) {
            Checkpoint::leave(Checkpoint::Hub);
            EventCounters::noteHbOk();
            PanicTail::breadcrumb(PanicTail::HubOk);
            ProgressWatch::note(ProgressWatch::Heartbeat);
        } else {
            Checkpoint::leave(Checkpoint::Hub);
            EventCounters::noteHbFail();
        }
        web_.updateConfig(deviceName_, hubHost_, hubPort_, heartbeatIntervalMs_);
    }

    if (otaPending_) {
        if (!Lifecycle::allowOta()) {
            // Defer Hub OTA until the project policy allows it (keep URL).
            static unsigned long lastDenyLogMs = 0;
            if (now - lastDenyLogMs > 10000UL) {
                lastDenyLogMs = now;
                DiagLog::printf("[OTA] deferred sysState=%s\n",
                                Lifecycle::name(Lifecycle::state()));
            }
        } else {
            otaPending_ = false;
            Checkpoint::enter(Checkpoint::Ota);
            Lifecycle::set(SystemState::Ota);
            ota_.scheduleUrl(otaUrl_);
            otaUrl_ = "";
            ota_.poll();  // blocking; success restarts via Recovery
            Checkpoint::leave(Checkpoint::Ota);
            if (Lifecycle::state() == SystemState::Ota) {
                Lifecycle::set(WiFi.status() == WL_CONNECTED ? SystemState::Ready
                                                             : SystemState::Degraded);
            }
        }
    }

    // Re-sample millis after heartbeat/OTA: lastSuccess_/ProgressWatch notes use
    // live millis(); comparing against a stale loop-start `now` underflows and
    // falsely trips WDT (~30s after boot, right after the first periodic HB).
    now = millis();
    ProgressWatch::evaluate(now);

#if WATCHDOG_TIMEOUT_S > 0
    // D-010 / M11: legacy WDT retained until ProgressWatch is field-proven.
    // While OTA is active, do not trip — download can exceed the heartbeat window.
    if (!ota_.active() &&
        now - lastSuccess_ > (unsigned long)WATCHDOG_TIMEOUT_S * 1000UL) {
        Serial.println("[WDT] Neustart");
        DiagLog::printf("[WDT] legacy fire age_s=%lu prog_hb_stalled=%d\n",
                        (unsigned long)((now - lastSuccess_) / 1000UL),
                        ProgressWatch::stalled(ProgressWatch::Heartbeat, now) ? 1 : 0);
        EventCounters::noteWdtFire();
        PanicTail::breadcrumb(PanicTail::WdtFire);
        Recovery::requestRestart(Recovery::LegacyWatchdog, "heartbeat_timeout");
    }
#endif

    net_.maintain();

    // Coarse WiFi health after services are up (not during Boot/OTA/Recovering).
    if (Lifecycle::state() == SystemState::Ready && WiFi.status() != WL_CONNECTED) {
        Lifecycle::set(SystemState::Degraded);
    } else if (Lifecycle::state() == SystemState::Degraded && WiFi.status() == WL_CONNECTED) {
        Lifecycle::set(SystemState::Ready);
    }

    CpuLoad::poll();
    delay(10);
}
