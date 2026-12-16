# Copyright (c) 2026 Sunny Arelli
# Author: Sunny Arelli
# SPDX-License-Identifier: Apache-2.0

"""Compare handover policies for one 6G NTN UE in a few seconds.

    python -m ephemo6g                                   # urban canyon in London, S-band, 10 min
    python -m ephemo6g --scenario open --site Edinburgh --link Ka
    python -m ephemo6g --policies A3,EPHEMO --duration 300 --json

Every policy is played against the same satellites, skyline and channel, so the
differences in the table come from the policies alone. The last column is the change
in neighbour measurements relative to the first policy listed.
"""

import argparse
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


def compare(scenario="urban_canyon", site="London", link="S", duration_s=600.0, eph_error_m=300.0,
            seed=0, policies=None):
    """Run each policy on one UE and return one row of KPIs per policy."""
    policies = parse_policies(DEFAULT_POLICIES) if policies is None else policies
    lat, lon = SITES[site]
    const = WalkerDelta()
    cfg = SimConfig(duration_s=duration_s, eph_pos_error_m=eph_error_m)
    rng = np.random.default_rng(seed)
    tracks = constellation_tracks(const, cfg, np.random.default_rng(rng.integers(2 ** 32)))
    sky = make_skyline(scenario, np.random.default_rng(rng.integers(2 ** 32)))
    ctx = build_ue_context(const, cfg, LINKS[link](), sky, lat, lon, *tracks, seed=int(rng.integers(2 ** 31)))
    run_seed = int(rng.integers(2 ** 31))
    rows = []
    for name in policies:
        t0 = time.perf_counter()
        m = run_policy(ctx, POLICIES[name](), seed=run_seed)
        row = {"policy": name, **{k: float(m[k]) for k, _, _ in COLUMNS}}
        row["run_time_s"] = time.perf_counter() - t0
        rows.append(row)
    base = rows[0]["neighbour_meas_per_s"]
    for row in rows:
        row["nbr_meas_change_pct"] = (100.0 * (row["neighbour_meas_per_s"] / base - 1.0)) if base else 0.0
    return rows


def format_table(rows):
    headers = ["policy"] + [h for _, h, _ in COLUMNS] + [f"vs {rows[0]['policy']}"]
    body = [[r["policy"]] + [fmt.format(r[k]) for k, _, fmt in COLUMNS] + [f"{r['nbr_meas_change_pct']:+.1f}%"]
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
    ap.add_argument("--json", action="store_true", help="print the rows as JSON")
    args = ap.parse_args(argv)
    if args.eph_error < 0:
        ap.error("--eph-error must not be negative")

    rows = compare(args.scenario, args.site, args.link, args.duration, args.eph_error, args.seed, args.policies)
    if args.json:
        print(json.dumps({"scenario": args.scenario, "site": args.site, "link": args.link,
                          "duration_s": args.duration, "eph_error_m": args.eph_error, "seed": args.seed,
                          "rows": rows}, indent=2))
    else:
        print(f"{args.scenario} UE near {args.site}, {args.link}-band, {args.duration:g} s simulated, "
              f"ephemeris error {args.eph_error:g} m, seed {args.seed}\n")
        print(format_table(rows))
    return 0


if __name__ == "__main__":
    sys.exit(main())
