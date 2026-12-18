# Copyright (c) 2026 Sunny Arelli
# Author: Sunny Arelli
# SPDX-License-Identifier: Apache-2.0

"""Compare handover policies for one 6G NTN UE in a few seconds.

    python -m ephemo6g                                   # urban canyon in London, S-band, 10 min
    python -m ephemo6g --scenario open --site Edinburgh --link Ka
    python -m ephemo6g --policies A3,EPHEMO --duration 300 --json
    python -m ephemo6g --ues 10 --csv per_ue.csv         # mean and 95% CI over 10 UEs

Every policy is played against the same satellites, skyline and channel, so the
differences in the table come from the policies alone. The last column is the change
in neighbour measurements relative to the first policy listed. With --ues N the UEs are
dropped within 0.3 degrees of the site, each with its own skyline and channel, and the
table shows the mean over UEs with a 95% confidence interval.
"""

import argparse
import csv
import json
import sys
import time

import numpy as np

from .channel import KA_BAND_VSAT, SCENARIOS, LinkBudget, make_skyline
from .orbit import WalkerDelta
from .policies import (A3Policy, CHOTimePolicy, EphemoPolicy, LCBCHOPolicy, LUCBPolicy, PlannedHOPolicy,
                       PredTopKPolicy, ServiceTimePolicy)
from .sim import SimConfig, build_ue_context, constellation_tracks, run_policy

SITES = {"London": (51.51, -0.13), "Manchester": (53.48, -2.24), "Edinburgh": (55.95, -3.19),
         "Cardiff": (51.48, -3.18), "Belfast": (54.60, -5.93)}
LINKS = {"S": LinkBudget, "Ka": lambda: KA_BAND_VSAT}
POLICIES = {
    "A3": A3Policy, "CHO-T": CHOTimePolicy, "LCB-CHO": LCBCHOPolicy, "PLAN": PlannedHOPolicy,
    "PRED-K": PredTopKPolicy, "LUCB": LUCBPolicy, "SVC-T": ServiceTimePolicy, "EPHEMO": EphemoPolicy,
    "EPHEMO-A": lambda: EphemoPolicy(adaptive=True, target_miss=0.1),
}
DEFAULT_POLICIES = "A3,CHO-T,PRED-K,EPHEMO,EPHEMO-A"
DROP_RADIUS_DEG = 0.3          # UEs 1..N-1 are dropped within this distance of the site, as in the main study

# Two-sided 95% Student t quantiles for 1..30 degrees of freedom (1.96 beyond).
_T95 = (12.706, 4.303, 3.182, 2.776, 2.571, 2.447, 2.365, 2.306, 2.262, 2.228, 2.201, 2.179, 2.160, 2.145,
        2.131, 2.120, 2.110, 2.101, 2.093, 2.086, 2.080, 2.074, 2.069, 2.064, 2.060, 2.056, 2.052, 2.048,
        2.045, 2.042)

COLUMNS = [  # (key in run_policy's result, header, format)
    ("rlf_per_min", "RLF/min", "{:.3f}"),
    ("outage_pct", "outage %", "{:.2f}"),
    ("handovers_per_min", "HO/min", "{:.2f}"),
    ("ping_pong_pct", "ping-pong %", "{:.1f}"),
    ("mean_sinr_db", "SINR dB", "{:.1f}"),
    ("neighbour_meas_per_s", "nbr meas/s", "{:.2f}"),
    ("meas_energy_mj_per_min", "meas mJ/min", "{:.1f}"),
]


def parse_policies(text):
    names = [p.strip() for p in text.split(",") if p.strip()]
    unknown = [p for p in names if p not in POLICIES]
    if unknown or not names:
        raise argparse.ArgumentTypeError(
            f"unknown policy {', '.join(unknown) or '(none)'}; choose from {', '.join(POLICIES)}")
    if len(set(names)) != len(names):
        raise argparse.ArgumentTypeError("each policy may be listed once")
    return names


def positive(text):
    value = float(text)
    if not value > 0:
        raise argparse.ArgumentTypeError("must be greater than 0")
    return value


def compare_per_ue(scenario="urban_canyon", site="London", link="S", duration_s=600.0, eph_error_m=300.0,
                   seed=0, policies=None, ues=1):
    """Run each policy on each of ``ues`` UEs; one row per (UE, policy).

    All UEs see the same constellation. UE 0 sits on the site itself; the others are
    dropped within DROP_RADIUS_DEG of it with their own skyline, channel and run seeds,
    so adding UEs never changes the results of the UEs already there.
    """
    policies = parse_policies(DEFAULT_POLICIES) if policies is None else policies
    if ues < 1:
        raise ValueError("ues must be at least 1")
    site_lat, site_lon = SITES[site]
    const = WalkerDelta()
    cfg = SimConfig(duration_s=duration_s, eph_pos_error_m=eph_error_m)
    rng = np.random.default_rng(seed)
    tracks = constellation_tracks(const, cfg, np.random.default_rng(rng.integers(2 ** 32)))
    rows = []
    for ue in range(ues):
        if ue:
            rng = np.random.default_rng([seed, ue])
            lat = site_lat + rng.uniform(-DROP_RADIUS_DEG, DROP_RADIUS_DEG)
            lon = site_lon + rng.uniform(-DROP_RADIUS_DEG, DROP_RADIUS_DEG)
        else:
            lat, lon = site_lat, site_lon
        sky = make_skyline(scenario, np.random.default_rng(rng.integers(2 ** 32)))
        ctx = build_ue_context(const, cfg, LINKS[link](), sky, lat, lon, *tracks, seed=int(rng.integers(2 ** 31)))
        run_seed = int(rng.integers(2 ** 31))
        for name in policies:
            t0 = time.perf_counter()
            m = run_policy(ctx, POLICIES[name](), seed=run_seed)
            row = {"ue": ue, "lat": round(float(lat), 5), "lon": round(float(lon), 5), "policy": name,
                   **{k: float(m[k]) for k, _, _ in COLUMNS}}
            row["run_time_s"] = time.perf_counter() - t0
            rows.append(row)
    return rows


