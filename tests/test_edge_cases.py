# Copyright (c) 2026 Sunny Arelli
# Author: Sunny Arelli
# SPDX-License-Identifier: Apache-2.0

"""Edge cases: TLE file formats and geometry, NMEA parsing, heading and envelope helpers,
handover failure accounting and the A3 baseline's s-Measure and offset."""

import os
import tempfile
import unittest

import numpy as np

from ephemo6g import (A3Policy, LinkBudget, SimConfig, WalkerDelta, build_ue_context, constellation_tracks,
                      make_skyline, run_policy)
from ephemo6g import field
from ephemo6g.policies import Policy

try:
    import sgp4  # noqa: F401
    HAVE_SGP4 = True
except ImportError:
    HAVE_SGP4 = False

if HAVE_SGP4:
    from ephemo6g.tle import TLEConstellation, ephemeris_error, epoch_jd, load_tle

ISS = ("ISS (ZARYA)",
       "1 25544U 98067A   19343.69339541  .00001764  00000-0  38792-4 0  9991",
       "2 25544  51.6439 211.2001 0007417  17.6667  85.6398 15.50103472202482")
ONEWEB = ("1 44057U 19010A   26293.19216370 -.00000064  00000+0 -20105-3 0  9994",
          "2 44057  87.9179 203.9812 0002140  62.0748 298.0600 13.16594346368017")


@unittest.skipUnless(HAVE_SGP4, "sgp4 not installed")
class TLEFormatTest(unittest.TestCase):
    def setUp(self):
        fd, self.path = tempfile.mkstemp(suffix=".tle")
        with os.fdopen(fd, "w") as f:                  # named entry, unnamed entry, blank lines
            f.write("\n".join(ISS) + "\n\n" + "\n".join(ONEWEB) + "\n")
        self.sats = load_tle(self.path)

    def tearDown(self):
        os.remove(self.path)

    def test_named_and_unnamed_entries(self):
        self.assertEqual(sorted(self.sats), [25544, 44057])
        self.assertEqual(self.sats[25544][0], "ISS (ZARYA)")
        self.assertEqual(self.sats[44057][0], "")

    def test_ephemeris_error_is_zero_against_itself(self):
        sat = self.sats[25544][1]
        const = TLEConstellation([sat], epoch_jd(sat))
        for err in ephemeris_error(const, const, np.array([0.0, 600.0])):
            np.testing.assert_allclose(err, 0.0, atol=1e-6)

    def test_subset_and_orbital_speed(self):
        iss, ow = self.sats[25544][1], self.sats[44057][1]
        const = TLEConstellation([iss, ow], epoch_jd(iss))
        only_iss = const.subset([0])
        self.assertEqual(len(only_iss.sats), 1)
        self.assertAlmostEqual(only_iss.orbital_speed_m_s, 7660.0, delta=40.0)   # ~420 km
        self.assertLess(const.subset([1]).orbital_speed_m_s, only_iss.orbital_speed_m_s)  # OneWeb ~1200 km


def nmea(body, stamp=None):
    """Sentence with a valid checksum (XOR of the characters between '$' and '*')."""
    x = 0
    for ch in body[1:]:
        x ^= ord(ch)
    return f"{body}*{x:02X}" + (f",{stamp}" if stamp else "")


def gsv(talker, sats, sig="1", stamp=None):
    body = f"${talker}GSV,1,1,{len(sats):02d}," + ",".join(f"{p},{e},{a},{c}" for p, e, a, c in sats) + f",{sig}"
    return nmea(body, stamp)


class FieldParseEdgeTest(unittest.TestCase):
    def test_non_nmea_lines_and_unknown_talkers_are_skipped(self):
        lines = ["# comment", "", "GPGSV,1,1,01,03,36,56,36,1", "$GPGSV,1,1,01,03,36,56,36,1",
                 gsv("XX", [("07", 20, 10, 30)], stamp=1621578425000),
                 gsv("GP", [("03", 36, 56, 36)], stamp=1621578425000)]
        log = field.parse_gsv(lines)
        self.assertEqual(list(log.sat), ["G03"])

    def test_no_gsv_data_raises(self):
        with self.assertRaises(ValueError):
            field.parse_gsv([nmea("$GNRMC,062844.00,A,2218.09,N,11411.41,E,0.0,,210521,,,D,V")])

    def test_gsv_before_any_time_is_dropped(self):
        lines = [gsv("GP", [("01", 30, 10, 40)]),        # no stamp and no RMC yet: no epoch
                 nmea("$GNRMC,000001.00,A,0,N,0,E,0,,010121,,,D,V"),
                 gsv("GP", [("02", 30, 10, 41)])]
        log = field.parse_gsv(lines, day_start_unix=0.0)
        self.assertEqual(list(log.sat), ["G02"])
        self.assertEqual(list(log.t), [1.0])

    def test_empty_prn_or_angles_are_skipped(self):
        log = field.parse_gsv([gsv("GP", [("", 30, 10, 40), ("05", "", 10, 40), ("06", 25, 200, 33)],
                                   stamp=1000)])
        self.assertEqual(list(log.sat), ["G06"])


