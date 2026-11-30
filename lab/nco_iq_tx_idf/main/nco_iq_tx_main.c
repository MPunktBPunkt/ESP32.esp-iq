/* Phase-9 UART lab harness around esp32-iq-tx (research/iq-tx NCO path). */
#include <stdio.h>
#include <string.h>
#include <stdlib.h>
#include "driver/uart.h"
#include "esp_rom_crc.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "iq_tx.h"
#include "soc/soc.h"

#define UART_NUM UART_NUM_0
#define UART_BAUD 2000000
#define MAX_SAMPLES 16128

static char line[96];
static size_t llen;
static uint32_t *host_buf;
static size_t host_n;
static unsigned channel = 1;

static void reply(const char *s) { uart_write_bytes(UART_NUM, s, strlen(s)); }

static void handle(char *s)
{
    while (*s == ' ') s++;
    size_t n = strlen(s);
    while (n && (s[n - 1] == '\r' || s[n - 1] == ' ')) s[--n] = 0;
    if (!n) return;

    unsigned a = 0, b = 0;
    char extra = 0;
    if (!strcmp(s, "INFO")) {
        iq_tx_status_t st = iq_tx_status();
        char h[128];
        snprintf(h, sizeof(h),
                 "NCO-IQ-TX iq_tx ch=%u rate=%lu nco=%d loaded=%u run=%d play=%08lx\n", channel,
                 (unsigned long)iq_tx_capabilities()->sample_rate_hz, iq_tx_get_nco_clear(),
                 (unsigned)st.samples, st.running ? 1 : 0, (unsigned long)st.playback_register);
        reply(h);
        /* Note: FREQ override is backend-side; INFO still reports Wi-Fi channel. */
    } else if (sscanf(s, "CH %u %c", &a, &extra) == 1 && a >= 1 && a <= 13) {
        /* Apply to backend settings so next START/HOLD retunes set_chanfreq. */
        iq_tx_stop();
        if (iq_tx_set_channel(a) != ESP_OK) {
            reply("ERR channel\n");
            return;
        }
        /* Clear experimental FREQ override → Wi-Fi grid from channel. */
        if (iq_tx_set_rf_mhz(0) != ESP_OK) {
            reply("ERR rf\n");
            return;
        }
        channel = a;
        reply("OK\n");
    } else if (sscanf(s, "FREQ %u %c", &a, &extra) == 1 && a >= 100 && a <= 6000) {
        /* Experimental absolute set_chanfreq target (MHz). Tone prep still uses channel. */
        iq_tx_stop();
        if (iq_tx_set_rf_mhz(a) != ESP_OK) {
            reply("ERR freq\n");
            return;
        }
        /* If on Wi-Fi grid, keep channel coherent for esp_phy_wifi_tx_tone. */
        if (a >= 2412 && a <= 2472 && ((a - 2412) % 5) == 0) {
            unsigned ch = 1 + (a - 2412) / 5;
            if (ch >= 1 && ch <= 13 && iq_tx_set_channel(ch) == ESP_OK)
                channel = ch;
        }
        char h[48];
        snprintf(h, sizeof(h), "OK freq=%u ch=%u\n", a, channel);
        reply(h);
    } else if (sscanf(s, "RATE %u %c", &a, &extra) == 1 && (a == 40 || a == 80)) {
        if (iq_tx_set_sample_rate(a * 1000000u) == ESP_OK)
            reply("OK\n");
        else
            reply("ERR rate\n");
    } else if (sscanf(s, "NCO %u %c", &a, &extra) == 1 && a <= 1) {
        iq_tx_set_nco_clear((int)a);
        reply("OK\n");
    } else if (!strcmp(s, "STOP")) {
        iq_tx_stop();
        reply("STOPPED\n");
    } else if (sscanf(s, "LOAD %u %x %c", &a, &b, &extra) == 2) {
        if (a < 256 || a > MAX_SAMPLES || (a % 256) != 0) {
            reply("ERR align\n");
            return;
        }
        iq_tx_stop();
        char h[40];
        snprintf(h, sizeof(h), "READY %u\n", (unsigned)(a * 4u));
        reply(h);
        free(host_buf);
        host_buf = calloc(a, sizeof(uint32_t));
        if (!host_buf) {
            reply("ERR oom\n");
            return;
        }
        uint8_t *raw = (uint8_t *)host_buf;
        size_t need = a * 4u, got = 0;
        int64_t t0 = esp_timer_get_time();
        while (got < need && (esp_timer_get_time() - t0) < 20000000) {
            int r = uart_read_bytes(UART_NUM, raw + got, need - got, pdMS_TO_TICKS(50));
            if (r > 0) got += (size_t)r;
        }
        if (got != need) {
            reply("ERR upload_timeout\n");
            return;
        }
        uint32_t crc = esp_rom_crc32_le(0, raw, need);
        if (b && crc != b) {
            snprintf(h, sizeof(h), "ERR crc %08lx\n", (unsigned long)crc);
            reply(h);
            return;
        }
        if (iq_tx_load(host_buf, a) != ESP_OK) {
            reply("ERR load\n");
            return;
        }
        host_n = a;
        snprintf(h, sizeof(h), "LOADED %u\n", a);
        reply(h);
    } else if (!strcmp(s, "START")) {
        if (iq_tx_start_loop() != ESP_OK)
            reply("ERR start\n");
        else {
            char h[64];
            snprintf(h, sizeof(h), "STARTED nco=%d play=%08lx\n", iq_tx_get_nco_clear(),
                     (unsigned long)iq_tx_status().playback_register);
            reply(h);
        }
    } else if (sscanf(s, "HOLD %u %c", &a, &extra) == 1 && a >= 20 && a <= 2000) {
        if (iq_tx_start_loop() != ESP_OK) {
            reply("ERR start\n");
            return;
        }
        uint32_t play = iq_tx_status().playback_register;
        vTaskDelay(pdMS_TO_TICKS(a));
        iq_tx_stop();
        char h[72];
        snprintf(h, sizeof(h), "HOLD %u nco=%d play=%08lx\n", a, iq_tx_get_nco_clear(),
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

void app_main(void)
{
    uart_config_t cfg = {.baud_rate = UART_BAUD,
                         .data_bits = UART_DATA_8_BITS,
                         .parity = UART_PARITY_DISABLE,
                         .stop_bits = UART_STOP_BITS_1,
                         .flow_ctrl = UART_HW_FLOWCTRL_DISABLE,
                         .source_clk = UART_SCLK_DEFAULT};
    uart_driver_install(UART_NUM, 4096, 4096, 0, NULL, 0);
    uart_param_config(UART_NUM, &cfg);
    uart_set_pin(UART_NUM, UART_PIN_NO_CHANGE, UART_PIN_NO_CHANGE, UART_PIN_NO_CHANGE,
                 UART_PIN_NO_CHANGE);

    reply("BOOT NCO-IQ-TX\n");
    iq_tx_config_t cfg_tx = {.channel = channel, .rf_backoff_qdb = 0};
    if (iq_tx_init(&cfg_tx) != ESP_OK) {
        reply("ERR iq_tx_init\n");
        return;
    }
    iq_tx_set_sample_rate(40000000);
    iq_tx_set_nco_clear(1);
    reply("READY\n");

    for (;;) {
        uint8_t c;
        int r = uart_read_bytes(UART_NUM, &c, 1, pdMS_TO_TICKS(100));
        if (r != 1) continue;
        if (c == '\n') {
            line[llen] = 0;
            handle(line);
            llen = 0;
        } else if (c != '\r' && llen + 1 < sizeof(line)) {
            line[llen++] = (char)c;
        }
    }
}
