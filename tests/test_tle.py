# Copyright (c) 2026 Sunny Arelli
# Author: Sunny Arelli
# SPDX-License-Identifier: Apache-2.0

"""Tests for real 6G NTN constellations from TLEs (ephemo6g.tle)."""

import os
import tempfile
import unittest

import numpy as np

try:
    import sgp4  # noqa: F401
    HAVE_SGP4 = True
except ImportError:
    HAVE_SGP4 = False

if HAVE_SGP4:
    from ephemo6g.tle import (SHELLS, TLEConstellation, ephemeris_error, epoch_jd, gmst_rad, load_tle,
                              mean_altitude_m, paired_shell)

# Vallado's ISS example TLE (as in the sgp4 package documentation).
ISS = ("ISS (ZARYA)",
       "1 25544U 98067A   19343.69339541  .00001764  00000-0  38792-4 0  9991",
       "2 25544  51.6439 211.2001 0007417  17.6667  85.6398 15.50103472202482")
DATA = os.path.join(os.path.dirname(__file__), "..", "data", "tle")


@unittest.skipUnless(HAVE_SGP4, "sgp4 not installed")
class TLETest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.path = os.path.join(self.dir, "iss.tle")
        with open(self.path, "w") as f:
            f.write("\n".join(ISS) + "\n")
        name, sat = load_tle(self.path)[25544]
        self.assertEqual(name, "ISS (ZARYA)")
        self.const = TLEConstellation([sat], epoch_jd(sat))

    def test_gmst_matches_sgp4(self):
        from sgp4.propagation import gstime
        jd = 2461334.25
        self.assertAlmostEqual(float(gmst_rad(np.array([jd]))[0]), gstime(jd), places=9)

    def test_ecef_radius_and_altitude(self):
        pos = self.const.propagate(np.linspace(0, 5400, 10))
        alt_km = (np.linalg.norm(pos, axis=-1) - 6371e3) / 1e3
        self.assertTrue(np.all((alt_km > 380) & (alt_km < 450)))
        self.assertAlmostEqual(mean_altitude_m(self.const.sats[0]) / 1e3, 420, delta=15)

    def test_velocity_matches_finite_difference(self):
        pos, vel = self.const.propagate(np.array([600.0, 600.01]), with_velocity=True)
        np.testing.assert_allclose((pos[1] - pos[0]) / 0.01, vel[0], atol=0.5)

    def test_time_offset_is_along_track(self):
        truth = self.const
        r, a, c = ephemeris_error(truth, truth, 0.0)
        self.assertLess(float(np.abs(np.concatenate([r, a, c])).max()), 1e-6)
        shifted = truth.propagate([100.0], time_offset_s=[0.1])
        base = truth.propagate([100.0])
        self.assertAlmostEqual(float(np.linalg.norm(shifted - base)), 0.1 * 7660, delta=60)

    @unittest.skipUnless(os.path.exists(os.path.join(DATA, "oneweb_gp.tle"))
                         and os.path.exists(os.path.join(DATA, "oneweb_sup.tle")),
                         "TLE files not present (run scripts/fetch_tle.py)")
    def test_snapshot_shell_is_paired_and_along_track_dominated(self):
        gp = load_tle(os.path.join(DATA, "oneweb_gp.tle"))
        sup = load_tle(os.path.join(DATA, "oneweb_sup.tle"))
        truth, eph, info = paired_shell(gp, sup, SHELLS["oneweb"])
        self.assertGreater(info["n_sats"], 500)
        self.assertEqual(truth.n_sats, eph.n_sats)
        self.assertAlmostEqual(info["mean_altitude_km"], 1200, delta=40)
        r, a, c = (x[0] for x in ephemeris_error(truth, eph, 0.0))
        self.assertGreater(np.nanmedian(np.abs(a)), np.nanmedian(np.abs(r)))
        self.assertGreater(np.nanmedian(np.abs(a)), np.nanmedian(np.abs(c)))


if __name__ == "__main__":
    unittest.main()
