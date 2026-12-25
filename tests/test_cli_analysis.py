# Copyright (c) 2026 Sunny Arelli
# Author: Sunny Arelli
# SPDX-License-Identifier: Apache-2.0

"""python -m ephemo6g: paired differences, parameter sweeps and Markdown output."""

import argparse
import csv
import json
import os
import tempfile
import unittest

import numpy as np

from ephemo6g.__main__ import (COLUMNS, METRICS, ci95_half_width, compare, compare_per_ue, format_sweep,
                               format_table, parse_sweep, run_sweep, summarise)
from tests.test_cli import run_main


class PairedTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.per_ue = compare_per_ue("urban_canyon", "London", "S", 90.0, 300.0, 3, ["A3", "EPHEMO"], ues=3)
        cls.rows = summarise(cls.per_ue)

    def test_reference_differences_are_zero(self):
        ref = self.rows[0]
        for k, _, _ in COLUMNS:
            self.assertEqual(ref[k + "_diff"], 0.0)
            self.assertEqual(ref[k + "_diff_ci95"], 0.0)

    def test_difference_is_mean_of_per_ue_differences(self):
        for k, _, _ in COLUMNS:
            a3 = {r["ue"]: r[k] for r in self.per_ue if r["policy"] == "A3"}
            diffs = [r[k] - a3[r["ue"]] for r in self.per_ue if r["policy"] == "EPHEMO"]
            self.assertAlmostEqual(self.rows[1][k + "_diff"], float(np.mean(diffs)), places=12)
            self.assertAlmostEqual(self.rows[1][k + "_diff_ci95"], ci95_half_width(diffs), places=12)
            # The mean difference equals the difference of the means.
            self.assertAlmostEqual(self.rows[1][k + "_diff"], self.rows[1][k] - self.rows[0][k], places=9)

    def test_paired_table_marks_reference_and_signs(self):
        text = format_table(self.rows, paired=True)
        lines = text.splitlines()
        self.assertIn("diff RLF/min", lines[0])
        self.assertIn("ref", lines[2])
        self.assertRegex(lines[3], r"[+-]\d")

    def test_existing_keys_unchanged(self):
        # Adding the paired columns must not change any of the existing summary values.
        plain = compare("urban_canyon", "London", "S", 90.0, 300.0, 3, ["A3", "EPHEMO"], ues=3)
        for a, b in zip(plain, self.rows):
            for k, _, _ in COLUMNS:
                self.assertEqual(a[k], b[k])
                self.assertEqual(a[k + "_ci95"], b[k + "_ci95"])


class MarkdownTest(unittest.TestCase):
    def test_markdown_table_shape(self):
        rows = compare("open", "Cardiff", "S", 60.0, 300.0, 1, ["A3", "EPHEMO"])
        lines = format_table(rows, markdown=True).splitlines()
        self.assertTrue(all(line.startswith("|") and line.endswith("|") for line in lines))
        self.assertEqual(lines[1].count("---"), len(COLUMNS) + 2)
        self.assertEqual(len(lines), 2 + len(rows))
        self.assertEqual(len({line.count("|") for line in lines}), 1)

    def test_markdown_from_the_command_line(self):
        code, out, _ = run_main("--duration", "60", "--policies", "A3,EPHEMO", "--markdown")
        self.assertEqual(code, 0)
        self.assertIn("| policy |", out)
        self.assertIn("| A3 |", out)

    def test_json_and_markdown_are_exclusive(self):
        code, _, err = run_main("--json", "--markdown")
        self.assertEqual(code, 2)
        self.assertIn("not allowed", err)


class SweepTest(unittest.TestCase):
    def test_parse_sweep(self):
        self.assertEqual(parse_sweep("eph-error=0,300"), ("eph-error", [0.0, 300.0]))
        self.assertEqual(parse_sweep("ues=1, 2"), ("ues", [1, 2]))
        self.assertEqual(parse_sweep("site=London,Belfast"), ("site", ["London", "Belfast"]))
        for bad in ("eph-error", "speed=1,2", "eph-error=", "eph-error=a", "eph-error=1,1", "eph-error=-5",
                    "duration=0", "site=Paris", "ues=0"):
            with self.assertRaises(argparse.ArgumentTypeError, msg=bad):
                parse_sweep(bad)

    def test_each_value_matches_a_direct_run(self):
        results = run_sweep("eph-error", [0.0, 1000.0], ["A3", "EPHEMO"], seed=4, scenario="open",
                            site="Belfast", link="S", duration_s=60.0)
        for value, rows, _ in results:
            direct = compare("open", "Belfast", "S", 60.0, value, 4, ["A3", "EPHEMO"])
            for a, b in zip(rows, direct):
                for k, _, _ in COLUMNS:
                    self.assertEqual(a[k], b[k])

    def test_sweep_table(self):
        results = run_sweep("duration", [30.0, 60.0], ["A3", "EPHEMO"], scenario="open", site="London",
                            link="S", eph_error_m=300.0)
        lines = format_sweep("duration", "ho", results).splitlines()
        self.assertIn("duration=30", lines[0])
        self.assertIn("duration=60", lines[0])
        self.assertTrue(lines[2].startswith("A3"))
        self.assertEqual(len(lines), 4)
        key = METRICS["ho"]
        self.assertIn(f"{results[1][1][1][key]:.2f}", lines[3])

    def test_sweep_from_the_command_line_with_csv_and_json(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "sweep.csv")
            code, out, _ = run_main("--sweep", "ues=1,2", "--duration", "30", "--policies", "A3,EPHEMO",
                                    "--metric", "nbr-meas", "--json", "--csv", path)
            self.assertEqual(code, 0)
            data = json.loads(out)
            self.assertEqual(data["sweep"], "ues")
            self.assertEqual([r["value"] for r in data["results"]], [1, 2])
            self.assertEqual([len(r["per_ue"]) for r in data["results"]], [2, 4])
            with open(path, newline="", encoding="utf-8") as fh:
                rows = list(csv.DictReader(fh))
            self.assertEqual(len(rows), 6)
            self.assertEqual(sorted({r["ues"] for r in rows}), ["1", "2"])

    def test_sweep_rejects_paired_and_bad_values(self):
        for argv in (["--sweep", "eph-error=0,300", "--paired"], ["--sweep", "speed=1"],
                     ["--sweep", "eph-error=0", "--metric", "nope"]):
            code, _, err = run_main(*argv)
            self.assertEqual(code, 2, argv)
            self.assertIn("error", err, argv)


if __name__ == "__main__":
    unittest.main()
