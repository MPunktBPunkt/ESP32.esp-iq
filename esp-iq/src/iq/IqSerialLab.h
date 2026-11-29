#pragma once

/**
 * @file IqSerialLab.h
 * @brief USB-UART lab commands for CAP16 metadata + binary export (esp-sdr framing).
 *
 * Commands (line-based, \\n terminated):
 *   IQ HELP
 *   IQ STATUS
 *   IQ CFG <samples> <rateCode> <freqMhz>
 *   IQ CAP              — capture, log metadata only (no binary dump)
 *   CAP16 <n> <rate>    — esp-sdr compatible: capture + DATA header + payload
 *   IQ DUMP             — re-send last CAP16 framing if still held
 */

#include "IqCaptureController.h"

namespace IqSerialLab {

void begin(IqCaptureController* ctrl);
void loop();

}  // namespace IqSerialLab
