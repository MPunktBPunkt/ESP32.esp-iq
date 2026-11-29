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
        reply("IQ HELP|STATUS|CFG <n> <rate> <freq>|CAP | DUMP | CAP16 <n> <rate>\n");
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
