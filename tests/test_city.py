# Copyright (c) 2026 Sunny Arelli
# Author: Sunny Arelli
# SPDX-License-Identifier: Apache-2.0

"""Tests of real-city 6G NTN geometry (ephemo6g.city) on synthetic rasters and streets (no downloads)."""

import unittest

import numpy as np

from ephemo6g import (EphemoPolicy, LinkBudget, SimConfig, WalkerDelta, build_ue_context, constellation_tracks,
                      run_policy)
from ephemo6g import city as C


def synthetic_city(wall_height=30.0, street_half_width=10.0):
    """2 km x 2 km raster with one north-south street, walls on both sides, around a known BNG point."""
    e_c, n_c = 532704, 181117
    dtm = np.full((2000, 2000), 10.0, dtype=np.float32)
    dsm = dtm.copy()
    cols = np.arange(2000) + (e_c - 1000) + 0.5
    dsm[:, np.abs(cols - e_c) > street_half_width] += wall_height
    return C.CityRaster("synthetic", dsm, dtm, float(e_c - 1000), float(n_c + 1000), 25.0, "urban"), (e_c, n_c)


class CoordinateTest(unittest.TestCase):
    def test_ordnance_survey_worked_example(self):
        e, n = C.osgb36_to_bng(np.radians(52 + 39 / 60 + 27.2531 / 3600), np.radians(1 + 43 / 60 + 4.5177 / 3600))
        self.assertAlmostEqual(float(e), 651409.903, places=2)
        self.assertAlmostEqual(float(n), 313177.270, places=2)

    def test_round_trip_and_landmark(self):
        lat, lon = C.bng_to_wgs84(*C.wgs84_to_bng(53.48, -2.24))
        self.assertAlmostEqual(float(lat), 53.48, places=6)
        self.assertAlmostEqual(float(lon), -2.24, places=6)
        e, n = C.wgs84_to_bng(51.500729, -0.124625)  # Elizabeth Tower, published grid ref TQ 30268 79640
        self.assertLess(abs(float(e) - 530268), 10)
        self.assertLess(abs(float(n) - 179640), 10)

    def test_grid_convergence_sign(self):
        self.assertLess(C.grid_bearing_of_true_north(*C.wgs84_to_bng(51.5, -0.1)), -1.0)  # east of 2 deg W
        self.assertGreater(C.grid_bearing_of_true_north(*C.wgs84_to_bng(51.5, -4.0)), 1.0)  # west of 2 deg W


class SkylineTest(unittest.TestCase):
    def test_street_canyon_horizon(self):
        city, (e, n) = synthetic_city()
        mask = C.horizon_mask(city, e, n, 0.0)
        # along the street (north/south) the horizon is low, across it the walls stand 28.5 m above the UE
        # at 10 m (the first raster column beyond the half-width): atan(28.5 / 10.5) ~ 70 degrees
        self.assertLess(mask[0], 1.0)
        self.assertLess(mask[180], 1.0)
        self.assertGreater(mask[90], 65.0)
        self.assertGreater(mask[270], 65.0)

    def test_small_objects_removed(self):
        city, (e, n) = synthetic_city()
        r, c = city.rc(e, n + 3)
        city.dsm[r, c] += 8.0  # a lamp post 3 m north of the UE
        self.assertGreater(C.horizon_mask(city, e, n, 0.0)[0], 60.0)
        city.dsm = C.remove_small_objects(city.dsm)
        self.assertLess(C.horizon_mask(city, e, n, 0.0)[0], 1.0)
        self.assertGreater(C.horizon_mask(city, e, n, 0.0)[90], 65.0)  # buildings stay


class StreetWalkTest(unittest.TestCase):
    def test_walk_follows_street_at_profile_speed(self):
        city, (e, n) = synthetic_city()
        xy = np.array([[e, n - 400.0], [e, n], [e, n + 400.0], [e + 300.0, n]])
        graph = C.StreetGraph(xy, [[1], [0, 2, 3], [1], [1]])
        box = (e - 500, n - 500, e + 500, n + 500)
        ee, nn, hdg, blk = C.street_walk(city, graph, box, "pedestrian", 1500, 0.5, np.random.default_rng(3))
        step = np.hypot(np.diff(ee), np.diff(nn))
        same_seg = np.diff(blk) == 0
        np.testing.assert_allclose(step[same_seg], 1.4 * 0.5, rtol=1e-6)
        self.assertTrue(np.all((ee >= box[0]) & (ee <= box[2]) & (nn >= box[1]) & (nn <= box[3])))
        conv = C.grid_bearing_of_true_north(e, n)
        on_street = (np.abs(ee[:-1] - e) < 1e-6) & (np.abs(ee[1:] - e) < 1e-6) & same_seg  # moving along x = e
        self.assertGreater(on_street.sum(), 100)
        grid_hdg = (hdg[:-1][on_street] + conv) % 360
        self.assertTrue(np.all(np.minimum(grid_hdg % 180, 180 - grid_hdg % 180) < 1e-6))  # north or south

    def test_moving_ue_runs_with_lidar_skyline(self):
        city, (e, n) = synthetic_city()
        xy = np.array([[e, n - 400.0], [e, n + 400.0]])
        graph = C.StreetGraph(xy, [[1], [0]])
        box = (e - 500, n - 500, e + 500, n + 500)
        cfg = SimConfig(duration_s=120.0)
        traj, sky = C.city_moving_ue(city, graph, box, "pedestrian", cfg.n_track_steps, cfg.dt_s,
                                     np.random.default_rng(4))
        self.assertEqual(sky.mask_deg.shape, (cfg.n_track_steps, 360))
        const = WalkerDelta()
        tracks = constellation_tracks(const, cfg, np.random.default_rng(0))
        ctx = build_ue_context(const, cfg, LinkBudget(), sky, float(traj.lat_deg[0]), float(traj.lon_deg[0]),
                               *tracks, seed=1, trajectory=traj)
        m = run_policy(ctx, EphemoPolicy(heading_relative=True), seed=0)
        self.assertTrue(np.isfinite(m["meas_energy_mj_per_min"]))


class GroupedCalibrationTest(unittest.TestCase):
    def test_grouped_multipliers_run_and_stay_in_range(self):
        from ephemo6g import make_skyline
        const, cfg = WalkerDelta(), SimConfig(duration_s=300.0)
        tracks = constellation_tracks(const, cfg, np.random.default_rng(0))
        ctx = build_ue_context(const, cfg, LinkBudget(), make_skyline("urban_canyon", np.random.default_rng(1)),
                               51.5, -0.1, *tracks, seed=2)
        for by in ("direction", "evidence"):
            pol = EphemoPolicy(adaptive=True, cal_groups=4, cal_by=by)
            run_policy(ctx, pol, seed=0)
            self.assertEqual(pol.z_grp.shape, (4,))
            self.assertTrue(np.all((pol.z_grp >= pol.z_min) & (pol.z_grp <= pol.z_max)))
            self.assertGreater(pol.n_checked, 0)


if __name__ == "__main__":
    unittest.main()
