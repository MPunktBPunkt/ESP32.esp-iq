/**
 * @file IqRemoteTcp.cpp
 * @brief IQTX v1 TCP server for remote CAP16 delivery.
 *
 * Wire frame (little-endian):
 *   magic[4]="IQTX"
 *   version u8=1
 *   flags u8   bit0=q_negated_on_wire
 *   reserved u16=0
 *   capture_id u32
 *   sample_rate_hz u32
 *   sample_count u32
 *   capture_us u32
 *   freq_mhz u32          // tuning metadata only
 *   payload_bytes u32
 *   payload_crc32 u32     // zlib/esp_rom CRC of CAP16 payload
 *   unix_ts u32           // 0 if unknown
 *   payload[payload_bytes]
 *   frame_crc32 u32       // CRC of header(40) || payload
 *
 * Text commands (LF-terminated):
 *   PING
 *   LAST
 *   CAP <samples> <rateCode> <freqMhz>
 */

#include "../core/EspHubConfig.h"

#if ESPHUB_ENABLE_IQ_MODULE

#include "IqRemoteTcp.h"

#include "../core/DiagLog.h"

#include <esp_rom_crc.h>
#include <string.h>
#include <time.h>

static constexpr size_t kHdrLen = 40;

static void put_u16(uint8_t* p, uint16_t v) {
    p[0] = (uint8_t)(v & 0xff);
    p[1] = (uint8_t)((v >> 8) & 0xff);
}
static void put_u32(uint8_t* p, uint32_t v) {
    p[0] = (uint8_t)(v & 0xff);
    p[1] = (uint8_t)((v >> 8) & 0xff);
    p[2] = (uint8_t)((v >> 16) & 0xff);
    p[3] = (uint8_t)((v >> 24) & 0xff);
}

static IqRemoteTcp* s_live = nullptr;

void IqRemoteTcp::begin(IqCaptureController* ctrl, uint16_t port) {
    ctrl_ = ctrl;
    port_ = port ? port : kDefaultPort;
    server_ = WiFiServer(port_);
    begun_ = true;
    s_live = this;
    DiagLog::printf("[IQ] IqRemoteTcp begin port=%u\n", (unsigned)port_);
    ensureListening();
}

void IqRemoteTcp::suspend() {
    if (listening_) server_.stop();
    listening_ = false;
    lastWifi_ = WL_IDLE_STATUS;
}

void IqRemoteTcp::suspendLive() {
    if (s_live) s_live->suspend();
}

void IqRemoteTcp::ensureListening() {
    if (!begun_) return;
    wl_status_t st = WiFi.status();
    if (st == WL_CONNECTED) {
        if (!listening_ || lastWifi_ != WL_CONNECTED) {
            server_.begin();
            listening_ = true;
            DiagLog::printf("[IQ] IqRemoteTcp listen %s:%u\n", WiFi.localIP().toString().c_str(),
                            (unsigned)port_);
        }
    } else {
        if (listening_) server_.stop();
        listening_ = false;
    }
    lastWifi_ = st;
}

void IqRemoteTcp::loop() {
    if (!begun_ || !ctrl_) return;
    ensureListening();
    if (!listening_) return;

    WiFiClient client = server_.available();
    if (!client) return;
    client.setTimeout(8000);
    handleClient(client);
    if (client.connected()) client.stop();
}

void IqRemoteTcp::sendErr(WiFiClient& client, const char* code) {
    rejects_++;
    char buf[96];
    snprintf(buf, sizeof(buf), "ERR %s\n", code);
    client.print(buf);
}

