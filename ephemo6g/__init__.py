# Copyright (c) 2026 Sunny Arelli
# Author: Sunny Arelli
# SPDX-License-Identifier: Apache-2.0

"""EPHEMO-6G: EPHEmeris-driven Measurement Orchestration for predictive handover
in 6G LEO non-terrestrial networks (NTN).

Modules
-------
orbit     6G NTN constellation propagation and UE-satellite geometry (delay, Doppler)
channel   6G NTN S-band / Ka-band link budgets, skyline blockage, shadow fading
residual  on-device directional residual model with measured uncertainty (~1.9 kB)
rrm       6G NTN RRM measurement cost: frequency layers, SMTC, measurement gaps, energy
policies  A3, CHO-T, LCB-CHO, PLAN, PRED-K, LUCB baselines and the proposed EPHEMO policy
sim       time-stepped 6G NTN mobility simulator and KPIs
mobility  moving 6G NTN UEs: street-grid trajectories, skyline that turns with the street
city      real UK city geometry for 6G NTN UEs: LiDAR skylines, OpenStreetMap street walks
field     6G NTN field check: logged per-satellite C/N0 replayed through learning, calibration and pruning
tle       real 6G NTN constellations from TLEs (SGP4), measured ephemeris error
"""

from .channel import KA_BAND_VSAT, LinkBudget, Skyline, make_skyline, SCENARIOS
from .orbit import WalkerDelta, geodetic_to_ecef, look_angles, doppler_hz, propagation_delay_s
from .policies import (A3Policy, CHOTimePolicy, EphemoPolicy, LCBCHOPolicy, LUCBPolicy, PlannedHOPolicy,
                       PredTopKPolicy, ServiceTimePolicy)
from .mobility import MovingSkyline, Trajectory, moving_canyon_skyline, street_grid_trajectory
from .rrm import RRMConfig
from .sim import SimConfig, UEContext, build_ue_context, constellation_tracks, run_policy
from .residual import ResidualModel

__version__ = "0.6.0"
__author__ = "Sunny Arelli"
__email__ = "sunnyarelli@gmail.com"
__license__ = "Apache-2.0"

__all__ = [
    "KA_BAND_VSAT", "LinkBudget", "Skyline", "make_skyline", "SCENARIOS",
    "WalkerDelta", "geodetic_to_ecef", "look_angles", "doppler_hz", "propagation_delay_s",
    "A3Policy", "CHOTimePolicy", "EphemoPolicy", "LCBCHOPolicy", "LUCBPolicy", "PlannedHOPolicy", "PredTopKPolicy", "ServiceTimePolicy",
    "MovingSkyline", "Trajectory", "moving_canyon_skyline", "street_grid_trajectory",
    "RRMConfig", "SimConfig", "UEContext", "build_ue_context", "constellation_tracks", "run_policy",
    "ResidualModel",
]
