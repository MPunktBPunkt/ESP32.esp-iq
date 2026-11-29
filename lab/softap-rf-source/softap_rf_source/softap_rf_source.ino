/**
 * External lab SoftAP RF source for ESP32.esp-iq Phase 6 loopback.
 * Target: classic ESP32 (e.g. WEMOS D1 mini32) — NOT ESP32-S3 tone/polar TX.
 *
 * Serial 115200, LF commands:
 *   HELP | STATUS | CH <1-13> | ON | OFF | BEACON <0|1>
 *
 * ON  = SoftAP advertising on selected channel (OFDM Wi-Fi, not CW tone)
 * OFF = SoftAP stopped (RF idle aside from crystal leakage)
 */
#include <WiFi.h>
#include <WiFiUdp.h>

static const char* AP_SSID = "espiq-lab-tx";
static const char* AP_PASS = "loopback1";  // >=8 chars

static int channel_ = 6;
static bool on_ = false;
static bool beacon_flood_ = false;
static uint32_t last_flood_ms_ = 0;
static String line_;

static void reply(const char* s) { Serial.println(s); }

static uint16_t chan_to_mhz(int ch) {
  if (ch == 14) return 2484;
  if (ch < 1) ch = 1;
  if (ch > 13) ch = 13;
  return (uint16_t)(2412 + (ch - 1) * 5);
}

static void print_status() {
  char buf[192];
  snprintf(buf, sizeof(buf),
           "STATUS on=%d ch=%d freq_mhz=%u ssid=%s mac=%s flood=%d",
           on_ ? 1 : 0, channel_, (unsigned)chan_to_mhz(channel_), AP_SSID,
           WiFi.softAPmacAddress().c_str(), beacon_flood_ ? 1 : 0);
  reply(buf);
}

static bool ap_on() {
  WiFi.mode(WIFI_AP);
  bool ok = WiFi.softAP(AP_SSID, AP_PASS, channel_, false /*ssid hidden*/, 4);
  on_ = ok;
  return ok;
}

static void ap_off() {
  WiFi.softAPdisconnect(true);
  WiFi.mode(WIFI_OFF);
  on_ = false;
  beacon_flood_ = false;
}

static void handle(const String& raw) {
  String s = raw;
  s.trim();
  if (s.length() == 0) return;
  if (s.equalsIgnoreCase("HELP")) {
    reply("HELP|STATUS|CH <1-13>|ON|OFF|BEACON <0|1>");
    return;
  }
  if (s.equalsIgnoreCase("STATUS")) {
    print_status();
    return;
  }
  if (s.startsWith("CH ") || s.startsWith("ch ")) {
    int ch = s.substring(3).toInt();
    if (ch < 1 || ch > 13) {
      reply("ERR bad_channel");
      return;
    }
    channel_ = ch;
    if (on_) {
      ap_off();
      delay(50);
      if (!ap_on()) {
        reply("ERR softap_fail");
        return;
      }
    }
    print_status();
    return;
  }
  if (s.equalsIgnoreCase("ON")) {
    if (!ap_on()) {
      reply("ERR softap_fail");
      return;
    }
    print_status();
    return;
  }
  if (s.equalsIgnoreCase("OFF")) {
    ap_off();
    print_status();
    return;
  }
  if (s.startsWith("BEACON ")) {
    int v = s.substring(7).toInt();
    beacon_flood_ = (v != 0) && on_;
    print_status();
    return;
  }
  reply("ERR unknown_cmd");
}

void setup() {
  Serial.begin(115200);
  delay(300);
  WiFi.persistent(false);
  ap_off();
  reply("softap-rf-source ready");
  print_status();
}

void loop() {
  while (Serial.available()) {
    char c = (char)Serial.read();
    if (c == '\r') continue;
    if (c == '\n') {
      handle(line_);
      line_ = "";
    } else if (line_.length() < 80) {
      line_ += c;
    }
  }
  /* Optional: short UDP bursts to increase airtime while SoftAP is on. */
  if (beacon_flood_ && on_ && (millis() - last_flood_ms_ > 20)) {
    last_flood_ms_ = millis();
    WiFiUDP udp;
    udp.begin(4210);
    IPAddress bcast = WiFi.softAPIP();
    bcast[3] = 255;
    udp.beginPacket(bcast, 4210);
    const char payload[] = "espiq-lab-tx-flood";
    udp.write((const uint8_t*)payload, sizeof(payload) - 1);
    udp.endPacket();
    udp.stop();
  }
}
