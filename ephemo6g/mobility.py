# Copyright (c) 2026 Sunny Arelli
# Author: Sunny Arelli
# SPDX-License-Identifier: Apache-2.0

"""Moving 6G NTN UEs: street-grid trajectories and a skyline that turns with the street.

Part of EPHEMO-6G. A pedestrian or vehicle UE moves along a Manhattan street
grid. At the end of each block it goes straight or turns left or right. The
street canyon is aligned with the current street, and every block has new
building heights, so the UE's blockage pattern changes with its heading and
position. :class:`MovingSkyline` exposes the same ``is_los`` interface as
:class:`ephemo6g.channel.Skyline`, with a time axis, and
:func:`ephemo6g.sim.build_ue_context` accepts the trajectory so that geometry is
computed from the UE's position at every step.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .orbit import EARTH_RADIUS_M

#: speed [m/s] and block length range [m] of the two mobility profiles
PROFILES = {"pedestrian": (1.4, (80.0, 200.0)), "vehicle": (13.9, (150.0, 400.0))}


@dataclass
class Trajectory:
    """Per-step UE track: geodetic position, heading [deg from north] and street-block index."""

    lat_deg: np.ndarray
    lon_deg: np.ndarray
    heading_deg: np.ndarray
    block: np.ndarray
    speed_m_s: float

    @property
    def n_blocks(self) -> int:
        return int(self.block.max()) + 1


def street_grid_trajectory(lat0: float, lon0: float, profile: str, n_steps: int, dt_s: float,
                           rng: np.random.Generator) -> Trajectory:
    """Walk or drive a street grid: straight (50%) or a 90-degree turn (25% each way) per block."""
    speed, (b_min, b_max) = PROFILES[profile]
    heading = rng.uniform(0, 360)
    lat = np.empty(n_steps)
    lon = np.empty(n_steps)
    hdg = np.empty(n_steps)
    blk = np.empty(n_steps, dtype=int)
    x = y = 0.0  # east, north [m] from the start
    block, left = 0, rng.uniform(b_min, b_max)
    step = speed * dt_s
    for k in range(n_steps):
        lat[k] = lat0 + np.degrees(y / EARTH_RADIUS_M)
        lon[k] = lon0 + np.degrees(x / (EARTH_RADIUS_M * np.cos(np.radians(lat0))))
        hdg[k] = heading
        blk[k] = block
        x += step * np.sin(np.radians(heading))
        y += step * np.cos(np.radians(heading))
        left -= step
        if left <= 0:
            heading = (heading + rng.choice([0.0, 0.0, 90.0, -90.0])) % 360
            block += 1
            left = rng.uniform(b_min, b_max)
    return Trajectory(lat, lon, hdg, blk, speed)


@dataclass
class MovingSkyline:
    """Time-varying horizon mask ``(T, 360)`` with the interface of :class:`Skyline`."""

    name: str
    mask_deg: np.ndarray  # shape (T, 360)
    nlos_loss_db: float
    shadow_std_los_db: float = 2.0
    shadow_std_nlos_db: float = 6.0

    def is_los(self, az_deg, el_deg):
        """Line of sight for arrays of shape ``(T, N)`` whose first axis is the time step."""
        idx = np.floor(np.asarray(az_deg)).astype(int) % 360
        return np.asarray(el_deg) >= np.take_along_axis(self.mask_deg[: idx.shape[0]], idx, axis=1)


def moving_canyon_skyline(traj: Trajectory, rng: np.random.Generator, n_track: int) -> MovingSkyline:
    """Urban street canyon aligned with the current street, with new building heights per block.

    Uses the same geometry as ``make_skyline("urban_canyon")``: an open sector of
    15-25 degrees half-width (12-18 degree horizon) along the street axis and walls
    of 45-70 degrees across it, one wall height per 10-degree azimuth block.
    Steps beyond the trajectory (prediction look-ahead) keep the last block.
    """
    az = np.arange(360)
    half_width = rng.uniform(15, 25)
    per_block = []
    for _ in range(traj.n_blocks):
        walls = rng.uniform(45, 70, size=36)[az // 10]
        per_block.append((walls, rng.uniform(12, 18)))
    T = len(traj.heading_deg)
    mask = np.empty((n_track, 360))
    for k in range(n_track):
        kk = min(k, T - 1)
        walls, street_mask = per_block[traj.block[kk]]
        delta = np.abs((az - traj.heading_deg[kk] + 90) % 180 - 90)
        mask[k] = np.where(delta <= half_width, street_mask, walls)
    return MovingSkyline("urban_canyon_moving", mask, nlos_loss_db=25.0)
