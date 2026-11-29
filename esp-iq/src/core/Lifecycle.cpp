/**
 * @file Lifecycle.cpp
 * @brief SystemState transitions and status fields.
 *
 * Base repository (keep when forking/copying):
 * https://github.com/MPunktBPunkt/ESP32.esp-hub
 */

#include "Lifecycle.h"
#include "DiagLog.h"

SystemState Lifecycle::state_ = SystemState::Boot;
uint32_t Lifecycle::sinceMs_ = 0;
Lifecycle::AllowOtaFn Lifecycle::allowOtaFn_ = nullptr;

const char* Lifecycle::name(SystemState s) {
    switch (s) {
        case SystemState::Boot: return "boot";
        case SystemState::WifiConnecting: return "wifi_connecting";
        case SystemState::WifiPortal: return "wifi_portal";
        case SystemState::WifiUp: return "wifi_up";
        case SystemState::ServicesUp: return "services_up";
        case SystemState::Ready: return "ready";
        case SystemState::Ota: return "ota";
        case SystemState::Degraded: return "degraded";
        case SystemState::Recovering: return "recovering";
        default: return "unknown";
    }
}

void Lifecycle::begin() {
    allowOtaFn_ = nullptr;
    state_ = SystemState::Boot;
    sinceMs_ = millis();
    DiagLog::printf("[SYS] state=%s\n", name(state_));
}

uint32_t Lifecycle::msInState() { return millis() - sinceMs_; }

bool Lifecycle::set(SystemState next) {
    if (state_ == next) return false;
    const SystemState from = state_;
    state_ = next;
    sinceMs_ = millis();
    DiagLog::printf("[SYS] state=%s (from %s)\n", name(next), name(from));
    return true;
}

bool Lifecycle::allowOta() {
    if (!allowOtaFn_) return true;
    return allowOtaFn_();
}

void Lifecycle::appendStatusFields(String& json) {
    json += ",\"sysState\":\"";
    json += name(state_);
    json += "\",\"sysStateAgeMs\":";
    json += String(msInState());
}
