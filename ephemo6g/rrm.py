# Copyright (c) 2026 Sunny Arelli
# Author: Sunny Arelli
# SPDX-License-Identifier: Apache-2.0

"""RRM measurement-cost model for 6G NTN: frequency layers, SMTC, measurement gaps, energy.

Part of EPHEMO-6G. Turns the abstract "number of neighbour measurements" into
quantities a 6G NTN modem designer cares about, following the NR-NTN Rel-17/18
RRC measurement framework (TS 38.331 ``MeasObjectNR`` with ``smtc`` /
``smtc4list-r17`` and ``MeasGapConfig`` with MGL / MGRP):

* every satellite transmits its SSB on one of ``frequency_reuse`` frequency
  layers (colours); a neighbour on the serving layer is an *intra-frequency*
  measurement taken inside an SMTC window without a gap, a neighbour on another
  layer is an *inter-frequency* measurement that needs a measurement gap;
* each measurement sample keeps the receiver on for the SMTC duration
  (intra-frequency) or the measurement-gap length (inter-frequency, including
  RF retuning), at a measurement power taken from the relative 3GPP TR 38.840
  UE power model and scaled to an absolute handheld value;
* inter-frequency gaps interrupt data reception on the serving link, and the
  gap pattern (one gap per MGRP) caps how many inter-frequency samples fit
  in a second.

A second, standard energy model is reported next to the absolute one: the
3GPP TR 38.840 FR1 UE power model in relative units (Tables 18 and 19:
SSB processing 100, light sleep 20, deep sleep 1; leaving light sleep costs
100 unit-ms over 6 ms, leaving deep sleep 450 unit-ms over 20 ms). Every
measurement *occasion* (a time step with at least one neighbour sample) is
charged one exit from sleep, and the receiver on-time is charged at the SSB
processing power above the sleep power. This counts the wake-ups that a
measurement schedule forces, which the absolute model ignores.

All constants are assumptions exposed as fields so that they can be changed.
"""

from __future__ import annotations

from dataclasses import dataclass

#: Example handheld battery used to express energy as a share of capacity (3.85 V, 4000 mAh).
BATTERY_J = 3.85 * 4.0 * 3600.0


@dataclass(frozen=True)
class RRMConfig:
    """Measurement-cost assumptions for a 6G NTN handheld UE."""

    frequency_reuse: int = 3          # SSB frequency layers (satellite colours)
    smtc_duration_ms: float = 2.0     # receiver on-time per intra-frequency sample
    mgl_ms: float = 6.0               # measurement-gap length (includes 2 x 0.5 ms RF retune)
    mgrp_ms: float = 40.0             # measurement-gap repetition period
    meas_power_mw: float = 150.0      # RF + baseband power while measuring (TR 38.840: 100 units)
    samples_per_measurement: int = 1  # L1 samples per (L3-filtered) measurement event
    # TR 38.840 FR1 relative power model (Tables 18-19)
    rel_meas_power: float = 100.0       # SSB or CSI-RS processing
    rel_light_sleep_power: float = 20.0
    rel_deep_sleep_power: float = 1.0
    rel_light_exit_energy: float = 100.0  # unit x ms, 6 ms transition
    rel_deep_exit_energy: float = 450.0   # unit x ms, 20 ms transition

    def layer(self, sat_id):
        """Frequency layer of a satellite (fixed colouring of the constellation)."""
        return sat_id % self.frequency_reuse

    @property
    def intra_energy_mj(self) -> float:
        return self.meas_power_mw * self.smtc_duration_ms * self.samples_per_measurement / 1e3

    @property
    def inter_energy_mj(self) -> float:
        return self.meas_power_mw * self.mgl_ms * self.samples_per_measurement / 1e3

    @property
    def max_gaps_per_s(self) -> float:
        return 1e3 / self.mgrp_ms

    def relative_energy(self, n_intra: int, n_inter: int, n_occasions: int, sleep: str = "light") -> float:
        """TR 38.840 energy [unit x s] of the neighbour measurements, above the sleep baseline."""
        on_ms = (n_intra * self.smtc_duration_ms + n_inter * self.mgl_ms) * self.samples_per_measurement
        if sleep == "light":
            exit_energy, base = self.rel_light_exit_energy, self.rel_light_sleep_power
        else:
            exit_energy, base = self.rel_deep_exit_energy, self.rel_deep_sleep_power
        return (n_occasions * exit_energy + on_ms * (self.rel_meas_power - base)) / 1e3

    def costs(self, n_intra: int, n_inter: int, duration_s: float, n_occasions: int = 0) -> dict:
        """Energy and gap KPIs for the given neighbour-measurement counts."""
        energy_mj = n_intra * self.intra_energy_mj + n_inter * self.inter_energy_mj
        gaps_per_s = n_inter * self.samples_per_measurement / duration_s
        per_min = 60.0 / duration_s
        return {
            "meas_occasions_per_s": n_occasions / duration_s,
            "rel_energy_light_per_min": per_min * self.relative_energy(n_intra, n_inter, n_occasions, "light"),
            "rel_energy_deep_per_min": per_min * self.relative_energy(n_intra, n_inter, n_occasions, "deep"),
            "intra_meas_per_s": n_intra / duration_s,
            "inter_meas_per_s": n_inter / duration_s,
            "meas_energy_mj_per_min": 60.0 * energy_mj / duration_s,
            "gap_interruption_pct": 100.0 * gaps_per_s * self.mgl_ms / 1e3,
            "gap_load_pct": 100.0 * gaps_per_s / self.max_gaps_per_s,
            "battery_pct_per_day": 100.0 * (energy_mj / 1e3) * (86400.0 / duration_s) / BATTERY_J,
        }
