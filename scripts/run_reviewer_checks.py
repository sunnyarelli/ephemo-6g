# Copyright (c) 2026 Sunny Arelli
# Author: Sunny Arelli
# SPDX-License-Identifier: Apache-2.0

"""Three robustness checks of the EPHEMO-6G papers (6G LEO NTN mobility), urban canyon, S-band.

Usage:
    python scripts/run_reviewer_checks.py               # full run (~20 min on 6 workers)
    python scripts/run_reviewer_checks.py --quick       # smoke run

Studies (seeded; fresh UEs, no other study is touched):
    coldstart  KPIs averaged over the first 2, 5, 10 and 30 minutes after power-on, with an empty
               residual model: how fast EPHEMO's learning pays off
    a3sweep    event A3 with offsets 1-5 dB and time-to-trigger 0.5-2 s against EPHEMO, so that the
               legacy baseline is compared at its best setting rather than at one fixed setting
    heading    moving UEs (synthetic street grid) whose heading estimate (compass / GNSS course) has an
               error of 0, 10 or 20 degrees (AR(1), 10 s correlation), for the policies that learn
               relative to the direction of travel

Outputs: results/reviewer_checks.json and results/reviewer_checks.md.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import zlib
from concurrent.futures import ProcessPoolExecutor

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

import run_extensions as E  # noqa: E402
from run_experiments import SPECS, drop_ues, mean_ci, paired  # noqa: E402

COLD_POLICIES = [(p, SPECS[p]) for p in ("A3", "PLAN", "PRED-K", "EPHEMO", "EPHEMO-A")]
A3_GRID = [(o, t) for o in (1.0, 2.0, 3.0, 5.0) for t in (0.5, 1.0, 2.0)]
A3_POLICIES = [(f"A3 {o:g} dB / {t:g} s", ("A3", {"offset_db": o, "ttt_s": t})) for o, t in A3_GRID]
A3_POLICIES += [("PRED-K", SPECS["PRED-K"]), ("EPHEMO", SPECS["EPHEMO"])]
H = {"heading_relative": True}
HEADING_POLICIES = [(f"{p}, {e:g} deg error", (p, {**H, "heading_noise_deg": float(e)}))
                    for p in ("PRED-K", "EPHEMO") for e in (0, 10, 20)]
HEADING_POLICIES += [("EPHEMO, north-fixed bins", ("EPHEMO", {}))]
KEYS = ("rlf_per_min", "meas_energy_mj_per_min", "handovers_per_min", "ping_pong_pct", "outage_pct",
        "interval_miss_pct")


def build_tasks(args):
    tasks = []

    def add(study, group, duration, ues, sky_tag, ctx_base, policies, profile="static"):
        for u, (site, lat, lon) in enumerate(ues):
            tasks.append({"duration": duration, "track_seed": args.seed, "study": study, "group": group,
                          "scenario": "urban_canyon", "profile": profile, "ue": u, "site": site, "lat": lat,
                          "lon": lon, "sky_seed": [args.seed, sky_tag, u, 2], "ctx_seed": ctx_base + u,
                          "run_seed": 1000 + u, "policies": policies})

    ues = drop_ues(args.cold_ues, np.random.default_rng(args.seed + 71))
    for minutes in args.windows:  # the same UEs and skylines, run for different lengths from power-on
        add("coldstart", f"{minutes:g} min", 60.0 * minutes, ues, 171, 900_000, COLD_POLICIES)
    ues = drop_ues(args.a3_ues, np.random.default_rng(args.seed + 81))
    add("a3sweep", "urban", args.duration, ues, 181, 950_000, A3_POLICIES)
    for i, prof in enumerate(("pedestrian", "vehicle")):
        ues = drop_ues(args.heading_ues, np.random.default_rng(args.seed + 91 + i))
        add("heading", prof, args.duration, ues, 191 + i, 1_500_000 + 50_000 * i, HEADING_POLICIES, profile=prof)
    return tasks


def aggregate(results, args):
    out = {"meta": {"seed": args.seed, "cold_ues": args.cold_ues, "a3_ues": args.a3_ues, "heading_ues": args.heading_ues,
                    "a3_duration_s": args.duration, "windows_min": list(args.windows)}}
    for study in ("coldstart", "a3sweep", "heading"):
        out[study] = {}
        for g in dict.fromkeys(r["group"] for r in results if r["study"] == study):
            res = sorted((r for r in results if r["study"] == study and r["group"] == g), key=lambda r: r["ue"])
            labels = [row["label"] for row in res[0]["rows"]]
            per = {lab: {k: [next(x for x in r["rows"] if x["label"] == lab).get(k, np.nan) for r in res]
                         for k in KEYS} for lab in labels}
            d = {lab: {k: mean_ci(per[lab][k]) for k in KEYS} for lab in labels}
            rng = np.random.default_rng([args.seed, zlib.crc32(f"{study}/{g}".encode())])
            ref = "EPHEMO" if "EPHEMO" in labels else "EPHEMO, 0 deg error"
            d["_paired_vs_EPHEMO"] = {b: {k: paired(per[ref][k], per[b][k], rng)
                                          for k in ("rlf_per_min", "meas_energy_mj_per_min")}
                                      for b in labels if b != ref}
            if study == "heading":  # EPHEMO vs. PRED-K at the same heading-error level
                d["_paired_same_error"] = {
                    e: {k: paired(per[f"EPHEMO, {e} deg error"][k], per[f"PRED-K, {e} deg error"][k], rng)
                        for k in ("rlf_per_min", "meas_energy_mj_per_min")} for e in ("0", "10", "20")}
            if study == "a3sweep":
                a3 = [lab for lab in labels if lab.startswith("A3 ")]
                d["_best_a3"] = min(a3, key=lambda lab: d[lab]["rlf_per_min"][0])
            out[study][g] = d
    return out


def write_md(agg, path):
    L = ["# Robustness checks (auto-generated by scripts/run_reviewer_checks.py)", "",
         f"Urban canyon, S-band. Cold start: {agg['meta']['cold_ues']} UEs, KPIs averaged from power-on (empty "
         f"residual model) over each window. A3 sweep: {agg['meta']['a3_ues']} UEs, "
         f"{agg['meta']['a3_duration_s'] / 60:.0f} min each. Mean (95% CI half-width).", "", "## Cold start", "",
         "| Window | Policy | RLF+HOF/min | mJ/min | HO/min | Interval miss [%] |", "|---|---|---|---|---|---|"]
    for g, d in agg["coldstart"].items():
        for lab, v in d.items():
            if lab.startswith("_"):
                continue
            L.append(f"| {g} | {lab} | {v['rlf_per_min'][0]:.3f} ({v['rlf_per_min'][1]:.3f}) | "
                     f"{v['meas_energy_mj_per_min'][0]:.1f} | {v['handovers_per_min'][0]:.2f} | "
                     f"{v['interval_miss_pct'][0]:.1f} |")
        p = d["_paired_vs_EPHEMO"]["PRED-K"]["rlf_per_min"]
        L.append(f"| {g} | EPHEMO - PRED-K (paired) | {p['mean']:+.3f} [{p['ci_lo']:+.3f}, {p['ci_hi']:+.3f}], "
                 f"p={p['p']:.2g} | | | |")
    d = agg["a3sweep"]["urban"]
    L += ["", "## Event A3 parameter sweep", "", f"Best A3 setting by RLF: {d['_best_a3']}.", "",
          "| Policy | RLF+HOF/min | mJ/min | HO/min | Ping-pong [%] | EPHEMO - policy, RLF (paired) |",
          "|---|---|---|---|---|---|"]
    for lab, v in d.items():
        if lab.startswith("_"):
            continue
        pv = d["_paired_vs_EPHEMO"].get(lab, {}).get("rlf_per_min")
        ptxt = f"{pv['mean']:+.3f} [{pv['ci_lo']:+.3f}, {pv['ci_hi']:+.3f}], p={pv['p']:.2g}" if pv else ""
        L.append(f"| {lab} | {v['rlf_per_min'][0]:.3f} ({v['rlf_per_min'][1]:.3f}) | "
                 f"{v['meas_energy_mj_per_min'][0]:.1f} | {v['handovers_per_min'][0]:.2f} | "
                 f"{v['ping_pong_pct'][0]:.1f} | {ptxt} |")
    L += ["", "## Heading error (moving UEs, synthetic street grid)", "",
          "| Profile | Policy | RLF+HOF/min | mJ/min | Interval miss [%] | EPHEMO 0 deg - policy, RLF (paired) |",
          "|---|---|---|---|---|---|"]
    for g, d in agg.get("heading", {}).items():
        for lab, v in d.items():
            if lab.startswith("_"):
                continue
            pv = d["_paired_vs_EPHEMO"].get(lab, {}).get("rlf_per_min")
            ptxt = f"{pv['mean']:+.3f} [{pv['ci_lo']:+.3f}, {pv['ci_hi']:+.3f}], p={pv['p']:.2g}" if pv else ""
            L.append(f"| {g} | {lab} | {v['rlf_per_min'][0]:.3f} ({v['rlf_per_min'][1]:.3f}) | "
                     f"{v['meas_energy_mj_per_min'][0]:.1f} | {v['interval_miss_pct'][0]:.1f} | {ptxt} |")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(L) + "\n")
    return L


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--quick", action="store_true")
    ap.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) - 2))
    ap.add_argument("--seed", type=int, default=2026)
    args = ap.parse_args()
    args.cold_ues, args.a3_ues, args.heading_ues = (3, 3, 3) if args.quick else (60, 40, 40)
    args.windows = (2, 5) if args.quick else (2, 5, 10, 30)
    args.duration = 300.0 if args.quick else 1800.0
    tasks = build_tasks(args)
    t0 = time.time()
    with ProcessPoolExecutor(max_workers=args.workers) as ex:
        results = list(ex.map(E.run_task, tasks, chunksize=1))
    agg = aggregate(results, args)
    root = os.path.join(os.path.dirname(__file__), "..", "results")
    with open(os.path.join(root, "reviewer_checks.json"), "w") as fh:
        json.dump(agg, fh, indent=1)
    print("\n".join(write_md(agg, os.path.join(root, "reviewer_checks.md"))))
    print(f"done in {time.time() - t0:.0f} s")


if __name__ == "__main__":
    main()
