# Copyright (c) 2026 Sunny Arelli
# Author: Sunny Arelli
# SPDX-License-Identifier: Apache-2.0

"""python -m ephemo6g: the one-UE policy comparison."""

import contextlib
import io
import json
import subprocess
import sys
import unittest

from ephemo6g.__main__ import POLICIES, compare, format_table, main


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


class CommandLineTest(unittest.TestCase):
    def test_json_output(self):
        code, out, _ = run_main("--duration", "60", "--policies", "A3,PRED-K", "--json", "--seed", "3")
        self.assertEqual(code, 0)
        data = json.loads(out)
        self.assertEqual(data["seed"], 3)
        self.assertEqual([r["policy"] for r in data["rows"]], ["A3", "PRED-K"])

    def test_bad_arguments_are_rejected(self):
        for argv in (["--policies", "A3,NOPE"], ["--policies", "A3,A3"], ["--policies", ","],
                     ["--duration", "0"], ["--eph-error", "-1"], ["--scenario", "moon"]):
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
