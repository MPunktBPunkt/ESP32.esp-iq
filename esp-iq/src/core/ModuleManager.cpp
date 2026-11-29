/**
 * @file ModuleManager.cpp
 * @brief ModuleManager registration and fan-out.
 *
 * Base repository (keep when forking/copying):
 * https://github.com/MPunktBPunkt/ESP32.esp-hub
 */

#include "ModuleManager.h"
#include "DiagLog.h"

bool ModuleManager::add(BaseModule* module) {
    if (!module || count_ >= kMaxModules) return false;
    modules_[count_++] = module;
    // May run before DiagLog::begin() — use Serial only here.
    Serial.printf("[MOD] register %s\n", module->name());
    return true;
}

void ModuleManager::beginAll() {
    for (uint8_t i = 0; i < count_; i++) {
        DiagLog::printf("[MOD] begin %s\n", modules_[i]->name());
        modules_[i]->begin();
    }
}

void ModuleManager::loopAll() {
    for (uint8_t i = 0; i < count_; i++) modules_[i]->loop();
}

void ModuleManager::registerRoutes(WebServer& server) {
    for (uint8_t i = 0; i < count_; i++) modules_[i]->registerRoutes(server);
}

void ModuleManager::appendStatusJson(String& json) const {
    if (count_ == 0) return;
    json += ",\"modules\":[";
    for (uint8_t i = 0; i < count_; i++) {
        if (i) json += ",";
        json += "\"";
        json += modules_[i]->name();
        json += "\"";
    }
    json += "]";
    for (uint8_t i = 0; i < count_; i++) modules_[i]->appendStatusJson(json);
}

String ModuleManager::buildUiTabsJson() const {
    UiTab tabs[kMaxModules];
    uint8_t n = 0;
    for (uint8_t i = 0; i < count_ && n < kMaxModules; i++) {
        UiTab t;
        if (!modules_[i]->uiTab(t) || !t.id || !t.title) continue;
        tabs[n++] = t;
    }
    // Insertion sort by order (tiny n).
    for (uint8_t i = 1; i < n; i++) {
        UiTab key = tabs[i];
        int j = (int)i - 1;
        while (j >= 0 && tabs[j].order > key.order) {
            tabs[j + 1] = tabs[j];
            j--;
        }
        tabs[j + 1] = key;
    }

    String j = "[";
    for (uint8_t i = 0; i < n; i++) {
        if (i) j += ",";
        j += "{\"id\":\"";
        j += tabs[i].id;
        j += "\",\"title\":\"";
        j += tabs[i].title;
        j += "\",\"order\":";
        j += String(tabs[i].order);
        j += ",\"panel\":\"";
        if (tabs[i].panelPath) {
            j += tabs[i].panelPath;
        } else {
            j += "/ui/tab/";
            j += tabs[i].id;
        }
        j += "\",\"script\":\"";
        if (tabs[i].scriptPath) {
            j += tabs[i].scriptPath;
        } else {
            j += "/ui/tab/";
            j += tabs[i].id;
            j += ".js";
        }
        j += "\"}";
    }
    j += "]";
    return j;
}
