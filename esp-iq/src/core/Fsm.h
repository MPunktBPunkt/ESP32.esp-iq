#pragma once

/**
 * @file Fsm.h
 * @brief Lightweight idempotent state-machine helper for project FSMs (D-021).
 *
 * Base repository (keep when forking/copying):
 * https://github.com/MPunktBPunkt/ESP32.esp-hub
 */

#include <Arduino.h>
#include "DiagLog.h"

/**
 * @brief Tiny FSM holder: idempotent set(), age, and DiagLog on transition.
 *
 * Use for domain machines (BLE link, workout, MSC phase, …). Keep domain
 * enums in the project module; do not put them into SystemState / Lifecycle.
 *
 * @tparam E  Enum (prefer enum class : uint8_t).
 */
template <typename E>
struct Fsm {
    E state{};
    uint32_t sinceMs = 0;

    /**
     * @brief Initialize without logging (call from begin()).
     * @param initial  Starting state.
     * @param nowMs    Timestamp; 0 uses millis().
     */
    void begin(E initial, uint32_t nowMs = 0) {
        state = initial;
        sinceMs = nowMs ? nowMs : millis();
    }

    /**
     * @brief Transition if different; log via DiagLog.
     * @param next    Target state.
     * @param nameFn  Maps state to a stable C-string (never null-return).
     * @param tag     Log tag, e.g. "BLE" → `[BLE] state=ready`.
     * @return true if the state changed.
     */
    bool set(E next, const char* (*nameFn)(E), const char* tag) {
        if (state == next) return false;
        state = next;
        sinceMs = millis();
        DiagLog::printf("[%s] state=%s\n", tag ? tag : "FSM",
                        (nameFn && nameFn(next)) ? nameFn(next) : "?");
        return true;
    }

    /** @brief Milliseconds spent in the current state. */
    uint32_t ageMs() const { return millis() - sinceMs; }
};
