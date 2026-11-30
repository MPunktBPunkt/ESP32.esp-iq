"""RTL-SDR qualitative comparison helper (not a calibrated reference)."""
from __future__ import annotations

import math
from typing import Any


RTL_LIMITS = {
    "independent_receiver": True,
    "calibrated_reference": False,
    "absolute_power_reference": False,
    "antenna_suitability": "LIMITED",
    "note": (
        "RTL2832U used for qualitative frequency/presence/shape comparison only. "
        "Antenna unsuitable/not optimal. No absolute dBm / calibrated RF claims."
    ),
}


def rtl_probe() -> dict[str, Any]:
    """Try to open RTL-SDR; return status without claiming calibration."""
    info = {**RTL_LIMITS, "usb_seen": False, "open_ok": False, "error": None}
    try:
        import subprocess

        r = subprocess.run(["lsusb"], capture_output=True, text=True, timeout=5)
        info["usb_seen"] = "0bda:2838" in (r.stdout or "") or "RTL2838" in (r.stdout or "")
    except Exception as e:  # noqa: BLE001
        info["error"] = f"lsusb:{e}"
    try:
        from rtlsdr import RtlSdr  # type: ignore

        sdr = RtlSdr()
        info["open_ok"] = True
        info["sample_rate_hz"] = float(sdr.sample_rate)
        sdr.close()
    except Exception as e:  # noqa: BLE001
        info["open_ok"] = False
        info["error"] = str(e)
    return info


def rtl_capture_spectrum(
    *,
    center_hz: float,
    sample_rate_hz: float = 2.4e6,
    n_samples: int = 256 * 1024,
    gain: str | float = "auto",
) -> dict[str, Any]:
    """Capture IQ and return relative spectrum peak (qualitative)."""
    base = {**RTL_LIMITS, "ok": False}
    try:
        from rtlsdr import RtlSdr  # type: ignore
        import numpy as np

        sdr = RtlSdr()
        sdr.sample_rate = sample_rate_hz
        sdr.center_freq = center_hz
        sdr.gain = gain
        iq = sdr.read_samples(n_samples)
        sdr.close()
        # numpy FFT relative dB
        win = np.hanning(len(iq))
        X = np.fft.fftshift(np.fft.fft(iq * win))
        p = np.abs(X) ** 2
        p = p / (p.max() or 1.0)
        dbfs = 10 * np.log10(p + 1e-18)
        freqs = np.fft.fftshift(np.fft.fftfreq(len(iq), 1 / sample_rate_hz))
        peak_i = int(np.argmax(dbfs))
        # top peaks exclude DC
        order = np.argsort(dbfs)[::-1]
        peaks = []
        for i in order[:20]:
            f = float(freqs[i])
            if abs(f) < sample_rate_hz / len(iq) * 2:
                continue
            if peaks and any(abs(f - p0["freq_bb_hz"]) < 5e3 for p0 in peaks):
                continue
            peaks.append({"freq_bb_hz": f, "dbfs_rel": float(dbfs[i])})
            if len(peaks) >= 5:
                break
        return {
            **base,
            "ok": True,
            "center_hz_programmed": center_hz,
            "sample_rate_hz": sample_rate_hz,
            "n_samples": int(len(iq)),
            "peak_bb_hz": float(freqs[peak_i]),
            "peak_dbfs_rel": float(dbfs[peak_i]),
            "peaks": peaks,
            "mean_power": float(np.mean(np.abs(iq) ** 2)),
            "absolute_rf_hz": "UNKNOWN",
            "note": "RTL center_freq is tuner programmed value — not ESP calibration proof",
        }
    except Exception as e:  # noqa: BLE001
        return {**base, "ok": False, "error": str(e)}
