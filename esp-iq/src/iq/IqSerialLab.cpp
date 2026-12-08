/**
 * @file IqSerialLab.cpp
 */

#include "../core/EspHubConfig.h"

#if ESPHUB_ENABLE_IQ_MODULE

#include "IqSerialLab.h"

#include "IqTxPlayer.h"
#include "../core/DiagLog.h"
#include "../core/NetworkWifi.h"
#include "../core/WebUi.h"

#include <WiFi.h>

#include <ctype.h>
#include <stdlib.h>
#include <string.h>

#include <esp_heap_caps.h>
#include <esp_rom_crc.h>
#include <esp_timer.h>

#include <esp_wifi.h>

#include "tx/iq_tx.h"

namespace IqSerialLab {

static IqCaptureController* ctrl_ = nullptr;
static String line_;

static void reply(const char* s) {
    Serial.print(s);
}

static const char* trace_op_name(uint8_t op) {
    switch (op) {
    case IQ_OP_READ:
        return "READ";
    case IQ_OP_WRITE:
        return "WRITE";
    case IQ_OP_READ_MASK:
        return "READ_MASK";
    case IQ_OP_WRITE_MASK:
        return "WRITE_MASK";
    default:
        return "OTHER";
    }
}

static const char* trace_fn_name(uint16_t slot) {
    switch (slot) {
    case 0x188:
        return "rom_i2c_readReg";
    case 0x190:
        return "rom_i2c_writeReg";
    case 0x194:
        return "rom_i2c_readReg_Mask";
    case 0x198:
        return "rom_i2c_writeReg_Mask";
    default:
        return "unknown";
    }
}

static bool state_mhz_ok(unsigned mhz) {
    switch (mhz) {
    case 2400:
    case 2405:
    case 2410:
    case 2412:
    case 2437:
    case 2452:
    case 2457:
    case 2467:
    case 2472:
        return true;
    default:
        return false;
    }
}

static void print_plli2c(const IqTraceWrite& w, uint8_t mode) {
    char msb[8];
    char lsb[8];
    char data[12];
    char value[12];
    if (w.hasField & IQ_FIELD_MASK) {
        snprintf(msb, sizeof(msb), "%u", (unsigned)w.msb);
        snprintf(lsb, sizeof(lsb), "%u", (unsigned)w.lsb);
    } else {
        snprintf(msb, sizeof(msb), "-");
        snprintf(lsb, sizeof(lsb), "-");
    }
    if (w.hasField & IQ_FIELD_DATA) {
        snprintf(data, sizeof(data), "%lx", (unsigned long)w.data);
        snprintf(value, sizeof(value), "-");
    } else {
        snprintf(data, sizeof(data), "-");
        snprintf(value, sizeof(value), "%lx", (unsigned long)w.ret);
    }
    const char* phase = "tune";
    if (w.phase == 2) {
        phase = "tail";
    } else if (mode == 0 || mode == 2) {
        phase = "offset";
    }
    char line[360];
    snprintf(line, sizeof(line),
             "PLLI2C t_us=%lu phase=%s op=%s fn=%s slot=%03x blk=%02x host=%u reg=%02x "
             "msb=%s lsb=%s value=%s data=%s ret=%08lx from=%08lx\n",
             (unsigned long)w.tUs, phase, trace_op_name(w.op), trace_fn_name(w.slot), (unsigned)w.slot,
             (unsigned)w.blk, (unsigned)w.host, (unsigned)w.reg, msb, lsb, value, data,
             (unsigned long)w.ret, (unsigned long)w.retAddr);
    reply(line);
}

static bool upperPrefix(const String& s, const char* prefix) {
    const size_t n = strlen(prefix);
    if ((size_t)s.length() < n) return false;
    for (size_t i = 0; i < n; i++) {
        if (toupper((unsigned char)s[i]) != prefix[i]) return false;
    }
    return true;
}

static bool applyProductConfig(unsigned n, unsigned rate, unsigned freq) {
    if (!ctrl_) {
        reply("ERR not_ready\n");
        return false;
    }
    if (ctrl_->busy()) {
        reply("ERR busy\n");
        return false;
    }
    if (n < 256 || n > IQ_CAP16_MAX_SAMPLES) {
        reply("ERR bad_samples\n");
        return false;
    }
    if (rate > 255 || iqRateCodeToHz((uint8_t)rate) == 0) {
        reply("ERR bad_rate\n");
        return false;
    }
    /* Label passed to set_chanfreq. Not a measured carrier. */
    if (freq < 2400 || freq > 2484) {
        reply("ERR bad_freq\n");
        return false;
    }
    IqCaptureConfig cfg = ctrl_->config();
    cfg.samples = (uint16_t)n;
    cfg.rateCode = (uint8_t)rate;
    cfg.freqMhz = (uint16_t)freq;
    ctrl_->configure(cfg);
    char buf[160];
    snprintf(buf, sizeof(buf),
             "OK n=%u rate=%u fs_hz=%lu freq_label=%u freq_abs=UNKNOWN\n", (unsigned)cfg.samples,
             (unsigned)cfg.rateCode, (unsigned long)iqRateCodeToHz(cfg.rateCode),
             (unsigned)cfg.freqMhz);
    reply(buf);
    return true;
}

static void replyStatus() {
    if (!ctrl_) {
        reply("ERR not_ready\n");
        return;
    }
    const IqCaptureResult& r = ctrl_->last();
    const IqCaptureConfig& c = ctrl_->config();
    const int thr = ctrl_->productTriggerThreshold();
    char thrBuf[16];
    if (thr < 0) {
        snprintf(thrBuf, sizeof(thrBuf), "none");
    } else {
        snprintf(thrBuf, sizeof(thrBuf), "%d", thr);
    }
    char buf[640];
    snprintf(buf, sizeof(buf),
             "IQSTATUS supported=%d enabled=%d busy=%d capture_state=%s "
             "cfg_n=%u cfg_rate=%u fs_hz=%lu cfg_freq=%u cfg_freq_label=%u freq_abs=UNKNOWN "
             "last_id=%lu last_n=%u last_crc=%08lx last_valid=%d last_us=%lu last_err=%s "
             "trigger_mode=%s trigger_threshold=%s trigger_source=%s trigger_eval=host "
             "hardware_pretrigger=NOT_PROVEN pin=%s\n",
             ctrl_->supported() ? 1 : 0, ctrl_->supported() ? 1 : 0, ctrl_->busy() ? 1 : 0,
             ctrl_->busy() ? "busy" : "idle", (unsigned)c.samples, (unsigned)c.rateCode,
             (unsigned long)iqRateCodeToHz(c.rateCode), (unsigned)c.freqMhz, (unsigned)c.freqMhz,
             (unsigned long)r.captureId, (unsigned)r.samples, (unsigned long)r.crc32,
             r.crcValid ? 1 : 0, (unsigned long)r.durationUs, iqErrorName(r.error),
             ctrl_->productTriggerMode(), thrBuf, ctrl_->productTriggerSource(),
             EspSdrCaptureAdapter::upstreamPin());
    reply(buf);
}

static void replyCapture() {
    if (!ctrl_) {
        reply("ERR not_ready\n");
        return;
    }
    IqCaptureError e = ctrl_->capture();
    if (e == IQ_ERR_RADIO) {
        reply("ERR radio_busy\n");
        return;
    }
    const IqCaptureResult& r = ctrl_->last();
    char buf[240];
    snprintf(buf, sizeof(buf),
             "IQCAP id=%lu n=%u rate=%u fs_hz=%lu freq_label=%u freq_abs=UNKNOWN "
             "bytes=%lu crc=%08lx valid=%d us=%lu err=%s\n",
             (unsigned long)r.captureId, (unsigned)r.samples, (unsigned)r.rateCode,
             (unsigned long)iqRateCodeToHz(r.rateCode), (unsigned)r.freqMhz,
             (unsigned long)r.payloadBytes, (unsigned long)r.crc32, r.crcValid ? 1 : 0,
             (unsigned long)r.durationUs, iqErrorName(e));
    reply(buf);
}

static void replyTrigger(const char* args) {
    if (!ctrl_) {
        reply("ERR not_ready\n");
        return;
    }
    char mode[16] = {0};
    long threshold = 0;
    const int got = sscanf(args, "%15s %ld", mode, &threshold);
    if (got < 1) {
        reply("ERR trigger\n");
        return;
    }
    const bool hasThreshold = got >= 2;
    if (!ctrl_->setProductTrigger(mode, threshold, hasThreshold)) {
        reply("ERR trigger\n");
        return;
    }
    const int thr = ctrl_->productTriggerThreshold();
    const char* units = "none";
    if (strcmp(ctrl_->productTriggerMode(), "POWER") == 0) units = "relative_complex_rms";
    if (strcmp(ctrl_->productTriggerMode(), "PEAK") == 0) units = "relative_min_rms";
    if (strcmp(ctrl_->productTriggerMode(), "IQ") == 0) units = "relative_magnitude";
    char buf[240];
    if (thr < 0) {
        snprintf(buf, sizeof(buf),
                 "IQTRIGGER mode=off threshold=none source=none eval=host "
                 "spec=not_a_hardware_specification\n");
    } else {
        snprintf(buf, sizeof(buf),
                 "IQTRIGGER mode=%s threshold=%d units=%s source=%s eval=host "
                 "spec=not_a_hardware_specification\n",
                 ctrl_->productTriggerMode(), thr, units, ctrl_->productTriggerSource());
    }
    reply(buf);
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

static void replyTxStatus() {
    IqTxView v;
    iqTxView(&v);
    char buf[256];
    snprintf(buf, sizeof(buf),
             "TXSTATUS enabled=1 state=%s radio_owner=%s configured=%d channel=%u "
             "rate_msps=%u fs_hz=%lu n=%u loaded=%d running=%d nco_clear=forced "
             "freq_abs=UNKNOWN power_dbm=UNKNOWN\n",
             v.state, v.radioOwner, v.configured, v.channel, v.rateMsps,
             v.configured ? 40000000ul : 0ul, (unsigned)v.samples, v.loaded, v.running);
    reply(buf);
}

static void replyTxConfig(const char* args) {
    unsigned channel = 0, rate = 0;
    char extra = 0;
    if (sscanf(args, "%u %u %c", &channel, &rate, &extra) != 2) {
        reply("ERR cfg\n");
        return;
    }
    const char* err = "ok";
    if (!iqTxConfig(channel, rate, &err)) {
        char buf[40];
        snprintf(buf, sizeof(buf), "ERR %s\n", err);
        reply(buf);
        return;
    }
    char buf[160];
    snprintf(buf, sizeof(buf),
             "OK channel=%u rate_msps=40 fs_hz=40000000 freq_abs=UNKNOWN power_dbm=UNKNOWN\n",
             channel);
    reply(buf);
}

static void replyTxLoad(const char* args) {
    unsigned n = 0, crc = 0;
    char extra = 0;
    if (sscanf(args, "%u %x %c", &n, &crc, &extra) != 2) {
        reply("ERR load\n");
        return;
    }
    const iq_tx_caps_t* caps = iq_tx_capabilities();
    if (n < 256 || n > caps->max_samples) {
        reply("ERR bad_samples\n");
        return;
    }
    if (n % caps->loop_alignment_samples) {
        reply("ERR align\n");
        return;
    }
    if (iqTxPlaybackRunning() || (ctrl_ && ctrl_->busy())) {
        reply("ERR busy\n");
        return;
    }
    char ready[32];
    snprintf(ready, sizeof(ready), "READY %u\n", n * 4u);
    reply(ready);

    uint32_t* words = (uint32_t*)heap_caps_malloc((size_t)n * sizeof(uint32_t), MALLOC_CAP_8BIT);
    if (!words) {
        reply("ERR no_mem\n");
        return;
    }
    uint8_t* raw = (uint8_t*)words;
    const size_t need = (size_t)n * 4u;
    size_t got = 0;
    const int64_t t0 = esp_timer_get_time();
    while (got < need && (esp_timer_get_time() - t0) < 20000000) {
        const int chunk = Serial.readBytes(raw + got, need - got);
        if (chunk > 0) got += (size_t)chunk;
    }
    if (got != need) {
        heap_caps_free(words);
        reply("ERR timeout\n");
        return;
    }
    const uint32_t sum = esp_rom_crc32_le(0, raw, need);
    if (sum != crc) {
        heap_caps_free(words);
        char buf[40];
        snprintf(buf, sizeof(buf), "ERR crc %08lx\n", (unsigned long)sum);
        reply(buf);
        return;
    }
    const char* err = "ok";
    if (!iqTxStore(words, n, &err)) {
        heap_caps_free(words);
        char buf[40];
        snprintf(buf, sizeof(buf), "ERR %s\n", err);
        reply(buf);
        return;
    }
    heap_caps_free(words);
    char buf[80];
    snprintf(buf, sizeof(buf), "LOADED n=%u crc=%08lx format=IQ10\n", n, (unsigned long)sum);
    reply(buf);
}

static void replyTxStart() {
    const char* err = "ok";
    if (!iqTxStart(ctrl_ && ctrl_->busy(), &err)) {
        char buf[40];
        snprintf(buf, sizeof(buf), "ERR %s\n", err);
        reply(buf);
        return;
    }
    IqTxView v;
    iqTxView(&v);
    char buf[200];
    snprintf(buf, sizeof(buf),
             "STARTED n=%u channel=%u rate_msps=40 nco_clear=forced "
             "freq_abs=UNKNOWN power_dbm=UNKNOWN\n",
             (unsigned)v.samples, v.channel);
    reply(buf);
}

static void replyTxRestore() {
    if (ctrl_ && ctrl_->busy()) {
        reply("ERR busy\n");
        return;
    }
    const char* err = "ok";
    if (!iqTxRestore(&err)) {
        char buf[160];
        snprintf(buf, sizeof(buf), "ERR %s\n", err);
        reply(buf);
        return;
    }
    WebUi::listenAgain();
    IqTxView v;
    iqTxView(&v);
    char buf[160];
    snprintf(buf, sizeof(buf),
             "OK radio_owner=%s wifi=up ip=%s state=%s freq_abs=UNKNOWN power_dbm=UNKNOWN\n",
             v.radioOwner, WiFi.localIP().toString().c_str(), v.state);
    reply(buf);
}

static void replyTxStop() {
    const bool suspended = networkWifiReconnectHeld();
    const char* err = "ok";
    if (!iqTxStop(&err)) {
        char buf[160];
        snprintf(buf, sizeof(buf), "ERR %s\n", err);
        reply(buf);
        return;
    }
    if (suspended) {
        WebUi::listenAgain();
    }
    IqTxView v;
    iqTxView(&v);
    char buf[120];
    snprintf(buf, sizeof(buf), "STOPPED running=%d radio_owner=%s state=%s\n", v.running,
             v.radioOwner, v.state);
    reply(buf);
}

static void handleLine(const String& raw) {
    String s = raw;
    s.trim();
    if (s.length() == 0) return;

    if (s.equalsIgnoreCase("IQ HELP") || s.equalsIgnoreCase("HELP IQ") ||
        s.equalsIgnoreCase("RX HELP")) {
        reply("IQ HELP product|IQ STATUS|RX STATUS|"
              "IQ CFG <n> <rate> <freq_label>|RX CONFIG <n> <rate> <freq_label>|"
              "IQ CAP|RX CAPTURE|IQ DUMP|CAP16 <n> <rate>|WIFICH|"
              "IQ TRIGGER <POWER|PEAK|IQ|OFF> [threshold]|RX TRIGGER <POWER|PEAK|IQ|OFF> [threshold]|"
              "freq_abs=UNKNOWN|trigger_eval=host|hardware_pretrigger=NOT_PROVEN\n");
        reply("TX HELP product|TX STATUS|TX CONFIG <channel 1..13> <rate_msps>|"
              "TX LOAD <n> <crc32>|TX RADIO release [free|keep]|TX RADIO restore|TX START|TX STOP|"
              "rate_msps=40|freq_abs=UNKNOWN|power_dbm=UNKNOWN|nco_clear=forced\n");
#if ESPHUB_IQ_LAB
        reply("IQ LAB CAP16NW|CADENCE|SENTINEL|PLLPROBE|PLLCAP|PLLHOLD|PLLTRACE|PLLSTATE\n");
#endif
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
        char buf[96];
        snprintf(buf, sizeof(buf), "WIFICH ok=%d chan=%u mhz=%u sec=%d mode=%d\n", ok ? 1 : 0,
                 (unsigned)pri, (unsigned)mhz, (int)sec, (int)mode);
        reply(buf);
        return;
    }
    if (s.equalsIgnoreCase("IQ STATUS") || s.equalsIgnoreCase("RX STATUS")) {
        replyStatus();
        return;
    }
    if (upperPrefix(s, "IQ CFG ") || upperPrefix(s, "RX CONFIG ")) {
        const char* args = s.c_str() + (upperPrefix(s, "IQ CFG ") ? 7 : 10);
        unsigned n = 0, rate = 0, freq = 0;
        if (sscanf(args, "%u %u %u", &n, &rate, &freq) != 3) {
            reply("ERR cfg\n");
            return;
        }
        applyProductConfig(n, rate, freq);
        return;
    }
    if (s.equalsIgnoreCase("IQ CAP") || s.equalsIgnoreCase("RX CAPTURE")) {
        replyCapture();
        return;
    }
    if (upperPrefix(s, "IQ TRIGGER ") || upperPrefix(s, "RX TRIGGER ")) {
        replyTrigger(s.c_str() + 11);
        return;
    }
    if (s.equalsIgnoreCase("IQ TRIGGER") || s.equalsIgnoreCase("RX TRIGGER")) {
        reply("ERR trigger\n");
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
    if (s.equalsIgnoreCase("TX HELP") || s.equalsIgnoreCase("TX STATUS")) {
        if (s.equalsIgnoreCase("TX HELP")) {
            reply("TX HELP product|TX STATUS|TX CONFIG <channel 1..13> <rate_msps>|"
                  "TX LOAD <n> <crc32>|TX RADIO release [free|keep]|TX RADIO restore|TX START|TX STOP|"
                  "rate_msps=40|freq_abs=UNKNOWN|power_dbm=UNKNOWN|nco_clear=forced\n");
        } else {
            replyTxStatus();
        }
        return;
    }
    if (upperPrefix(s, "TX CONFIG ")) {
        replyTxConfig(s.c_str() + 10);
        return;
    }
    if (s.equalsIgnoreCase("TX CONFIG")) {
        reply("ERR cfg\n");
        return;
    }
    if (upperPrefix(s, "TX LOAD ")) {
        replyTxLoad(s.c_str() + 8);
        return;
    }
    if (s.equalsIgnoreCase("TX LOAD")) {
        reply("ERR load\n");
        return;
    }
    if (s.equalsIgnoreCase("TX RADIO release") || s.equalsIgnoreCase("TX RADIO release free") ||
        s.equalsIgnoreCase("TX RADIO release keep")) {
        if (ctrl_ && ctrl_->busy()) {
            reply("ERR busy\n");
            return;
        }
        const bool keep = s.equalsIgnoreCase("TX RADIO release keep");
        const char* err = "ok";
        if (!iqTxRelease(keep ? IQ_WIFI_KEEP : IQ_WIFI_FREE, &err)) {
            char buf[48];
            snprintf(buf, sizeof(buf), "ERR %s\n", err);
            reply(buf);
            return;
        }
        if (keep) {
            reply("OK radio_owner=hub wifi=up policy=keep freq_abs=UNKNOWN power_dbm=UNKNOWN\n");
        } else {
            reply("OK radio_owner=released wifi=down policy=free freq_abs=UNKNOWN power_dbm=UNKNOWN\n");
        }
        return;
    }
    if (s.equalsIgnoreCase("TX RADIO restore")) {
        replyTxRestore();
        return;
    }
    if (upperPrefix(s, "TX RADIO")) {
        reply("ERR radio\n");
        return;
    }
    if (s.equalsIgnoreCase("TX START")) {
        replyTxStart();
        return;
    }
    if (s.equalsIgnoreCase("TX STOP")) {
        replyTxStop();
        return;
    }
    if (upperPrefix(s, "TX ")) {
        reply("ERR unknown\n");
        return;
    }
#if ESPHUB_IQ_LAB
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
    /* One set_chanfreq(2412) and one set_rf_freq_offset(0, 2405, 0). CAP16 is unchanged. */
    if (s.equalsIgnoreCase("PLLTRACE")) {
        if (!ctrl_) {
            reply("ERR not_ready\n");
            return;
        }
        constexpr uint16_t kN = 16380;
        constexpr uint8_t kRate = 6;
        const size_t frame = (size_t)kN * 2u;
        const size_t need = frame * 2u;
        uint8_t* buf = (uint8_t*)heap_caps_malloc(need, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
        if (!buf) buf = (uint8_t*)heap_caps_malloc(need, MALLOC_CAP_8BIT);
        IqTraceWrite* writes = (IqTraceWrite*)heap_caps_malloc(
            sizeof(IqTraceWrite) * IQ_TRACE_MAX_WRITES, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
        if (!writes) {
            writes = (IqTraceWrite*)heap_caps_malloc(sizeof(IqTraceWrite) * IQ_TRACE_MAX_WRITES,
                                                     MALLOC_CAP_8BIT);
        }
        if (!buf || !writes) {
            if (buf) heap_caps_free(buf);
            if (writes) heap_caps_free(writes);
            reply("ERR no_mem\n");
            return;
        }
        IqCaptureConfig cfg = ctrl_->config();
        cfg.samples = kN;
        cfg.rateCode = kRate;
        cfg.freqMhz = 2405;
        cfg.restoreWifi = true;
        IqTraceSnap snaps[IQ_TRACE_SNAPS];
        IqTraceWrite tail[IQ_TRACE_TAIL];
        IqHoldDump caps[2];
        IqTraceMeta meta{};
        IqCaptureError e = ctrl_->adapter().tuneTrace(cfg, buf, snaps, writes, tail, caps, &meta);
        if (e != IQ_OK) {
            heap_caps_free(buf);
            heap_caps_free(writes);
            char err[64];
            snprintf(err, sizeof(err), "ERR %s\n", iqErrorName(e));
            reply(err);
            return;
        }
        char line[480];
        snprintf(line, sizeof(line),
                 "PLLMETA t0_us=%lu hook=%u abi=%u abi_match=%u table=%08lx fn188=%08lx fn190=%08lx "
                 "fn194=%08lx fn198=%08lx writes=%lu stored=%u ckgen_wrote=%u s1=%lu s1_done=%lu "
                 "s3=%lu s3_done=%lu\n",
                 (unsigned long)meta.t0AbsUs, (unsigned)meta.hookOk, (unsigned)meta.abi,
                 (unsigned)meta.abiMatch, (unsigned long)meta.table, (unsigned long)meta.fn188,
                 (unsigned long)meta.fn190, (unsigned long)meta.fn194, (unsigned long)meta.fn198,
                 (unsigned long)meta.writeTotal, (unsigned)meta.writeStored, (unsigned)meta.ckgenWrote,
                 (unsigned long)meta.s1Us, (unsigned long)meta.s1DoneUs, (unsigned long)meta.s3Us,
                 (unsigned long)meta.s3DoneUs);
        reply(line);
        reply("PLLDIG nco_word=UNKNOWN nco_en=UNKNOWN nco_phase=UNKNOWN nco_reset=UNKNOWN "
              "playback=UNKNOWN filter=UNKNOWN agc_mode=UNKNOWN agc_gain=UNKNOWN\n");
        auto print_snap = [&](const IqTraceSnap& sn) {
            char r62[80];
            char r63[40];
            int p = 0;
            r62[0] = 0;
            for (int i = 0; i < 13; i++) {
                p += snprintf(r62 + p, (size_t)(sizeof(r62) - p), "%s%02x", i ? "," : "", sn.r62[i]);
            }
            p = 0;
            r63[0] = 0;
            for (int i = 0; i < 6; i++) {
                p += snprintf(r63 + p, (size_t)(sizeof(r63) - p), "%s%02x", i ? "," : "", sn.r63[i]);
            }
            const unsigned w = ((unsigned)sn.r63[3] << 16) | ((unsigned)sn.r63[4] << 8) |
                               (unsigned)sn.r63[5];
            const unsigned cap = (unsigned)sn.r62[1] + ((sn.r62[2] & 0x10u) ? 256u : 0u);
            snprintf(line, sizeof(line),
                     "PLLSNAP id=%s t_us=%lu r62=%s r63=%s r65=%02x r67h0=%02x,%02x r67h1=%02x,%02x "
                     "w=%06x cap=%u\n",
                     sn.id, (unsigned long)sn.tUs, r62, r63, sn.r65_0, sn.r67_4_h0, sn.r67_5_h0,
                     sn.r67_4_h1, sn.r67_5_h1, w, cap);
            reply(line);
        };
        print_snap(snaps[0]);
        print_snap(snaps[1]);
        snprintf(line, sizeof(line), "PLLSTEP id=S1 t_us=%lu t_done_us=%lu op=set_chanfreq mhz=2412\n",
                 (unsigned long)meta.s1Us, (unsigned long)meta.s1DoneUs);
        reply(line);
        print_snap(snaps[2]);
        snprintf(line, sizeof(line),
                 "PLLSTEP id=S3 t_us=%lu t_done_us=%lu op=set_rf_freq_offset mhz=2405\n",
                 (unsigned long)meta.s3Us, (unsigned long)meta.s3DoneUs);
        reply(line);
        for (int i = 3; i <= 7; i++) print_snap(snaps[i]);
        auto print_wr = [&](const IqTraceWrite& w) {
            print_plli2c(w, 0);
            yield();
        };
        for (uint16_t i = 0; i < meta.writeStored; i++) {
            print_wr(writes[i]);
        }
        if (meta.writeTotal > meta.writeStored) {
            uint32_t lastUs = meta.writeStored ? writes[meta.writeStored - 1].tUs : 0;
            uint16_t extra = 0;
            for (uint8_t i = 0; i < meta.tailCount; i++) {
                if (tail[i].tUs > lastUs || meta.writeStored == 0) extra++;
            }
            snprintf(line, sizeof(line), "PLLGAP dropped=%lu tail=%u\n",
                     (unsigned long)(meta.writeTotal - meta.writeStored - extra), extra);
            reply(line);
            for (uint8_t i = 0; i < meta.tailCount; i++) {
                if (tail[i].tUs > lastUs || meta.writeStored == 0) print_wr(tail[i]);
            }
        }
        for (unsigned i = 0; i < 2; i++) {
            if (i == 1) print_snap(snaps[9]);
            snprintf(line, sizeof(line),
                     "PLLCAP i=%u step=%s format=CAP16 n=%u rate=%u fs_hz=%lu err=%s rail=%u "
                     "done=%u crc=%08lx us=%lu owner=%08lx lane_written=000c2040 bank=3fcd0000 "
                     "trigger=bit19_pulse\n",
                     i, i == 0 ? "S8" : "S11", (unsigned)kN, (unsigned)kRate, 16000000ul,
                     iqErrorName(caps[i].error), (unsigned)caps[i].rail, (unsigned)meta.doneBit[i],
                     (unsigned long)caps[i].crc32, (unsigned long)caps[i].durationUs,
                     (unsigned long)meta.ownerBefore[i]);
            reply(line);
            if (caps[i].error == IQ_OK) {
                char h[96];
                snprintf(h, sizeof(h), "DATA %u %08lx %lu\n", (unsigned)kN,
                         (unsigned long)caps[i].crc32, (unsigned long)caps[i].durationUs);
                Serial.print(h);
                Serial.write(buf + (size_t)i * frame, frame);
            }
            print_snap(i == 0 ? snaps[8] : snaps[10]);
        }
        reply("PLLTRACEEND\n");
        heap_caps_free(buf);
        heap_caps_free(writes);
        return;
    }
    /* One hooked tune. CHAN logs set_chanfreq. OFF logs only set_rf_freq_offset
     * after an unhooked set_chanfreq(2412). No CKGEN write. */
    if (upperPrefix(s, "PLLSTATE ")) {
        if (!ctrl_) {
            reply("ERR not_ready\n");
            return;
        }
        char kind[8] = {0};
        unsigned mhz = 0;
        unsigned rate = 6;
        if (sscanf(s.c_str() + 9, "%7s %u %u", kind, &mhz, &rate) < 2) {
            reply("ERR parse\n");
            return;
        }
        for (char* p = kind; *p; ++p) *p = (char)toupper((unsigned char)*p);
        uint8_t mode = 0;
        if (strcmp(kind, "CHAN") == 0) {
            mode = 1;
        } else if (strcmp(kind, "OFF") == 0) {
            mode = 2;
        } else {
            reply("ERR parse\n");
            return;
        }
        if (!state_mhz_ok(mhz) || (rate != 0 && rate != 1 && rate != 6)) {
            reply("ERR parse\n");
            return;
        }
        constexpr uint16_t kN = 16380;
        const size_t frame = (size_t)kN * 2u;
        uint8_t* buf = (uint8_t*)heap_caps_malloc(frame, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
        if (!buf) buf = (uint8_t*)heap_caps_malloc(frame, MALLOC_CAP_8BIT);
        IqTraceWrite* writes = (IqTraceWrite*)heap_caps_malloc(
            sizeof(IqTraceWrite) * IQ_TRACE_MAX_WRITES, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
        if (!writes) {
            writes = (IqTraceWrite*)heap_caps_malloc(sizeof(IqTraceWrite) * IQ_TRACE_MAX_WRITES,
                                                     MALLOC_CAP_8BIT);
        }
        if (!buf || !writes) {
            if (buf) heap_caps_free(buf);
            if (writes) heap_caps_free(writes);
            reply("ERR no_mem\n");
            return;
        }
        IqCaptureConfig cfg = ctrl_->config();
        cfg.samples = kN;
        cfg.rateCode = (uint8_t)rate;
        cfg.freqMhz = (uint16_t)mhz;
        cfg.restoreWifi = true;
        IqStateSnap snaps[IQ_STATE_SNAPS];
        IqTraceWrite tail[IQ_TRACE_TAIL];
        IqHoldDump cap{};
        IqTraceMeta meta{};
        IqCaptureError e = ctrl_->adapter().tuneState((uint16_t)mhz, mode, cfg, buf, snaps, writes, tail, &cap, &meta);
        if (e != IQ_OK) {
            heap_caps_free(buf);
            heap_caps_free(writes);
            char err[64];
            snprintf(err, sizeof(err), "ERR %s\n", iqErrorName(e));
            reply(err);
            return;
        }
        char line[640];
        snprintf(line, sizeof(line),
                 "PLLMETA t0_us=%lu hook=%u tail_hook=%u abi=%u abi_match=%u mode=%s mhz=%u "
                 "table=%08lx fn188=%08lx fn190=%08lx fn194=%08lx fn198=%08lx writes=%lu stored=%u "
                 "s1=%lu s1_done=%lu s3=%lu s3_done=%lu snaps=%u\n",
                 (unsigned long)meta.t0AbsUs, (unsigned)meta.hookOk, (unsigned)meta.tailHooked,
                 (unsigned)meta.abi, (unsigned)meta.abiMatch, mode == 1 ? "CHAN" : "OFF", mhz,
                 (unsigned long)meta.table, (unsigned long)meta.fn188, (unsigned long)meta.fn190,
                 (unsigned long)meta.fn194, (unsigned long)meta.fn198, (unsigned long)meta.writeTotal,
                 (unsigned)meta.writeStored, (unsigned long)meta.s1Us, (unsigned long)meta.s1DoneUs,
                 (unsigned long)meta.s3Us, (unsigned long)meta.s3DoneUs, (unsigned)meta.snapCount);
        reply(line);
        auto print_state = [&](const IqStateSnap& sn) {
            char r62[80];
            char r63[40];
            int p = 0;
            r62[0] = 0;
            for (int i = 0; i < 13; i++) {
                p += snprintf(r62 + p, (size_t)(sizeof(r62) - p), "%s%02x", i ? "," : "", sn.r62[i]);
            }
            p = 0;
            r63[0] = 0;
            for (int i = 0; i < 6; i++) {
                p += snprintf(r63 + p, (size_t)(sizeof(r63) - p), "%s%02x", i ? "," : "", sn.r63[i]);
            }
            const unsigned w = ((unsigned)sn.r63[3] << 16) | ((unsigned)sn.r63[4] << 8) | (unsigned)sn.r63[5];
            snprintf(line, sizeof(line),
                     "PLLSTATESNAP id=%s t_us=%lu r62=%s r63=%s r65=%02x "
                     "r66=%02x,%02x,%02x,%02x r67h0=%02x,%02x r67h1=%02x,%02x "
                     "r62_05=%02x r62_07=%02x r62_12=%02x w=%06x\n",
                     sn.id, (unsigned long)sn.tUs, r62, r63, sn.r65_0, sn.r66_2, sn.r66_3, sn.r66_4,
                     sn.r66_8, sn.r67_4_h0, sn.r67_5_h0, sn.r67_4_h1, sn.r67_5_h1, sn.r62[5], sn.r62[7],
                     sn.r62[12], w);
            reply(line);
            snprintf(line, sizeof(line),
                     "PLLMMIO id=%s e0c4=%08lx e150=%08lx e170=%08lx c130=%08lx\n",
                     sn.id, (unsigned long)sn.mmioE0c4, (unsigned long)sn.mmioE150,
                     (unsigned long)sn.mmioE170, (unsigned long)sn.mmioC130);
            reply(line);
        };
        for (uint8_t i = 0; i < meta.snapCount && i < IQ_STATE_SNAPS; i++) print_state(snaps[i]);
        if (!meta.hookOk) {
            reply("PLLSTATEEND hook=0\n");
            heap_caps_free(buf);
            heap_caps_free(writes);
            return;
        }
        snprintf(line, sizeof(line),
                 "PLLSTEP id=TUNE t_us=%lu t_done_us=%lu op=%s mhz=%u prep_in_trace=0\n",
                 (unsigned long)meta.s1Us, (unsigned long)meta.s1DoneUs,
                 mode == 1 ? "set_chanfreq" : "set_rf_freq_offset", mhz);
        reply(line);
        snprintf(line, sizeof(line), "PLLSTEP id=TAIL t_us=%lu t_done_us=%lu hooked=%u\n",
                 (unsigned long)meta.s3Us, (unsigned long)meta.s3DoneUs, (unsigned)meta.tailHooked);
        reply(line);
        for (uint16_t i = 0; i < meta.writeStored; i++) {
            print_plli2c(writes[i], mode);
            yield();
        }
        if (meta.writeTotal > meta.writeStored) {
            uint32_t lastUs = meta.writeStored ? writes[meta.writeStored - 1].tUs : 0;
            uint16_t extra = 0;
            for (uint8_t i = 0; i < meta.tailCount; i++) {
                if (tail[i].tUs > lastUs || meta.writeStored == 0) extra++;
            }
            snprintf(line, sizeof(line), "PLLGAP dropped=%lu tail=%u\n",
                     (unsigned long)(meta.writeTotal - meta.writeStored - extra), extra);
            reply(line);
            for (uint8_t i = 0; i < meta.tailCount; i++) {
                if (tail[i].tUs > lastUs || meta.writeStored == 0) print_plli2c(tail[i], mode);
            }
        }
        const uint32_t fs = iqRateCodeToHz((uint8_t)rate);
        snprintf(line, sizeof(line),
                 "PLLCAP i=0 step=CAP format=CAP16 n=%u rate=%u fs_hz=%lu err=%s rail=%u "
                 "done=%u crc=%08lx us=%lu owner=%08lx\n",
                 (unsigned)kN, rate, (unsigned long)fs, iqErrorName(cap.error), (unsigned)cap.rail,
                 (unsigned)meta.doneBit[0], (unsigned long)cap.crc32, (unsigned long)cap.durationUs,
                 (unsigned long)meta.ownerBefore[0]);
        reply(line);
        if (cap.error == IQ_OK) {
            char h[96];
            snprintf(h, sizeof(h), "DATA %u %08lx %lu\n", (unsigned)kN, (unsigned long)cap.crc32,
                     (unsigned long)cap.durationUs);
            Serial.print(h);
            Serial.write(buf, frame);
        }
        reply("PLLSTATEEND hook=1\n");
        heap_caps_free(buf);
        heap_caps_free(writes);
        return;
    }
#endif /* ESPHUB_IQ_LAB */
    reply("ERR unknown\n");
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
