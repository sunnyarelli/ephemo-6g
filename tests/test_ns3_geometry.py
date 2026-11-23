# Copyright (c) 2026 Sunny Arelli
# Author: Sunny Arelli
# SPDX-License-Identifier: Apache-2.0
"""The satellite placement of scripts/run_ns3_check.py gives ns-3 the true elevation and distance."""
import unittest
import numpy as np

from ephemo6g.orbit import EARTH_RADIUS_M

try:
    from ns import ns  # noqa: F401
    HAVE_NS3 = True
except Exception:  # pragma: no cover - ns-3 is optional
    HAVE_NS3 = False


@unittest.skipUnless(HAVE_NS3, "ns-3 (pip install ns3) not installed")
class TestNs3Geometry(unittest.TestCase):
    def test_elevation_and_distance(self):
        h = 600e3
        ue = ns.CreateObject[ns.GeocentricConstantPositionMobilityModel]()
        ue.SetGeographicPosition(ns.Vector(51.5, -0.1, 0.0))
        sat = ns.CreateObject[ns.GeocentricConstantPositionMobilityModel]()
        for el_deg in (10.0, 17.3, 35.0, 62.5, 89.0):
            el = np.radians(el_deg)
            gamma = np.degrees(np.arccos(EARTH_RADIUS_M * np.cos(el) / (EARTH_RADIUS_M + h)) - el)
            sat.SetGeographicPosition(ns.Vector(51.5 + gamma, -0.1, h))
            rng = np.sqrt((EARTH_RADIUS_M + h) ** 2 - (EARTH_RADIUS_M * np.cos(el)) ** 2) - EARTH_RADIUS_M * np.sin(el)
            self.assertAlmostEqual(ue.GetElevationAngle(sat), el_deg, delta=0.05)
            self.assertAlmostEqual(ue.GetDistanceFrom(sat) / rng, 1.0, delta=1e-3)


if __name__ == "__main__":
    unittest.main()
