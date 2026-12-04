/**
 * @file IqSerialLab.cpp
 */

#include "../core/EspHubConfig.h"

#if ESPHUB_ENABLE_IQ_MODULE

#include "IqSerialLab.h"

#include "../core/DiagLog.h"

#include <ctype.h>
#include <stdlib.h>
#include <string.h>

#include <esp_heap_caps.h>

#include <esp_wifi.h>

namespace IqSerialLab {

static IqCaptureController* ctrl_ = nullptr;
static String line_;

static void reply(const char* s) {
    Serial.print(s);
}

static void sendCap16Framing(const IqCaptureResult& r) {
    if (r.error != IQ_OK || !r.payload || !r.crcValid) {
        char err[96];
        snprintf(err, sizeof(err), "ERR %s\n", iqErrorName(r.error));
        reply(err);
        return;
    }
    char h[96];
    snprintf(h, sizeof(h), "DATA %u %08lx %lu\n", (unsigned)r.samples, (unsigned long)r.crc32,
             (unsigned long)r.durationUs);
    Serial.print(h);
    Serial.write(r.payload, r.payloadBytes);
}

static void handleLine(const String& raw) {
    String s = raw;
    s.trim();
    if (s.length() == 0) return;

    if (s.equalsIgnoreCase("IQ HELP") || s.equalsIgnoreCase("HELP IQ")) {
        reply("IQ HELP|STATUS|CFG <n> <rate> <freq>|CAP|DUMP|CAP16 <n> <rate>|"
              "CAP16NW <n> <rate>|CADENCE <n> <rate> <freq> <count>|"
              "SENTINEL <n> <rate> <freq> <count> <mult_x100>|WIFICH|"
              "PLLPROBE <product|offset> <mhz>|PLLCAP <product|offset> <n> <rate> <mhz>|"
              "PLLHOLD <product|offset> <count> <n> <rate> <mhz>\n");
        return;
    }
    /* Phase 2h: report STA primary channel as independent WLAN frequency anchor. */
    if (s.equalsIgnoreCase("IQ WIFICH") || s.equalsIgnoreCase("WIFICH")) {
        uint8_t pri = 0;
        wifi_second_chan_t sec = WIFI_SECOND_CHAN_NONE;
        wifi_mode_t mode = WIFI_MODE_NULL;
        (void)esp_wifi_get_mode(&mode);
        bool ok = esp_wifi_get_channel(&pri, &sec) == ESP_OK && pri >= 1 && pri <= 14;
        uint16_t mhz = 0;
        if (ok) {
            mhz = (pri == 14) ? 2484 : (uint16_t)(2407 + 5 * pri);
        }
        char buf[128];
        snprintf(buf, sizeof(buf),
                 "WIFICH ok=%d chan=%u mhz=%u sec=%d mode=%d\n", ok ? 1 : 0, (unsigned)pri,
                 (unsigned)mhz, (int)sec, (int)mode);
        reply(buf);
        return;
    }
    if (s.equalsIgnoreCase("IQ STATUS")) {
        if (!ctrl_) {
            reply("ERR not_ready\n");
            return;
        }
        const IqCaptureResult& r = ctrl_->last();
        const IqCaptureConfig& c = ctrl_->config();
        char buf[256];
        snprintf(buf, sizeof(buf),
                 "IQSTATUS supported=%d busy=%d cfg_n=%u cfg_rate=%u cfg_freq=%u "
                 "last_id=%lu last_n=%u last_crc=%08lx last_valid=%d last_us=%lu last_err=%s pin=%s\n",
                 ctrl_->supported() ? 1 : 0, ctrl_->busy() ? 1 : 0, (unsigned)c.samples,
                 (unsigned)c.rateCode, (unsigned)c.freqMhz, (unsigned long)r.captureId,
                 (unsigned)r.samples, (unsigned long)r.crc32, r.crcValid ? 1 : 0,
                 (unsigned long)r.durationUs, iqErrorName(r.error),
                 EspSdrCaptureAdapter::upstreamPin());
        reply(buf);
        return;
    }
    if (s.startsWith("IQ CFG ")) {
        unsigned n = 0, rate = 0, freq = 0;
        if (sscanf(s.c_str() + 7, "%u %u %u", &n, &rate, &freq) != 3) {
            reply("ERR cfg\n");
            return;
        }
        IqCaptureConfig cfg;
        cfg.samples = (uint16_t)n;
        cfg.rateCode = (uint8_t)rate;
        cfg.freqMhz = (uint16_t)freq;
        ctrl_->configure(cfg);
        reply("OK\n");
        return;
    }
    if (s.equalsIgnoreCase("IQ CAP")) {
        IqCaptureError e = ctrl_->capture();
        const IqCaptureResult& r = ctrl_->last();
        char buf[192];
        snprintf(buf, sizeof(buf),
                 "IQCAP id=%lu n=%u rate=%u freq=%u bytes=%lu crc=%08lx valid=%d us=%lu err=%s\n",
                 (unsigned long)r.captureId, (unsigned)r.samples, (unsigned)r.rateCode,
                 (unsigned)r.freqMhz, (unsigned long)r.payloadBytes, (unsigned long)r.crc32,
                 r.crcValid ? 1 : 0, (unsigned long)r.durationUs, iqErrorName(e));
        reply(buf);
        return;
    }
    if (s.equalsIgnoreCase("IQ DUMP")) {
        sendCap16Framing(ctrl_->last());
        return;
    }
    /* esp-sdr compatible */
    if (s.startsWith("CAP16 ")) {
        unsigned n = 0, rate = 0;
        if (sscanf(s.c_str() + 6, "%u %u", &n, &rate) != 2) {
            reply("ERR parse\n");
            return;
        }
        IqCaptureConfig cfg = ctrl_->config();
        cfg.samples = (uint16_t)n;
        cfg.rateCode = (uint8_t)rate;
        cfg.restoreWifi = true;
        ctrl_->configure(cfg);
        IqCaptureError e = ctrl_->capture();
        if (e != IQ_OK) {
            char err[64];
            snprintf(err, sizeof(err), "ERR %s\n", iqErrorName(e));
            reply(err);
            return;
        }
        sendCap16Framing(ctrl_->last());
        return;
    }
    /* Phase 2g: single dump without WiFi teardown (follow with CAP16 to restore). */
    if (s.startsWith("CAP16NW ")) {
        unsigned n = 0, rate = 0;
        if (sscanf(s.c_str() + 8, "%u %u", &n, &rate) != 2) {
            reply("ERR parse\n");
            return;
        }
        IqCaptureConfig cfg = ctrl_->config();
        cfg.samples = (uint16_t)n;
        cfg.rateCode = (uint8_t)rate;
        cfg.restoreWifi = false;
        ctrl_->configure(cfg);
        IqCaptureError e = ctrl_->capture();
        cfg.restoreWifi = true;
        ctrl_->configure(cfg);
        if (e != IQ_OK) {
            char err[64];
            snprintf(err, sizeof(err), "ERR %s\n", iqErrorName(e));
            reply(err);
            return;
        }
        sendCap16Framing(ctrl_->last());
        return;
    }
    /* Phase 2g: dense dumps without WiFi cycle; stats only (optional DATA if last OK). */
    if (s.startsWith("IQ CADENCE ") || s.startsWith("CADENCE ")) {
        const char* p = s.startsWith("IQ ") ? s.c_str() + 11 : s.c_str() + 8;
        unsigned n = 0, rate = 0, freq = 0, count = 0;
        if (sscanf(p, "%u %u %u %u", &n, &rate, &freq, &count) != 4) {
            reply("ERR parse\n");
            return;
        }
        IqCaptureConfig cfg = ctrl_->config();
        cfg.samples = (uint16_t)n;
        cfg.rateCode = (uint8_t)rate;
        cfg.freqMhz = (uint16_t)freq;
        cfg.restoreWifi = true;
        ctrl_->configure(cfg);
        IqCaptureError e = ctrl_->cadence((uint16_t)count, 0);
        const IqCadenceStats& st = ctrl_->cadenceStats();
        char buf[256];
        snprintf(buf, sizeof(buf),
                 "CADENCE dumps=%u ok=%u rail=%u incomplete=%u timeout=%u "
                 "first_rail=%d elapsed_ms=%lu energy_base=%lu energy_last=%lu err=%s\n",
                 (unsigned)st.dumps, (unsigned)st.ok, (unsigned)st.rail, (unsigned)st.incomplete,
                 (unsigned)st.timeout, (int)st.first_rail_dump, (unsigned long)st.elapsed_ms,
                 (unsigned long)st.energy_baseline, (unsigned long)st.energy_last, iqErrorName(e));
        reply(buf);
        return;
    }
    /* Phase 2g on-device energy latch: CADENCE with threshold, then DATA if triggered. */
    if (s.startsWith("IQ SENTINEL ") || s.startsWith("SENTINEL ")) {
        const char* p = s.startsWith("IQ ") ? s.c_str() + 12 : s.c_str() + 9;
        unsigned n = 0, rate = 0, freq = 0, count = 0, mult = 0;
        if (sscanf(p, "%u %u %u %u %u", &n, &rate, &freq, &count, &mult) != 5) {
            reply("ERR parse\n");
            return;
        }
        if (mult < 110) mult = 250; /* default 2.5× baseline if too low */
        IqCaptureConfig cfg = ctrl_->config();
        cfg.samples = (uint16_t)n;
        cfg.rateCode = (uint8_t)rate;
        cfg.freqMhz = (uint16_t)freq;
        cfg.restoreWifi = true;
        ctrl_->configure(cfg);
        IqCaptureError e = ctrl_->cadence((uint16_t)count, (uint16_t)mult);
        const IqCadenceStats& st = ctrl_->cadenceStats();
        char buf[288];
        snprintf(buf, sizeof(buf),
                 "SENTINEL triggered=%d dumps=%u ok=%u rail=%u incomplete=%u timeout=%u "
                 "trigger_dump=%d elapsed_ms=%lu energy_base=%lu energy_last=%lu mult_x100=%u "
                 "err=%s\n",
                 st.triggered ? 1 : 0, (unsigned)st.dumps, (unsigned)st.ok, (unsigned)st.rail,
                 (unsigned)st.incomplete, (unsigned)st.timeout, (int)st.trigger_dump,
                 (unsigned long)st.elapsed_ms, (unsigned long)st.energy_baseline,
                 (unsigned long)st.energy_last, mult, iqErrorName(e));
        reply(buf);
        if (st.triggered && e == IQ_OK) {
            sendCap16Framing(ctrl_->last());
        }
        return;
    }
    /* A-2026-135: read 0x63/0x62/0x65/0x67 after one tune. Does not replace CAP16. */
    if (s.startsWith("PLLPROBE ")) {
        char pathName[16] = {0};
        unsigned mhz = 0;
        if (sscanf(s.c_str() + 9, "%15s %u", pathName, &mhz) != 2 || mhz > 65535) {
            reply("ERR parse\n");
            return;
        }
        uint8_t path = 0;
        if (strcmp(pathName, "product") == 0) {
            path = 0;
        } else if (strcmp(pathName, "offset") == 0) {
            path = 1;
        } else {
            reply("ERR path\n");
            return;
        }
        if (!ctrl_) {
            reply("ERR not_ready\n");
            return;
        }
        IqPllSnap snap;
        if (!ctrl_->adapter().probePll(path, (uint16_t)mhz, &snap)) {
            reply("ERR not_ready\n");
            return;
        }
        const unsigned wH1 = ((unsigned)snap.r63_3_h1 << 16) | ((unsigned)snap.r63_4_h1 << 8) |
                             (unsigned)snap.r63_5_h1;
        const unsigned wH0 = ((unsigned)snap.r63_3_h0 << 16) | ((unsigned)snap.r63_4_h0 << 8) |
                             (unsigned)snap.r63_5_h0;
        const unsigned preW = ((unsigned)snap.pre_r63_3 << 16) | ((unsigned)snap.pre_r63_4 << 8) |
                              (unsigned)snap.pre_r63_5;
        const unsigned postW = ((unsigned)snap.post_r63_3 << 16) | ((unsigned)snap.post_r63_4 << 8) |
                               (unsigned)snap.post_r63_5;
        char buf[1100];
        snprintf(buf, sizeof(buf),
                 "PLLPROBE path=%s req=%u chanfreq=%u offset=%u "
                 "w_h1=%06x w_h0=%06x "
                 "r63_0_h1=%02x r63_3_h1=%02x r63_4_h1=%02x r63_5_h1=%02x "
                 "r62_7_h1=%02x r62_12_h1=%02x r65_0_h1=%02x bit4=%u "
                 "r67_4_h0=%02x r67_5_h0=%02x r67_4_h1=%02x r67_5_h1=%02x "
                 "edge=%u base=%u pre_w=%06x post_w=%06x "
                 "pre_r62=%02x,%02x post_r62=%02x,%02x "
                 "pre_s63=%02x,%02x,%02x,%02x post_s63=%02x,%02x,%02x,%02x "
                 "pre_ck=%02x post_ck=%02x pre_b4=%u post_b4=%u "
                 "pre67=%02x,%02x,%02x,%02x post67=%02x,%02x,%02x,%02x "
                 "pre62e=%02x,%02x,%02x,%02x post62e=%02x,%02x,%02x,%02x "
                 "s62e=%02x,%02x,%02x,%02x\n",
                 pathName, (unsigned)snap.requestedMhz, (unsigned)snap.chanfreqMhz,
                 (unsigned)snap.offsetCalled, wH1, wH0, snap.r63_0_h1, snap.r63_3_h1,
                 snap.r63_4_h1, snap.r63_5_h1, snap.r62_7_h1, snap.r62_12_h1, snap.r65_0_h1,
                 (snap.r65_0_h1 & 0x10) ? 1u : 0u, snap.r67_4_h0, snap.r67_5_h0, snap.r67_4_h1,
                 snap.r67_5_h1, (unsigned)snap.edgeValid, (unsigned)snap.baseValid, preW, postW,
                 snap.pre_r62_7, snap.pre_r62_12, snap.post_r62_7, snap.post_r62_12, snap.pre_r63_0,
                 snap.pre_r63_3, snap.pre_r63_4, snap.pre_r63_5, snap.post_r63_0, snap.post_r63_3,
                 snap.post_r63_4, snap.post_r63_5, snap.pre_r65_0, snap.post_r65_0,
                 (snap.pre_r65_0 & 0x10) ? 1u : 0u, (snap.post_r65_0 & 0x10) ? 1u : 0u,
                 snap.pre_r67_4_h0, snap.pre_r67_5_h0, snap.pre_r67_4_h1, snap.pre_r67_5_h1,
                 snap.post_r67_4_h0, snap.post_r67_5_h0, snap.post_r67_4_h1, snap.post_r67_5_h1,
                 snap.pre_r62_0, snap.pre_r62_1, snap.pre_r62_2, snap.pre_r62_11, snap.post_r62_0,
                 snap.post_r62_1, snap.post_r62_2, snap.post_r62_11, snap.r62_0_h1, snap.r62_1_h1,
                 snap.r62_2_h1, snap.r62_11_h1);
        reply(buf);
        return;
    }
    /* Same tune paths as PLLPROBE, then one CAP16 dump. */
    if (s.startsWith("PLLCAP ")) {
        char pathName[16] = {0};
        unsigned n = 0, rate = 0, mhz = 0;
        if (sscanf(s.c_str() + 7, "%15s %u %u %u", pathName, &n, &rate, &mhz) != 4) {
            reply("ERR parse\n");
            return;
        }
        uint8_t path = 0;
        if (strcmp(pathName, "product") == 0) {
            path = 0;
        } else if (strcmp(pathName, "offset") == 0) {
            path = 1;
        } else {
            reply("ERR path\n");
            return;
        }
        if (!ctrl_) {
            reply("ERR not_ready\n");
            return;
        }
        IqCaptureConfig cfg = ctrl_->config();
        cfg.samples = (uint16_t)n;
        cfg.rateCode = (uint8_t)rate;
        cfg.freqMhz = (uint16_t)mhz;
        cfg.restoreWifi = true;
        uint8_t* buf = nullptr;
        /* Reuse the controller payload by running through a local buffer owned here
         * only for the reply; the controller buffer is the last capture. Allocate
         * on the controller by configuring and using adapter directly. */
        static uint8_t* cap = nullptr;
        static size_t capN = 0;
        size_t need = (size_t)n * 2u;
        if (need > capN) {
            uint8_t* grown = (uint8_t*)realloc(cap, need);
            if (!grown) {
                reply("ERR no_mem\n");
                return;
            }
            cap = grown;
            capN = need;
        }
        buf = cap;
        uint32_t crc = 0, us = 0;
        IqPllSnap snap{};
        IqCaptureError e = ctrl_->adapter().captureVia(path, cfg, buf, &crc, &us, &snap);
        const unsigned w = ((unsigned)snap.r63_3_h1 << 16) | ((unsigned)snap.r63_4_h1 << 8) |
                           (unsigned)snap.r63_5_h1;
        const unsigned preW = ((unsigned)snap.pre_r63_3 << 16) | ((unsigned)snap.pre_r63_4 << 8) |
                              (unsigned)snap.pre_r63_5;
        const unsigned postW = ((unsigned)snap.post_r63_3 << 16) | ((unsigned)snap.post_r63_4 << 8) |
                               (unsigned)snap.post_r63_5;
        char reg[320];
        snprintf(reg, sizeof(reg),
                 "PLLCAPREG path=%s req=%u chanfreq=%u offset=%u edge=%u base=%u "
                 "pre_w=%06x post_w=%06x w=%06x r63_0=%02x "
                 "r62_1=%02x r62_2=%02x r62_7=%02x r62_11=%02x r62_12=%02x "
                 "pre_r62_1=%02x post_r62_1=%02x\n",
                 pathName, (unsigned)snap.requestedMhz, (unsigned)snap.chanfreqMhz,
                 (unsigned)snap.offsetCalled, (unsigned)snap.edgeValid, (unsigned)snap.baseValid,
                 preW, postW, w, snap.r63_0_h1, snap.r62_1_h1, snap.r62_2_h1, snap.r62_7_h1,
                 snap.r62_11_h1, snap.r62_12_h1, snap.pre_r62_1, snap.post_r62_1);
        reply(reg);
        if (e != IQ_OK) {
            char err[64];
            snprintf(err, sizeof(err), "ERR %s\n", iqErrorName(e));
            reply(err);
            return;
        }
        char h[96];
        snprintf(h, sizeof(h), "DATA %u %08lx %lu\n", n, (unsigned long)crc, (unsigned long)us);
        Serial.print(h);
        Serial.write(buf, need);
        return;
    }
    /* One tune, then count dumps. No set_chanfreq between dumps. CAP16 is unchanged. */
    if (s.startsWith("PLLHOLD ")) {
        char pathName[16] = {0};
        unsigned count = 0, n = 0, rate = 0, mhz = 0;
        if (sscanf(s.c_str() + 8, "%15s %u %u %u %u", pathName, &count, &n, &rate, &mhz) != 5) {
            reply("ERR parse\n");
            return;
        }
        uint8_t path = 0;
        if (strcmp(pathName, "product") == 0) {
            path = 0;
        } else if (strcmp(pathName, "offset") == 0) {
            path = 1;
        } else {
            reply("ERR path\n");
            return;
        }
        if (count < 1 || count > IQ_HOLD_MAX_DUMPS || n < 256 || n > IQ_CAP16_MAX_SAMPLES ||
            mhz > 65535) {
            reply("ERR parse\n");
            return;
        }
        if (!ctrl_) {
            reply("ERR not_ready\n");
            return;
        }
        const size_t frame = (size_t)n * 2u;
        const size_t need = frame * (size_t)count;
        uint8_t* buf = (uint8_t*)heap_caps_malloc(need, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
        if (!buf) {
            buf = (uint8_t*)heap_caps_malloc(need, MALLOC_CAP_8BIT);
        }
        if (!buf) {
            reply("ERR no_mem\n");
            return;
        }
        IqCaptureConfig cfg = ctrl_->config();
        cfg.samples = (uint16_t)n;
        cfg.rateCode = (uint8_t)rate;
        cfg.freqMhz = (uint16_t)mhz;
        cfg.restoreWifi = true;
        IqPllSnap snap{};
        IqHoldDump dumps[IQ_HOLD_MAX_DUMPS];
        IqCaptureError e =
            ctrl_->adapter().captureHold(path, cfg, (uint16_t)count, buf, &snap, dumps);
        if (e != IQ_OK) {
            heap_caps_free(buf);
            char err[64];
            snprintf(err, sizeof(err), "ERR %s\n", iqErrorName(e));
            reply(err);
            return;
        }
        const unsigned w = ((unsigned)snap.r63_3_h1 << 16) | ((unsigned)snap.r63_4_h1 << 8) |
                           (unsigned)snap.r63_5_h1;
        const unsigned preW = ((unsigned)snap.pre_r63_3 << 16) | ((unsigned)snap.pre_r63_4 << 8) |
                              (unsigned)snap.pre_r63_5;
        const unsigned postW = ((unsigned)snap.post_r63_3 << 16) | ((unsigned)snap.post_r63_4 << 8) |
                               (unsigned)snap.post_r63_5;
        char reg[360];
        snprintf(reg, sizeof(reg),
                 "PLLHOLDTUNE path=%s req=%u chanfreq=%u offset=%u edge=%u base=%u "
                 "pre_w=%06x post_w=%06x w=%06x r63_0=%02x "
                 "r62_1=%02x r62_2=%02x r62_7=%02x r62_11=%02x r62_12=%02x "
                 "pre_r62_1=%02x post_r62_1=%02x count=%u\n",
                 pathName, (unsigned)snap.requestedMhz, (unsigned)snap.chanfreqMhz,
                 (unsigned)snap.offsetCalled, (unsigned)snap.edgeValid, (unsigned)snap.baseValid,
                 preW, postW, w, snap.r63_0_h1, snap.r62_1_h1, snap.r62_2_h1, snap.r62_7_h1,
                 snap.r62_11_h1, snap.r62_12_h1, snap.pre_r62_1, snap.post_r62_1, count);
        reply(reg);
        unsigned ok = 0;
        unsigned rail = 0;
        for (unsigned i = 0; i < count; i++) {
            const unsigned dw = ((unsigned)dumps[i].r63_3_h1 << 16) |
                                ((unsigned)dumps[i].r63_4_h1 << 8) | (unsigned)dumps[i].r63_5_h1;
            char line[220];
            snprintf(line, sizeof(line),
                     "PLLHOLDREG i=%u err=%s rail=%u w=%06x r63_0=%02x "
                     "r62_1=%02x r62_2=%02x r62_7=%02x r62_12=%02x us=%lu\n",
                     i, iqErrorName(dumps[i].error), (unsigned)dumps[i].rail, dw, dumps[i].r63_0_h1,
                     dumps[i].r62_1_h1, dumps[i].r62_2_h1, dumps[i].r62_7_h1, dumps[i].r62_12_h1,
                     (unsigned long)dumps[i].durationUs);
            reply(line);
            if (dumps[i].error != IQ_OK) {
                continue;
            }
            ok++;
            if (dumps[i].rail) rail++;
            char h[96];
            snprintf(h, sizeof(h), "DATA %u %08lx %lu\n", n, (unsigned long)dumps[i].crc32,
                     (unsigned long)dumps[i].durationUs);
            Serial.print(h);
            Serial.write(buf + (size_t)i * frame, frame);
        }
        char end[80];
        snprintf(end, sizeof(end), "PLLHOLDEND dumps=%u ok=%u rail=%u\n", count, ok, rail);
        reply(end);
        heap_caps_free(buf);
        return;
    }
}

void begin(IqCaptureController* ctrl) {
    ctrl_ = ctrl;
    line_.reserve(96);
    DiagLog::printf("[IQ] SerialLab ready (IQ HELP / CAP16)\n");
}

void loop() {
    if (!ctrl_) return;
    while (Serial.available() > 0) {
        char c = (char)Serial.read();
        if (c == '\r') continue;
        if (c == '\n') {
            handleLine(line_);
            line_ = "";
            continue;
        }
        if (line_.length() < 120) line_ += c;
    }
}

}  // namespace IqSerialLab

#endif /* ESPHUB_ENABLE_IQ_MODULE */
