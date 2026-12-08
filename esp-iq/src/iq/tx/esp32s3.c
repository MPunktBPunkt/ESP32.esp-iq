/* SPDX-License-Identifier: GPL-3.0-or-later
 * Extracted from the verified S3 iq_sdr_prepare_tx / rf_timing_probe path.
 * Preserve vendor RF bring-up; the three explicit NCO clears are essential.
 */
#include "backend.h"

#include <stdbool.h>

#include "esp_check.h"
#include "esp_phy_cert_test.h"
#include "esp_phy_init.h"
#include "esp_private/periph_ctrl.h"
#include "esp_rom_sys.h"
#include "esp_wifi.h"
#include "soc/periph_defs.h"
#include "soc/soc.h"

#define SRAM_BASE 0x3fcd0000u
#define SRAM_END 0x3fce0000u
#define OWNER 0x600c101cu
#define ADC 0x60033d5cu
#define PLAY 0x60033d64u
/* The product image already reserves 0x3fcb0000..0x3fce0000 for the RX dump.
 * A second SOC_RESERVE_MEMORY_REGION over 0x3fcd0000..0x3fce0000 aborts boot.
 * Playback still writes SRAM_BASE. Capture is refused while that playback runs. */

extern void rom_pbus_debugmode(void), rom_pbus_workmode(void);
extern void rom_pbus_xpd_tx_on(unsigned, unsigned), rom_pbus_xpd_tx_off(void);
extern void rom_pbus_xpd_rx_off(void);
extern void rom_set_txclk_en(unsigned), rom_set_rxclk_en(unsigned), rom_dac_rate_set(unsigned);
extern void rom_loopback_mode_en(unsigned), rom_set_loopback_gain(unsigned, unsigned, unsigned);
extern void force_txon_mode(unsigned, unsigned, unsigned), stop_tx_tone(unsigned);
extern void set_chanfreq(unsigned, unsigned);

const char *iq_backend_init_step = "";
static iq_tx_config_t settings;
static unsigned rf_mhz_override; /* 0 = derive from channel Wi-Fi grid */
static uint32_t owner_idle;
static const uint32_t rates[] = {40000000, 80000000};
static iq_tx_caps_t caps = {"ESP32-S3", 40000000, 16128, 256, false, rates, 2};
/* Phase-9 lab: when 0, skip NCO bit18 clear (A/B discrimination). Default 1 = research path. */
static int s_nco_clear = 1;
static bool phy_held;
void iq_backend_set_nco_clear(int enable)
{
    s_nco_clear = enable ? 1 : 0;
}
int iq_backend_get_nco_clear(void)
{
    return s_nco_clear;
}
static inline void fence(void)
{
    __asm__ volatile("memw" ::: "memory");
}
static esp_err_t step_fail(esp_err_t rc, const char *name)
{
    if (rc != ESP_OK) {
        iq_backend_init_step = name;
    }
    return rc;
}
const iq_tx_caps_t *iq_backend_caps(void)
{
    return &caps;
}
void iq_backend_set_rate(uint32_t sample_rate_hz)
{
    caps.sample_rate_hz = sample_rate_hz;
}

esp_err_t iq_backend_stop(void)
{
    REG_WRITE(PLAY, 0);
    REG_WRITE(ADC, 0);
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
    return ESP_OK;
}

esp_err_t iq_backend_set_channel(unsigned channel)
{
    if (channel < 1 || channel > 13) {
        return ESP_ERR_INVALID_ARG;
    }
    settings.channel = channel;
    return ESP_OK;
}

esp_err_t iq_backend_set_rf_mhz(unsigned rf_mhz)
{
    /* 0 clears override (use Wi-Fi grid). Nonzero: experimental set_chanfreq target. */
    rf_mhz_override = rf_mhz;
    return ESP_OK;
}

