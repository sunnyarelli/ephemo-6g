# Copyright (c) 2026 Sunny Arelli
# Author: Sunny Arelli
# SPDX-License-Identifier: Apache-2.0

"""python -m ephemo6g: the one-UE policy comparison."""

import contextlib
import csv
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest

import numpy as np

from ephemo6g.__main__ import (DROP_RADIUS_DEG, POLICIES, SITES, ci95_half_width, compare, compare_per_ue,
                               format_table, main, summarise)


def run_main(*argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = main(list(argv))
        except SystemExit as e:
            code = e.code
    return code, out.getvalue(), err.getvalue()


class CompareTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = compare("urban_canyon", "London", "S", 120.0, 300.0, 1, ["A3", "EPHEMO"])

    def test_one_row_per_policy_in_order(self):
        self.assertEqual([r["policy"] for r in self.rows], ["A3", "EPHEMO"])
        self.assertEqual(self.rows[0]["nbr_meas_change_pct"], 0.0)

    def test_ephemo_measures_fewer_neighbours_than_a3(self):
        a3, ephemo = self.rows
        self.assertLess(ephemo["neighbour_meas_per_s"], a3["neighbour_meas_per_s"])
        self.assertLess(ephemo["nbr_meas_change_pct"], 0.0)

    def test_same_seed_same_numbers(self):
        again = compare("urban_canyon", "London", "S", 120.0, 300.0, 1, ["A3", "EPHEMO"])
        for a, b in zip(self.rows, again):
            a, b = dict(a), dict(b)
            a.pop("run_time_s"), b.pop("run_time_s")
            self.assertEqual(a, b)

    def test_reference_policy_is_the_first_listed(self):
        rows = compare("open", "Belfast", "Ka", 60.0, 0.0, 2, ["EPHEMO", "A3"])
        self.assertEqual(rows[0]["policy"], "EPHEMO")
        self.assertEqual(rows[0]["nbr_meas_change_pct"], 0.0)

    def test_table_has_header_rule_and_rows(self):
        lines = format_table(self.rows).splitlines()
        self.assertTrue(lines[0].startswith("policy") and lines[0].rstrip().endswith("vs A3"))
        self.assertEqual(set(lines[1].replace(" ", "")), {"-"})
        self.assertTrue(lines[2].startswith("A3") and lines[2].rstrip().endswith("+0.0%"))
        self.assertEqual(len(lines), 4)

    def test_every_listed_policy_can_be_built(self):
        for name, make in POLICIES.items():
            self.assertTrue(hasattr(make(), "name"), name)


class ManyUEsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.per_ue = compare_per_ue("suburban", "Cardiff", "S", 60.0, 300.0, 4, ["A3", "EPHEMO"], ues=4)

    def test_rows_per_ue_and_policy(self):
        self.assertEqual([(r["ue"], r["policy"]) for r in self.per_ue],
                         [(u, p) for u in range(4) for p in ("A3", "EPHEMO")])

    def test_ue0_at_site_others_dropped_nearby(self):
        lat0, lon0 = SITES["Cardiff"]
        self.assertEqual((self.per_ue[0]["lat"], self.per_ue[0]["lon"]), (lat0, lon0))
        spots = {(r["lat"], r["lon"]) for r in self.per_ue}
        self.assertEqual(len(spots), 4)
        for lat, lon in spots:
            self.assertLessEqual(abs(lat - lat0), DROP_RADIUS_DEG)
            self.assertLessEqual(abs(lon - lon0), DROP_RADIUS_DEG)

    def test_first_ue_matches_a_single_ue_run(self):
        one = compare_per_ue("suburban", "Cardiff", "S", 60.0, 300.0, 4, ["A3", "EPHEMO"], ues=1)
        strip = lambda rows: [{k: v for k, v in r.items() if k != "run_time_s"} for r in rows]  # noqa: E731
        self.assertEqual(strip(one), strip(self.per_ue[:2]))

    def test_summary_is_mean_with_ci(self):
        rows = summarise(self.per_ue)
        self.assertEqual([r["policy"] for r in rows], ["A3", "EPHEMO"])
        a3 = [r["neighbour_meas_per_s"] for r in self.per_ue if r["policy"] == "A3"]
        self.assertAlmostEqual(rows[0]["neighbour_meas_per_s"], float(np.mean(a3)))
        self.assertAlmostEqual(rows[0]["neighbour_meas_per_s_ci95"], ci95_half_width(a3))
        self.assertEqual(rows[0]["ues"], 4)
        self.assertIn(" +-", format_table(rows))

    def test_ci95_half_width(self):
        self.assertEqual(ci95_half_width([3.0]), 0.0)
        self.assertEqual(ci95_half_width([2.0, 2.0, 2.0]), 0.0)
        self.assertAlmostEqual(ci95_half_width([0.0, 2.0]), 12.706)   # sd sqrt(2), n 2
        self.assertAlmostEqual(ci95_half_width(list(range(100))), 1.96 * np.std(range(100), ddof=1) / 10)

    def test_zero_ues_rejected(self):
        with self.assertRaises(ValueError):
            compare_per_ue(ues=0)


class CommandLineTest(unittest.TestCase):
    def test_json_output(self):
        code, out, _ = run_main("--duration", "60", "--policies", "A3,PRED-K", "--json", "--seed", "3")
        self.assertEqual(code, 0)
        data = json.loads(out)
        self.assertEqual(data["seed"], 3)
        self.assertEqual([r["policy"] for r in data["rows"]], ["A3", "PRED-K"])

    def test_csv_and_json_with_several_ues(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "per_ue.csv")
            code, out, _ = run_main("--duration", "60", "--policies", "A3,EPHEMO", "--ues", "2",
                                    "--csv", path, "--json")
            self.assertEqual(code, 0)
            data = json.loads(out)
            self.assertEqual(data["ues"], 2)
            self.assertEqual(len(data["per_ue"]), 4)
            with open(path, newline="", encoding="utf-8") as fh:
                rows = list(csv.DictReader(fh))
        self.assertEqual(len(rows), 4)
        self.assertEqual([r["policy"] for r in rows], ["A3", "EPHEMO", "A3", "EPHEMO"])
        self.assertAlmostEqual(float(rows[0]["neighbour_meas_per_s"]), data["per_ue"][0]["neighbour_meas_per_s"])

    def test_table_header_mentions_ues(self):
        code, out, _ = run_main("--duration", "60", "--policies", "A3,EPHEMO", "--ues", "2")
        self.assertEqual(code, 0)
        self.assertIn("2 UEs near London", out)
        self.assertIn("mean +- 95% CI", out)

    def test_bad_arguments_are_rejected(self):
        for argv in (["--policies", "A3,NOPE"], ["--policies", "A3,A3"], ["--policies", ","],
                     ["--duration", "0"], ["--eph-error", "-1"], ["--scenario", "moon"], ["--ues", "0"]):
            code, _, err = run_main(*argv)
            self.assertEqual(code, 2, argv)
            self.assertIn("error", err, argv)

    def test_runs_as_module(self):
        r = subprocess.run([sys.executable, "-m", "ephemo6g", "--duration", "60", "--policies", "A3,EPHEMO"],
                           capture_output=True, text=True, timeout=300)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("urban_canyon UE near London", r.stdout)
        self.assertIn("EPHEMO", r.stdout)


if __name__ == "__main__":
    unittest.main()
