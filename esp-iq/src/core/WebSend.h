#pragma once

/**
 * @file WebSend.h
 * @brief Tiny helpers to send PROGMEM HTML/JS (plain or gzip) from modules.
 *
 * Base repository (keep when forking/copying):
 * https://github.com/MPunktBPunkt/ESP32.esp-hub
 */

#include <Arduino.h>
#include <WebServer.h>

namespace WebSend {

/** @brief Send a PROGMEM C-string as text/html (no gzip). */
inline void htmlP(WebServer& server, PGM_P html) {
    server.sendHeader(F("Cache-Control"), F("no-store"));
    server.send_P(200, "text/html", html);
}

/** @brief Send a PROGMEM C-string as application/javascript. */
inline void jsP(WebServer& server, PGM_P js) {
    server.sendHeader(F("Cache-Control"), F("no-store"));
    server.send_P(200, "application/javascript", js);
}

/** @brief Send gzip bytes from PROGMEM with Content-Encoding. */
inline void gzipP(WebServer& server, const char* contentType, const uint8_t* data, size_t len) {
    server.sendHeader(F("Content-Encoding"), F("gzip"));
    server.sendHeader(F("Cache-Control"), F("no-store"));
    server.send_P(200, contentType, (PGM_P)data, len);
}

}  // namespace WebSend
