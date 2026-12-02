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

/** Phase 2e: constant I/Q wire bytes ⇒ dump produced a rail/DC stick (MEASURED sticky SHA). */
static bool packed_iq_is_constant(const uint8_t* payload, unsigned nSamples) {
    if (!payload || nSamples < 2) return true;
    const uint8_t i0 = payload[0];
    const uint8_t q0 = payload[1];
    for (unsigned j = 1; j < nSamples; j++) {
        if (payload[2 * j] != i0 || payload[2 * j + 1] != q0) return false;
    }
    return true;
}

static bool wifi_channel_mhz(uint16_t freqMhz) {
    return (freqMhz >= 2412 && freqMhz <= 2472 && ((freqMhz - 2412) % 5) == 0) || freqMhz == 2484;
}

static bool prepare_rx(uint16_t freqMhz, uint16_t* freqUsedOut) {
    /* Wi-Fi channel freqs: set_chanfreq(mhz,0) as esp-sdr.
     * Non-WiFi labels (e.g. Zigbee 2405/2475): still TRY set_chanfreq(requested) —
     * silent clamp-to-2412 hid Phase2d LO intent (FACT from prior source). Fallback
     * to 2412 only if outside 2400..2484. */
    uint16_t use = freqMhz;
    if (freqMhz < 2400 || freqMhz > 2484) {
        DiagLog::printf("[IQ] prepare_rx: freq %u out of 2400..2484 — using 2412\n",
                        (unsigned)freqMhz);
        use = 2412;
    } else if (!wifi_channel_mhz(freqMhz)) {
        DiagLog::printf("[IQ] prepare_rx: freq %u not WiFi channel — trying set_chanfreq as-is\n",
                        (unsigned)freqMhz);
    }
    if (freqUsedOut) *freqUsedOut = use;

    /* Ensure radio stack is up (Hub already started WiFi STA). */
    wifi_mode_t mode = WIFI_MODE_NULL;
    if (esp_wifi_get_mode(&mode) != ESP_OK) {
        return false;
    }

    set_chanfreq(use, 0);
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

/** Wait until STA reports an AP (post previous capture's wifi cycle). */
static void wait_sta_assoc(uint32_t timeoutMs) {
    const int64_t t0 = esp_timer_get_time();
    while ((esp_timer_get_time() - t0) < (int64_t)timeoutMs * 1000) {
        wifi_ap_record_t ap{};
        if (esp_wifi_sta_get_ap_info(&ap) == ESP_OK) {
            return;
        }
        esp_rom_delay_us(20000);
    }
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

static uint32_t packed_mean_energy(const uint8_t* payload, unsigned nSamples) {
    /* Relative int8 wire energy; NOT dBm. */
    uint64_t acc = 0;
    for (unsigned j = 0; j < nSamples; j++) {
        int32_t i = (int8_t)payload[2 * j];
        int32_t q = (int8_t)payload[2 * j + 1];
        acc += (uint64_t)(i * i + q * q);
    }
    return nSamples ? (uint32_t)(acc / nSamples) : 0;
}

static void wifi_cycle_restore(uint8_t pri, wifi_second_chan_t sec, bool haveChan) {
    /* Dump prep (set_chanfreq/pbus) leaves STA radio unusable until WiFi is
     * cycled. Soft reconnect alone is insufficient (MEASURED Phase 2). */
    (void)esp_wifi_disconnect();
    (void)esp_wifi_stop();
    (void)esp_wifi_start();
    if (haveChan) {
        (void)esp_wifi_set_channel(pri, sec);
    }
    (void)esp_wifi_connect();
}

IqCaptureError EspSdrCaptureAdapter::capture(const IqCaptureConfig& cfg, uint8_t* outPayload,
                                             uint32_t* crc32, uint32_t* durationUs) {
    if (!begun_) return IQ_ERR_NOT_READY;
    if (!outPayload || !crc32 || !durationUs) return IQ_ERR_NO_MEM;
    if (cfg.samples < 256 || cfg.samples > IQ_CAP16_MAX_SAMPLES) return IQ_ERR_BAD_SAMPLES;
    if (cfg.rateCode != 0 && cfg.rateCode != 1 && cfg.rateCode != 6) return IQ_ERR_BAD_RATE;

    /* Phase 2e: previous CAP16 cycles WiFi; wait for STA before next dump. */
    wait_sta_assoc(2500);

    /* Remember STA channel so we can restore after set_chanfreq dump prep. */
    uint8_t pri = 0;
    wifi_second_chan_t sec = WIFI_SECOND_CHAN_NONE;
    bool haveChan = esp_wifi_get_channel(&pri, &sec) == ESP_OK && pri >= 1;

    /* Do NOT vTaskSuspendAll(): PHY/WiFi take mutexes (would assert).
     * Hold the PHY lock around prepare+dump like esp-sdr gain paths. */
    _lock_t phyLock = phy_get_lock();
    _lock_acquire(&phyLock);

    uint16_t freqUsed = cfg.freqMhz;
    bool prepOk = prepare_rx(cfg.freqMhz, &freqUsed);
    IqCaptureError err = IQ_ERR_NOT_READY;
    uint32_t elapsed = 0;
    unsigned attempts = 0;
    if (prepOk) {
        /* Phase 2e MEASURED: consecutive dumps can return byte-identical constant
         * rail payloads (sticky SHA). Retry dump+pack when packed IQ is constant. */
        const unsigned kMaxAttempts = 4;
        for (attempts = 1; attempts <= kMaxAttempts; attempts++) {
            err = dump_once(cfg.samples, cfg.rateCode, &elapsed);
            if (err != IQ_OK) break;
            pack_iq8_to(IQ_BUFFER, cfg.samples, outPayload);
            if (!packed_iq_is_constant(outPayload, cfg.samples)) {
                *crc32 = esp_rom_crc32_le(0, outPayload, (size_t)cfg.samples * 2u);
                *durationUs = elapsed;
                break;
            }
            DiagLog::printf(
                "[IQ] constant IQ dump attempt %u/%u freq_used=%u — retry\n", attempts,
                kMaxAttempts, (unsigned)freqUsed);
            err = IQ_ERR_INCOMPLETE; /* treat sticky constant as incomplete until last try */
            if (attempts < kMaxAttempts) {
                _lock_release(&phyLock);
                esp_rom_delay_us(50000);
                _lock_acquire(&phyLock);
                (void)prepare_rx(cfg.freqMhz, &freqUsed);
            } else {
                /* Last attempt still constant: do not publish as OK (Phase 2e). */
                *crc32 = 0;
                *durationUs = elapsed;
                err = IQ_ERR_INCOMPLETE;
                DiagLog::printf("[IQ] constant IQ dump persisted after %u attempts → INCOMPLETE\n",
                                attempts);
            }
        }
    }

    _lock_release(&phyLock);

    if (cfg.restoreWifi) {
        wifi_cycle_restore(pri, sec, haveChan);
    }

    if (!prepOk) return IQ_ERR_NOT_READY;
    return err;
}

IqCaptureError EspSdrCaptureAdapter::cadence(const IqCaptureConfig& cfg, uint16_t count,
                                             uint16_t energyMultX100, uint8_t* outPayload,
                                             uint32_t* crc32, uint32_t* durationUs,
                                             IqCadenceStats* stats) {
    if (!begun_) return IQ_ERR_NOT_READY;
    if (!outPayload || !crc32 || !durationUs || !stats) return IQ_ERR_NO_MEM;
    if (cfg.samples < 256 || cfg.samples > IQ_CAP16_MAX_SAMPLES) return IQ_ERR_BAD_SAMPLES;
    if (cfg.rateCode != 0 && cfg.rateCode != 1 && cfg.rateCode != 6) return IQ_ERR_BAD_RATE;
    if (count < 1 || count > 2000) return IQ_ERR_BAD_SAMPLES;

    *stats = IqCadenceStats{};
    wait_sta_assoc(2500);

    uint8_t pri = 0;
    wifi_second_chan_t sec = WIFI_SECOND_CHAN_NONE;
    bool haveChan = esp_wifi_get_channel(&pri, &sec) == ESP_OK && pri >= 1;

    _lock_t phyLock = phy_get_lock();
    _lock_acquire(&phyLock);

    uint16_t freqUsed = cfg.freqMhz;
    bool prepOk = prepare_rx(cfg.freqMhz, &freqUsed);
    IqCaptureError lastErr = IQ_ERR_NOT_READY;
    const int64_t t0 = esp_timer_get_time();

    if (prepOk) {
        for (uint16_t i = 0; i < count; i++) {
            stats->dumps = (uint16_t)(i + 1);
            /* Phase 2g MEASURED: dump_once×N under one prepare without rail-retry
             * collapses to constant IQ from dump0. Re-prepare + Phase2e rail retry
             * per dump; still no WiFi teardown between dumps. */
            bool gotOk = false;
            uint32_t elapsed = 0;
            IqCaptureError err = IQ_ERR_INCOMPLETE;
            for (unsigned attempt = 1; attempt <= 3; attempt++) {
                if (attempt > 1 || i > 0) {
                    _lock_release(&phyLock);
                    esp_rom_delay_us(2000);
                    _lock_acquire(&phyLock);
                    (void)prepare_rx(cfg.freqMhz, &freqUsed);
                }
                err = dump_once(cfg.samples, cfg.rateCode, &elapsed);
                if (err == IQ_ERR_TIMEOUT) {
                    break;
                }
                if (err != IQ_OK) {
                    continue;
                }
                pack_iq8_to(IQ_BUFFER, cfg.samples, outPayload);
                if (!packed_iq_is_constant(outPayload, cfg.samples)) {
                    gotOk = true;
                    break;
                }
                err = IQ_ERR_INCOMPLETE;
            }

            if (err == IQ_ERR_TIMEOUT) {
                stats->timeout++;
                lastErr = err;
                continue;
            }
            if (!gotOk) {
                if (err == IQ_ERR_INCOMPLETE) {
                    stats->rail++;
                    if (stats->first_rail_dump < 0) stats->first_rail_dump = (int16_t)i;
                } else {
                    stats->incomplete++;
                }
                lastErr = err;
                /* Phase 2e: rails never count as energy events. */
                continue;
            }

            uint32_t eMean = packed_mean_energy(outPayload, cfg.samples);
            stats->energy_last = eMean;
            stats->ok++;
            stats->energy_sum_ok += eMean;
            /* Baseline = mean of first 8 OK dumps (more stable than first-only). */
            if (stats->ok <= 8) {
                stats->energy_baseline =
                    stats->energy_sum_ok / (stats->ok ? stats->ok : 1);
                if (stats->energy_baseline == 0) stats->energy_baseline = 1;
            }

            *crc32 = esp_rom_crc32_le(0, outPayload, (size_t)cfg.samples * 2u);
            *durationUs = elapsed;
            lastErr = IQ_OK;

            if (energyMultX100 > 0 && stats->ok >= 8) {
                const uint32_t thr =
                    (uint32_t)(((uint64_t)stats->energy_baseline * energyMultX100) / 100u);
                if (eMean >= thr && eMean > stats->energy_baseline) {
                    stats->triggered = true;
                    stats->trigger_dump = (int16_t)i;
                    DiagLog::printf(
                        "[IQ] cadence TRIGGER dump=%u energy=%lu baseline=%lu thr=%lu\n",
                        (unsigned)i, (unsigned long)eMean, (unsigned long)stats->energy_baseline,
                        (unsigned long)thr);
                    break;
                }
            }
        }
    }

    _lock_release(&phyLock);
    stats->elapsed_ms = (uint32_t)((esp_timer_get_time() - t0) / 1000);
    /* Always restore WiFi after cadence batch. */
    wifi_cycle_restore(pri, sec, haveChan);

    if (!prepOk) return IQ_ERR_NOT_READY;
    if (stats->triggered) return IQ_OK;
    if (stats->ok > 0) return IQ_OK;
    return lastErr;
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

IqCaptureError EspSdrCaptureAdapter::cadence(const IqCaptureConfig&, uint16_t, uint16_t, uint8_t*,
                                             uint32_t*, uint32_t*, IqCadenceStats*) {
    return IQ_ERR_UNSUPPORTED_TARGET;
}

#endif /* S3 */

#endif /* ESPHUB_ENABLE_IQ_MODULE */