esp_err_t iq_backend_init(const iq_tx_config_t *config)
{
    settings = *config;
    rf_mhz_override = 0;
    wifi_init_config_t wifi = WIFI_INIT_CONFIG_DEFAULT();
    wifi.nvs_enable = false;
    wifi.static_rx_buf_num = 4;
    wifi.dynamic_rx_buf_num = 8;
    wifi.dynamic_tx_buf_num = 8;
    /* Arduino-ESP32 sdkconfig sets TX_BUFFER_TYPE to static. Those DMA
     * buffers do not fit once the RX dump has reserved 0x3fcb0000..0x3fce0000.
     * This prelude only powers the PHY and is torn down before playback, so
     * use the dynamic buffers the hub STA already used on this image. */
    wifi.tx_buf_type = 1;
    wifi.static_tx_buf_num = 0;
    wifi.cache_tx_buf_num = 4;
    iq_backend_init_step = "";
    ESP_RETURN_ON_ERROR(step_fail(esp_wifi_init(&wifi), "wifi_init"), "iq_tx", "Wi-Fi init");
    ESP_RETURN_ON_ERROR(step_fail(esp_wifi_set_storage(WIFI_STORAGE_RAM), "storage"), "iq_tx", "storage");
    ESP_RETURN_ON_ERROR(step_fail(esp_wifi_set_mode(WIFI_MODE_STA), "mode"), "iq_tx", "mode");
    ESP_RETURN_ON_ERROR(step_fail(esp_wifi_start(), "start"), "iq_tx", "start");
    ESP_RETURN_ON_ERROR(step_fail(esp_wifi_set_ps(WIFI_PS_NONE), "ps"), "iq_tx", "power save");
    ESP_RETURN_ON_ERROR(step_fail(esp_wifi_stop(), "stop"), "iq_tx", "stop");
    ESP_RETURN_ON_ERROR(step_fail(esp_wifi_deinit(), "deinit"), "iq_tx", "deinit");
    esp_wifi_power_domain_on();
    periph_module_enable(PERIPH_WIFI_MODULE);
    esp_phy_enable(PHY_MODEM_WIFI);
    phy_held = true;
    esp_phy_rftest_config(1);
    esp_phy_rftest_init();
    esp_phy_tx_contin_en(false);
    esp_phy_cbw40m_en(false);
    owner_idle = REG_READ(OWNER) & ~15u;
    return iq_backend_stop();
}

esp_err_t iq_backend_shutdown(void)
{
    iq_backend_stop();
    if (!phy_held) {
        return ESP_OK;
    }
    esp_phy_tx_contin_en(false);
    esp_phy_rftest_config(0);
    esp_phy_disable(PHY_MODEM_WIFI);
    esp_wifi_power_domain_off();
    periph_module_disable(PERIPH_WIFI_MODULE);
    phy_held = false;
    return ESP_OK;
}

esp_err_t iq_backend_load(const uint32_t *samples, size_t count)
{
    REG_WRITE(OWNER, owner_idle);
    volatile uint32_t *dest = (volatile uint32_t *)SRAM_BASE;
    for (size_t n = 0; n < count; ++n) {
        dest[n] = samples[n];
    }
    fence();
    return ESP_OK;
}

esp_err_t iq_backend_start(size_t count, uint32_t period_us)
{
    if (period_us) {
        return ESP_ERR_NOT_SUPPORTED;
    }
    unsigned dac_clock = caps.sample_rate_hz == 40000000 ? 1 : 0;
    unsigned tune_mhz = rf_mhz_override ? rf_mhz_override : (2412 + 5 * (settings.channel - 1));
    set_chanfreq(tune_mhz, 0);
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
    esp_phy_wifi_tx_tone(1, settings.channel, settings.rf_backoff_qdb);
    rom_set_txclk_en(1);
    rom_set_rxclk_en(0);
    rom_dac_rate_set(dac_clock);
    if (s_nco_clear) {
        REG_CLR_BIT(0x60006040, BIT(18));
        REG_CLR_BIT(0x60006044, BIT(18));
        REG_CLR_BIT(0x6000604c, BIT(18));
    }
    REG_WRITE(ADC, 0);
    REG_WRITE(PLAY, 0);
    REG_WRITE(OWNER, owner_idle | 4u);
    uint32_t control = (uint32_t)count | (((uint32_t)count & 255u) << 20) | BIT(19);
    if (!dac_clock) {
        control |= BIT(15);
    }
    REG_WRITE(PLAY, control);
    fence();
    REG_WRITE(PLAY, control | BIT(31));
    fence();
    return ESP_OK;
}
uint32_t iq_backend_playback_register(void)
{
    return REG_READ(PLAY);
}
