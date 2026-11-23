# Copyright (c) 2026 Sunny Arelli
# Author: Sunny Arelli
# SPDX-License-Identifier: Apache-2.0

"""Tests for 6G NTN orbital geometry (ephemo6g.orbit)."""

import unittest

import numpy as np

from ephemo6g.orbit import (EARTH_RADIUS_M, SPEED_OF_LIGHT, WalkerDelta, doppler_hz, geodetic_to_ecef,
                            look_angles, propagation_delay_s)


class OrbitTest(unittest.TestCase):
    def setUp(self):
        self.const = WalkerDelta(n_planes=4, sats_per_plane=5)

    def test_leo_600km_speed_and_period(self):
        self.assertAlmostEqual(self.const.orbital_speed_m_s, 7562, delta=5)
        self.assertAlmostEqual(self.const.period_s / 60, 96.5, delta=0.2)

    def test_radius_is_constant(self):
        pos = self.const.propagate(np.linspace(0, 6000, 7))
        r = np.linalg.norm(pos, axis=-1)
        np.testing.assert_allclose(r, self.const.orbit_radius_m, rtol=1e-9)

    def test_velocity_matches_finite_difference(self):
        t = np.array([100.0, 100.01])
        pos, vel = self.const.propagate(t, with_velocity=True)
        fd = (pos[1] - pos[0]) / 0.01
        np.testing.assert_allclose(fd, vel[0], atol=0.5)

    def test_zenith_geometry(self):
        ue = geodetic_to_ecef(10.0, 20.0)
        sat = ue * (EARTH_RADIUS_M + 600e3) / EARTH_RADIUS_M
        el, _, rng = look_angles(ue, sat[None, :])
        self.assertAlmostEqual(float(el[0]), 90.0, places=4)
        self.assertAlmostEqual(float(rng[0]), 600e3, delta=1e-3)
        self.assertAlmostEqual(float(propagation_delay_s(rng[0])), 600e3 / SPEED_OF_LIGHT)

    def test_azimuth_north_east(self):
        ue = geodetic_to_ecef(0.0, 0.0)
        north = ue + np.array([0.0, 0.0, 1000.0]) + ue / np.linalg.norm(ue) * 10
        east = ue + np.array([0.0, 1000.0, 0.0]) + ue / np.linalg.norm(ue) * 10
        _, az, _ = look_angles(ue, np.stack([north, east]))
        np.testing.assert_allclose(az, [0.0, 90.0], atol=1e-6)

    def test_doppler_zero_at_closest_approach_and_signed(self):
        ue = geodetic_to_ecef(0.0, 0.0)
        sat = ue * (EARTH_RADIUS_M + 600e3) / EARTH_RADIUS_M
        v_tangent = np.array([0.0, 7500.0, 0.0])
        self.assertAlmostEqual(float(doppler_hz(ue, sat, v_tangent, 2e9)), 0.0, places=6)
        approaching = -sat / np.linalg.norm(sat) * 1000.0
        self.assertGreater(float(doppler_hz(ue, sat, approaching, 2e9)), 0.0)

    def test_time_offset_moves_along_track_only(self):
        offset = np.full(self.const.n_sats, 0.1)
        a = self.const.propagate([50.0])
        b = self.const.propagate([50.0], time_offset_s=offset)
        shift = np.linalg.norm(b - a, axis=-1)
        np.testing.assert_allclose(shift, self.const.orbital_speed_m_s * 0.1, rtol=1e-3)


if __name__ == "__main__":
    unittest.main()