class FieldHelperTest(unittest.TestCase):
    def test_heading_interpolates_across_north(self):
        heading = field.heading_at(np.array([0.0, 2.0]), np.array([350.0, 10.0]))
        self.assertAlmostEqual(float(heading(1.0)), 0.0, places=6)      # not 180
        self.assertAlmostEqual(float(heading(0.5)), 355.0, places=6)

    def test_envelope_is_non_decreasing_and_skips_sparse_bins(self):
        rng = np.random.default_rng(3)
        n = 4000
        el = rng.uniform(10, 90, n)
        cn0 = 30 + 0.2 * el + rng.normal(0, 3, n)
        cn0[(el > 60) & (el < 65)] -= 20                              # a dip the envelope must not follow
        log = field.GsvLog(np.arange(n, dtype=float), np.arange(n), np.array(["G01"] * n), el,
                           np.zeros(n), cn0)
        env = field.los_envelope(log)
        grid = np.linspace(10, 90, 81)
        self.assertTrue(np.all(np.diff(env(grid)) >= 0))
        sparse = field.GsvLog(np.arange(40, dtype=float), np.arange(40), np.array(["G01"] * 40),
                              np.r_[np.full(35, 30.0), np.full(5, 80.0)], np.zeros(40), np.full(40, 40.0))
        self.assertEqual(float(field.los_envelope(sparse)(80.0)), 40.0)  # 5-sample bin ignored


class _HandToWeakest(Policy):
    """Hands over once, to the weakest visible satellite below Q_out."""

    name = "weakest"

    def reset(self, ctx):
        super().reset(ctx)
        self.done = False

    def step(self, k, serving):
        if self.done:
            return None
        s = np.where(self.ctx.visible[k], self.ctx.sinr[k], np.inf)
        s[serving] = np.inf
        j = int(np.argmin(s))
        if np.isfinite(s[j]) and s[j] < self.ctx.cfg.q_out_db:
            self.done = True
            return j
        return None


class HandoverAccountingTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.const = WalkerDelta()
        cls.cfg = SimConfig(duration_s=300.0)
        tracks = constellation_tracks(cls.const, cls.cfg, np.random.default_rng(0))
        sky = make_skyline("urban_canyon", np.random.default_rng(1))
        cls.ctx = build_ue_context(cls.const, cls.cfg, LinkBudget(), sky, 51.5, -0.1, *tracks, seed=2)

    def test_handover_to_a_target_below_q_out_fails(self):
        kpi = run_policy(self.ctx, _HandToWeakest(), seed=1)
        self.assertEqual(kpi["ho_failures"], 1)
        self.assertEqual(len(kpi["ho_events"]), 1)
        self.assertGreater(kpi["rlf_per_min"], 0.0)

    def test_s_measure_suppresses_neighbour_measurements(self):
        # With the serving link always above s-Measure, A3 measures no neighbours itself: what is
        # left is the cell search after each radio link failure, as for a policy that never measures.
        legacy = run_policy(self.ctx, A3Policy(), seed=1)
        gated = run_policy(self.ctx, A3Policy(s_measure_db=-100.0), seed=1)
        idle = run_policy(self.ctx, Policy(), seed=1)
        self.assertEqual(gated["neighbour_meas_per_s"], idle["neighbour_meas_per_s"])
        self.assertGreater(legacy["neighbour_meas_per_s"], 50 * gated["neighbour_meas_per_s"])
        self.assertEqual(gated["handovers_per_min"], 0.0)

    def test_huge_a3_offset_never_triggers(self):
        kpi = run_policy(self.ctx, A3Policy(offset_db=200.0), seed=1)
        self.assertEqual(kpi["handovers_per_min"], 0.0)
        self.assertEqual(kpi["ping_pong_pct"], 0.0)


if __name__ == "__main__":
    unittest.main()
