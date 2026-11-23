# Copyright (c) 2026 Sunny Arelli
# Author: Sunny Arelli
# SPDX-License-Identifier: Apache-2.0

"""Mobility policies for 6G LEO NTN: baselines and the proposed EPHEMO scheme.

Part of EPHEMO-6G.

* :class:`A3Policy` -- classic measurement-based handover (event A3 with
  offset and time-to-trigger), inherited from terrestrial 5G NR.
* :class:`CHOTimePolicy` -- ephemeris/time-triggered conditional handover in
  the spirit of 3GPP Rel-17/18 NR-NTN: leave the serving satellite shortly
  before it sets and pick the candidate with the longest remaining visibility.
* :class:`PredTopKPolicy` -- predictive baseline ("PRED-K"): point prediction of
  each candidate's SINR trajectory from ephemeris plus a learned residual
  correction, and a *fixed* top-K periodic measurement schedule.
* :class:`EphemoPolicy` -- the proposed 6G scheme, EPHEmeris-driven Measurement
  Orchestration: every candidate's useful dwell time is predicted as a
  *confidence interval* whose width comes from measured residual dispersion;
  a neighbour is measured only if its optimistic dwell could beat the best
  pessimistic dwell (confidence-bound pruning), only inside an
  uncertainty-driven planning window; the target is chosen by its verified
  pessimistic dwell.
"""

from __future__ import annotations

import numpy as np

from .channel import ar1_shadowing
from .residual import ResidualModel


class Policy:
    name = "base"

    def reset(self, ctx) -> None:
        self.ctx = ctx

    def notify_serving(self, k: int, serving: int) -> None:
        pass

    def step(self, k: int, serving: int):
        return None


class A3Policy(Policy):
    """Measurement-based A3 handover (5G NR legacy baseline for 6G NTN comparisons)."""

    name = "A3"

    def __init__(self, offset_db: float = 3.0, ttt_s: float = 1.0, s_measure_db: float | None = None,
                 l3_alpha: float = 0.5):
        self.offset_db = offset_db
        self.ttt_s = ttt_s
        # s-Measure (TS 38.331): neighbours are measured only while the L3-filtered serving
        # quality (here SINR) is below this threshold. None = always measure (legacy A3).
        self.s_measure_db = s_measure_db
        self.l3_alpha = l3_alpha

    def reset(self, ctx):
        super().reset(ctx)
        self.cand, self.cnt = -1, 0
        self.ttt_steps = max(1, int(round(self.ttt_s / ctx.dt)))
        self.l3 = None

    def notify_serving(self, k, serving):
        self.cand, self.cnt = -1, 0
        self.l3 = None

    def step(self, k, serving):
        if self.s_measure_db is not None:
            _, s = self.ctx.measure(k, [serving])
            self.l3 = s[0] if self.l3 is None else (1 - self.l3_alpha) * self.l3 + self.l3_alpha * s[0]
            if self.l3 >= self.s_measure_db:
                self.cand, self.cnt = -1, 0
                return None
        vis = np.flatnonzero(self.ctx.visible[k])
        rx, _ = self.ctx.measure(k, vis)
        serv = rx[vis == serving]
        if serv.size == 0:
            return None
        rx = np.where(vis == serving, -np.inf, rx)
        best = int(np.argmax(rx))
        if rx[best] > serv[0] + self.offset_db:
            j = int(vis[best])
            self.cnt = self.cnt + 1 if j == self.cand else 1
            self.cand = j
            if self.cnt >= self.ttt_steps:
                return j
        else:
            self.cand, self.cnt = -1, 0
        return None


class CHOTimePolicy(Policy):
    """Rel-17/18-style time-triggered CHO baseline for 6G NTN (geometry only)."""

    name = "CHO-T"

    def __init__(self, guard_s: float = 10.0, min_margin_deg: float = 5.0,
                 exec_threshold_db: float = -2.0, max_candidates: int = 3):
        self.guard_s = guard_s
        self.min_margin_deg = min_margin_deg
        self.exec_threshold_db = exec_threshold_db
        self.max_candidates = max_candidates

    def step(self, k, serving):
        ctx = self.ctx
        ctx.measure(k, serving)  # serving-link monitoring
        rem = ctx.eph_remaining[k]
        if rem[serving] * ctx.dt > self.guard_s:
            return None
        ok = ctx.eph_el[k] >= ctx.cfg.min_elevation_deg + self.min_margin_deg
        ok[serving] = False
        cands = np.flatnonzero(ok)
        cands = cands[np.argsort(-rem[cands])][: self.max_candidates]
        for j in cands:
            _, s = ctx.measure(k, j)
            if s[0] >= self.exec_threshold_db:
                return int(j)
        return None


