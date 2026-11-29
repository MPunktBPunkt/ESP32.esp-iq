/**
 * @file EspSdrCaptureAdapter.cpp
 * @brief S3 dump CAP16 path adapted from esp-sdr main/targets/esp32s3/receiver.c @ 3ab3b65.
 */

#include "../core/EspHubConfig.h"

#if ESPHUB_ENABLE_IQ_MODULE

#include "EspSdrCaptureAdapter.h"

#include "../core/DiagLog.h"

#include <esp_private/phy.h>
#include <esp_rom_crc.h>
#include <esp_rom_sys.h>
#include <esp_timer.h>
#include <soc/soc.h>
#include <string.h>
#include <sys/lock.h>

#if defined(ARDUINO_ESP32S3_DEV) || (defined(CONFIG_IDF_TARGET_ESP32S3) && CONFIG_IDF_TARGET_ESP32S3)

#include <esp_wifi.h>
#include <heap_memory_layout.h>

/* Keep dump + ring banks out of the heap (esp-sdr sram_guard / SOC_RESERVE). */
SOC_RESERVE_MEMORY_REGION(0x3fcb0000, 0x3fce0000, espiq_s3_rf_dump);

#define IQ_BUFFER ((uint32_t*)0x3fcd0000)
#define SRAM_OWNER_REG 0x600c101cu
#define DUMP_CTRL_REG 0x60033d5cu
#define DUMP_LANE_REG 0x60033d90u
#define MARKER 0xa5a0055au

/* ROM / libphy symbols used by esp-sdr S3 prepare_rx (names as linked in Arduino 3.3.11). */
extern "C" {
void set_chanfreq(unsigned mhz, unsigned);
void stop_tx_tone(unsigned);
void rom_pbus_workmode(void);
void rom_pbus_xpd_rx_on(unsigned);
void rom_pbus_xpd_tx_off(void);
void rom_set_rxclk_en(unsigned);
void rom_rx_gain_force(unsigned manual, unsigned index);
}

static void pack_iq8_to(const uint32_t* words, unsigned n, uint8_t* out) {
    /* Exact algorithm from esp-sdr burst_capture.h pack_iq8 @ 3ab3b65. */
    for (unsigned j = 0; j < n; j++) {
        uint32_t w = words[j];
        out[2 * j] = (uint8_t)((w >> 2) & 255);       /* I[9:2] */
        out[2 * j + 1] = (uint8_t)((w >> 12) & 255); /* Q[19:12] wire byte (= −Q convention) */
    }
}

static bool prepare_rx(uint16_t freqMhz) {
    /* Wi-Fi channel frequencies use set_chanfreq(mhz,0); else fall back to 2412 + offset path
     * is UNKNOWN without full rx_lo/set_rf_freq_offset port — constrain to channel freqs. */
    bool channel = (freqMhz >= 2412 && freqMhz <= 2472 && ((freqMhz - 2412) % 5) == 0) || freqMhz == 2484;
    if (!channel) {
        DiagLog::printf("[IQ] prepare_rx: freq %u not a WiFi channel — using 2412\n", (unsigned)freqMhz);
        freqMhz = 2412;
    }

    /* Ensure radio stack is up (Hub already started WiFi STA). */
    wifi_mode_t mode = WIFI_MODE_NULL;
    if (esp_wifi_get_mode(&mode) != ESP_OK) {
        return false;
    }

    set_chanfreq(freqMhz, 0);
    stop_tx_tone(1);
    rom_pbus_workmode();
    rom_pbus_xpd_tx_off();
    rom_pbus_xpd_rx_on(1);
    rom_set_rxclk_en(1);
    esp_rom_delay_us(3000);
    /* Hardware AGC (manual=0). Full rx_gain_verified_apply wrap not ported. */
    rom_rx_gain_force(0, 0);
    return true;
}

