# Copyright (c) 2026 Sunny Arelli
# Author: Sunny Arelli
# SPDX-License-Identifier: Apache-2.0

"""Link-level channel abstraction for 6G NTN (S-band LEO to handheld UE).

Part of EPHEMO-6G. Provides:

* :class:`LinkBudget` -- geometric received power (EIRP, free-space path loss,
  satellite array scan loss, atmospheric loss) following the 3GPP TR 38.821
  Set-1 S-band assumptions, the usual baseline for 6G NTN direct-to-device work.
* :class:`Skyline` -- a deterministic horizon (building) mask around the UE that
  decides line-of-sight vs. blocked links, i.e. the local environment that a
  6G UE can *learn* but that is invisible to ephemeris alone.
* :func:`ar1_shadowing` -- time-correlated log-normal shadow fading.

The model is an abstraction for mobility studies, not a replacement for a full
TR 38.811 channel; all constants are exposed so they can be changed.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .orbit import EARTH_RADIUS_M, SPEED_OF_LIGHT

BOLTZMANN_DBW_PER_K_HZ = -228.6


@dataclass(frozen=True)
class LinkBudget:
    """Downlink budget for a 6G NTN LEO beam serving a handheld UE."""

    carrier_hz: float = 2.0e9
    bandwidth_hz: float = 30e6
    eirp_density_dbw_per_mhz: float = 34.0
    scan_loss_exponent: float = 1.2
    ue_antenna_gain_dbi: float = 0.0
    ue_noise_figure_db: float = 7.0
    ambient_temp_k: float = 290.0
    interference_isolation_db: float = 18.0  # co-channel beams of other satellites point elsewhere
    frequency_reuse: int = 3
    system_noise_temp_k: float = 0.0  # if > 0, overrides ambient temperature x noise figure (VSAT G/T)
    zenith_atm_loss_db: float = 0.05  # clear-sky gaseous loss at zenith (ITU-R P.676 order)
    extra_nlos_loss_db: float = 0.0   # added to the skyline's NLoS loss (higher bands diffract less)

    @property
    def eirp_dbw(self) -> float:
        return self.eirp_density_dbw_per_mhz + 10 * np.log10(self.bandwidth_hz / 1e6)

    @property
    def noise_dbw(self) -> float:
        if self.system_noise_temp_k > 0:
            return (BOLTZMANN_DBW_PER_K_HZ + 10 * np.log10(self.system_noise_temp_k)
                    + 10 * np.log10(self.bandwidth_hz))
        return (BOLTZMANN_DBW_PER_K_HZ + 10 * np.log10(self.ambient_temp_k)
                + 10 * np.log10(self.bandwidth_hz) + self.ue_noise_figure_db)

    @property
    def interference_factor(self) -> float:
        """Linear factor applied to other satellites' power to obtain interference."""
        return 10 ** (-self.interference_isolation_db / 10) / self.frequency_reuse

    def fspl_db(self, range_m):
        return 20 * np.log10(4 * np.pi * np.asarray(range_m) * self.carrier_hz / SPEED_OF_LIGHT)

    def scan_loss_db(self, el_deg, altitude_m: float):
        """Phased-array scan loss for the off-nadir angle that serves elevation ``el_deg``."""
        sin_nadir = EARTH_RADIUS_M * np.cos(np.radians(el_deg)) / (EARTH_RADIUS_M + altitude_m)
        cos_nadir = np.sqrt(np.clip(1 - sin_nadir ** 2, 1e-6, 1.0))
        return -10 * self.scan_loss_exponent * np.log10(cos_nadir)

    def atmospheric_loss_db(self, el_deg):
        """Clear-sky gaseous loss scaled by the air mass (ITU-R P.676 order of magnitude)."""
        return self.zenith_atm_loss_db / np.maximum(np.sin(np.radians(el_deg)), np.sin(np.radians(5.0)))

    def rx_power_dbw(self, range_m, el_deg, altitude_m: float):
        """Geometric received power [dBW]: everything a 6G UE can predict from ephemeris."""
        return (self.eirp_dbw + self.ue_antenna_gain_dbi - self.fspl_db(range_m)
                - self.scan_loss_db(el_deg, altitude_m) - self.atmospheric_loss_db(el_deg))


