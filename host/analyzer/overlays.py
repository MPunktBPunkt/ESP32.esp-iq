"""Reference band overlays — interpretive markers, not PHY proof."""
from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any


@dataclass
class BandOverlay:
    id: str
    label: str
    bb_start_hz: float
    bb_stop_hz: float
    kind: str  # capture | trust | nominal_channel | ofdm_subcarriers | occupied | peak
    role: str  # reference_marker | measurement | trust_gate
    note: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def wifi_80211_20mhz_overlays(*, lo_programmed_mhz: int | None, channel: int = 6) -> list[BandOverlay]:
    """Nominal 802.11 20 MHz channel markers relative to programmed LO label.

    Absolute RF remains UNKNOWN. Center uses IEEE channel table as *command intent*
    only when lo_programmed_mhz matches the nominal channel center.
    """
    # IEEE 2.4 GHz channel centers
    centers = {i: 2407 + 5 * i for i in range(1, 14)}  # ch1=2412 … 
    # fix: 2407+5*1=2412 yes
    nom_mhz = centers.get(channel)
    overlays: list[BandOverlay] = []
    if nom_mhz is None:
        return overlays
    # BB offset of nominal channel center vs programmed LO label
    if lo_programmed_mhz is None:
        offset_hz = 0.0
        note_lo = "LO not programmed — overlays drawn around BB 0 as nominal-relative markers only"
    else:
        offset_hz = (nom_mhz - lo_programmed_mhz) * 1e6
        note_lo = (
            f"Nominal CH{channel} center {nom_mhz} MHz vs LO label {lo_programmed_mhz} MHz "
            f"→ channel BB offset {offset_hz/1e6:.3f} MHz (LO is command label, abs RF UNKNOWN)"
        )
    overlays.append(
        BandOverlay(
            id=f"wifi_ch{channel}_nominal_20m",
            label=f"802.11 CH{channel} nominal ±10 MHz",
            bb_start_hz=offset_hz - 10e6,
            bb_stop_hz=offset_hz + 10e6,
            kind="nominal_channel",
            role="reference_marker",
            note=note_lo + " — NOT proof of WLAN",
        )
    )
    overlays.append(
        BandOverlay(
            id=f"wifi_ch{channel}_ofdm_approx",
            label=f"802.11 CH{channel} OFDM subcarriers ≈±8.125 MHz",
            bb_start_hz=offset_hz - 8.125e6,
            bb_stop_hz=offset_hz + 8.125e6,
            kind="ofdm_subcarriers",
            role="reference_marker",
            note="Approximate active subcarrier span — reference only, not detection",
        )
    )
    return overlays


def build_spectrum_overlays(
    *,
    fs_hz: int,
    trust_lower_hz: float,
    trust_upper_hz: float,
    peak_bb_hz: float | None,
    occupied_lo_hz: float | None,
    occupied_hi_hz: float | None,
    lo_programmed_mhz: int | None,
    include_wifi_ch6: bool = True,
) -> list[dict]:
    out: list[BandOverlay] = [
        BandOverlay(
            id="capture_nyquist",
            label="Digital capture ±Fs/2",
            bb_start_hz=-fs_hz / 2,
            bb_stop_hz=fs_hz / 2,
            kind="capture",
            role="measurement",
            note="Digital Nyquist span",
        ),
        BandOverlay(
            id="trust_a127",
            label="Trusted measurement ±5 MHz (A-127)",
            bb_start_hz=trust_lower_hz,
            bb_stop_hz=trust_upper_hz,
            kind="trust",
            role="trust_gate",
            note="A-2026-127 trusted analysis span",
        ),
    ]
    if occupied_lo_hz is not None and occupied_hi_hz is not None:
        out.append(
            BandOverlay(
                id="occupied_signal",
                label="Estimated occupied BW",
                bb_start_hz=occupied_lo_hz,
                bb_stop_hz=occupied_hi_hz,
                kind="occupied",
                role="measurement",
                note="From relative OBW estimate — not PHY ID",
            )
        )
    if peak_bb_hz is not None:
        out.append(
            BandOverlay(
                id="peak",
                label="Peak",
                bb_start_hz=peak_bb_hz,
                bb_stop_hz=peak_bb_hz,
                kind="peak",
                role="measurement",
                note="Spectral peak BB",
            )
        )
    if include_wifi_ch6:
        out.extend(wifi_80211_20mhz_overlays(lo_programmed_mhz=lo_programmed_mhz, channel=6))
    return [o.to_dict() for o in out]
