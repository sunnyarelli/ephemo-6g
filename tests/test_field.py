# Copyright (c) 2026 Sunny Arelli
# Author: Sunny Arelli
# SPDX-License-Identifier: Apache-2.0

"""Tests of the 6G NTN field-check replay (NMEA parsing, envelope, calibration on logged C/N0)."""

import unittest

import numpy as np

from ephemo6g import field


def nmea(body, stamp=None):
    """Sentence with a valid checksum (XOR of the characters between '$' and '*')."""
    x = 0
    for ch in body[1:]:
        x ^= ord(ch)
    return f"{body}*{x:02X}" + (f",{stamp}" if stamp else "")


def gsv(talker, sats, sig="1", stamp=None):
    body = f"${talker}GSV,1,1,{len(sats):02d}," + ",".join(f"{p},{e},{a},{c}" for p, e, a, c in sats) + f",{sig}"
    return nmea(body, stamp)


class TestParse(unittest.TestCase):
    def test_android_stamps_and_untracked(self):
        lines = [gsv("GP", [("03", 36, 56, 36), ("01", 11, 40, "")], stamp=1621578425974),
                 gsv("GA", [("05", 50, 120, 30)], stamp=1621578426001),
                 gsv("GP", [("03", 36, 56, 31)], sig="8", stamp=1621578426001)]  # L5: ignored
        log = field.parse_gsv(lines)
        self.assertEqual(list(log.t), [1621578426.0])  # both stamps round to the same second
        got = {s: (e, c) for s, e, c in zip(log.sat, log.el, log.cn0)}
        self.assertEqual(got["G03"][1], 36.0)
        self.assertTrue(np.isnan(got["G01"][1]))  # in view, not tracked
        self.assertEqual(got["E05"], (50.0, 30.0))

    def test_ublox_rmc_time_and_signal_zero(self):
        lines = [nmea("$GNRMC,062844.00,A,2218.09,N,11411.41,E,0.0,,210521,,,D,V"),
                 gsv("GP", [("14", 84, 149, 34)]),
                 gsv("GP", [("09", 6, 142, ""), ("14", 84, 149, "")], sig="0")]
        log = field.parse_gsv(lines, day_start_unix=1621555200.0)
        self.assertEqual(log.t[0], 1621555200.0 + 6 * 3600 + 28 * 60 + 44)
        got = dict(zip(log.sat, log.cn0))
        self.assertEqual(got["G14"], 34.0)  # tracked entry is not overwritten by the untracked list
        self.assertTrue(np.isnan(got["G09"]))


def synthetic_log(n_epochs=1200, blocked_az=(90, 180), seed=0):
    """Satellites at fixed directions; those in ``blocked_az`` arrive 15 dB down."""
    rng = np.random.default_rng(seed)
    az = np.arange(0, 360, 30.0)
    el = np.full(az.size, 45.0)
    rows = []
    for k in range(n_epochs):
        for j, a in enumerate(az):
            loss = 15.0 if blocked_az[0] <= a < blocked_az[1] else 0.0
            rows.append((k, f"G{j:02d}", el[j], a, 40.0 - loss + rng.normal(0, 1.5)))
    ep, sat, e, a, c = zip(*rows)
    return field.GsvLog(np.arange(n_epochs, dtype=float), np.array(ep), np.array(sat), np.array(e), np.array(a),
                        np.array(c))


class TestReplay(unittest.TestCase):
    def test_envelope_and_blockage(self):
        log = synthetic_log()
        env = field.los_envelope(log)
        self.assertGreater(float(env(45.0)), 40.0)
        b = field.blockage_stats(log, env)
        self.assertAlmostEqual(b["attenuated_pct"], 100.0 * 3 / 12, delta=2.0)
        self.assertAlmostEqual(b["attenuated_median_db"], 15.0, delta=2.5)

    def test_learning_prunes_and_calibration_tracks_target(self):
        log = synthetic_log()
        env = field.los_envelope(log)
        heading = lambda t: 0.0  # noqa: E731
        geo = field.replay(log, env, heading, field.ReplayConfig(learn=False), 20.0)
        self.assertEqual(geo["measured_pct"], 0.0)
        self.assertAlmostEqual(geo["wrong_pct_of_all"], 25.0, delta=1.0)  # the blocked quarter
        ep = field.replay(log, env, heading, field.ReplayConfig(), 20.0)
        self.assertLess(ep["wrong_pct_of_all"], 2.0)   # learned blockage: decisions become right
        self.assertLess(ep["measured_pct"], 50.0)      # and most satellites need no measurement
        a = field.replay(log, env, heading, field.ReplayConfig(adaptive=True, target_miss=0.2), 20.0)
        # an easy, stationary world: z shrinks to its floor and the miss rate stays at or below the target
        self.assertLess(a["final_z"], 1.0)
        self.assertLessEqual(a["interval_miss_pct"], 25.0)


if __name__ == "__main__":
    unittest.main()
