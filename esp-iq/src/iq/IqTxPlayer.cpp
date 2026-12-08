#include "IqTxPlayer.h"

#include "tx/iq_tx.h"

#include "../core/NetworkWifi.h"
#include "../core/WebUi.h"
#include "IqRemoteTcp.h"

#include <ESPmDNS.h>
#include <WiFi.h>

#include <esp_heap_caps.h>
#include <esp_wifi.h>

#include <stdio.h>
#include <string.h>

enum IqRadioMode {
    IQ_RADIO_HUB = 0,
    IQ_RADIO_OWNED_KEEP,
    IQ_RADIO_OWNED_FREE,
    IQ_RADIO_PLAYING,
};

static char s_err[48];
static bool s_configured;
static bool s_released;
static bool s_inited;
static bool s_everStarted;
static IqRadioMode s_mode = IQ_RADIO_HUB;
static unsigned s_channel;
static uint32_t* s_words;
static size_t s_count;

static const char* ownerName() {
    if (s_inited) return "tx";
    if (s_released) return "released";
    return "hub";
}

static const char* stateName() {
    if (iqTxPlaybackRunning()) return "playing";
    if (s_everStarted) return "stopped";
    if (s_released) return "released";
    return "idle";
}

bool iqTxPlaybackRunning() {
    return s_inited && iq_tx_status().running;
}

void iqTxView(IqTxView* out) {
    out->configured = s_configured ? 1 : 0;
    out->loaded = s_count ? 1 : 0;
    out->running = iqTxPlaybackRunning() ? 1 : 0;
    out->released = s_released ? 1 : 0;
    out->channel = s_configured ? s_channel : 0;
    out->rateMsps = s_configured ? 40u : 0u;
    out->samples = s_count;
    out->state = stateName();
    out->radioOwner = ownerName();
}

bool iqTxConfig(unsigned channel, unsigned rateMsps, const char** err) {
    if (iqTxPlaybackRunning()) {
        *err = "busy";
        return false;
    }
    if (channel < 1 || channel > 13) {
        *err = "bad_channel";
        return false;
    }
    /* 80 is a library rate. A-2026-175 accepts only the measured 40. */
    if (rateMsps != 40) {
        *err = "bad_rate";
        return false;
    }
    s_channel = channel;
    s_configured = true;
    if (s_inited) {
        esp_err_t rc = iq_tx_set_channel(channel);
        if (rc != ESP_OK) {
            *err = "bad_channel";
            return false;
        }
        iq_tx_set_nco_clear(1);
    }
    *err = "ok";
    return true;
}

bool iqTxRelease(IqWifiPolicy policy, const char** err) {
    if (iqTxPlaybackRunning() || s_mode == IQ_RADIO_PLAYING) {
        *err = "busy";
        return false;
    }
    if (policy == IQ_WIFI_KEEP) {
        if (s_mode == IQ_RADIO_OWNED_FREE || networkWifiReconnectHeld()) {
            *err = "wifi_down";
            return false;
        }
        s_mode = IQ_RADIO_OWNED_KEEP;
        s_released = false;
        *err = "ok";
        return true;
    }
    if (s_mode == IQ_RADIO_OWNED_FREE && networkWifiReconnectHeld()) {
        s_released = true;
        *err = "ok";
        return true;
    }
    /* Listening sockets do not survive esp_wifi_deinit(). Close them first
     * or the next station start reboots while DHCP runs. */
    WebUi::suspend();
    IqRemoteTcp::suspendLive();
    MDNS.end();
    networkWifiHoldReconnect(true);
    WiFi.disconnect(false, false);
    if (!WiFi.mode(WIFI_OFF)) {
        (void)esp_wifi_stop();
        esp_err_t rc = esp_wifi_deinit();
        if (rc != ESP_OK && rc != ESP_ERR_WIFI_NOT_INIT) {
            if (WiFi.status() == WL_CONNECTED) {
                networkWifiHoldReconnect(false);
            }
            *err = "radio_busy";
            return false;
        }
    }
    s_mode = IQ_RADIO_OWNED_FREE;
    s_released = true;
    *err = "ok";
    return true;
}

