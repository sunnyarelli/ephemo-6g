# Copyright (c) 2026 Sunny Arelli
# Author: Sunny Arelli
# SPDX-License-Identifier: Apache-2.0

"""End-to-end tests of the 6G NTN mobility simulator and policies."""

import unittest

import numpy as np

from ephemo6g import (KA_BAND_VSAT, A3Policy, CHOTimePolicy, EphemoPolicy, LCBCHOPolicy, LinkBudget,
                      PlannedHOPolicy, PredTopKPolicy, RRMConfig, SimConfig, WalkerDelta, build_ue_context,
                      constellation_tracks, make_skyline, run_policy)
from ephemo6g.sim import remaining_visible_steps


class SimTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.const = WalkerDelta()
        cls.cfg = SimConfig(duration_s=300.0)
        cls.link = LinkBudget()
        cls.tracks = constellation_tracks(cls.const, cls.cfg, np.random.default_rng(0))
        sky = make_skyline("urban_canyon", np.random.default_rng(1))
        cls.ctx = build_ue_context(cls.const, cls.cfg, cls.link, sky, 51.5, -0.1, *cls.tracks, seed=2)

    def test_remaining_visible_steps(self):
        vis = np.array([[1, 0], [1, 1], [0, 1], [1, 1]], dtype=bool)
        np.testing.assert_array_equal(remaining_visible_steps(vis), [[2, 0], [1, 3], [0, 2], [1, 1]])

    def test_context_shapes_and_visibility(self):
        ctx = self.ctx
        self.assertEqual(ctx.el.shape, ctx.sinr.shape)
        self.assertGreaterEqual(ctx.el.shape[0], ctx.T)
        self.assertTrue(np.all(ctx.visible[: ctx.T].sum(axis=1) > 0), "UK site should always see a satellite")
        self.assertTrue(np.all(np.isneginf(ctx.sinr[~ctx.visible])))

    def test_all_policies_run_and_report_kpis(self):
        for pol in [A3Policy(), CHOTimePolicy(), LCBCHOPolicy(), PlannedHOPolicy(), PredTopKPolicy(),
                    EphemoPolicy(), EphemoPolicy(learning=False)]:
            m = run_policy(self.ctx, pol, seed=3)
            for key in ["handovers_per_min", "rlf_per_min", "outage_pct", "measurements_per_s",
                        "neighbour_meas_per_s", "meas_energy_mj_per_min", "gap_interruption_pct"]:
                self.assertGreaterEqual(m[key], 0.0, (pol.name, key))
            self.assertLessEqual(m["outage_pct"], 100.0)

    def test_deterministic(self):
        a = run_policy(self.ctx, EphemoPolicy(), seed=4)
        b = run_policy(self.ctx, EphemoPolicy(), seed=4)
        self.assertEqual(a["handovers_per_min"], b["handovers_per_min"])
        self.assertEqual(a["measurements_per_s"], b["measurements_per_s"])

    def test_ephemo_measures_far_less_than_a3_and_pred_k(self):
        a3 = run_policy(self.ctx, A3Policy(), seed=5)["neighbour_meas_per_s"]
        pk = run_policy(self.ctx, PredTopKPolicy(), seed=5)["neighbour_meas_per_s"]
        ep = run_policy(self.ctx, EphemoPolicy(), seed=5)["neighbour_meas_per_s"]
        self.assertLess(ep, a3 / 20)
        self.assertLess(ep, pk)

    def test_confidence_bound_pruning(self):
        pol = EphemoPolicy(budget=5, min_width_s=10.0)
        cands = np.arange(4)
        lo = np.array([60.0, 10.0, 40.0, 5.0])
        hi = np.array([70.0, 100.0, 50.0, 55.0])
        # 0 is the best pessimistic (60 s); 1 could beat it; 2 and 3 cannot (hi <= 60).
        np.testing.assert_array_equal(pol.select_measurements(cands, lo, hi), [1, 0])
        narrow = EphemoPolicy(budget=5, min_width_s=20.0)
        np.testing.assert_array_equal(narrow.select_measurements(cands, lo, hi), [1])
        no_prune = EphemoPolicy(budget=2, pruning=False)
        np.testing.assert_array_equal(no_prune.select_measurements(cands, lo, hi), [1, 0])

    def test_interval_diagnostics_and_adaptive_calibration(self):
        fixed = run_policy(self.ctx, EphemoPolicy(), seed=6)
        self.assertIn("interval_miss_pct", fixed)
        self.assertEqual(fixed["final_z"], 1.0)
        adaptive = run_policy(self.ctx, EphemoPolicy(adaptive=True, target_miss=0.1), seed=6)
        self.assertNotEqual(adaptive["final_z"], 1.0)
        self.assertGreaterEqual(adaptive["final_z"], 0.25)
        self.assertLessEqual(adaptive["final_z"], 3.0)
        # A stricter target must not end with a narrower interval than a looser one.
        strict = run_policy(self.ctx, EphemoPolicy(adaptive=True, target_miss=0.02), seed=6)
        loose = run_policy(self.ctx, EphemoPolicy(adaptive=True, target_miss=0.4), seed=6)
        self.assertGreaterEqual(strict["final_z"], loose["final_z"])

    def test_ephemeris_residuals_are_small(self):
        d, f = self.ctx.delay_doppler_error(100, int(np.argmax(self.ctx.el[100])))
        self.assertLess(d, 1e-5)   # < 10 us for a 300 m along-track error
        self.assertLess(f, 500.0)

    def test_zero_step_reestablishment_terminates(self):
        # reestablish_s below dt/2 rounds to zero steps; on a sparse shell with gaps in coverage the
        # loop used to retry the same step forever.
        cfg = SimConfig(duration_s=600.0, reestablish_s=0.0, lookahead_s=60.0)
        const = WalkerDelta(n_planes=6, sats_per_plane=4)
        tracks = constellation_tracks(const, cfg, np.random.default_rng(0))
        ctx = build_ue_context(const, cfg, LinkBudget(), make_skyline("open", np.random.default_rng(0)),
                               51.5, -0.1, *tracks, seed=0)
        self.assertFalse(ctx.visible[: ctx.T].any(axis=1).all(), "test needs a coverage gap")
        kpi = run_policy(ctx, A3Policy(), seed=0)
        self.assertGreater(kpi["outage_pct"], 0)

