# Copyright (c) 2026 Sunny Arelli
# Author: Sunny Arelli
# SPDX-License-Identifier: Apache-2.0

"""Tests of moving 6G NTN UEs (ephemo6g.mobility), heading-relative learning and the LUCB baseline."""

import unittest

import numpy as np

from ephemo6g import (EphemoPolicy, LinkBudget, LUCBPolicy, SimConfig, WalkerDelta, build_ue_context,
                      constellation_tracks, geodetic_to_ecef, look_angles, make_skyline, moving_canyon_skyline,
                      run_policy, street_grid_trajectory)
from ephemo6g.mobility import Trajectory


class MobilityTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.const = WalkerDelta()
        cls.cfg = SimConfig(duration_s=300.0)
        cls.link = LinkBudget()
        cls.tracks = constellation_tracks(cls.const, cls.cfg, np.random.default_rng(0))

    def test_trajectory_speed_and_street_grid_headings(self):
        n = 2000
        tr = street_grid_trajectory(51.5, -0.1, "vehicle", n, 0.5, np.random.default_rng(1))
        pos = geodetic_to_ecef(tr.lat_deg, tr.lon_deg).T
        step = np.linalg.norm(np.diff(pos, axis=0), axis=1)
        np.testing.assert_allclose(step, 13.9 * 0.5, rtol=1e-3)
        turns = (tr.heading_deg - tr.heading_deg[0]) % 90
        self.assertTrue(np.all(np.minimum(turns, 90 - turns) < 1e-9), "street grid: 90-degree turns only")
        self.assertGreater(tr.n_blocks, 3)

    def test_track_look_angles_match_static_ue(self):
        true_pos = self.tracks[0][:50]
        ue = geodetic_to_ecef(51.5, -0.1)
        el, az, rng = look_angles(ue, true_pos)
        el2, az2, rng2 = look_angles(np.tile(ue, (50, 1)), true_pos)
        np.testing.assert_allclose(el2, el, atol=1e-9)
        np.testing.assert_allclose(rng2, rng, rtol=1e-12)
        np.testing.assert_allclose(np.cos(np.radians(az2 - az)), 1.0, atol=1e-12)

    def test_moving_skyline_follows_street(self):
        n = 400
        tr = Trajectory(np.full(n, 51.5), np.full(n, -0.1), np.r_[np.zeros(200), np.full(200, 90.0)],
                        np.r_[np.zeros(200, int), np.ones(200, int)], 1.4)
        sky = moving_canyon_skyline(tr, np.random.default_rng(2), n)
        az = np.zeros((n, 1))
        el = np.full((n, 1), 30.0)
        los = sky.is_los(az, el)[:, 0]
        self.assertTrue(los[:200].all(), "looking along a north-south street is open")
        self.assertFalse(los[200:].any(), "after turning east, north is blocked by walls")

    def test_stationary_trajectory_reproduces_static_context(self):
        sky = make_skyline("open", np.random.default_rng(3))
        static = build_ue_context(self.const, self.cfg, self.link, sky, 51.5, -0.1, *self.tracks, seed=4)
        n = self.cfg.n_track_steps
        tr = Trajectory(np.full(n, 51.5), np.full(n, -0.1), np.zeros(n), np.zeros(n, int), 0.0)
        moving = build_ue_context(self.const, self.cfg, self.link, sky, 51.5, -0.1, *self.tracks, seed=4,
                                  trajectory=tr)
        np.testing.assert_allclose(moving.el, static.el, atol=1e-9)
        np.testing.assert_allclose(moving.sinr[moving.visible], static.sinr[static.visible], atol=1e-6)

    def test_moving_ue_policies_run(self):
        n = self.cfg.n_track_steps
        rng = np.random.default_rng(5)
        tr = street_grid_trajectory(51.5, -0.1, "pedestrian", n, self.cfg.dt_s, rng)
        sky = moving_canyon_skyline(tr, rng, n)
        ctx = build_ue_context(self.const, self.cfg, self.link, sky, 51.5, -0.1, *self.tracks, seed=6,
                               trajectory=tr)
        for pol in [EphemoPolicy(heading_relative=True), EphemoPolicy(), LUCBPolicy(heading_relative=True)]:
            m = run_policy(ctx, pol, seed=7)
            self.assertGreaterEqual(m["rlf_per_min"], 0.0)
            self.assertGreater(m["neighbour_meas_per_s"], 0.0, pol.name)

    def test_heading_relative_bins_rotate_with_heading(self):
        n = self.cfg.n_track_steps
        tr = Trajectory(np.full(n, 51.5), np.full(n, -0.1), np.full(n, 90.0), np.zeros(n, int), 0.0)
        sky = make_skyline("open", np.random.default_rng(8))
        ctx = build_ue_context(self.const, self.cfg, self.link, sky, 51.5, -0.1, *self.tracks, seed=9,
                               trajectory=tr)
        pol = EphemoPolicy(heading_relative=True)
        pol.reset(ctx)
        ks = np.array([0])
        expected = pol.model.cell_index(ctx.eph_az[ks] - 90.0, ctx.eph_el[ks])
        np.testing.assert_array_equal(pol._cells(ks, 0), expected)


if __name__ == "__main__":
    unittest.main()