def ci95_half_width(values):
    """Half-width of the 95% confidence interval of the mean (Student t); 0 for one value."""
    n = len(values)
    if n < 2:
        return 0.0
    t = _T95[n - 2] if n - 1 <= len(_T95) else 1.96
    return float(t * np.std(values, ddof=1) / np.sqrt(n))


def summarise(per_ue):
    """Mean over UEs of each KPI per policy, with ``<kpi>_ci95`` half-widths, in policy order."""
    order = list(dict.fromkeys(r["policy"] for r in per_ue))
    rows = []
    for name in order:
        mine = [r for r in per_ue if r["policy"] == name]
        row = {"policy": name, "ues": len(mine)}
        for k, _, _ in COLUMNS:
            vals = [r[k] for r in mine]
            row[k] = float(np.mean(vals))
            row[k + "_ci95"] = ci95_half_width(vals)
        row["run_time_s"] = float(np.mean([r["run_time_s"] for r in mine]))
        rows.append(row)
    base = rows[0]["neighbour_meas_per_s"]
    for row in rows:
        row["nbr_meas_change_pct"] = (100.0 * (row["neighbour_meas_per_s"] / base - 1.0)) if base else 0.0
    return rows


def compare(scenario="urban_canyon", site="London", link="S", duration_s=600.0, eph_error_m=300.0,
            seed=0, policies=None, ues=1):
    """Run each policy on ``ues`` UEs and return one row per policy (mean over UEs)."""
    return summarise(compare_per_ue(scenario, site, link, duration_s, eph_error_m, seed, policies, ues))


def write_csv(per_ue, path):
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(per_ue[0]))
        w.writeheader()
        w.writerows(per_ue)


def format_table(rows):
    with_ci = any(r.get("ues", 1) > 1 for r in rows)

    def cell(r, k, fmt):
        return fmt.format(r[k]) + (" +-" + fmt.format(r[k + "_ci95"]) if with_ci else "")

    headers = ["policy"] + [h for _, h, _ in COLUMNS] + [f"vs {rows[0]['policy']}"]
    body = [[r["policy"]] + [cell(r, k, fmt) for k, _, fmt in COLUMNS] + [f"{r['nbr_meas_change_pct']:+.1f}%"]
            for r in rows]
    widths = [max(len(h), *(len(line[i]) for line in body)) for i, h in enumerate(headers)]
    lines = ["  ".join(h.ljust(w) if i == 0 else h.rjust(w) for i, (h, w) in enumerate(zip(headers, widths)))]
    lines.append("  ".join("-" * w for w in widths))
    for line in body:
        lines.append("  ".join(c.ljust(w) if i == 0 else c.rjust(w) for i, (c, w) in enumerate(zip(line, widths))))
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m ephemo6g", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--scenario", choices=SCENARIOS, default="urban_canyon")
    ap.add_argument("--site", choices=list(SITES), default="London")
    ap.add_argument("--link", choices=list(LINKS), default="S", help="S-band handset or Ka-band VSAT")
    ap.add_argument("--duration", type=positive, default=600.0, help="simulated seconds (default 600)")
    ap.add_argument("--eph-error", type=float, default=300.0, metavar="M",
                    help="1-sigma along-track ephemeris error in metres (default 300)")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--policies", type=parse_policies, default=parse_policies(DEFAULT_POLICIES),
                    help=f"comma-separated, first one is the reference (default {DEFAULT_POLICIES}; "
                         f"available: {', '.join(POLICIES)})")
    ap.add_argument("--ues", type=int, default=1, metavar="N",
                    help="average over N UEs dropped around the site, with 95%% CIs (default 1)")
    ap.add_argument("--json", action="store_true", help="print the summary and per-UE rows as JSON")
    ap.add_argument("--csv", metavar="FILE", help="also write one row per UE and policy to FILE")
    args = ap.parse_args(argv)
    if args.eph_error < 0:
        ap.error("--eph-error must not be negative")
    if args.ues < 1:
        ap.error("--ues must be at least 1")

    per_ue = compare_per_ue(args.scenario, args.site, args.link, args.duration, args.eph_error, args.seed,
                            args.policies, args.ues)
    rows = summarise(per_ue)
    if args.csv:
        write_csv(per_ue, args.csv)
    if args.json:
        print(json.dumps({"scenario": args.scenario, "site": args.site, "link": args.link,
                          "duration_s": args.duration, "eph_error_m": args.eph_error, "seed": args.seed,
                          "ues": args.ues, "rows": rows, "per_ue": per_ue}, indent=2))
    else:
        who = "UE" if args.ues == 1 else f"{args.ues} UEs"
        print(f"{args.scenario} {who} near {args.site}, {args.link}-band, {args.duration:g} s simulated, "
              f"ephemeris error {args.eph_error:g} m, seed {args.seed}"
              + (" (mean +- 95% CI over UEs)" if args.ues > 1 else "") + "\n")
        print(format_table(rows))
        if args.csv:
            print(f"\nper-UE rows written to {args.csv}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