if __name__ == "__main__":
    unittest.main()


class RRMCostTest(unittest.TestCase):
    """6G NTN measurement-gap / SMTC energy accounting."""

    def test_energy_and_gap_arithmetic(self):
        rrm = RRMConfig(smtc_duration_ms=2.0, mgl_ms=6.0, mgrp_ms=40.0, meas_power_mw=150.0)
        self.assertAlmostEqual(rrm.intra_energy_mj, 0.3)
        self.assertAlmostEqual(rrm.inter_energy_mj, 0.9)
        c = rrm.costs(n_intra=60, n_inter=60, duration_s=60.0)
        self.assertAlmostEqual(c["meas_energy_mj_per_min"], 60 * 0.3 + 60 * 0.9)
        self.assertAlmostEqual(c["gap_interruption_pct"], 0.6)  # 1 gap/s x 6 ms
        self.assertAlmostEqual(c["gap_load_pct"], 4.0)          # 1 of 25 gap occasions per s

    def test_intra_inter_split_follows_frequency_layers(self):
        const, cfg = WalkerDelta(), SimConfig(duration_s=120.0)
        tracks = constellation_tracks(const, cfg, np.random.default_rng(0))
        ctx = build_ue_context(const, cfg, LinkBudget(), make_skyline("open", np.random.default_rng(1)),
                               51.5, -0.1, *tracks, seed=2)
        ctx.reset_run(0)
        ctx.serving = 0
        idx = np.arange(1, ctx.n_sats)
        ctx.measure(0, idx)
        same = int(np.count_nonzero(ctx.layer[idx] == ctx.layer[0]))
        self.assertEqual((ctx.n_intra, ctx.n_inter), (same, idx.size - same))
        self.assertEqual(ctx.n_neighbour_measurements, idx.size)
        self.assertEqual(ctx.n_occasions, 1)   # one step, one receiver wake-up
        ctx.measure(0, idx[:1])
        ctx.measure(3, 0)                      # serving only: no occasion
        ctx.measure(5, idx[:1])
        self.assertEqual(ctx.n_occasions, 2)

    def test_tr38840_relative_energy(self):
        rrm = RRMConfig(smtc_duration_ms=2.0, mgl_ms=6.0)
        # 10 occasions, 10 intra (2 ms) + 5 inter (6 ms) samples = 50 ms on-time
        self.assertAlmostEqual(rrm.relative_energy(10, 5, 10, "light"), (10 * 100 + 50 * (100 - 20)) / 1e3)
        self.assertAlmostEqual(rrm.relative_energy(10, 5, 10, "deep"), (10 * 450 + 50 * (100 - 1)) / 1e3)
        c = rrm.costs(n_intra=10, n_inter=5, duration_s=30.0, n_occasions=10)
        self.assertAlmostEqual(c["rel_energy_light_per_min"], 2 * 5.0)
        self.assertAlmostEqual(c["meas_occasions_per_s"], 10 / 30)


class BaselineAndBandTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.const = WalkerDelta()
        cls.cfg = SimConfig(duration_s=300.0)
        cls.tracks = constellation_tracks(cls.const, cls.cfg, np.random.default_rng(0))

    def test_ka_band_vsat_budget_is_usable(self):
        link = KA_BAND_VSAT
        rx = link.rx_power_dbw(600e3, 90.0, 600e3)
        self.assertGreater(rx - link.noise_dbw, 10.0)   # comfortable SNR at zenith
        self.assertLess(rx - link.noise_dbw, 20.0)

    def test_lcb_safe_time_below_point_prediction(self):
        sky = make_skyline("open", np.random.default_rng(1))
        ctx = build_ue_context(self.const, self.cfg, LinkBudget(), sky, 51.5, -0.1, *self.tracks, seed=2)
        pol = LCBCHOPolicy()
        pol.reset(ctx)
        mu, _ = pol.predict(0)
        T, safe = pol.dwell_s(mu), pol.safe_time_s(0, mu)
        vis = ctx.eph_visible[0]
        self.assertTrue(np.all(safe[vis] < T[vis]))

    def test_plan_measures_less_than_pred_k(self):
        sky = make_skyline("suburban", np.random.default_rng(1))
        ctx = build_ue_context(self.const, self.cfg, LinkBudget(), sky, 51.5, -0.1, *self.tracks, seed=2)
        plan = run_policy(ctx, PlannedHOPolicy(), seed=1)
        pk = run_policy(ctx, PredTopKPolicy(), seed=1)
        self.assertLess(plan["neighbour_meas_per_s"], pk["neighbour_meas_per_s"])