bool iqTxStore(const uint32_t* words, size_t count, const char** err) {
    if (iqTxPlaybackRunning()) {
        *err = "busy";
        return false;
    }
    const iq_tx_caps_t* caps = iq_tx_capabilities();
    if (!words || count < 256 || count > caps->max_samples) {
        *err = "bad_samples";
        return false;
    }
    if (count % caps->loop_alignment_samples) {
        *err = "align";
        return false;
    }
    for (size_t i = 0; i < count; i++) {
        if (words[i] & 0xfff00000u) {
            *err = "format";
            return false;
        }
    }
    uint32_t* copy = (uint32_t*)heap_caps_malloc(count * sizeof(uint32_t), MALLOC_CAP_8BIT);
    if (!copy) {
        *err = "no_mem";
        return false;
    }
    memcpy(copy, words, count * sizeof(uint32_t));
    heap_caps_free(s_words);
    s_words = copy;
    s_count = count;
    *err = "ok";
    return true;
}

bool iqTxStart(bool captureBusy, const char** err) {
    if (captureBusy || iqTxPlaybackRunning()) {
        *err = "busy";
        return false;
    }
    if (!s_configured) {
        *err = "cfg";
        return false;
    }
    if (!s_count || !s_words) {
        *err = "load";
        return false;
    }
    if (s_mode == IQ_RADIO_OWNED_KEEP) {
        *err = "wifi_shared";
        return false;
    }
    if (s_mode != IQ_RADIO_OWNED_FREE && !s_inited) {
        *err = "radio_busy";
        return false;
    }
    if (!s_inited) {
        iq_tx_config_t cfg = {};
        cfg.channel = s_channel;
        cfg.rf_backoff_qdb = 0; /* library field, not a dBm command */
        esp_err_t rc = iq_tx_init(&cfg);
        if (rc != ESP_OK) {
            snprintf(s_err, sizeof(s_err), "init_%s_%x", iq_tx_last_init_step(), (unsigned)rc);
            *err = s_err;
            return false;
        }
        s_inited = true;
    }
    iq_tx_set_nco_clear(1);
    if (iq_tx_get_nco_clear() != 1) {
        *err = "init";
        return false;
    }
    if (iq_tx_set_channel(s_channel) != ESP_OK) {
        *err = "bad_channel";
        return false;
    }
    if (iq_tx_set_sample_rate(40000000u) != ESP_OK) {
        *err = "bad_rate";
        return false;
    }
    esp_err_t loaded = iq_tx_load(s_words, s_count);
    if (loaded != ESP_OK) {
        *err = loaded == ESP_ERR_INVALID_ARG ? "format" : "load";
        return false;
    }
    if (iq_tx_start_loop() != ESP_OK) {
        *err = "start";
        return false;
    }
    s_everStarted = true;
    s_mode = IQ_RADIO_PLAYING;
    *err = "ok";
    return true;
}

bool iqTxRestore(const char** err) {
    if (iqTxPlaybackRunning()) {
        if (iq_tx_stop() != ESP_OK) {
            *err = "stop";
            return false;
        }
    }
    if (s_inited) {
        if (iq_tx_deinit() != ESP_OK) {
            s_mode = IQ_RADIO_OWNED_FREE;
            s_released = true;
            *err = "wifi_restore";
            return false;
        }
        s_inited = false;
    }
    if (s_mode == IQ_RADIO_OWNED_KEEP && !networkWifiReconnectHeld()) {
        s_mode = IQ_RADIO_HUB;
        s_released = false;
        *err = "ok";
        return true;
    }
    if (!networkWifiRestoreSta(err)) {
        s_mode = IQ_RADIO_OWNED_FREE;
        s_released = true;
        return false;
    }
    s_mode = IQ_RADIO_HUB;
    s_released = false;
    *err = "ok";
    return true;
}

bool iqTxStop(const char** err) {
    const bool suspended = s_mode == IQ_RADIO_OWNED_FREE || s_mode == IQ_RADIO_PLAYING || s_inited ||
                           networkWifiReconnectHeld();
    if (!suspended) {
        s_mode = IQ_RADIO_HUB;
        s_released = false;
        *err = "ok";
        return true;
    }
    return iqTxRestore(err);
}
