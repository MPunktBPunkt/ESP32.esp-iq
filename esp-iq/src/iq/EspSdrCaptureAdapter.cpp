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
void set_rf_freq_offset(unsigned crystal, unsigned mhz, int offsetKhz);
void stop_tx_tone(unsigned);
void rom_pbus_workmode(void);
void rom_pbus_xpd_rx_on(unsigned);
void rom_pbus_xpd_tx_off(void);
void rom_set_rxclk_en(unsigned);
void rom_rx_gain_force(unsigned manual, unsigned index);
unsigned rom_chip_i2c_readReg(unsigned block, unsigned host, unsigned reg);
void rom_chip_i2c_writeReg(unsigned block, unsigned host, unsigned reg, unsigned value);
/* First word is a pointer to the PHY function table. Filled at runtime. */
extern uint32_t g_phyFuns;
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

static void wait_sta_assoc(uint32_t timeoutMs);
static void wifi_cycle_restore(uint8_t pri, wifi_second_chan_t sec, bool haveChan);

struct TuneInfo {
    uint16_t chanfreq = 0;
    uint8_t offsetCalled = 0;
};

static uint8_t i2c_read(unsigned block, unsigned host, unsigned reg) {
    return (uint8_t)rom_chip_i2c_readReg(block, host, reg);
}

/** esp-sdr rx_lo_select(false): CKGEN 0x65 host 1 reg 0 bit 4 clear, other bits kept. */
static void ckgen_force_normal() {
    unsigned old = rom_chip_i2c_readReg(0x65, 1, 0);
    unsigned value = old & ~0x10u;
    if (value != old) {
        rom_chip_i2c_writeReg(0x65, 1, 0, value);
    }
}

/** Host 1. post=false fills pre_* and sets baseValid. post=true fills post_* only. */
static void read_tune_edge(IqPllSnap* edge, bool post) {
    const uint8_t r62_0 = i2c_read(0x62, 1, 0);
    const uint8_t r62_1 = i2c_read(0x62, 1, 1);
    const uint8_t r62_2 = i2c_read(0x62, 1, 2);
    const uint8_t r62_7 = i2c_read(0x62, 1, 7);
    const uint8_t r62_11 = i2c_read(0x62, 1, 11);
    const uint8_t r62_12 = i2c_read(0x62, 1, 12);
    const uint8_t r63_0 = i2c_read(0x63, 1, 0);
    const uint8_t r63_3 = i2c_read(0x63, 1, 3);
    const uint8_t r63_4 = i2c_read(0x63, 1, 4);
    const uint8_t r63_5 = i2c_read(0x63, 1, 5);
    const uint8_t r65_0 = i2c_read(0x65, 1, 0);
    const uint8_t r67_4_h0 = i2c_read(0x67, 0, 4);
    const uint8_t r67_5_h0 = i2c_read(0x67, 0, 5);
    const uint8_t r67_4_h1 = i2c_read(0x67, 1, 4);
    const uint8_t r67_5_h1 = i2c_read(0x67, 1, 5);
    if (!post) {
        edge->pre_r62_0 = r62_0;
        edge->pre_r62_1 = r62_1;
        edge->pre_r62_2 = r62_2;
        edge->pre_r62_7 = r62_7;
        edge->pre_r62_11 = r62_11;
        edge->pre_r62_12 = r62_12;
        edge->pre_r63_0 = r63_0;
        edge->pre_r63_3 = r63_3;
        edge->pre_r63_4 = r63_4;
        edge->pre_r63_5 = r63_5;
        edge->pre_r65_0 = r65_0;
        edge->pre_r67_4_h0 = r67_4_h0;
        edge->pre_r67_5_h0 = r67_5_h0;
        edge->pre_r67_4_h1 = r67_4_h1;
        edge->pre_r67_5_h1 = r67_5_h1;
        edge->baseValid = 1;
    } else {
        edge->post_r62_0 = r62_0;
        edge->post_r62_1 = r62_1;
        edge->post_r62_2 = r62_2;
        edge->post_r62_7 = r62_7;
        edge->post_r62_11 = r62_11;
        edge->post_r62_12 = r62_12;
        edge->post_r63_0 = r63_0;
        edge->post_r63_3 = r63_3;
        edge->post_r63_4 = r63_4;
        edge->post_r63_5 = r63_5;
        edge->post_r65_0 = r65_0;
        edge->post_r67_4_h0 = r67_4_h0;
        edge->post_r67_5_h0 = r67_5_h0;
        edge->post_r67_4_h1 = r67_4_h1;
        edge->post_r67_5_h1 = r67_5_h1;
    }
}

/**
 * path 0: product set_chanfreq(requested) inside 2400..2484.
 * path 1: Wi-Fi grid stays set_chanfreq(mhz). Otherwise set_chanfreq(2412)
 * then set_rf_freq_offset(0, mhz, 0). CKGEN bit 4 is cleared first on path 1.
 * edge, when set, is sampled immediately before and after that offset call.
 */