static IqCaptureError dump_once(unsigned n, unsigned rateCode, uint32_t* elapsedUs) {
    if (n < 256 || n > IQ_CAP16_MAX_SAMPLES) return IQ_ERR_BAD_SAMPLES;
    if (rateCode != 0 && rateCode != 1 && rateCode != 6) return IQ_ERR_BAD_RATE;

    for (unsigned j = 0; j < n; j++) IQ_BUFFER[j] = MARKER;

    uint32_t owner = REG_READ(SRAM_OWNER_REG);
    int64_t start = esp_timer_get_time();
    REG_WRITE(DUMP_CTRL_REG, 0);
    /* rx_pack=0 lanes 0..3 (I/Q), rx_agc=0 — release defaults from esp-sdr. */
    REG_WRITE(DUMP_LANE_REG, 0u | (1u << 6) | (2u << 12) | (3u << 18));
    REG_WRITE(SRAM_OWNER_REG, (owner & ~15u) | 4u);

    uint32_t rate_bits = rateCode == 1 ? (1u << 15) : rateCode == 6 ? (1u << 16) : 0;
    uint32_t ctrl = 0x80000000u | rate_bits | n;
    REG_WRITE(DUMP_CTRL_REG, ctrl);
    REG_WRITE(DUMP_CTRL_REG, ctrl | (1u << 19));
    REG_WRITE(DUMP_CTRL_REG, ctrl);
    while (!(REG_READ(DUMP_CTRL_REG) & (1u << 18)) && esp_timer_get_time() - start < 20000) {
    }
    bool done = (REG_READ(DUMP_CTRL_REG) & (1u << 18)) != 0;
    *elapsedUs = (uint32_t)(esp_timer_get_time() - start);
    REG_WRITE(DUMP_CTRL_REG, 0);
    REG_WRITE(SRAM_OWNER_REG, owner);

    if (!done) return IQ_ERR_TIMEOUT;
    for (unsigned j = 0; j < n; j++) {
        if (IQ_BUFFER[j] == MARKER) return IQ_ERR_INCOMPLETE;
    }
    return IQ_OK;
}

void EspSdrCaptureAdapter::begin() {
    begun_ = true;
    DiagLog::printf("[IQ] EspSdrCaptureAdapter begin pin=%s\n", upstreamPin());
}

bool EspSdrCaptureAdapter::supported() const {
    return true;
}

IqCaptureError EspSdrCaptureAdapter::capture(const IqCaptureConfig& cfg, uint8_t* outPayload,
                                             uint32_t* crc32, uint32_t* durationUs) {
    if (!begun_) return IQ_ERR_NOT_READY;
    if (!outPayload || !crc32 || !durationUs) return IQ_ERR_NO_MEM;
    if (cfg.samples < 256 || cfg.samples > IQ_CAP16_MAX_SAMPLES) return IQ_ERR_BAD_SAMPLES;
    if (cfg.rateCode != 0 && cfg.rateCode != 1 && cfg.rateCode != 6) return IQ_ERR_BAD_RATE;

    /* Remember STA channel so we can restore after set_chanfreq dump prep. */
    uint8_t pri = 0;
    wifi_second_chan_t sec = WIFI_SECOND_CHAN_NONE;
    bool haveChan = esp_wifi_get_channel(&pri, &sec) == ESP_OK && pri >= 1;

    /* Do NOT vTaskSuspendAll(): PHY/WiFi take mutexes (would assert).
     * Hold the PHY lock around prepare+dump like esp-sdr gain paths. */
    _lock_t phyLock = phy_get_lock();
    _lock_acquire(&phyLock);

    bool prepOk = prepare_rx(cfg.freqMhz);
    IqCaptureError err = IQ_ERR_NOT_READY;
    uint32_t elapsed = 0;
    if (prepOk) {
        err = dump_once(cfg.samples, cfg.rateCode, &elapsed);
        if (err == IQ_OK) {
            pack_iq8_to(IQ_BUFFER, cfg.samples, outPayload);
            *crc32 = esp_rom_crc32_le(0, outPayload, (size_t)cfg.samples * 2u);
            *durationUs = elapsed;
        }
    }

    _lock_release(&phyLock);

    /* Dump prep (set_chanfreq/pbus) leaves STA radio unusable until WiFi is
     * cycled. Soft reconnect alone is insufficient (MEASURED Phase 2). */
    (void)esp_wifi_disconnect();
    (void)esp_wifi_stop();
    (void)esp_wifi_start();
    if (haveChan) {
        (void)esp_wifi_set_channel(pri, sec);
    }
    (void)esp_wifi_connect();

    if (!prepOk) return IQ_ERR_NOT_READY;
    return err;
}

#else  /* !S3 */

void EspSdrCaptureAdapter::begin() {
    begun_ = true;
    DiagLog::printf("[IQ] EspSdrCaptureAdapter: target unsupported\n");
}

bool EspSdrCaptureAdapter::supported() const {
    return false;
}

IqCaptureError EspSdrCaptureAdapter::capture(const IqCaptureConfig&, uint8_t*, uint32_t*, uint32_t*) {
    return IQ_ERR_UNSUPPORTED_TARGET;
}

#endif /* S3 */

#endif /* ESPHUB_ENABLE_IQ_MODULE */