class _PredictiveBase(Policy):
    """Shared ephemeris + residual-model prediction machinery for 6G NTN policies."""

    def __init__(self, learning=True, horizon_s=120.0, horizon_step_s=2.0, lead_s=6.0,
                 gamma_ho_db=-2.0, admit_margin_db=1.0, l3_alpha=0.5, gain_trigger_db=6.0,
                 gain_min_dwell_s=60.0, shadow_std_db=2.0, model_kwargs=None, heading_relative=False,
                 heading_noise_deg=0.0, heading_noise_tau_s=10.0):
        self.learning = learning
        # Moving UEs: index the residual model by azimuth relative to the direction of travel,
        # so that what was learned about the street canyon is re-anchored after every turn.
        self.heading_relative = heading_relative
        # Error of the UE's own heading estimate (compass / GNSS course): AR(1), std and correlation time.
        self.heading_noise_deg = heading_noise_deg
        self.heading_noise_tau_s = heading_noise_tau_s
        self.horizon_s = horizon_s
        self.horizon_step_s = horizon_step_s
        self.lead_s = lead_s
        self.gamma_ho_db = gamma_ho_db
        self.admit_margin_db = admit_margin_db
        self.l3_alpha = l3_alpha
        self.gain_trigger_db = gain_trigger_db
        self.gain_min_dwell_s = gain_min_dwell_s
        self.shadow_std_db = shadow_std_db
        self.model_kwargs = model_kwargs or {}

    def reset(self, ctx):
        super().reset(ctx)
        self.model = ResidualModel(enabled=self.learning, **self.model_kwargs)
        self.heading = ctx.heading_deg if (self.heading_relative and ctx.heading_deg is not None) else None
        if self.heading is not None and self.heading_noise_deg > 0:
            # Seeded per UE (start position), so every policy with the same error level sees the same error.
            rng = np.random.default_rng([int(round(ctx.lat_deg * 1e6)) % 2 ** 31, int(round(ctx.lon_deg * 1e6)) % 2 ** 31,
                                         int(round(self.heading_noise_deg * 10))])
            err = ar1_shadowing(len(self.heading), 1, ctx.dt, self.heading_noise_tau_s, rng)[:, 0]
            self.heading = (self.heading + self.heading_noise_deg * err) % 360.0
        if self.heading is None:
            self.eph_cell = self.model.cell_index(ctx.eph_az, ctx.eph_el)
        step = max(1, int(round(self.horizon_step_s / ctx.dt)))
        self.h_steps = np.arange(0, int(round(self.horizon_s / ctx.dt)) + 1, step)
        self.lead_n = int(np.searchsorted(self.h_steps, int(round(self.lead_s / ctx.dt)), side="right"))
        self.noise_lin = 10 ** (ctx.link.noise_dbw / 10)
        self.l3 = None

    def notify_serving(self, k, serving):
        self.l3 = None

    def _measure_and_learn(self, k, idx):
        idx = np.atleast_1d(idx)
        rx, s = self.ctx.measure(k, idx)
        for j, r in zip(idx, rx):
            self.model.update(self._cells(np.array([k]), k)[0, int(j)], self.ctx.eph_rx_geo_dbw[k, int(j)] - r)
        return rx, s

    def _cells(self, ks, k):
        """Residual-model bins of every satellite at steps ``ks``, seen from the UE at step ``k``.

        A moving UE does not know its future turns, so look-ahead steps use its current heading.
        """
        if self.heading is None:
            return self.eph_cell[ks]
        return self.model.cell_index(self.ctx.eph_az[ks] - self.heading[k], self.ctx.eph_el[ks])

    def _monitor_serving(self, k, serving):
        _, s = self._measure_and_learn(k, serving)
        self.l3 = s[0] if self.l3 is None else (1 - self.l3_alpha) * self.l3 + self.l3_alpha * s[0]

    def predict(self, k):
        """Predicted SINR mean and std [dB], each shape ``(H, N)``, over the horizon."""
        ks = np.minimum(k + self.h_steps, self.ctx.eph_rx_geo_dbw.shape[0] - 1)
        cells = self._cells(ks, k)
        self._pred_cells = cells
        p_db = self.ctx.eph_rx_geo_dbw[ks] - self.model.mean_db(cells)
        vis = self.ctx.eph_visible[ks]
        p = np.where(vis, 10 ** (p_db / 10), 0.0)
        interference = (p.sum(axis=1, keepdims=True) - p) * self.ctx.link.interference_factor
        with np.errstate(divide="ignore"):
            mu = 10 * np.log10(p / (self.noise_lin + interference))
        sd = np.sqrt(self.model.std_db(cells) ** 2 + self.shadow_std_db ** 2)
        return np.where(vis, mu, -np.inf), np.where(vis, sd, 0.0)

    def dwell_s(self, sinr):
        """Time [s] until the given SINR trajectory first drops below gamma_ho."""
        bad = sinr < self.gamma_ho_db
        first_bad = np.where(bad.any(axis=0), bad.argmax(axis=0), bad.shape[0])
        return first_bad * self.horizon_step_s

    def _quality_trigger(self, k, cands, dwell, now_db):
        gain = [j for j in cands if dwell[j] >= self.gain_min_dwell_s
                and now_db[j] >= self.l3 + self.gain_trigger_db]
        if gain:
            j = max(gain, key=lambda c: now_db[c])
            _, sj = self._measure_and_learn(k, j)
            if sj[0] >= self.l3 + self.gain_trigger_db / 2:
                return int(j)
        return None