bool IqRemoteTcp::sendIqtx(WiFiClient& client, const IqCaptureResult& r) {
    if (r.error != IQ_OK || !r.payload || !r.crcValid || r.payloadBytes == 0) {
        sendErr(client, "no_capture");
        return false;
    }
    if (r.payloadBytes != (uint32_t)r.samples * 2u) {
        sendErr(client, "bad_length");
        return false;
    }

    uint8_t hdr[kHdrLen];
    memset(hdr, 0, sizeof(hdr));
    hdr[0] = 'I';
    hdr[1] = 'Q';
    hdr[2] = 'T';
    hdr[3] = 'X';
    hdr[4] = 1;     // version
    hdr[5] = 0x01;  // flags: q_negated_on_wire
    put_u16(hdr + 6, 0);
    put_u32(hdr + 8, r.captureId);
    put_u32(hdr + 12, r.sampleRateHz);
    put_u32(hdr + 16, r.samples);
    put_u32(hdr + 20, r.durationUs);
    put_u32(hdr + 24, r.freqMhz);
    put_u32(hdr + 28, r.payloadBytes);
    put_u32(hdr + 32, r.crc32);
    put_u32(hdr + 36, 0);  // unix_ts UNKNOWN

    uint32_t frameCrc = esp_rom_crc32_le(0, hdr, kHdrLen);
    frameCrc = esp_rom_crc32_le(frameCrc, r.payload, r.payloadBytes);

    if (client.write(hdr, kHdrLen) != kHdrLen) {
        sendErr(client, "write_hdr");
        return false;
    }
    size_t left = r.payloadBytes;
    const uint8_t* p = r.payload;
    while (left) {
        size_t chunk = left > 1024 ? 1024 : left;
        size_t n = client.write(p, chunk);
        if (n == 0) {
            rejects_++;
            return false;
        }
        p += n;
        left -= n;
    }
    uint8_t crcBuf[4];
    put_u32(crcBuf, frameCrc);
    if (client.write(crcBuf, 4) != 4) {
        rejects_++;
        return false;
    }
    framesSent_++;
    DiagLog::printf("[IQ] IQTX sent id=%lu bytes=%lu frame_crc=%08lx\n",
                    (unsigned long)r.captureId, (unsigned long)r.payloadBytes,
                    (unsigned long)frameCrc);
    return true;
}

void IqRemoteTcp::handleClient(WiFiClient& client) {
    String line;
    line.reserve(96);
    uint32_t t0 = millis();
    while (client.connected() && millis() - t0 < 8000) {
        while (client.available()) {
            char c = (char)client.read();
            if (c == '\r') continue;
            if (c == '\n') goto got_line;
            if (line.length() < 120) line += c;
            t0 = millis();
        }
        delay(1);
    }
    sendErr(client, "timeout");
    return;

got_line:
    line.trim();
    if (line.length() == 0) {
        sendErr(client, "empty");
        return;
    }

    if (line.equalsIgnoreCase("PING")) {
        client.print("PONG\n");
        return;
    }

    if (line.equalsIgnoreCase("LAST")) {
        sendIqtx(client, ctrl_->last());
        return;
    }

    if (line.startsWith("CAP ") || line.equalsIgnoreCase("CAP")) {
        unsigned n = IQ_CAP16_DEFAULT_SAMPLES;
        unsigned rate = IQ_RATE_80MS;
        unsigned freq = 2442;
        if (line.length() > 4) {
            if (sscanf(line.c_str() + 4, "%u %u %u", &n, &rate, &freq) < 1) {
                sendErr(client, "bad_cap_args");
                return;
            }
        }
        if (n < 256 || n > IQ_CAP16_MAX_SAMPLES) {
            sendErr(client, "bad_samples");
            return;
        }
        if (iqRateCodeToHz((uint8_t)rate) == 0) {
            sendErr(client, "bad_rate");
            return;
        }

        /* ACK before dump — WiFi (and this TCP session) will drop during capture. */
        client.print("ACK CAP\n");
        client.flush();
        delay(20);

        IqCaptureConfig cfg;
        cfg.samples = (uint16_t)n;
        cfg.rateCode = (uint8_t)rate;
        cfg.freqMhz = (uint16_t)freq;
        ctrl_->configure(cfg);
        IqCaptureError e = ctrl_->capture();
        /* Connection almost certainly dead after WiFi stop/start. If somehow
         * still up, try to deliver; otherwise client reconnects with LAST. */
        if (client.connected() && e == IQ_OK) {
            sendIqtx(client, ctrl_->last());
        }
        listening_ = false;  // force re-listen after WiFi recovery
        return;
    }

    sendErr(client, "unknown_cmd");
}

#endif /* ESPHUB_ENABLE_IQ_MODULE */
