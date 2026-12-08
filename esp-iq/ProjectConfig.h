#pragma once

/**
 * @file ProjectConfig.h
 * @brief User-editable device/hub/timeout configuration macros.
 *
 * Repository: https://github.com/MPunktBPunkt/ESP32.esp-iq
 * Base: esp-hub-base 1.12.0 @ 82019757887ecc982de0af0debc51fc22c78f8c9
 *       (https://github.com/MPunktBPunkt/ESP32.esp-hub)
 */

#ifndef DEVICE_NAME
#define DEVICE_NAME            "ESP32.esp-iq"
#endif
#ifndef FW_VERSION
#define FW_VERSION             "0.4.2"
#endif

/**
 * IQ feature gate (Phase 1).
 * Override at compile time: -DESPHUB_ENABLE_IQ_MODULE=0|1
 */
#ifndef ESPHUB_ENABLE_IQ_MODULE
#define ESPHUB_ENABLE_IQ_MODULE 1
#endif

/**
 * Lab serial commands (PLLPROBE, PLLCAP, PLLHOLD, PLLTRACE, PLLSTATE,
 * CAP16NW, CADENCE, SENTINEL). Default off. The product image exposes the RX
 * contract and IQ10 playback, not these lab commands. Capture, pack,
 * and IQTX do not use this switch.
 */
#ifndef ESPHUB_IQ_LAB
#define ESPHUB_IQ_LAB 0
#endif

#ifndef ESPHUB_ENABLE_EXAMPLE_MODULE
#define ESPHUB_ENABLE_EXAMPLE_MODULE 0
#endif
#ifndef ESPHUB_ENABLE_TEST_MODULE
#define ESPHUB_ENABLE_TEST_MODULE 0
#endif

#ifndef HUB_HOST
#define HUB_HOST               "192.168.178.113"
#endif
#ifndef HUB_PORT
#define HUB_PORT               8093
#endif
#ifndef WIFI_AP_NAME
#define WIFI_AP_NAME           "ESP-IQ-Setup"
#endif
#ifndef WIFI_PORTAL_TIMEOUT_S
#define WIFI_PORTAL_TIMEOUT_S  180
#endif
#ifndef DEFAULT_INTERVAL_S
#define DEFAULT_INTERVAL_S     30
#endif
#ifndef WATCHDOG_TIMEOUT_S
#define WATCHDOG_TIMEOUT_S     300
#endif
#ifndef PROGRESS_TIMEOUT_S
#define PROGRESS_TIMEOUT_S     WATCHDOG_TIMEOUT_S
#endif
#ifndef RESET_BUTTON_PIN
#define RESET_BUTTON_PIN       0
#endif
#ifndef RESET_HOLD_SEC
#define RESET_HOLD_SEC         3
#endif

/**
 * IQ capture target gate (informational for Phase 1 status).
 * Classic ESP32 remains unsupported for capture (Phase 0 decision).
 *
 * Prefer ARDUINO_ESP32S3_DEV (-D from FQBN) because ProjectConfig may be
 * included before sdkconfig.h; `#if defined(CONFIG_IDF_TARGET_ESP32S3)` is
 * insufficient (macro may exist as 0 on other targets / be absent early).
 */
#if defined(ARDUINO_ESP32S3_DEV) || (defined(CONFIG_IDF_TARGET_ESP32S3) && CONFIG_IDF_TARGET_ESP32S3)
#define ESPHUB_IQ_TARGET_SUPPORTED 1
#else
#define ESPHUB_IQ_TARGET_SUPPORTED 0
#endif
