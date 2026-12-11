# Copyright (c) 2026 Sunny Arelli
# Author: Sunny Arelli
# SPDX-License-Identifier: Apache-2.0

"""Time-stepped mobility simulator for 6G LEO NTN.

Part of EPHEMO-6G. :func:`build_ue_context` pre-computes, for one ground UE,
the *true* radio environment (geometry + skyline blockage + shadowing +
interference) and the *ephemeris-predicted* geometry that the 6G UE itself
can compute from aged broadcast ephemeris. :func:`run_policy` then plays a
mobility policy against that environment with a simplified radio-link-failure
(RLF) model (Qout / T310 / re-establishment) and returns KPIs.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .channel import LinkBudget, Skyline, ar1_shadowing
from .orbit import WalkerDelta, geodetic_to_ecef, look_angles, SPEED_OF_LIGHT
from .rrm import RRMConfig


@dataclass(frozen=True)
class SimConfig:
    """Simulation parameters for one 6G NTN mobility experiment."""

    duration_s: float = 1200.0
    dt_s: float = 0.5
    min_elevation_deg: float = 10.0
    q_out_db: float = -7.0          # SINR below which the radio link is out-of-sync
    t310_s: float = 1.0             # out-of-sync time that declares RLF
    reestablish_s: float = 1.0      # service interruption after RLF / HO failure
    meas_noise_db: float = 1.0      # L1/L3 measurement error (1-sigma)
    shadow_tau_s: float = 5.0       # shadowing correlation time
    ping_pong_window_s: float = 30.0
    eph_pos_error_m: float = 300.0  # 1-sigma along-track error of the UE's ephemeris
    lookahead_s: float = 300.0      # ephemeris propagated beyond the run so predictions never run out
    rrm: RRMConfig = RRMConfig()    # frequency layers, SMTC, measurement gaps, measurement energy

    @property
    def n_steps(self) -> int:
        return int(round(self.duration_s / self.dt_s))

    @property
    def n_track_steps(self) -> int:
        return self.n_steps + int(round(self.lookahead_s / self.dt_s))

    @property
    def times_s(self) -> np.ndarray:
        return np.arange(self.n_track_steps) * self.dt_s


def constellation_tracks(const: WalkerDelta, cfg: SimConfig, rng: np.random.Generator):
    """True and ephemeris-predicted satellite positions, each ``(T + lookahead, N, 3)``.

    Ephemeris error is modelled as a per-satellite along-track time offset, the
    dominant error mode of propagated LEO ephemeris used by 6G NTN UEs.
    """
    t = cfg.times_s
    true_pos = const.propagate(t)
    offset_s = rng.standard_normal(const.n_sats) * cfg.eph_pos_error_m / const.orbital_speed_m_s
    eph_pos = const.propagate(t, time_offset_s=offset_s)
    return true_pos, eph_pos


def remaining_visible_steps(visible: np.ndarray) -> np.ndarray:
    """For each (k, j): number of consecutive steps from k on that j stays visible."""
    rem = np.zeros(visible.shape, dtype=np.int32)
    rem[-1] = visible[-1]
    for k in range(visible.shape[0] - 2, -1, -1):
        rem[k] = np.where(visible[k], rem[k + 1] + 1, 0)
    return rem


def sinr_db(power_dbw: np.ndarray, visible: np.ndarray, link: LinkBudget) -> np.ndarray:
    """Per-satellite downlink SINR [dB] given the received powers of all visible satellites."""
    p = np.where(visible, 10 ** (power_dbw / 10), 0.0)
    total = p.sum(axis=-1, keepdims=True)
    interference = (total - p) * link.interference_factor
    with np.errstate(divide="ignore"):
        s = 10 * np.log10(p / (10 ** (link.noise_dbw / 10) + interference))
    return np.where(visible, s, -np.inf)


class UEContext:
    """Everything one 6G NTN UE experiences (truth) and knows (ephemeris)."""

    def __init__(self, const: WalkerDelta, cfg: SimConfig, link: LinkBudget, skyline: Skyline,
                 lat_deg: float, lon_deg: float, true_pos: np.ndarray, eph_pos: np.ndarray,
                 rng: np.random.Generator, trajectory=None):
        self.cfg, self.link, self.skyline, self.const = cfg, link, skyline, const
        self.lat_deg, self.lon_deg = lat_deg, lon_deg
        self.dt = cfg.dt_s
        self.T = cfg.n_steps
        if trajectory is None:  # static UE
            ue = geodetic_to_ecef(lat_deg, lon_deg)
            self.heading_deg = None
        else:  # moving UE (ephemo6g.mobility): position and heading per step
            idx = np.minimum(np.arange(true_pos.shape[0]), len(trajectory.lat_deg) - 1)
            ue = geodetic_to_ecef(trajectory.lat_deg[idx], trajectory.lon_deg[idx]).T
            self.heading_deg = trajectory.heading_deg[idx]

        el_all, _, _ = look_angles(ue, true_pos)
        cols = np.flatnonzero(el_all.max(axis=0) >= cfg.min_elevation_deg - 2.0)
        self.sat_ids = cols

        self.el, self.az, self.range_m = look_angles(ue, true_pos[:, cols])
        self.eph_el, self.eph_az, self.eph_range_m = look_angles(ue, eph_pos[:, cols])
        self.visible = self.el >= cfg.min_elevation_deg
        self.eph_visible = self.eph_el >= cfg.min_elevation_deg

        alt = const.altitude_m
        geo = link.rx_power_dbw(self.range_m, self.el, alt)
        self.los = skyline.is_los(self.az, self.el)
        shadow = ar1_shadowing(self.el.shape[0], len(cols), cfg.dt_s, cfg.shadow_tau_s, rng)
        shadow *= np.where(self.los, skyline.shadow_std_los_db, skyline.shadow_std_nlos_db)
        nlos_db = skyline.nlos_loss_db + (link.extra_nlos_loss_db if skyline.nlos_loss_db > 0 else 0.0)
        rx = geo - np.where(self.los, 0.0, nlos_db) + shadow
        self.rx_dbw = np.where(self.visible, rx, -np.inf)
        self.sinr = sinr_db(self.rx_dbw, self.visible, link)

        eph_geo = link.rx_power_dbw(self.eph_range_m, self.eph_el, alt)
        self.eph_rx_geo_dbw = np.where(self.eph_visible, eph_geo, -np.inf)
        self.eph_remaining = remaining_visible_steps(self.eph_visible)

        self.layer = cfg.rrm.layer(self.sat_ids)
        self._meas_rng = None
        self.reset_counters()

    def reset_counters(self) -> None:
        self.n_measurements = 0
        self.n_neighbour_measurements = 0
        self.n_intra = 0   # neighbour samples on the serving frequency layer (SMTC, no gap)
        self.n_inter = 0   # neighbour samples on another layer (measurement gap)
        self.n_occasions = 0  # time steps with at least one neighbour sample (receiver wake-ups)
        self._occasion_step = -1
        self.serving = -1

    @property
    def n_sats(self) -> int:
        return len(self.sat_ids)

    def reset_run(self, seed: int) -> None:
        self._meas_rng = np.random.default_rng(seed)
        self.reset_counters()

    def measure(self, k: int, idx):
        """Measure received power and SINR of satellites ``idx`` at step ``k`` (counts cost)."""
        idx = np.atleast_1d(idx)
        self.n_measurements += idx.size
        nbr = idx[idx != self.serving]
        self.n_neighbour_measurements += nbr.size
        if nbr.size and k != self._occasion_step:
            self.n_occasions += 1
            self._occasion_step = k
        if self.serving < 0:  # cell search without a serving layer: every layer needs a gap
            self.n_inter += nbr.size
        else:
            intra = int(np.count_nonzero(self.layer[nbr] == self.layer[self.serving]))
            self.n_intra += intra
            self.n_inter += nbr.size - intra
        noise = self._meas_rng.standard_normal((2, idx.size)) * self.cfg.meas_noise_db
        return self.rx_dbw[k, idx] + noise[0], self.sinr[k, idx] + noise[1]

    def reestablish(self, k: int) -> int:
        """Cell search after RLF: measure every visible satellite and camp on the best."""
        self.serving = -1  # every satellite measured during cell search counts as a neighbour
        vis = np.flatnonzero(self.visible[k])
        if vis.size == 0:
            return -1
        _, s = self.measure(k, vis)
        return int(vis[np.argmax(s)])

    def delay_doppler_error(self, k: int, j: int):
        """|true - ephemeris| one-way delay [s] and Doppler [Hz] for satellite j at step k.

        This is the residual a 6G UE would see after pre-compensating timing
        advance and frequency from ephemeris before a RACH-less handover.
        """
        k0, k1 = max(k - 1, 0), k + 1
        span = (k1 - k0) * self.dt
        rr_true = (self.range_m[k1, j] - self.range_m[k0, j]) / span
        rr_eph = (self.eph_range_m[k1, j] - self.eph_range_m[k0, j]) / span
        d_err = abs(self.range_m[k, j] - self.eph_range_m[k, j]) / SPEED_OF_LIGHT
        f_err = abs(rr_true - rr_eph) * self.link.carrier_hz / SPEED_OF_LIGHT
        return d_err, f_err


def build_ue_context(const, cfg, link, skyline, lat_deg, lon_deg, true_pos, eph_pos, seed, trajectory=None):
    return UEContext(const, cfg, link, skyline, lat_deg, lon_deg, true_pos, eph_pos,
                     np.random.default_rng(seed), trajectory=trajectory)


def run_policy(ctx: UEContext, policy, seed: int = 0) -> dict:
    """Play ``policy`` against ``ctx`` and return 6G NTN mobility KPIs."""
    cfg, dt, T = ctx.cfg, ctx.dt, ctx.T
    t310 = int(round(cfg.t310_s / dt))
    # At least one step: re-establishment cannot be instantaneous, and with zero steps a UE that
    # finds no visible satellite would retry at the same step forever.
    reest = max(1, int(round(cfg.reestablish_s / dt)))
    pp_window = int(round(cfg.ping_pong_window_s / dt))

    ctx.reset_run(seed)
    policy.reset(ctx)
    serving = ctx.reestablish(0)
    policy.notify_serving(0, serving)

    out_cnt = outage = rlf = hos = ho_fail = ping_pong = 0
    blocked_until = 0
    last_served: dict[int, int] = {}
    served_sinr = []
    ho_events = []

    k = 0
    while k < T:
        if k < blocked_until:
            outage += 1
            k += 1
            continue
        if serving < 0 or not ctx.visible[k, serving]:
            if serving >= 0:
                rlf += 1
            serving = ctx.reestablish(k)
            policy.notify_serving(k, serving)
            out_cnt = 0
            blocked_until = k + reest
            continue

        s = ctx.sinr[k, serving]
        served_sinr.append(s)
        if s < cfg.q_out_db:
            out_cnt += 1
            outage += 1
        else:
            out_cnt = 0
        if out_cnt >= t310:
            rlf += 1
            serving = ctx.reestablish(k)
            policy.notify_serving(k, serving)
            out_cnt = 0
            blocked_until = k + 1 + reest
            k += 1
            continue

        last_served[serving] = k
        ctx.serving = serving
        target = policy.step(k, serving)
        if target is not None and target >= 0 and target != serving:
            hos += 1
            ho_events.append((k, serving, target))
            if target in last_served and k - last_served[target] <= pp_window:
                ping_pong += 1
            if ctx.sinr[k, target] < cfg.q_out_db:
                ho_fail += 1
                serving = ctx.reestablish(k)
                blocked_until = k + 1 + reest
            else:
                serving = target
            policy.notify_serving(k, serving)
            out_cnt = 0
        k += 1

    minutes = T * dt / 60.0
    extra = policy.extra_metrics() if hasattr(policy, "extra_metrics") else {}
    served = np.asarray(served_sinr)
    served = served[np.isfinite(served)]
    return {
        "policy": policy.name,
        "handovers_per_min": hos / minutes,
        "rlf_per_min": (rlf + ho_fail) / minutes,
        "ho_failures": ho_fail,
        "outage_pct": 100.0 * outage / T,
        "ping_pong_pct": 100.0 * ping_pong / hos if hos else 0.0,
        "mean_sinr_db": float(served.mean()) if served.size else float("nan"),
        "measurements_per_s": ctx.n_measurements / (T * dt),
        "neighbour_meas_per_s": ctx.n_neighbour_measurements / (T * dt),
        **cfg.rrm.costs(ctx.n_intra, ctx.n_inter, T * dt, ctx.n_occasions),
        "ho_events": ho_events,
        "served_sinr": served,
        **extra,
    }
