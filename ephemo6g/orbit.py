# Copyright (c) 2026 Sunny Arelli
# Author: Sunny Arelli
# SPDX-License-Identifier: Apache-2.0

"""Orbital geometry for 6G non-terrestrial networks (NTN).

Part of EPHEMO-6G. Propagates a Walker-delta LEO constellation and computes the
UE-to-satellite quantities that a 6G NTN user equipment (UE) can derive locally
from broadcast satellite ephemeris (as already standardised for 5G NR-NTN in
3GPP Rel-17 SIB19, and expected to be carried forward into 6G NTN): look angles,
slant range, one-way propagation delay and Doppler shift.

Modelling simplifications (deliberate and documented): circular Keplerian
orbits, no J2 perturbation, spherical Earth. These are adequate for the
minute-scale mobility decisions studied in EPHEMO-6G.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

EARTH_RADIUS_M = 6371.0e3
EARTH_MU = 3.986004418e14  # m^3/s^2
EARTH_ROT_RAD_S = 7.2921159e-5
SPEED_OF_LIGHT = 299_792_458.0


@dataclass(frozen=True)
class WalkerDelta:
    """Walker-delta constellation i:T/P/F of circular orbits for a 6G LEO NTN layer.

    Defaults follow the 600 km LEO reference of 3GPP TR 38.821, which is also
    the common starting point for 6G NTN studies.
    """

    altitude_m: float = 600e3
    inclination_deg: float = 53.0
    n_planes: int = 36
    sats_per_plane: int = 20
    phasing: int = 1

    @property
    def n_sats(self) -> int:
        return self.n_planes * self.sats_per_plane

    @property
    def orbit_radius_m(self) -> float:
        return EARTH_RADIUS_M + self.altitude_m

    @property
    def mean_motion_rad_s(self) -> float:
        return float(np.sqrt(EARTH_MU / self.orbit_radius_m ** 3))

    @property
    def orbital_speed_m_s(self) -> float:
        return self.mean_motion_rad_s * self.orbit_radius_m

    @property
    def period_s(self) -> float:
        return 2 * np.pi / self.mean_motion_rad_s

    def _elements(self):
        plane = np.repeat(np.arange(self.n_planes), self.sats_per_plane)
        slot = np.tile(np.arange(self.sats_per_plane), self.n_planes)
        raan = 2 * np.pi * plane / self.n_planes
        u0 = 2 * np.pi * slot / self.sats_per_plane + 2 * np.pi * self.phasing * plane / self.n_sats
        return raan, u0

    def propagate(self, t_s, time_offset_s=None, with_velocity: bool = False):
        """Satellite ECEF positions (and optionally velocities) at times ``t_s``.

        ``time_offset_s`` (shape ``(n_sats,)``) shifts each satellite along its
        track, which is how EPHEMO-6G models aged/erroneous 6G NTN ephemeris:
        the dominant ephemeris error of a LEO orbit is along-track.

        Returns ``pos`` with shape ``(T, N, 3)`` [m], and ``vel`` with the same
        shape [m/s] if ``with_velocity``.
        """
        t = np.atleast_1d(np.asarray(t_s, dtype=float))[:, None]
        raan, u0 = self._elements()
        t_orbit = t if time_offset_s is None else t + np.asarray(time_offset_s, dtype=float)[None, :]
        u = u0[None, :] + self.mean_motion_rad_s * t_orbit

        inc = np.radians(self.inclination_deg)
        c_o, s_o = np.cos(raan)[None, :], np.sin(raan)[None, :]
        c_u, s_u = np.cos(u), np.sin(u)
        c_i, s_i = np.cos(inc), np.sin(inc)
        r = self.orbit_radius_m

        x = r * (c_o * c_u - s_o * s_u * c_i)
        y = r * (s_o * c_u + c_o * s_u * c_i)
        z = r * (s_u * s_i)

        # ECI -> ECEF rotation uses the true time (Earth rotation is not an ephemeris error).
        theta = EARTH_ROT_RAD_S * t
        c_t, s_t = np.cos(theta), np.sin(theta)
        xe = x * c_t + y * s_t
        ye = -x * s_t + y * c_t
        pos = np.stack([xe, ye, z], axis=-1)
        if not with_velocity:
            return pos

        rn = r * self.mean_motion_rad_s
        vx = rn * (-c_o * s_u - s_o * c_u * c_i)
        vy = rn * (-s_o * s_u + c_o * c_u * c_i)
        vz = rn * (c_u * s_i)
        vxe = vx * c_t + vy * s_t + EARTH_ROT_RAD_S * ye
        vye = -vx * s_t + vy * c_t - EARTH_ROT_RAD_S * xe
        vel = np.stack([vxe, vye, vz], axis=-1)
        return pos, vel


def geodetic_to_ecef(lat_deg: float, lon_deg: float, height_m: float = 0.0) -> np.ndarray:
    """Spherical-Earth position of a 6G NTN ground UE in ECEF [m]."""
    lat, lon = np.radians(lat_deg), np.radians(lon_deg)
    r = EARTH_RADIUS_M + height_m
    return np.array([r * np.cos(lat) * np.cos(lon), r * np.cos(lat) * np.sin(lon), r * np.sin(lat)])


def look_angles(ue_ecef: np.ndarray, sat_pos: np.ndarray):
    """Elevation [deg], azimuth [deg, clockwise from north] and slant range [m].

    ``sat_pos`` has shape ``(..., 3)``. These angles index the 6G UE's learned
    directional residual model (see :mod:`ephemo6g.residual`).
    """
    ue = np.asarray(ue_ecef, dtype=float)
    if ue.ndim == 2:
        return _look_angles_track(ue, sat_pos)
    d = sat_pos - ue
    rng = np.linalg.norm(d, axis=-1)
    lat = np.arcsin(ue[2] / np.linalg.norm(ue))
    lon = np.arctan2(ue[1], ue[0])
    up = np.array([np.cos(lat) * np.cos(lon), np.cos(lat) * np.sin(lon), np.sin(lat)])
    east = np.array([-np.sin(lon), np.cos(lon), 0.0])
    north = np.array([-np.sin(lat) * np.cos(lon), -np.sin(lat) * np.sin(lon), np.cos(lat)])
    el = np.degrees(np.arcsin(np.clip(d @ up / rng, -1.0, 1.0)))
    az = np.degrees(np.arctan2(d @ east, d @ north)) % 360.0
    return el, az, rng


def _look_angles_track(ue: np.ndarray, sat_pos: np.ndarray):
    """:func:`look_angles` for a moving 6G NTN UE: ``ue`` is ``(T, 3)``, ``sat_pos`` is ``(T, N, 3)``."""
    d = sat_pos - ue[:, None, :]
    rng = np.linalg.norm(d, axis=-1)
    lat = np.arcsin(ue[:, 2] / np.linalg.norm(ue, axis=1))
    lon = np.arctan2(ue[:, 1], ue[:, 0])
    up = np.stack([np.cos(lat) * np.cos(lon), np.cos(lat) * np.sin(lon), np.sin(lat)], axis=1)
    east = np.stack([-np.sin(lon), np.cos(lon), np.zeros_like(lon)], axis=1)
    north = np.stack([-np.sin(lat) * np.cos(lon), -np.sin(lat) * np.sin(lon), np.cos(lat)], axis=1)
    dot = lambda v: np.einsum("tnc,tc->tn", d, v)  # noqa: E731
    el = np.degrees(np.arcsin(np.clip(dot(up) / rng, -1.0, 1.0)))
    az = np.degrees(np.arctan2(dot(east), dot(north))) % 360.0
    return el, az, rng


def propagation_delay_s(range_m):
    """One-way UE-satellite delay, used for 6G NTN timing-advance pre-compensation."""
    return np.asarray(range_m) / SPEED_OF_LIGHT


def doppler_hz(ue_ecef: np.ndarray, sat_pos: np.ndarray, sat_vel: np.ndarray, carrier_hz: float):
    """Downlink Doppler shift seen by a static 6G NTN UE [Hz] (positive when approaching)."""
    d = sat_pos - np.asarray(ue_ecef, dtype=float)
    range_rate = np.sum(d * sat_vel, axis=-1) / np.linalg.norm(d, axis=-1)
    return -carrier_hz * range_rate / SPEED_OF_LIGHT