class PredTopKPolicy(_PredictiveBase):
    """PRED-K baseline: point prediction with a fixed top-K periodic measurement schedule."""

    def __init__(self, top_k=3, explore_period_s=5.0, **kw):
        super().__init__(**kw)
        self.name = "PRED-K"
        self.top_k = top_k
        self.explore_period_s = explore_period_s

    def reset(self, ctx):
        super().reset(ctx)
        self.explore_steps = max(1, int(round(self.explore_period_s / ctx.dt)))

    def step(self, k, serving):
        ctx = self.ctx
        self._monitor_serving(k, serving)
        mu, _ = self.predict(k)
        dwell = self.dwell_s(mu)
        mask = ctx.eph_visible[k] & (mu[0] >= self.gamma_ho_db + self.admit_margin_db)
        mask[serving] = False
        cands = np.flatnonzero(mask)
        cands = cands[np.lexsort((-mu[0, cands], -dwell[cands]))][: self.top_k]

        if k % self.explore_steps == 0 and cands.size:
            self._measure_and_learn(k, cands)
            mu, _ = self.predict(k)
            dwell = self.dwell_s(mu)

        if self.l3 < self.gamma_ho_db or mu[: self.lead_n, serving].min() < self.gamma_ho_db:
            for j in cands:
                if dwell[j] <= dwell[serving]:
                    continue
                _, sj = self._measure_and_learn(k, j)
                if sj[0] >= self.gamma_ho_db:
                    return int(j)
            return None
        return self._quality_trigger(k, cands, dwell, mu[0])


