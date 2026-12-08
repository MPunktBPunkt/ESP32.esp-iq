/**
 * The RX dump reserves 0x3fcb0000..0x3fce0000. After Arduino's station
 * init the largest DMA block on this module is 948 bytes, so esp-aes
 * cannot allocate a frame buffer and encrypted TX never leaves. Shrink
 * the pools that are taken from that DMA heap. Counts stay at or above
 * the playback prelude (dynamic 8 is the prelude; the station can live
 * with fewer because it does not run at the same time).
 */
#include "esp_wifi.h"

esp_err_t __real_esp_wifi_init(const wifi_init_config_t* config);

esp_err_t __wrap_esp_wifi_init(const wifi_init_config_t* config) {
    wifi_init_config_t cfg;
    if (config == 0) {
        return __real_esp_wifi_init(config);
    }
    cfg = *config;
    /* The playback prelude already asks for 8. Only the station init
     * (Arduino's 32) is reduced, and only while that driver is up. */
    if (cfg.dynamic_tx_buf_num > 8 || cfg.dynamic_rx_buf_num > 8) {
        cfg.dynamic_tx_buf_num = 4;
        cfg.dynamic_rx_buf_num = 4;
        cfg.static_rx_buf_num = 2;
        if (cfg.cache_tx_buf_num > 2) cfg.cache_tx_buf_num = 2;
        cfg.mgmt_sbuf_num = 6;
        cfg.rx_ba_win = 2;
    }
    return __real_esp_wifi_init(&cfg);
}
