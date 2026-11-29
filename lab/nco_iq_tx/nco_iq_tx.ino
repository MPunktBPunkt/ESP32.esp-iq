/**
 * Phase-9 lab: minimal research/iq-tx style bring-up on ESP32-S3.
 *
 * Ports the verified sequence from esp32-iq-tx firmware/src/targets/esp32s3.c:
 *   tone prep → optional 3× NCO bit18 clear → bank grant → PLAY @ 0x60033D64
 *
 * UART0 protocol @ 2000000 (CH343). Not integrated into ESP32.esp-iq (RX-only).
 *
 * Commands (newline-terminated):
 *   INFO | CH <1..13> | RATE 40|80 | NCO 0|1 | STOP | TXTONE 0|1
 *   LOAD <n> <crc32hex>   then n×4 little-endian IQ10 words
 *   START                 loop PLAY with current NCO mode
 *   HOLD <ms>             START then STOP after ms (for CAP sync)
 */
#include <Arduino.h>
#include <string.h>
#include <stdlib.h>
#include <esp_rom_crc.h>
#include <esp_wifi.h>
#include <esp_phy_init.h>
#include <esp_phy_cert_test.h>
#include <esp_private/periph_ctrl.h>
#include <soc/soc.h>
#include <soc/periph_defs.h>

#define SRAM_BASE 0x3fcd0000u
#define SRAM_END 0x3fce0000u
#define OWNER 0x600c101cu
#define ADC_REG 0x60033d5cu
#define PLAY 0x60033d64u
#define MAX_SAMPLES 16128u

extern "C" {
void rom_pbus_debugmode(void);
void rom_pbus_workmode(void);
void rom_pbus_xpd_tx_on(unsigned, unsigned);
void rom_pbus_xpd_tx_off(void);
void rom_pbus_xpd_rx_off(void);
void rom_set_txclk_en(unsigned);
void rom_set_rxclk_en(unsigned);
void rom_dac_rate_set(unsigned);
void rom_loopback_mode_en(unsigned);
void rom_set_loopback_gain(unsigned, unsigned, unsigned);
void force_txon_mode(unsigned, unsigned, unsigned);
void stop_tx_tone(unsigned);
void set_chanfreq(unsigned, unsigned);
}

static HardwareSerial &Port = Serial0; /* UART0 → CH343 */
static uint32_t owner_idle;
static unsigned channel = 1;
static unsigned backoff_qdb = 0;
static uint32_t sample_rate_hz = 40000000;
static bool nco_clear = true;
static bool rf_ready = false;
static size_t loaded = 0;
static bool running = false;
static char linebuf[96];
static size_t linelen = 0;

static inline void fence(void) { __asm__ volatile("memw" ::: "memory"); }

static void reply(const char *s) { Port.print(s); }

static uint32_t pack_iq10(int16_t i, int16_t q) {
  return ((uint32_t)i & 1023u) | (((uint32_t)q & 1023u) << 10);
}

static void rf_stop(void) {
  REG_WRITE(PLAY, 0);
  REG_WRITE(ADC_REG, 0);
  stop_tx_tone(0);
  force_txon_mode(0, 0, 0);
  rom_loopback_mode_en(0);
  rom_pbus_xpd_tx_off();
  rom_pbus_xpd_rx_off();
  rom_set_txclk_en(0);
  rom_set_rxclk_en(0);
  rom_pbus_workmode();
  REG_WRITE(OWNER, owner_idle);
  fence();
  running = false;
}