#: Ka-band (20 GHz) downlink to a VSAT-class phased-array terminal, TR 38.821 Set-1 style:
#: 4 dBW/MHz EIRP density over 400 MHz, 39.7 dBi gain and G/T 15.9 dB/K (T_sys ~ 240 K).
#: The high-gain terminal suppresses other satellites far more than a handheld does.
KA_BAND_VSAT = LinkBudget(carrier_hz=20e9, bandwidth_hz=400e6, eirp_density_dbw_per_mhz=4.0,
                          ue_antenna_gain_dbi=39.7, system_noise_temp_k=240.0,
                          interference_isolation_db=30.0, zenith_atm_loss_db=0.5,
                          extra_nlos_loss_db=10.0)


@dataclass
class Skyline:
    """Horizon mask (1-degree azimuth resolution) of the 6G UE's surroundings."""

    name: str
    mask_deg: np.ndarray  # shape (360,): minimum elevation that is line-of-sight
    nlos_loss_db: float
    shadow_std_los_db: float = 2.0
    shadow_std_nlos_db: float = 6.0

    def is_los(self, az_deg, el_deg):
        idx = np.floor(np.asarray(az_deg)).astype(int) % 360
        return np.asarray(el_deg) >= self.mask_deg[idx]


SCENARIOS = ("open", "suburban", "urban_canyon")


def make_skyline(kind: str, rng: np.random.Generator) -> Skyline:
    """Random but reproducible 6G NTN UE environment.

    * ``open``: rural, horizon below the minimum elevation (no blockage).
    * ``suburban``: a handful of buildings/trees occupying azimuth sectors.
    * ``urban_canyon``: street canyon, open along the street axis, high walls across it.
    """
    az = np.arange(360)
    if kind == "open":
        return Skyline(kind, rng.uniform(2.0, 6.0) + np.zeros(360), nlos_loss_db=0.0)

    if kind == "suburban":
        mask = np.full(360, 6.0)
        for _ in range(rng.integers(4, 8)):
            centre, half_width = rng.uniform(0, 360), rng.uniform(8, 25)
            height = rng.uniform(18, 40)
            delta = np.abs((az - centre + 180) % 360 - 180)
            mask = np.where(delta <= half_width, np.maximum(mask, height), mask)
        return Skyline(kind, mask, nlos_loss_db=18.0)

    if kind == "urban_canyon":
        street = rng.uniform(0, 180)
        half_width = rng.uniform(15, 25)
        delta = np.abs((az - street + 90) % 180 - 90)  # distance to street axis (both directions)
        block_heights = rng.uniform(45, 70, size=36)  # one wall height per 10-degree block
        walls = block_heights[az // 10]
        mask = np.where(delta <= half_width, rng.uniform(12, 18), walls)
        return Skyline(kind, mask, nlos_loss_db=25.0)

    raise ValueError(f"unknown scenario {kind!r}; expected one of {SCENARIOS}")


def ar1_shadowing(n_steps: int, n_links: int, dt_s: float, tau_s: float, rng: np.random.Generator):
    """Unit-variance first-order autoregressive (Gauss-Markov) process, shape ``(T, N)``."""
    rho = np.exp(-dt_s / tau_s)
    innov = rng.standard_normal((n_steps, n_links)) * np.sqrt(1 - rho ** 2)
    out = np.empty((n_steps, n_links))
    out[0] = rng.standard_normal(n_links)
    for k in range(1, n_steps):
        out[k] = rho * out[k - 1] + innov[k]
    return out