static bool tune_rx(uint8_t path, uint16_t freqMhz, TuneInfo* info, IqPllSnap* edge = nullptr) {
    uint16_t use = freqMhz;
    if (freqMhz < 2400 || freqMhz > 2484) {
        DiagLog::printf("[IQ] tune_rx: freq %u out of 2400..2484 — using 2412\n",
                        (unsigned)freqMhz);
        use = 2412;
    } else if (path == 0 && !wifi_channel_mhz(freqMhz)) {
        DiagLog::printf("[IQ] tune_rx: freq %u not WiFi channel — set_chanfreq as-is\n",
                        (unsigned)freqMhz);
    }

    wifi_mode_t mode = WIFI_MODE_NULL;
    if (esp_wifi_get_mode(&mode) != ESP_OK) {
        return false;
    }

    const bool grid = wifi_channel_mhz(use);
    if (path == 0) {
        if (info) {
            info->chanfreq = use;
            info->offsetCalled = 0;
        }
        set_chanfreq(use, 0);
        if (edge) {
            read_tune_edge(edge, false);
        }
    } else {
        ckgen_force_normal();
        const uint16_t parked = grid ? use : (uint16_t)2412;
        if (info) {
            info->chanfreq = parked;
            info->offsetCalled = grid ? 0 : 1;
        }
        set_chanfreq(parked, 0);
        if (!grid) {
            if (edge) {
                read_tune_edge(edge, false);
            }
            set_rf_freq_offset(0, use, 0);
            if (edge) {
                read_tune_edge(edge, true);
                edge->edgeValid = 1;
            }
        } else if (edge) {
            read_tune_edge(edge, false);
        }
    }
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

static bool prepare_rx(uint16_t freqMhz, uint16_t* freqUsedOut) {
    TuneInfo info{};
    bool ok = tune_rx(0, freqMhz, &info);
    if (freqUsedOut) *freqUsedOut = info.chanfreq;
    return ok;
}

/** Product path only. Call after prepare_rx, before dump_once, phy lock held. */
static void fill_freq_baseline(IqFreqBaseline* b, uint16_t requested, uint16_t selected,
                               uint32_t sampleRateHz) {
    b->valid = true;
    b->requestedMhz = requested;
    b->selectedMhz = selected;
    b->sampleRateHz = sampleRateHz;
    b->r62_7_h1 = i2c_read(0x62, 1, 7);
    b->r62_12_h1 = i2c_read(0x62, 1, 12);
    b->r63_0_h1 = i2c_read(0x63, 1, 0);
    b->r63_3_h1 = i2c_read(0x63, 1, 3);
    b->r63_4_h1 = i2c_read(0x63, 1, 4);
    b->r63_5_h1 = i2c_read(0x63, 1, 5);
    b->r65_0_h1 = i2c_read(0x65, 1, 0);
    b->r67_4_h0 = i2c_read(0x67, 0, 4);
    b->r67_5_h0 = i2c_read(0x67, 0, 5);
    b->r67_4_h1 = i2c_read(0x67, 1, 4);
    b->r67_5_h1 = i2c_read(0x67, 1, 5);
}

static void fill_pll_snap(IqPllSnap* out) {
    out->r63_0_h1 = i2c_read(0x63, 1, 0);
    out->r63_3_h1 = i2c_read(0x63, 1, 3);
    out->r63_4_h1 = i2c_read(0x63, 1, 4);
    out->r63_5_h1 = i2c_read(0x63, 1, 5);
    out->r63_3_h0 = i2c_read(0x63, 0, 3);
    out->r63_4_h0 = i2c_read(0x63, 0, 4);
    out->r63_5_h0 = i2c_read(0x63, 0, 5);
    out->r62_7_h1 = i2c_read(0x62, 1, 7);
    out->r62_12_h1 = i2c_read(0x62, 1, 12);
    out->r62_0_h1 = i2c_read(0x62, 1, 0);
    out->r62_1_h1 = i2c_read(0x62, 1, 1);
    out->r62_2_h1 = i2c_read(0x62, 1, 2);
    out->r62_11_h1 = i2c_read(0x62, 1, 11);
    out->r65_0_h1 = i2c_read(0x65, 1, 0);
    /* esp-sdr S3 LPF? reads host 0. eSpDR writes host 1. Keep both. */
    out->r67_4_h0 = i2c_read(0x67, 0, 4);
    out->r67_5_h0 = i2c_read(0x67, 0, 5);
    out->r67_4_h1 = i2c_read(0x67, 1, 4);
    out->r67_5_h1 = i2c_read(0x67, 1, 5);
}

static void fill_hold_regs(IqHoldDump* d) {
    d->r63_0_h1 = i2c_read(0x63, 1, 0);
    d->r63_3_h1 = i2c_read(0x63, 1, 3);
    d->r63_4_h1 = i2c_read(0x63, 1, 4);
    d->r63_5_h1 = i2c_read(0x63, 1, 5);
    d->r62_1_h1 = i2c_read(0x62, 1, 1);
    d->r62_2_h1 = i2c_read(0x62, 1, 2);
    d->r62_7_h1 = i2c_read(0x62, 1, 7);
    d->r62_12_h1 = i2c_read(0x62, 1, 12);
}

bool EspSdrCaptureAdapter::probePll(uint8_t path, uint16_t freqMhz, IqPllSnap* out) {
    if (!begun_ || !out) return false;
    if (path > 1) return false;

    wait_sta_assoc(2500);
    uint8_t pri = 0;
    wifi_second_chan_t sec = WIFI_SECOND_CHAN_NONE;
    bool haveChan = esp_wifi_get_channel(&pri, &sec) == ESP_OK && pri >= 1;

    _lock_t phyLock = phy_get_lock();
    _lock_acquire(&phyLock);

    *out = IqPllSnap{};
    out->path = path;
    out->requestedMhz = freqMhz;
    TuneInfo info{};
    bool ok = tune_rx(path, freqMhz, &info, out);
    if (ok) {
        out->chanfreqMhz = info.chanfreq;
        out->offsetCalled = info.offsetCalled;
        fill_pll_snap(out);
    }

    _lock_release(&phyLock);
    wifi_cycle_restore(pri, sec, haveChan);
    return ok;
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

static IqCaptureError dump_once(unsigned n, unsigned rateCode, uint32_t* elapsedUs,
                                uint32_t* ownerBefore = nullptr, uint8_t* doneOut = nullptr) {
    if (n < 256 || n > IQ_CAP16_MAX_SAMPLES) return IQ_ERR_BAD_SAMPLES;
    if (rateCode != 0 && rateCode != 1 && rateCode != 6) return IQ_ERR_BAD_RATE;

    for (unsigned j = 0; j < n; j++) IQ_BUFFER[j] = MARKER;

    uint32_t owner = REG_READ(SRAM_OWNER_REG);
    if (ownerBefore) *ownerBefore = owner;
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
    if (doneOut) *doneOut = done ? 1 : 0;
    *elapsedUs = (uint32_t)(esp_timer_get_time() - start);
    REG_WRITE(DUMP_CTRL_REG, 0);
    REG_WRITE(SRAM_OWNER_REG, owner);

    if (!done) return IQ_ERR_TIMEOUT;
    for (unsigned j = 0; j < n; j++) {
        if (IQ_BUFFER[j] == MARKER) return IQ_ERR_INCOMPLETE;
    }
    return IQ_OK;
}

IqCaptureError EspSdrCaptureAdapter::captureVia(uint8_t path, const IqCaptureConfig& cfg,
                                                  uint8_t* outPayload, uint32_t* crc32,
                                                  uint32_t* durationUs, IqPllSnap* snap) {
    if (!begun_) return IQ_ERR_NOT_READY;
    if (path > 1) return IQ_ERR_BAD_RATE;
    if (!outPayload || !crc32 || !durationUs) return IQ_ERR_NO_MEM;
    if (cfg.samples < 256 || cfg.samples > IQ_CAP16_MAX_SAMPLES) return IQ_ERR_BAD_SAMPLES;
    if (cfg.rateCode != 0 && cfg.rateCode != 1 && cfg.rateCode != 6) return IQ_ERR_BAD_RATE;

    wait_sta_assoc(2500);
    uint8_t pri = 0;
    wifi_second_chan_t sec = WIFI_SECOND_CHAN_NONE;
    bool haveChan = esp_wifi_get_channel(&pri, &sec) == ESP_OK && pri >= 1;

    _lock_t phyLock = phy_get_lock();
    _lock_acquire(&phyLock);

    IqCaptureError err = IQ_ERR_NOT_READY;
    uint32_t elapsed = 0;
    const unsigned kMaxAttempts = 4;
    if (snap) *snap = IqPllSnap{};
    for (unsigned attempts = 1; attempts <= kMaxAttempts; attempts++) {
        TuneInfo info{};
        if (!tune_rx(path, cfg.freqMhz, &info, snap)) {
            err = IQ_ERR_NOT_READY;
            break;
        }
        if (snap) {
            snap->path = path;
            snap->requestedMhz = cfg.freqMhz;
            snap->chanfreqMhz = info.chanfreq;
            snap->offsetCalled = info.offsetCalled;
            fill_pll_snap(snap);
        }
        err = dump_once(cfg.samples, cfg.rateCode, &elapsed);
        if (err != IQ_OK) break;
        pack_iq8_to(IQ_BUFFER, cfg.samples, outPayload);
        if (!packed_iq_is_constant(outPayload, cfg.samples)) {
            *crc32 = esp_rom_crc32_le(0, outPayload, (size_t)cfg.samples * 2u);
            *durationUs = elapsed;
            break;
        }
        err = IQ_ERR_INCOMPLETE;
        if (attempts == kMaxAttempts) {
            *crc32 = 0;
            *durationUs = elapsed;
        } else {
            _lock_release(&phyLock);
            esp_rom_delay_us(50000);
            _lock_acquire(&phyLock);
        }
    }

    _lock_release(&phyLock);
    if (cfg.restoreWifi) {
        wifi_cycle_restore(pri, sec, haveChan);
    }
    return err;
}

IqCaptureError EspSdrCaptureAdapter::captureHold(uint8_t path, const IqCaptureConfig& cfg,
                                                  uint16_t count, uint8_t* outPayload,
                                                  IqPllSnap* snap, IqHoldDump* dumps) {
    if (!begun_ || !outPayload || !snap || !dumps) return IQ_ERR_NO_MEM;
    if (path > 1) return IQ_ERR_BAD_RATE;
    if (count < 1 || count > IQ_HOLD_MAX_DUMPS) return IQ_ERR_BAD_SAMPLES;
    if (cfg.samples < 256 || cfg.samples > IQ_CAP16_MAX_SAMPLES) return IQ_ERR_BAD_SAMPLES;
    if (cfg.rateCode != 0 && cfg.rateCode != 1 && cfg.rateCode != 6) return IQ_ERR_BAD_RATE;

    /* 80 ms covers neither a retune nor a WiFi restart. Eight gaps span several
     * softap beacons while the tune call stays the one at the start. */
    static constexpr uint32_t kGapUs = 80000;

    wait_sta_assoc(2500);
    uint8_t pri = 0;
    wifi_second_chan_t sec = WIFI_SECOND_CHAN_NONE;
    bool haveChan = esp_wifi_get_channel(&pri, &sec) == ESP_OK && pri >= 1;

    _lock_t phyLock = phy_get_lock();
    _lock_acquire(&phyLock);

    *snap = IqPllSnap{};
    TuneInfo info{};
    if (!tune_rx(path, cfg.freqMhz, &info, snap)) {
        _lock_release(&phyLock);
        if (cfg.restoreWifi) {
            wifi_cycle_restore(pri, sec, haveChan);
        }
        return IQ_ERR_NOT_READY;
    }
    snap->path = path;
    snap->requestedMhz = cfg.freqMhz;
    snap->chanfreqMhz = info.chanfreq;
    snap->offsetCalled = info.offsetCalled;
    fill_pll_snap(snap);

    const size_t frame = (size_t)cfg.samples * 2u;
    for (uint16_t i = 0; i < count; i++) {
        if (i > 0) {
            esp_rom_delay_us(kGapUs);
        }
        dumps[i] = IqHoldDump{};
        uint32_t elapsed = 0;
        uint8_t* dst = outPayload + (size_t)i * frame;
        IqCaptureError err = dump_once(cfg.samples, cfg.rateCode, &elapsed);
        dumps[i].durationUs = elapsed;
        if (err == IQ_OK) {
            pack_iq8_to(IQ_BUFFER, cfg.samples, dst);
            dumps[i].rail = packed_iq_is_constant(dst, cfg.samples) ? 1 : 0;
            dumps[i].crc32 = esp_rom_crc32_le(0, dst, frame);
            dumps[i].error = IQ_OK;
        } else {
            dumps[i].error = err;
            memset(dst, 0, frame);
        }
        fill_hold_regs(&dumps[i]);
    }

    _lock_release(&phyLock);
    if (cfg.restoreWifi) {
        wifi_cycle_restore(pri, sec, haveChan);
    }
    return IQ_OK;
}

namespace {

using Phy3 = uint32_t (*)(uint32_t, uint32_t, uint32_t);
using Phy4 = uint32_t (*)(uint32_t, uint32_t, uint32_t, uint32_t);
using Phy5 = uint32_t (*)(uint32_t, uint32_t, uint32_t, uint32_t, uint32_t);
using Phy6 = uint32_t (*)(uint32_t, uint32_t, uint32_t, uint32_t, uint32_t, uint32_t);

/* rev0 ROM bodies (esp32s3_rev0_rom.elf, 20240305). Not the linker stubs. */
static constexpr uint32_t kRomRead = 0x400357f8u;
static constexpr uint32_t kRomWrite = 0x40035880u;
static constexpr uint32_t kRomReadMask = 0x4003589cu;
static constexpr uint32_t kRomWriteMask = 0x400358d8u;

static IqTraceWrite* g_tw = nullptr;
static uint16_t g_tstored = 0;
static uint32_t g_ttotal = 0;
static IqTraceWrite g_tail[IQ_TRACE_TAIL];
static uint8_t g_tail_i = 0;
static uint8_t g_tail_n = 0;
static uint8_t g_phase = 1;
static int64_t g_t0 = 0;

static Phy3 g_orig188 = nullptr;
static Phy4 g_orig190 = nullptr;
static Phy5 g_orig194 = nullptr;
static Phy6 g_orig198 = nullptr;
static volatile uint32_t* g_cell188 = nullptr;
static volatile uint32_t* g_cell190 = nullptr;
static volatile uint32_t* g_cell194 = nullptr;
static volatile uint32_t* g_cell198 = nullptr;

static bool looks_code(uint32_t p) {
    return (p >= 0x40000000u && p < 0x40080000u) || (p >= 0x40370000u && p < 0x40400000u) ||
           (p >= 0x42000000u && p < 0x44000000u);
}

static void log_op(uint16_t slot, uint8_t op, uint32_t block, uint32_t host, uint32_t reg, uint32_t msb,
                  uint32_t lsb, uint32_t data, uint32_t ret, uint8_t hasField, uint32_t from) {
    int64_t dt = esp_timer_get_time() - g_t0;
    IqTraceWrite rec{};
    rec.tUs = dt > 0 ? (uint32_t)dt : 0;
    rec.slot = slot;
    rec.op = op;
    rec.phase = g_phase;
    rec.blk = (uint8_t)block;
    rec.host = (uint8_t)host;
    rec.reg = (uint8_t)reg;
    rec.msb = (uint8_t)msb;
    rec.lsb = (uint8_t)lsb;
    rec.hasField = hasField;
    rec.data = data;
    rec.ret = ret;
    rec.retAddr = from;
    g_ttotal++;
    if (g_tw && g_tstored < IQ_TRACE_MAX_WRITES) {
        g_tw[g_tstored++] = rec;
    }
    g_tail[g_tail_i] = rec;
    g_tail_i = (uint8_t)((g_tail_i + 1) % IQ_TRACE_TAIL);
    if (g_tail_n < IQ_TRACE_TAIL) g_tail_n++;
}

/* The original call is first, so every argument is live across it and the
 * compiler has to pass the full signature. Logging runs after the RF access. */

static uint32_t __attribute__((noinline)) hook188(uint32_t block, uint32_t host, uint32_t reg) {
    uint32_t from = (uint32_t)__builtin_return_address(0);
    uint32_t v = g_orig188 ? g_orig188(block, host, reg) : 0;
    log_op(0x188, IQ_OP_READ, block, host, reg, 0, 0, 0, v, 0, from);
    return v;
}

static uint32_t __attribute__((noinline)) hook190(uint32_t block, uint32_t host, uint32_t reg, uint32_t data) {
    uint32_t from = (uint32_t)__builtin_return_address(0);
    uint32_t v = g_orig190 ? g_orig190(block, host, reg, data) : 0;
    log_op(0x190, IQ_OP_WRITE, block, host, reg, 0, 0, data, v, IQ_FIELD_DATA, from);
    return v;
}

static uint32_t __attribute__((noinline)) hook194(uint32_t block, uint32_t host, uint32_t reg, uint32_t msb,
                                                  uint32_t lsb) {
    uint32_t from = (uint32_t)__builtin_return_address(0);
    uint32_t v = g_orig194 ? g_orig194(block, host, reg, msb, lsb) : 0;
    log_op(0x194, IQ_OP_READ_MASK, block, host, reg, msb, lsb, 0, v, IQ_FIELD_MASK, from);
    return v;
}

static uint32_t __attribute__((noinline)) hook198(uint32_t block, uint32_t host, uint32_t reg, uint32_t msb,
                                                  uint32_t lsb, uint32_t data) {
    uint32_t from = (uint32_t)__builtin_return_address(0);
    uint32_t v = g_orig198 ? g_orig198(block, host, reg, msb, lsb, data) : 0;
    log_op(0x198, IQ_OP_WRITE_MASK, block, host, reg, msb, lsb, data, v,
           (uint8_t)(IQ_FIELD_MASK | IQ_FIELD_DATA), from);
    return v;
}

static void trace_restore() {
    if (g_cell188) *g_cell188 = (uint32_t)g_orig188;
    if (g_cell190) *g_cell190 = (uint32_t)g_orig190;
    if (g_cell194) *g_cell194 = (uint32_t)g_orig194;
    if (g_cell198) *g_cell198 = (uint32_t)g_orig198;
    g_cell188 = g_cell190 = g_cell194 = g_cell198 = nullptr;
    __asm__ __volatile__("memw" ::: "memory");
}

static bool trace_bind(IqTraceMeta* meta) {
    g_cell188 = g_cell190 = g_cell194 = g_cell198 = nullptr;
    g_orig188 = nullptr;
    g_orig190 = nullptr;
    g_orig194 = nullptr;
    g_orig198 = nullptr;
    meta->abi = IQ_TRACE_ABI;
    uint32_t table = g_phyFuns;
    meta->table = table;
    if ((table & 3u) != 0 || table < 0x3c000000u || table >= 0x3fd00000u) {
        meta->abiMatch = 0;
        return false;
    }
    volatile uint32_t* base = (volatile uint32_t*)table;
    uint32_t f188 = base[0x188 / 4];
    uint32_t f190 = base[0x190 / 4];
    uint32_t f194 = base[0x194 / 4];
    uint32_t f198 = base[0x198 / 4];
    meta->fn188 = f188;
    meta->fn190 = f190;
    meta->fn194 = f194;
    meta->fn198 = f198;
    meta->abiMatch = (f188 == kRomRead && f190 == kRomWrite && f194 == kRomReadMask && f198 == kRomWriteMask) ? 1 : 0;
    if (!meta->abiMatch || !looks_code(f188) || !looks_code(f190) || !looks_code(f194) || !looks_code(f198)) {
        return false;
    }
    g_orig188 = (Phy3)f188;
    g_orig190 = (Phy4)f190;
    g_orig194 = (Phy5)f194;
    g_orig198 = (Phy6)f198;
    g_cell188 = &base[0x188 / 4];
    g_cell190 = &base[0x190 / 4];
    g_cell194 = &base[0x194 / 4];
    g_cell198 = &base[0x198 / 4];
    return true;
}

static void trace_arm() {
    if (!g_cell188 || !g_cell190 || !g_cell194 || !g_cell198) return;
    *g_cell188 = (uint32_t)hook188;
    *g_cell190 = (uint32_t)hook190;
    *g_cell194 = (uint32_t)hook194;
    *g_cell198 = (uint32_t)hook198;
    __asm__ __volatile__("memw" ::: "memory");
}

static bool trace_install(IqTraceMeta* meta) {
    if (!trace_bind(meta)) return false;
    trace_arm();
    return true;
}

static void snap_into(IqTraceSnap* s, const char* id, int64_t t0) {
    memset(s, 0, sizeof(*s));
    size_t n = strlen(id);
    if (n > 5) n = 5;
    memcpy(s->id, id, n);
    int64_t dt = esp_timer_get_time() - t0;
    s->tUs = dt > 0 ? (uint32_t)dt : 0;
    for (unsigned i = 0; i < 13; i++) s->r62[i] = i2c_read(0x62, 1, i);
    for (unsigned i = 0; i < 6; i++) s->r63[i] = i2c_read(0x63, 1, i);
    s->r65_0 = i2c_read(0x65, 1, 0);
    s->r67_4_h0 = i2c_read(0x67, 0, 4);
    s->r67_5_h0 = i2c_read(0x67, 0, 5);
    s->r67_4_h1 = i2c_read(0x67, 1, 4);
    s->r67_5_h1 = i2c_read(0x67, 1, 5);
}

static void snap_state(IqStateSnap* s, const char* id, int64_t t0) {
    memset(s, 0, sizeof(*s));
    size_t n = strlen(id);
    if (n > 7) n = 7;
    memcpy(s->id, id, n);
    int64_t dt = esp_timer_get_time() - t0;
    s->tUs = dt > 0 ? (uint32_t)dt : 0;
    for (unsigned i = 0; i < 13; i++) s->r62[i] = i2c_read(0x62, 1, i);
    for (unsigned i = 0; i < 6; i++) s->r63[i] = i2c_read(0x63, 1, i);
    s->r65_0 = i2c_read(0x65, 1, 0);
    /* Host 1 matches the associated-station reads of the digital BBPLL. */
    s->r66_2 = i2c_read(0x66, 1, 2);
    s->r66_3 = i2c_read(0x66, 1, 3);
    s->r66_4 = i2c_read(0x66, 1, 4);
    s->r66_8 = i2c_read(0x66, 1, 8);
    s->r67_4_h0 = i2c_read(0x67, 0, 4);
    s->r67_5_h0 = i2c_read(0x67, 0, 5);
    s->r67_4_h1 = i2c_read(0x67, 1, 4);
    s->r67_5_h1 = i2c_read(0x67, 1, 5);
    s->mmioE0c4 = REG_READ(0x6000e0c4);
    s->mmioE150 = REG_READ(0x6000e150);
    s->mmioE170 = REG_READ(0x6000e170);
    s->mmioC130 = REG_READ(0x6001c130);
}

static void wait_until(int64_t absUs) {
    while (esp_timer_get_time() < absUs) {
    }
}

static void copy_tail(IqTraceWrite* tail, uint8_t* count) {
    uint8_t n = g_tail_n;
    uint8_t start = (uint8_t)((g_tail_i + IQ_TRACE_TAIL - n) % IQ_TRACE_TAIL);
    for (uint8_t i = 0; i < n; i++) {
        tail[i] = g_tail[(start + i) % IQ_TRACE_TAIL];
    }
    *count = n;
}

}  // namespace

IqCaptureError EspSdrCaptureAdapter::tuneTrace(const IqCaptureConfig& cfg, uint8_t* outPayload,
                                                IqTraceSnap* snaps, IqTraceWrite* writes,
                                                IqTraceWrite* tail, IqHoldDump* caps,
                                                IqTraceMeta* meta) {
    if (!begun_ || !outPayload || !snaps || !writes || !tail || !caps || !meta) return IQ_ERR_NO_MEM;
    if (cfg.samples < 256 || cfg.samples > IQ_CAP16_MAX_SAMPLES) return IQ_ERR_BAD_SAMPLES;
    if (cfg.rateCode != 0 && cfg.rateCode != 1 && cfg.rateCode != 6) return IQ_ERR_BAD_RATE;

    wait_sta_assoc(2500);
    uint8_t pri = 0;
    wifi_second_chan_t sec = WIFI_SECOND_CHAN_NONE;
    bool haveChan = esp_wifi_get_channel(&pri, &sec) == ESP_OK && pri >= 1;

    _lock_t phyLock = phy_get_lock();
    _lock_acquire(&phyLock);

    *meta = IqTraceMeta{};
    g_tw = writes;
    g_tstored = 0;
    g_ttotal = 0;
    g_tail_i = 0;
    g_tail_n = 0;
    memset(writes, 0, sizeof(IqTraceWrite) * IQ_TRACE_MAX_WRITES);
    memset(tail, 0, sizeof(IqTraceWrite) * IQ_TRACE_TAIL);

    const int64_t t0 = esp_timer_get_time();
    g_t0 = t0;
    meta->t0AbsUs = (uint32_t)t0;

    /* S0: phy lock held, no tune in this command yet. */
    snap_into(&snaps[0], "S0", t0);
    /* Same CKGEN bit clear PLLHOLD's offset path does, isolated as its own sample. */
    ckgen_force_normal();
    snap_into(&snaps[1], "S0B", t0);
    meta->ckgenWrote = snaps[0].r65_0 != snaps[1].r65_0 ? 1 : 0;

    /* S1. Not repeated. */
    meta->s1Us = (uint32_t)(esp_timer_get_time() - t0);
    set_chanfreq(2412, 0);
    meta->s1DoneUs = (uint32_t)(esp_timer_get_time() - t0);
    /* S2. */
    snap_into(&snaps[2], "S2", t0);

    /* S3. Hooks cover only this call, then the table is restored. */
    g_phase = 1;
    bool hooked = trace_install(meta);
    meta->hookOk = hooked ? 1 : 0;
    const int64_t t3 = esp_timer_get_time();
    meta->s3Us = (uint32_t)(t3 - t0);
    set_rf_freq_offset(0, 2405, 0);
    const int64_t t3done = esp_timer_get_time();
    meta->s3DoneUs = (uint32_t)(t3done - t0);
    if (hooked) trace_restore();

    /* S4 immediate, then +1 ms, +10 ms, +80 ms from the offset return. */
    snap_into(&snaps[3], "S4", t0);
    wait_until(t3done + 1000);
    snap_into(&snaps[4], "S5", t0);
    wait_until(t3done + 10000);
    snap_into(&snaps[5], "S6", t0);
    wait_until(t3done + 80000);
    snap_into(&snaps[6], "S7", t0);

    /* S7R: PLLHOLD's post-tune RX enable. No second set_chanfreq or offset. */
    stop_tx_tone(1);
    rom_pbus_workmode();
    rom_pbus_xpd_tx_off();
    rom_pbus_xpd_rx_on(1);
    rom_set_rxclk_en(1);
    esp_rom_delay_us(3000);
    rom_rx_gain_force(0, 0);
    snap_into(&snaps[7], "S7R", t0);

    const size_t frame = (size_t)cfg.samples * 2u;
    for (unsigned i = 0; i < 2; i++) {
        if (i == 1) {
            /* S10 is taken 80 ms after S9, then the second capture. */
            wait_until((int64_t)t0 + (int64_t)snaps[8].tUs + 80000);
            snap_into(&snaps[9], "S10", t0);
        }
        caps[i] = IqHoldDump{};
        uint32_t elapsed = 0;
        uint8_t* dst = outPayload + (size_t)i * frame;
        IqCaptureError err =
            dump_once(cfg.samples, cfg.rateCode, &elapsed, &meta->ownerBefore[i], &meta->doneBit[i]);
        caps[i].durationUs = elapsed;
        if (err == IQ_OK) {
            pack_iq8_to(IQ_BUFFER, cfg.samples, dst);
            caps[i].rail = packed_iq_is_constant(dst, cfg.samples) ? 1 : 0;
            caps[i].crc32 = esp_rom_crc32_le(0, dst, frame);
            caps[i].error = IQ_OK;
        } else {
            caps[i].error = err;
            memset(dst, 0, frame);
        }
        snap_into(&snaps[8 + (i == 0 ? 0 : 2)], i == 0 ? "S9" : "S12", t0);
    }

    meta->writeTotal = g_ttotal;
    meta->writeStored = g_tstored;
    copy_tail(tail, &meta->tailCount);
    g_tw = nullptr;

    _lock_release(&phyLock);
    if (cfg.restoreWifi) {
        wifi_cycle_restore(pri, sec, haveChan);
    }
    return IQ_OK;
}

IqCaptureError EspSdrCaptureAdapter::tuneState(uint16_t mhz, uint8_t mode, const IqCaptureConfig& cfg,
                                                uint8_t* outPayload, IqStateSnap* snaps, IqTraceWrite* writes,
                                                IqTraceWrite* tail, IqHoldDump* cap, IqTraceMeta* meta) {
    if (!begun_ || !outPayload || !snaps || !writes || !tail || !cap || !meta) return IQ_ERR_NO_MEM;
    if (cfg.samples < 256 || cfg.samples > IQ_CAP16_MAX_SAMPLES) return IQ_ERR_BAD_SAMPLES;
    if (cfg.rateCode != 0 && cfg.rateCode != 1 && cfg.rateCode != 6) return IQ_ERR_BAD_RATE;
    if ((mode != 1 && mode != 2) || mhz < 2400 || mhz > 2484) return IQ_ERR_BAD_RATE;

    wait_sta_assoc(2500);
    uint8_t pri = 0;
    wifi_second_chan_t sec = WIFI_SECOND_CHAN_NONE;
    bool haveChan = esp_wifi_get_channel(&pri, &sec) == ESP_OK && pri >= 1;

    _lock_t phyLock = phy_get_lock();
    _lock_acquire(&phyLock);

    *meta = IqTraceMeta{};
    meta->stateMode = mode;
    meta->stateMhz = mhz;
    g_tw = writes;
    g_tstored = 0;
    g_ttotal = 0;
    g_tail_i = 0;
    g_tail_n = 0;
    g_phase = 1;
    memset(writes, 0, sizeof(IqTraceWrite) * IQ_TRACE_MAX_WRITES);
    memset(tail, 0, sizeof(IqTraceWrite) * IQ_TRACE_TAIL);
    memset(snaps, 0, sizeof(IqStateSnap) * IQ_STATE_SNAPS);

    const int64_t t0 = esp_timer_get_time();
    g_t0 = t0;
    meta->t0AbsUs = (uint32_t)t0;
    uint8_t nsnap = 0;
    snap_state(&snaps[nsnap++], "BEFORE", t0);

    /* Refuse the tune when the table is not the rev0 ROM. No RF write. */
    if (!trace_bind(meta)) {
        meta->hookOk = 0;
        meta->snapCount = nsnap;
        meta->writeTotal = g_ttotal;
        meta->writeStored = g_tstored;
        g_tw = nullptr;
        _lock_release(&phyLock);
        return IQ_OK;
    }
    meta->hookOk = 1;

    if (mode == 2) {
        /* Not hooked. This prep call is absent from the i2c trace. */
        set_chanfreq(2412, 0);
        snap_state(&snaps[nsnap++], "GRID", t0);
    }

    g_phase = 1;
    trace_arm();
    meta->s1Us = (uint32_t)(esp_timer_get_time() - t0);
    if (mode == 1) {
        set_chanfreq(mhz, 0);
    } else {
        set_rf_freq_offset(0, mhz, 0);
    }
    meta->s1DoneUs = (uint32_t)(esp_timer_get_time() - t0);
    trace_restore();
    snap_state(&snaps[nsnap++], mode == 1 ? "TUNE" : "OFF", t0);

    /* Tail is a second hooked window. Re-bind so a restored table is patched again.
     * A failed re-bind must not wipe the ABI result of the tune window. */
    const uint8_t abiMatch = meta->abiMatch;
    const uint8_t hookOk = meta->hookOk;
    const uint32_t fn188 = meta->fn188;
    const uint32_t fn190 = meta->fn190;
    const uint32_t fn194 = meta->fn194;
    const uint32_t fn198 = meta->fn198;
    if (trace_bind(meta)) {
        meta->tailHooked = 1;
        g_phase = 2;
        trace_arm();
    }
    meta->abiMatch = abiMatch;
    meta->hookOk = hookOk;
    meta->fn188 = fn188;
    meta->fn190 = fn190;
    meta->fn194 = fn194;
    meta->fn198 = fn198;
    meta->s3Us = (uint32_t)(esp_timer_get_time() - t0);
    stop_tx_tone(1);
    rom_pbus_workmode();
    rom_pbus_xpd_tx_off();
    rom_pbus_xpd_rx_on(1);
    rom_set_rxclk_en(1);
    esp_rom_delay_us(3000);
    rom_rx_gain_force(0, 0);
    meta->s3DoneUs = (uint32_t)(esp_timer_get_time() - t0);
    if (meta->tailHooked) trace_restore();
    snap_state(&snaps[nsnap++], "TAIL", t0);

    *cap = IqHoldDump{};
    uint32_t elapsed = 0;
    IqCaptureError err = dump_once(cfg.samples, cfg.rateCode, &elapsed, &meta->ownerBefore[0], &meta->doneBit[0]);
    cap->durationUs = elapsed;
    cap->error = err;
    if (err == IQ_OK) {
        pack_iq8_to(IQ_BUFFER, cfg.samples, outPayload);
        cap->rail = packed_iq_is_constant(outPayload, cfg.samples) ? 1 : 0;
        cap->crc32 = esp_rom_crc32_le(0, outPayload, (size_t)cfg.samples * 2u);
    } else {
        memset(outPayload, 0, (size_t)cfg.samples * 2u);
    }
    snap_state(&snaps[nsnap++], "CAP", t0);

    meta->snapCount = nsnap;
    meta->writeTotal = g_ttotal;
    meta->writeStored = g_tstored;
    copy_tail(tail, &meta->tailCount);
    g_tw = nullptr;

    _lock_release(&phyLock);
    if (cfg.restoreWifi) {
        wifi_cycle_restore(pri, sec, haveChan);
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
    /* No separate PHY-AUTO step exists after set_chanfreq. prepare_rx already
     * finished its own pbus / 3 ms / AGC sequence. Sample here, before dump_once
     * and before wifi_cycle_restore. The UART line is printed later with captureId. */
    baseline_ = IqFreqBaseline{};
    if (prepOk) {
        fill_freq_baseline(&baseline_, cfg.freqMhz, freqUsed, iqRateCodeToHz(cfg.rateCode));
    }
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
                if (prepare_rx(cfg.freqMhz, &freqUsed)) {
                    fill_freq_baseline(&baseline_, cfg.freqMhz, freqUsed,
                                       iqRateCodeToHz(cfg.rateCode));
                }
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
    baseline_ = IqFreqBaseline{};
    return IQ_ERR_UNSUPPORTED_TARGET;
}

IqCaptureError EspSdrCaptureAdapter::cadence(const IqCaptureConfig&, uint16_t, uint16_t, uint8_t*,
                                             uint32_t*, uint32_t*, IqCadenceStats*) {
    return IQ_ERR_UNSUPPORTED_TARGET;
}

bool EspSdrCaptureAdapter::probePll(uint8_t, uint16_t, IqPllSnap*) {
    return false;
}

IqCaptureError EspSdrCaptureAdapter::captureVia(uint8_t, const IqCaptureConfig&, uint8_t*, uint32_t*,
                                                uint32_t*, IqPllSnap*) {
    return IQ_ERR_UNSUPPORTED_TARGET;
}

#endif /* S3 */

#endif /* ESPHUB_ENABLE_IQ_MODULE */
