#pragma once

/**
 * Product wrapper around the vendored iq_tx playback core.
 * The core is the S3 desk library named by A-2026-175. This wrapper
 * does not call iq_tx_set_rf_mhz and does not expose NCO as a switch.
 * Amplitude is not a command: it is whatever the host put in the IQ10 words.
 */

#include <stddef.h>
#include <stdint.h>
#include <stdbool.h>

struct IqTxView {
    int configured;
    int loaded;
    int running;
    int released;
    unsigned channel;
    unsigned rateMsps;
    size_t samples;
    const char* state;
    const char* radioOwner;
};

void iqTxView(IqTxView* out);
bool iqTxPlaybackRunning();

/** Stores a WLAN channel label and the only accepted rate, 40. */
bool iqTxConfig(unsigned channel, unsigned rateMsps, const char** err);

/**
 * Stops the hub from taking the radio back. Does not start playback.
 * Required before the first start. A start while the hub still holds
 * the radio returns radio_busy.
 */
bool iqTxRelease(const char** err);

/** Copies a validated IQ10 buffer. Rejects a bad word instead of masking it. */
bool iqTxStore(const uint32_t* words, size_t count, const char** err);

/** Starts the existing loop. captureBusy refuses to share the radio with CAP16. */
bool iqTxStart(bool captureBusy, const char** err);

bool iqTxStop(const char** err);
