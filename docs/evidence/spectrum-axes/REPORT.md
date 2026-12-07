# Spectrum axis labels

The product page draws numeric ticks on the spectrum Y axis. The values are relative dB of the normalized CAP16 FFT. 0 dB is the strongest bin of that FFT. The scale is not dBm.

Center 0 MHz is baseband. ACQUIRE still sends the existing CAP16 command label 2412 MHz, which is the nominal Wi-Fi channel 1 label. That label is shown as a mix-down command. It is not a measured carrier. Absolute RF stays UNKNOWN.

The device list is the USB serial from the kernel. Filling the list does not open the port. READ opens the selected port and compares the boot banner with the firmware version in ProjectConfig.h. On 2026-12-07 both boards answered 0.4.0: USB 54CE026242 and USB 54CE025095.

A browser was not clicked for the tick marks. The health response on this host reports command_label_mhz 2412 and wifi_channel 1.
