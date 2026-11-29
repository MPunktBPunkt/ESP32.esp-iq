#pragma once

/**
 * @file Lifecycle.h
 * @brief Coarse application system state (D-004 / D-005 / D-021).
 *
 * Base repository (keep when forking/copying):
 * https://github.com/MPunktBPunkt/ESP32.esp-hub
 *
 * Distinct from Checkpoint (crash where), ProgressWatch (stall), and
 * operation FSMs such as OtaService::State. Domain FSMs use Fsm<>.
 */

#include <Arduino.h>

/**
 * @brief Shared readiness states for every hub firmware.
 *
 * Project-specific graphs (BLE, A2DP, MSC, …) stay local; gate OTA via
 * setAllowOta() instead of extending this enum with domain values.
 */
enum class SystemState : uint8_t {
    Boot = 0,
    WifiConnecting = 1,
    WifiPortal = 2,
    WifiUp = 3,
    ServicesUp = 4,
    Ready = 5,
    Ota = 6,
    Degraded = 7,
    Recovering = 8,
};

/**
 * @brief Observable system lifecycle driven by AppCore / NetworkWifi / OTA.
 */
class Lifecycle {
public:
    /** @brief Optional OTA policy; return false to defer Hub OTA. Default: allow. */
    using AllowOtaFn = bool (*)();

    /** @brief Set Boot and clear policy hook (call once early in AppCore::begin). */
    static void begin();

    /** @brief Current system state. */
    static SystemState state() { return state_; }

    /** @brief Stable name for logs / JSON. */
    static const char* name(SystemState s);

    /** @brief Milliseconds in the current state. */
    static uint32_t msInState();

    /**
     * @brief Idempotent transition with DiagLog line.
     * @param next  Target state.
     * @return true if the state changed.
     */
    static bool set(SystemState next);

    /** @brief True unless a project hook returns false. */
    static bool allowOta();

    /**
     * @brief Install OTA gate (e.g. reject while streaming).
     * @param fn  Hook or nullptr for always-allow.
     */
    static void setAllowOta(AllowOtaFn fn) { allowOtaFn_ = fn; }

    /**
     * @brief Additive /api/status fields: sysState, sysStateAgeMs.
     * @param[in,out] json Status JSON buffer.
     */
    static void appendStatusFields(String& json);

private:
    static SystemState state_;
    static uint32_t sinceMs_;
    static AllowOtaFn allowOtaFn_;
};