class ServiceTimePolicy(_PredictiveBase):
    """SVC-T baseline: neighbour measurements gated by ephemeris service times (prior-art style).

    Follows the idea of skipping neighbour measurements while the serving satellite's remaining
    service time is long, and skipping neighbours whose own remaining service time is short
    (cf. LG, US 11,863,291 B2). Remaining service times come from ephemeris geometry only; every
    neighbour that passes both thresholds is measured once per period. Triggers and target
    verification are those of PRED-K, so only the measurement-selection rule differs.
    """

    def __init__(self, serving_threshold_s=60.0, neighbour_min_s=60.0, period_s=5.0, bounds=None, z=1.0, **kw):
        super().__init__(**kw)
        # bounds (off by default) replaces the ephemeris service times by dwell times computed from the
        # learned confidence bounds, the straightforward way of adding uncertainty to service-time gating:
        # the serving satellite's pessimistic dwell, and the neighbours' pessimistic ("pess") or
        # optimistic ("opt") dwell. Every admitted neighbour is still measured once per period.
        self.bounds = bounds
        self.z = z
        self.name = "SVC-T" if bounds is None else f"SVC-U-{bounds}"
        self.serving_threshold_s = serving_threshold_s
        self.neighbour_min_s = neighbour_min_s
        self.period_s = period_s

    def reset(self, ctx):
        super().reset(ctx)
        self.period_steps = max(1, int(round(self.period_s / ctx.dt)))

    def step(self, k, serving):
        ctx = self.ctx
        self._monitor_serving(k, serving)
        mu, sd = self.predict(k)
        dwell = self.dwell_s(mu)
        if self.bounds is None:
            remaining = ctx.eph_remaining[k] * ctx.dt
            serving_left = remaining[serving]
        else:
            lo = self.dwell_s(mu - self.z * sd)
            remaining = lo if self.bounds == "pess" else self.dwell_s(mu + self.z * sd)
            serving_left = lo[serving]
        mask = ctx.eph_visible[k] & (remaining >= self.neighbour_min_s) & (mu[0] >= self.gamma_ho_db + self.admit_margin_db)
        mask[serving] = False
        cands = np.flatnonzero(mask)
        cands = cands[np.lexsort((-mu[0, cands], -dwell[cands]))]
        if k % self.period_steps == 0 and cands.size and serving_left < self.serving_threshold_s:
            self._measure_and_learn(k, cands)
            mu, _ = self.predict(k)
            dwell = self.dwell_s(mu)
        if self.l3 < self.gamma_ho_db or mu[: self.lead_n, serving].min() < self.gamma_ho_db:
            for j in cands:
                if dwell[j] <= dwell[serving]:
                    continue
                _, sj = self._measure_and_learn(k, j)
                if sj[0] >= self.gamma_ho_db:
                    return int(j)
            return None
        return self._quality_trigger(k, cands, dwell, mu[0])