static bool rf_init(void) {
  wifi_init_config_t wifi = WIFI_INIT_CONFIG_DEFAULT();
  wifi.nvs_enable = false;
  wifi.static_rx_buf_num = 4;
  wifi.dynamic_rx_buf_num = 8;
  wifi.dynamic_tx_buf_num = 8;
  if (esp_wifi_init(&wifi) != ESP_OK) return false;
  esp_wifi_set_storage(WIFI_STORAGE_RAM);
  esp_wifi_set_mode(WIFI_MODE_STA);
  esp_wifi_start();
  esp_wifi_set_ps(WIFI_PS_NONE);
  esp_wifi_stop();
  esp_wifi_deinit();
  esp_wifi_power_domain_on();
  periph_module_enable(PERIPH_WIFI_MODULE);
  esp_phy_enable(PHY_MODEM_WIFI);
  esp_phy_rftest_config(1);
  esp_phy_rftest_init();
  esp_phy_tx_contin_en(false);
  esp_phy_cbw40m_en(false);
  owner_idle = REG_READ(OWNER) & ~15u;
  rf_stop();
  rf_ready = true;
  return true;
}

static bool rf_start_play(void) {
  if (!rf_ready || !loaded) return false;
  unsigned dac_clock = (sample_rate_hz == 40000000u) ? 1u : 0u;
  set_chanfreq(2412 + 5 * (channel - 1), 0);
  stop_tx_tone(0);
  rom_pbus_debugmode();
  rom_set_txclk_en(1);
  rom_dac_rate_set(dac_clock);
  rom_pbus_xpd_tx_on(0, 128);
  rom_set_rxclk_en(1);
  rom_set_loopback_gain(0, 0x104, 128);
  rom_loopback_mode_en(1);
  force_txon_mode(1, 0, 10);
  esp_rom_delay_us(20);
  rom_loopback_mode_en(0);
  esp_phy_wifi_tx_tone(1, channel, backoff_qdb);
  rom_set_txclk_en(1);
  rom_set_rxclk_en(0);
  rom_dac_rate_set(dac_clock);
  if (nco_clear) {
    REG_CLR_BIT(0x60006040, BIT(18));
    REG_CLR_BIT(0x60006044, BIT(18));
    REG_CLR_BIT(0x6000604c, BIT(18));
  }
  REG_WRITE(ADC_REG, 0);
  REG_WRITE(PLAY, 0);
  REG_WRITE(OWNER, owner_idle | 4u);
  uint32_t control = (uint32_t)loaded | (((uint32_t)loaded & 255u) << 20) | BIT(19);
  if (!dac_clock) control |= BIT(15);
  REG_WRITE(PLAY, control);
  fence();
  REG_WRITE(PLAY, control | BIT(31));
  fence();
  running = true;
  return true;
}

static bool load_words(size_t n, uint32_t expect_crc) {
  if (n < 256 || n > MAX_SAMPLES || (n % 256) != 0) {
    reply("ERR align\n");
    return false;
  }
  char h[40];
  snprintf(h, sizeof(h), "READY %u\n", (unsigned)(n * 4u));
  reply(h);
  volatile uint32_t *dest = (volatile uint32_t *)SRAM_BASE;
  REG_WRITE(OWNER, owner_idle);
  fence();
  uint8_t *raw = (uint8_t *)malloc(n * 4u);
  if (!raw) {
    reply("ERR oom\n");
    return false;
  }
  size_t got = 0;
  uint32_t t0 = millis();
  while (got < n * 4u && (millis() - t0) < 15000) {
    while (Port.available() && got < n * 4u) raw[got++] = (uint8_t)Port.read();
  }
  if (got != n * 4u) {
    free(raw);
    reply("ERR upload_timeout\n");
    return false;
  }
  uint32_t crc = esp_rom_crc32_le(0, raw, n * 4u);
  if (expect_crc && crc != expect_crc) {
    free(raw);
    snprintf(h, sizeof(h), "ERR crc %08lx\n", (unsigned long)crc);
    reply(h);
    return false;
  }
  for (size_t i = 0; i < n; i++) {
    dest[i] = ((uint32_t)raw[4 * i]) | ((uint32_t)raw[4 * i + 1] << 8) |
              ((uint32_t)raw[4 * i + 2] << 16) | ((uint32_t)raw[4 * i + 3] << 24);
  }
  fence();
  free(raw);
  loaded = n;
  snprintf(h, sizeof(h), "LOADED %u\n", (unsigned)n);
  reply(h);
  return true;
}

