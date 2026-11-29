# Phase 11.6 — NCO model (this path)

## What the code does

After `esp_phy_wifi_tx_tone(...)`, the backend optionally clears **BIT(18)** at:

- `0x60006040`
- `0x60006044`
- `0x6000604c`

Author/REGISTERS.md: these bits enable NCO **tone generators**. Clearing them disables CW generators so SRAM IQ playback can dominate RF.

## What we do *not* program

No frequency tuning word is written to NCO regs in `esp32s3.c`.
Baseband frequency comes from the complex IQ waveform at \(F_s \in \{40,80\}\) Msps.

## Formula used in lab

\[
s[n] = A \cdot e^{j 2\pi f_{\mathrm{IQ}} n / F_s}
\]

packed as IQ10. Expected RX CAP16 peak near \(f_{\mathrm{IQ}}\) when TX≈RX LO.

Phase-10 measurement: \(f_{\mathrm{meas}} \approx f_{\mathrm{IQ}}\), R²≈0.999995, σ≈5 kHz.

## Unknowns

- Full NCO accumulator width / programmed-tone resolution if used as CW synth
- Absolute RF carrier Hz without external reference
