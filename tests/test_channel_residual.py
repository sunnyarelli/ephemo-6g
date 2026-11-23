# Copyright (c) 2026 Sunny Arelli
# Author: Sunny Arelli
# SPDX-License-Identifier: Apache-2.0

"""Tests for the 6G NTN channel abstraction and the on-device residual model."""

import unittest

import numpy as np

from ephemo6g.channel import SCENARIOS, LinkBudget, ar1_shadowing, make_skyline
from ephemo6g.residual import ResidualModel


class ChannelTest(unittest.TestCase):
    def test_fspl_known_value(self):
        # 2 GHz over 600 km: 32.45 + 20log10(2000 MHz) + 20log10(600 km) = 154.03 dB
        self.assertAlmostEqual(float(LinkBudget().fspl_db(600e3)), 154.03, delta=0.05)

    def test_noise_floor(self):
        self.assertAlmostEqual(LinkBudget().noise_dbw, -122.2, delta=0.1)

    def test_scan_loss_zero_at_nadir_and_grows(self):
        lb = LinkBudget()
        self.assertAlmostEqual(float(lb.scan_loss_db(90.0, 600e3)), 0.0, places=3)
        self.assertGreater(float(lb.scan_loss_db(10.0, 600e3)), float(lb.scan_loss_db(45.0, 600e3)))

    def test_open_sky_never_blocks_above_10_deg(self):
        sky = make_skyline("open", np.random.default_rng(0))
        self.assertTrue(np.all(sky.is_los(np.arange(360), np.full(360, 10.0))))

    def test_urban_canyon_blocks_across_street(self):
        sky = make_skyline("urban_canyon", np.random.default_rng(1))
        self.assertGreater(sky.mask_deg.max(), 40)
        self.assertLess(sky.mask_deg.min(), 20)

    def test_all_scenarios_build(self):
        for sc in SCENARIOS:
            self.assertEqual(make_skyline(sc, np.random.default_rng(2)).mask_deg.shape, (360,))
        with self.assertRaises(ValueError):
            make_skyline("moon", np.random.default_rng(0))

    def test_ar1_statistics(self):
        x = ar1_shadowing(20000, 4, 0.5, 5.0, np.random.default_rng(3))
        self.assertAlmostEqual(float(x.std()), 1.0, delta=0.1)
        lag1 = np.corrcoef(x[:-1, 0], x[1:, 0])[0, 1]
        self.assertAlmostEqual(float(lag1), np.exp(-0.1), delta=0.05)


class ResidualModelTest(unittest.TestCase):
    def test_memory_fits_embedded_budget(self):
        self.assertLessEqual(ResidualModel().memory_bytes, 2048)

    def test_unobserved_bins_are_uncertain_and_observation_shrinks_it(self):
        m = ResidualModel(column_prior=False)
        c = int(m.cell_index(95.0, 42.0))
        before = float(m.std_db(c))
        self.assertGreater(before, 9.0)
        for _ in range(10):
            m.update(c, 3.0)
        self.assertLess(float(m.std_db(c)), before / 2)
        self.assertAlmostEqual(float(m.mean_db(c)), 3.0)

    def test_dispersion_tracks_noisy_residuals(self):
        rng = np.random.default_rng(0)
        quiet, noisy = ResidualModel(column_prior=False), ResidualModel(column_prior=False)
        for x in 10 + rng.normal(0, 0.2, 200):
            quiet.update(0, x)
        for x in 10 + rng.normal(0, 5.0, 200):
            noisy.update(0, x)
        self.assertGreater(float(noisy.std_db(0)), float(quiet.std_db(0)) + 2.0)

    def test_quantisation_and_clipping(self):
        m = ResidualModel(column_prior=False)
        c = int(m.cell_index(0.0, 30.0))
        m.update(c, 1000.0)
        self.assertAlmostEqual(float(m.mean_db(c)), m.max_db)
        m2 = ResidualModel(column_prior=False)
        m2.update(c, -5.0)
        self.assertEqual(float(m2.mean_db(c)), 0.0)

    def test_column_prior_fills_mean_but_keeps_uncertainty(self):
        m = ResidualModel()
        m.update(int(m.cell_index(200.0, 47.0)), 25.0)
        below = m.cell_index(np.full(3, 200.0), np.array([12.0, 30.0, 40.0]))
        np.testing.assert_allclose(m.mean_db(below), 25.0)
        self.assertTrue(np.all(m.std_db(below) > 9.0))
        self.assertEqual(float(m.mean_db(m.cell_index(200.0, 60.0))), 0.0)

    def test_disabled_model_never_learns(self):
        m = ResidualModel(enabled=False)
        m.update(0, 30.0)
        self.assertEqual(int(m.mean_q.sum()), 0)


if __name__ == "__main__":
    unittest.main()