static void handle_line(char *s) {
  while (*s == ' ' || *s == '\t') s++;
  size_t L = strlen(s);
  while (L && (s[L - 1] == '\r' || s[L - 1] == ' ')) s[--L] = 0;
  if (!L) return;

  unsigned a = 0, b = 0;
  char extra = 0;
  if (!strcmp(s, "INFO")) {
    char h[96];
    snprintf(h, sizeof(h),
             "NCO-IQ-TX ch=%u rate=%lu nco=%u loaded=%u run=%u play=%08lx\n", channel,
             (unsigned long)sample_rate_hz, nco_clear ? 1 : 0, (unsigned)loaded,
             running ? 1 : 0, (unsigned long)REG_READ(PLAY));
    reply(h);
  } else if (sscanf(s, "CH %u %c", &a, &extra) == 1 && a >= 1 && a <= 13) {
    channel = a;
    reply("OK\n");
  } else if (sscanf(s, "RATE %u %c", &a, &extra) == 1 && (a == 40 || a == 80)) {
    sample_rate_hz = a * 1000000u;
    reply("OK\n");
  } else if (sscanf(s, "NCO %u %c", &a, &extra) == 1 && a <= 1) {
    nco_clear = (a != 0);
    reply("OK\n");
  } else if (!strcmp(s, "STOP")) {
    rf_stop();
    reply("STOPPED\n");
  } else if (sscanf(s, "TXTONE %u %c", &a, &extra) == 1 && a <= 1) {
    if (!rf_ready) {
      reply("ERR not_ready\n");
      return;
    }
    if (a) {
      set_chanfreq(2412 + 5 * (channel - 1), 0);
      esp_phy_wifi_tx_tone(1, channel, backoff_qdb);
      reply("TXTONE on\n");
    } else {
      esp_phy_wifi_tx_tone(0, channel, backoff_qdb);
      stop_tx_tone(0);
      reply("TXTONE off\n");
    }
  } else if (sscanf(s, "LOAD %u %x %c", &a, &b, &extra) == 2) {
    if (running) rf_stop();
    load_words(a, b);
  } else if (!strcmp(s, "START")) {
    if (!rf_start_play())
      reply("ERR start\n");
    else {
      char h[48];
      snprintf(h, sizeof(h), "STARTED nco=%u play=%08lx\n", nco_clear ? 1 : 0,
               (unsigned long)REG_READ(PLAY));
      reply(h);
    }
  } else if (sscanf(s, "HOLD %u %c", &a, &extra) == 1 && a >= 20 && a <= 2000) {
    if (!rf_start_play()) {
      reply("ERR start\n");
      return;
    }
    delay(a);
    uint32_t play = REG_READ(PLAY);
    rf_stop();
    char h[64];
    snprintf(h, sizeof(h), "HOLD %u nco=%u play=%08lx\n", a, nco_clear ? 1 : 0,
             (unsigned long)play);
    reply(h);
  } else if (!strcmp(s, "PEEKNCO")) {
    char h[80];
    snprintf(h, sizeof(h), "NCO %08lx %08lx %08lx\n", (unsigned long)REG_READ(0x60006040),
             (unsigned long)REG_READ(0x60006044), (unsigned long)REG_READ(0x6000604c));
    reply(h);
  } else {
    reply("ERR command\n");
  }
}

void setup() {
  Port.begin(2000000);
  delay(200);
  reply("BOOT NCO-IQ-TX\n");
  if (!rf_init()) {
    reply("ERR rf_init\n");
  } else {
    reply("READY\n");
  }
}

void loop() {
  while (Port.available()) {
    char c = (char)Port.read();
    if (c == '\n') {
      linebuf[linelen] = 0;
      handle_line(linebuf);
      linelen = 0;
    } else if (c != '\r' && linelen + 1 < sizeof(linebuf)) {
      linebuf[linelen++] = c;
    }
  }
}
