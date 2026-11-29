#pragma once

/**
 * @file UiTab.h
 * @brief Compile-time tab descriptor for optional BaseModules (D-022).
 *
 * Base repository (keep when forking/copying):
 * https://github.com/MPunktBPunkt/ESP32.esp-hub
 *
 * Modules own their panel HTML/JS (served via registerRoutes).
 * Base shell only discovers tabs through /api/ui/tabs.
 */

#include <Arduino.h>

/**
 * @brief One SPA tab contributed by a module.
 *
 * Strings must be PROGMEM/static literals — no heap copies.
 * Panel URL defaults to "/ui/tab/<id>" and "/ui/tab/<id>.js" if null.
 */
struct UiTab {
    const char* id = nullptr;     // e.g. "wg" — also used in data-tab / panel id
    const char* title = nullptr;  // button label
    uint16_t order = 100;         // lower = earlier; core status=0, ota=1000
    const char* panelPath = nullptr;  // optional override; nullptr → /ui/tab/<id>
    const char* scriptPath = nullptr; // optional override; nullptr → /ui/tab/<id>.js
};