class EphemoPolicy(_PredictiveBase):
    """EPHEMO: EPHEmeris-driven Measurement Orchestration for 6G NTN predictive handover.

    Ablation switches: ``pruning`` (confidence-bound pruning of measurement
    candidates; off = measure the top-``budget`` by optimistic dwell),
    ``planning_window`` (orchestrate only when the serving link's pessimistic
    dwell is short; off = always), ``z`` (confidence multiplier; 0 = point
    prediction) and ``learning`` (residual model on/off).

    Adaptive confidence calibration (``adaptive=True``): every neighbour
    measurement is checked against the interval predicted for it just before;
    the confidence multiplier is then nudged so that the long-run fraction of
    measurements falling outside their interval tracks ``target_miss``
    (an online, per-UE calibration in the spirit of adaptive conformal
    inference). Over-confident UEs (e.g. in street canyons) widen their
    intervals and measure more; well-predicted UEs (open sky) narrow them and
    measure less -- without hand-tuning ``z`` per environment.

    Grouped calibration (``cal_groups > 1``, with ``adaptive=True``): one
    confidence multiplier per group of residual-model bins, each nudged only by
    the measurements taken in its own group. ``cal_by="direction"`` groups bins
    into equal azimuth sectors (relative to the direction of travel when
    ``heading_relative`` is set); ``cal_by="evidence"`` groups them by how often
    they have been observed (never, once, 2-3 times, ...). Studied in
    ``scripts/explore_calibration.py``: on development seeds neither grouping
    lowered the measurement energy at an equal achieved miss rate, so the
    single multiplier remains the default.
    """

    def __init__(self, z=1.0, budget=3, epoch_s=5.0, plan_window_s=60.0, window_margin_db=3.0,
                 min_width_s=10.0, pruning=True, planning_window=True, adaptive=False,
                 target_miss=0.1, z_step=0.05, z_min=0.25, z_max=3.0, cal_groups=1, cal_by="direction",
                 early_trigger="mean", ho_hysteresis_db=None, low_margin_db=None, margin_tau_s=60.0,
                 window_by_service_time=False, neighbour_min_service_s=None, **kw):
        super().__init__(**kw)
        # Service-time options (off by default; studied against the service-time baseline SVC-T):
        # window_by_service_time opens the planning window from the serving satellite's remaining
        # ephemeris service time instead of its pessimistic dwell; neighbour_min_service_s drops
        # candidates whose remaining ephemeris service time is shorter than this.
        self.window_by_service_time = window_by_service_time
        self.neighbour_min_service_s = neighbour_min_service_s
        # Low-margin fallback (off by default): while the running mean of the filtered serving SINR
        # above gamma is below low_margin_db, the UE uses the fixed top-K schedule of PRED-K instead of
        # confidence-bound pruning, because the dwell intervals then carry no information.
        self.low_margin_db = low_margin_db
        self.margin_tau_s = margin_tau_s
        # Low-SINR handover options (off by default; every stored result uses the defaults):
        # early_trigger="upper" fires the predictive coverage trigger only when even the optimistic
        # serving trajectory dips below gamma within the lead time; ho_hysteresis_db requires the
        # verified target to exceed the filtered serving SINR by this margin (as A3's offset does).
        self.early_trigger = early_trigger
        self.ho_hysteresis_db = ho_hysteresis_db
        self.name = ("EPHEMO-A" if adaptive else "EPHEMO") if self.learning else "EPHEMO-nolearn"
        if adaptive and cal_groups > 1:
            self.name = f"EPHEMO-A ({cal_groups} {cal_by} groups)"
        self.cal_groups = cal_groups
        self.cal_by = cal_by
        self.adaptive = adaptive
        self.target_miss = target_miss
        self.z_step = z_step
        self.z_min = z_min
        self.z_max = z_max
        self.z0 = z
        self.budget = budget
        self.epoch_s = epoch_s
        self.plan_window_s = plan_window_s
        self.window_margin_db = window_margin_db
        self.min_width_s = min_width_s
        self.pruning = pruning
        self.planning_window = planning_window

    def reset(self, ctx):
        super().reset(ctx)
        self.epoch_steps = max(1, int(round(self.epoch_s / ctx.dt)))
        self.z = self.z0
        self.margin = None
        self.top_k, self.explore_steps = self.budget, self.epoch_steps   # used by the low-margin fallback
        self.fallback_steps = 0
        self.z_grp = np.full(self.cal_groups, float(self.z0))
        self._now = None          # (mu[0], sd[0], z[0], sector[0]) of the latest prediction
        self.n_checked = 0
        self.n_missed = 0

    def _group(self, cells):
        """Calibration group of residual-model bins."""
        if self.cal_by == "evidence":  # 0: never observed, then 1..cal_groups-1 by observation count
            n = self.model.count.ravel()[cells].astype(int)
            return np.minimum(np.ceil(np.log2(1 + n)).astype(int), self.cal_groups - 1)
        return (cells // self.model.n_el) * self.cal_groups // self.model.n_az

    def _bounds(self, k):
        mu, sd = self.predict(k)
        if self.cal_groups > 1:
            sec = self._group(self._pred_cells)
            z = self.z_grp[sec]
            self._now = (mu[0], sd[0], z[0], sec[0])
        else:
            z = self.z
            self._now = (mu[0], sd[0], np.full(mu.shape[1], self.z), None)
        lo = self.dwell_s(mu - z * sd)   # pessimistic dwell
        hi = self.dwell_s(mu + z * sd)   # optimistic dwell
        return mu, sd, lo, hi

    def _measure_and_learn(self, k, idx):
        idx = np.atleast_1d(idx)
        rx, s = super()._measure_and_learn(k, idx)
        if self._now is not None:
            mu0, sd0, _, sec0 = self._now
            for j, sj in zip(idx, s):
                if j == self.ctx.serving or not (np.isfinite(mu0[j]) and np.isfinite(sj)):
                    continue
                zj = self.z if sec0 is None else self.z_grp[sec0[j]]  # current multiplier, as in the scalar form
                missed = abs(sj - mu0[j]) > zj * sd0[j]
                self.n_checked += 1
                self.n_missed += int(missed)
                if self.adaptive and sec0 is not None:
                    c = sec0[j]
                    self.z_grp[c] = np.clip(self.z_grp[c] + self.z_step * (float(missed) - self.target_miss),
                                            self.z_min, self.z_max)
                elif self.adaptive:
                    self.z = float(np.clip(self.z + self.z_step * (float(missed) - self.target_miss),
                                           self.z_min, self.z_max))
        return rx, s

    def extra_metrics(self) -> dict:
        """Calibration diagnostics reported alongside the standard KPIs."""
        out = {"interval_miss_pct": 100.0 * self.n_missed / self.n_checked if self.n_checked else float("nan"),
               "final_z": float(self.z_grp.mean()) if self.cal_groups > 1 else self.z}
        if self.low_margin_db is not None:
            out["fallback_pct"] = 100.0 * self.fallback_steps / max(1, self.ctx.T)
        return out

    def select_measurements(self, cands, lo, hi):
        """Confidence-bound pruning: which neighbours are worth measuring now."""
        if cands.size == 0:
            return cands
        if not self.pruning:
            return cands[np.argsort(-hi[cands])][: self.budget]
        best_lo = lo[cands].max()
        useful = cands[(hi[cands] > best_lo) & (hi[cands] - lo[cands] >= self.min_width_s)]
        return useful[np.argsort(-hi[useful])][: self.budget]

    def _update_margin(self):
        a = min(1.0, self.ctx.dt / self.margin_tau_s)
        m = self.l3 - self.gamma_ho_db
        self.margin = m if self.margin is None else (1 - a) * self.margin + a * m

    def step(self, k, serving):
        if self.low_margin_db is not None and self.margin is not None and self.margin < self.low_margin_db:
            self.fallback_steps += 1
            j = PredTopKPolicy.step(self, k, serving)
            self._update_margin()
            return j
        j = self._ephemo_step(k, serving)
        if self.low_margin_db is not None:
            self._update_margin()
        return j

    def _ephemo_step(self, k, serving):
        ctx = self.ctx
        self._monitor_serving(k, serving)
        mu, sd, lo, hi = self._bounds(k)
        mask = ctx.eph_visible[k] & (mu[0] + self._now[2] * sd[0] >= self.gamma_ho_db + self.admit_margin_db)
        if self.neighbour_min_service_s is not None:
            mask &= ctx.eph_remaining[k] * ctx.dt >= self.neighbour_min_service_s
        mask[serving] = False
        cands = np.flatnonzero(mask)

        serving_window = ctx.eph_remaining[k, serving] * ctx.dt if self.window_by_service_time else lo[serving]
        in_window = (not self.planning_window
                     or self.l3 < self.gamma_ho_db + self.window_margin_db
                     or serving_window <= self.plan_window_s)
        if in_window and k % self.epoch_steps == 0:
            meas = self.select_measurements(cands, lo, hi)
            if meas.size:
                self._measure_and_learn(k, meas)
                mu, sd, lo, hi = self._bounds(k)

        # Coverage trigger on the *expected* serving trajectory (not a confidence bound).
        traj = mu[: self.lead_n, serving]
        if self.early_trigger == "upper":
            traj = traj + self._now[2][serving] * sd[: self.lead_n, serving]
        if self.l3 < self.gamma_ho_db or traj.min() < self.gamma_ho_db:
            accept = (self.gamma_ho_db if self.ho_hysteresis_db is None
                      else max(self.gamma_ho_db, self.l3 + self.ho_hysteresis_db))
            ranked = cands[np.lexsort((-mu[0, cands], -lo[cands]))]
            tried = 0
            for j in ranked:
                if tried >= self.budget:
                    break
                if hi[j] <= lo[serving]:
                    continue  # cannot beat staying, even optimistically
                tried += 1
                _, sj = self._measure_and_learn(k, j)
                if sj[0] >= accept:
                    return int(j)
            return None
        # Quality trigger on expected gain and expected dwell; the verification
        # measurement inside _quality_trigger guards against optimistic predictions.
        return self._quality_trigger(k, cands, self.dwell_s(mu), mu[0])


class LCBCHOPolicy(_PredictiveBase):
    """LCB-CHO baseline: uncertainty-aware CHO *timing* with an assumed uncertainty.

    Independent re-implementation, for 6G NTN comparisons, of the lower-confidence-bound
    trigger of Khan (ISETC'26), following the method described in its public repository
    (no code reused): the
    remaining usable link time T of the serving satellite is predicted from
    ephemeris geometry, its standard deviation is *assumed* by propagating fixed
    elevation / margin / measurement / delay uncertainties through the local
    slope of the predicted SINR, and CHO executes when the safe time
    ``T - z_alpha * sigma_T`` falls below the handover overhead. Candidates are
    ranked by the same safe time. Unlike EPHEMO, nothing is learned online and the
    uncertainty is used for timing only, not for choosing what to measure. A
    radio fallback (L3 serving SINR below the HO threshold) is added to make the
    baseline stronger in blockage.
    """

    def __init__(self, z_alpha=1.645, sigma_elev_deg=1.0, sigma_margin_db=1.5, sigma_meas_s=0.2,
                 sigma_delay_s=1.0, overhead_s=3.1, min_slope_db_s=0.01, max_candidates=3, **kw):
        kw.setdefault("learning", False)
        super().__init__(**kw)
        self.name = "LCB-CHO"
        self.z_alpha = z_alpha
        self.sigma_elev_deg = sigma_elev_deg
        self.sigma_margin_db = sigma_margin_db
        self.sigma_meas_s = sigma_meas_s
        self.sigma_delay_s = sigma_delay_s
        self.overhead_s = overhead_s
        self.min_slope_db_s = min_slope_db_s
        self.max_candidates = max_candidates

    def safe_time_s(self, k, mu):
        """Lower confidence bound of each satellite's remaining usable time [s]."""
        T = self.dwell_s(mu)
        n_h = mu.shape[0]
        hc = np.minimum((T / self.horizon_step_s).astype(int), n_h - 1)
        hp = np.maximum(hc - 1, 0)
        cols = np.arange(mu.shape[1])
        with np.errstate(invalid="ignore"):
            slope = (mu[hc, cols] - mu[hp, cols]) / self.horizon_step_s
        slope = np.where(np.isfinite(slope), np.abs(slope), 0.0)
        slope = np.maximum(slope, self.min_slope_db_s)
        ks = np.minimum(k + self.h_steps, self.ctx.eph_el.shape[0] - 1)
        el = self.ctx.eph_el[ks]
        el_rate = np.abs(el[hc, cols] - el[hp, cols]) / self.horizon_step_s
        sens = np.where(el_rate > 1e-6, slope / np.maximum(el_rate, 1e-6), 0.0)  # dSINR/del
        sigma_cnr = np.sqrt((sens * self.sigma_elev_deg) ** 2 + self.sigma_margin_db ** 2)
        sigma_t = np.sqrt((sigma_cnr / slope) ** 2 + self.sigma_meas_s ** 2 + self.sigma_delay_s ** 2)
        sigma_t = np.where(hc >= n_h - 1, np.hypot(self.sigma_meas_s, self.sigma_delay_s), sigma_t)
        return T - self.z_alpha * sigma_t

    def step(self, k, serving):
        ctx = self.ctx
        self._monitor_serving(k, serving)
        mu, _ = self.predict(k)
        safe = self.safe_time_s(k, mu)
        radio_trigger = self.l3 < self.gamma_ho_db
        if safe[serving] > self.overhead_s and not radio_trigger:
            return None
        mask = ctx.eph_visible[k] & (mu[0] >= self.gamma_ho_db + self.admit_margin_db)
        mask[serving] = False
        cands = np.flatnonzero(mask)
        cands = cands[np.argsort(-safe[cands])][: self.max_candidates]
        for j in cands:
            if not radio_trigger and safe[j] <= safe[serving]:
                continue
            _, sj = self._measure_and_learn(k, j)
            if sj[0] >= self.gamma_ho_db:
                return int(j)
        return None


class PlannedHOPolicy(_PredictiveBase):
    """PLAN baseline: PreHO-style planned handover from point prediction, minimal measurement.

    In the spirit of PreHO (He et al., 2026), which plans handovers in advance
    because LEO channels are predictable: the next target is the candidate
    with the longest *point-predicted* dwell (greedy longest-dwell chaining
    minimises the number of handovers for interval coverage), executed when the
    expected serving trajectory drops below the threshold. Only the planned
    target (and one fallback) is measured, at execution time; there is no
    exploration and no use of uncertainty. Uses the same learned residual model
    as EPHEMO, so the comparison isolates *uncertainty-driven measurement*.
    """

    def __init__(self, fallbacks=1, **kw):
        super().__init__(**kw)
        self.name = "PLAN"
        self.fallbacks = fallbacks

    def step(self, k, serving):
        ctx = self.ctx
        self._monitor_serving(k, serving)
        mu, _ = self.predict(k)
        if self.l3 >= self.gamma_ho_db and mu[: self.lead_n, serving].min() >= self.gamma_ho_db:
            return None
        dwell = self.dwell_s(mu)
        mask = ctx.eph_visible[k] & (mu[0] >= self.gamma_ho_db + self.admit_margin_db)
        mask[serving] = False
        cands = np.flatnonzero(mask)
        cands = cands[np.lexsort((-mu[0, cands], -dwell[cands]))][: 1 + self.fallbacks]
        for j in cands:
            if dwell[j] <= dwell[serving]:
                continue
            _, sj = self._measure_and_learn(k, j)
            if sj[0] >= self.gamma_ho_db:
                return int(j)
        return None


class LUCBPolicy(_PredictiveBase):
    """LUCB baseline: textbook best-arm identification applied directly to 6G NTN neighbour selection.

    The arms are the ephemeris-visible candidate satellites and the reward is the
    measured SINR, assumed stationary as in the bandit literature (Kalyanakrishnan
    et al., ICML 2012). Each arm's empirical mean starts from the ephemeris point
    prediction (one pseudo-sample) and its confidence radius shrinks as
    ``beta * sigma / sqrt(1 + n)``. Every epoch the UE samples the empirical best arm
    and the strongest challenger (highest upper bound) unless the two are already
    separated; at a handover trigger it ranks candidates by lower bound and verifies
    them by measurement. Prediction, residual learning, triggers and verification are
    those of EPHEMO, so the comparison isolates EPHEMO's dwell-time intervals, its
    learned per-direction uncertainty and its pruning rule.
    """

    def __init__(self, budget=3, epoch_s=5.0, sigma_db=3.0, beta=1.0, **kw):
        super().__init__(**kw)
        self.name = "LUCB"
        self.budget = budget
        self.epoch_s = epoch_s
        self.sigma_db = sigma_db
        self.beta = beta

    def reset(self, ctx):
        super().reset(ctx)
        self.epoch_steps = max(1, int(round(self.epoch_s / ctx.dt)))
        self.sum = np.zeros(ctx.n_sats)
        self.n = np.zeros(ctx.n_sats)

    def _measure_and_learn(self, k, idx):
        idx = np.atleast_1d(idx)
        rx, s = super()._measure_and_learn(k, idx)
        for j, sj in zip(idx, s):
            if j != self.ctx.serving and np.isfinite(sj):
                self.sum[j] += sj
                self.n[j] += 1
        return rx, s

    def step(self, k, serving):
        ctx = self.ctx
        self._monitor_serving(k, serving)
        mu, _ = self.predict(k)
        mask = ctx.eph_visible[k] & (mu[0] >= self.gamma_ho_db + self.admit_margin_db)
        mask[serving] = False
        cands = np.flatnonzero(mask)

        def bounds():
            m = (mu[0, cands] + self.sum[cands]) / (1.0 + self.n[cands])
            r = self.beta * self.sigma_db / np.sqrt(1.0 + self.n[cands])
            return m, r

        if k % self.epoch_steps == 0 and cands.size:
            m, r = bounds()
            best = int(np.argmax(m))
            if cands.size == 1:
                pick = [cands[best]]
            else:
                ucb = np.where(np.arange(cands.size) == best, -np.inf, m + r)
                ch = int(np.argmax(ucb))
                pick = [] if m[best] - r[best] >= m[ch] + r[ch] else [cands[best], cands[ch]]
            if pick:
                self._measure_and_learn(k, np.array(pick))
                mu, _ = self.predict(k)

        if self.l3 < self.gamma_ho_db or mu[: self.lead_n, serving].min() < self.gamma_ho_db:
            if cands.size == 0:
                return None
            m, r = bounds()
            for j in cands[np.argsort(-(m - r))][: self.budget]:
                _, sj = self._measure_and_learn(k, j)
                if sj[0] >= self.gamma_ho_db:
                    return int(j)
            return None
        return self._quality_trigger(k, cands, self.dwell_s(mu), mu[0])
