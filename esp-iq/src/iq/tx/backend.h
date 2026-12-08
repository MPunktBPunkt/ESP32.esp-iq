/* SPDX-License-Identifier: GPL-3.0-or-later */
#pragma once
#include "iq_tx.h"
const iq_tx_caps_t *iq_backend_caps(void);
/* Empty, or the prelude call that made iq_backend_init return non-OK. */
extern const char *iq_backend_init_step;
esp_err_t iq_backend_init(const iq_tx_config_t *config);
/* Pair of a successful init. Stops playback registers and drops the PHY
 * the prelude took. Idempotent when the PHY was not taken. */
esp_err_t iq_backend_shutdown(void);
/* Lab: update carrier while stopped. channel 1..13; rf_mhz_override 0 = Wi-Fi grid. */
esp_err_t iq_backend_set_channel(unsigned channel);
esp_err_t iq_backend_set_rf_mhz(unsigned rf_mhz);
void iq_backend_set_rate(uint32_t sample_rate_hz);
esp_err_t iq_backend_load(const uint32_t *samples, size_t count);
void iq_backend_set_nco_clear(int enable);
int iq_backend_get_nco_clear(void);
esp_err_t iq_backend_start(size_t count, uint32_t period_us);
esp_err_t iq_backend_stop(void);
uint32_t iq_backend_playback_register(void);
