# Copyright (c) 2026 Sunny Arelli
# Author: Sunny Arelli
# SPDX-License-Identifier: Apache-2.0

"""Directional residual model with measured uncertainty for 6G NTN prediction.

Part of EPHEMO-6G. A 6G NTN UE predicts each satellite's received power from
broadcast ephemeris. The *residual* between that geometric prediction and what the
UE actually measures (local blockage, body or vehicle loss, mounting, model error)
is the part ephemeris cannot explain. :class:`ResidualModel` keeps, for each
coarse look-direction bin, two quantised statistics learned online from the UE's
own measurements:

* the residual **mean** (dB of excess loss), an exponential moving average; and
* the residual **dispersion** (EMA of absolute deviation, in dB),

from which it derives a per-direction **predictive standard deviation** that
shrinks with the number of observations and is large for directions never
observed. These uncertainties drive EPHEMO's measurement orchestration
(:mod:`ephemo6g.policies`); the mean alone is only a correction term.

Storage: three uint8 arrays (mean, dispersion, count) of 648 bins, about 1.9 kB,
which fits the memory budget of a 6G IoT or RedCap modem.
"""

from __future__ import annotations

import numpy as np

MAD_TO_STD = 1.2533  # E|x - mu| = sigma * sqrt(2/pi) for a Gaussian


class ResidualModel:
    """Quantised per-direction residual mean and uncertainty, learned online on the 6G UE."""

    def __init__(self, az_bin_deg: int = 10, el_bin_deg: int = 5, learning_rate: float = 0.35,
                 step_db: float = 0.25, prior_std_db: float = 10.0, min_std_db: float = 1.0,
                 column_prior: bool = True, column_threshold_db: float = 8.0, enabled: bool = True):
        if 360 % az_bin_deg or 90 % el_bin_deg:
            raise ValueError("bin sizes must divide 360 and 90 degrees")
        self.az_bin_deg = az_bin_deg
        self.el_bin_deg = el_bin_deg
        self.n_az = 360 // az_bin_deg
        self.n_el = 90 // el_bin_deg
        self.learning_rate = learning_rate
        self.step_db = step_db
        self.prior_std_db = prior_std_db
        self.min_std_db = min_std_db
        self.column_prior = column_prior
        self.column_threshold_db = column_threshold_db
        self.enabled = enabled
        shape = (self.n_az, self.n_el)
        self.mean_q = np.zeros(shape, dtype=np.uint8)
        self.disp_q = np.zeros(shape, dtype=np.uint8)
        self.count = np.zeros(shape, dtype=np.uint8)

    @property
    def memory_bytes(self) -> int:
        return self.mean_q.nbytes + self.disp_q.nbytes + self.count.nbytes

    @property
    def max_db(self) -> float:
        return 255 * self.step_db

    def cell_index(self, az_deg, el_deg):
        """Flat bin index for (azimuth, elevation) arrays of any shape."""
        a = (np.floor(np.asarray(az_deg) / self.az_bin_deg).astype(int)) % self.n_az
        e = np.clip(np.floor(np.asarray(el_deg) / self.el_bin_deg).astype(int), 0, self.n_el - 1)
        return a * self.n_el + e

    def mean_db(self, cell):
        """Predicted excess loss [dB] (0 where never observed)."""
        return self.mean_q.ravel()[cell] * self.step_db

    def std_db(self, cell):
        """Predictive standard deviation [dB] of the residual in each bin.

        Combines the measured dispersion with an epistemic term
        ``prior_std / sqrt(1 + n)`` that is large for unobserved directions.
        """
        n = self.count.ravel()[cell].astype(float)
        aleatoric = np.maximum(self.disp_q.ravel()[cell] * self.step_db * MAD_TO_STD, self.min_std_db)
        epistemic = self.prior_std_db / np.sqrt(1.0 + n)
        return np.sqrt(aleatoric ** 2 + epistemic ** 2)

    def _q(self, value_db: float) -> int:
        return int(np.clip(np.rint(value_db / self.step_db), 0, 255))

    def update(self, cell: int, residual_db: float) -> None:
        """Fold one observed residual (geometric prediction - measurement, dB) into ``cell``."""
        if not self.enabled or not np.isfinite(residual_db):
            return
        a, e = divmod(int(cell), self.n_el)
        obs = float(np.clip(residual_db, 0.0, self.max_db))
        if self.count[a, e] == 0:
            mean, disp = obs, 0.0
        else:
            cur = self.mean_q[a, e] * self.step_db
            dev = abs(obs - cur)
            mean = cur + self.learning_rate * (obs - cur)
            disp = self.disp_q[a, e] * self.step_db
            disp = disp + self.learning_rate * (dev - disp)
        self.mean_q[a, e] = self._q(mean)
        self.disp_q[a, e] = self._q(disp)
        self.count[a, e] = min(int(self.count[a, e]) + 1, 255)

        if self.column_prior and obs >= self.column_threshold_db:
            # Optional physical prior: an occluder at elevation e also occludes lower
            # elevations at this azimuth. Only the mean of unobserved bins is filled;
            # their uncertainty stays at the prior, so orchestration still verifies them.
            below = np.arange(e)
            unseen = below[self.count[a, below] == 0]
            self.mean_q[a, unseen] = np.maximum(self.mean_q[a, unseen], self._q(obs))

    def mean_array_db(self) -> np.ndarray:
        """Residual means as float dB, shape ``(n_az, n_el)``, for inspection."""
        return self.mean_q.astype(float) * self.step_db

    def std_array_db(self) -> np.ndarray:
        """Predictive std as float dB, shape ``(n_az, n_el)``, for inspection."""
        cells = np.arange(self.n_az * self.n_el)
        return self.std_db(cells).reshape(self.n_az, self.n_el)
