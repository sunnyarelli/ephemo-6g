# Copyright (c) 2026 Sunny Arelli
# Author: Sunny Arelli
# SPDX-License-Identifier: Apache-2.0

"""Extension studies of the EPHEMO-6G papers (6G LEO NTN mobility), run after the main study.

Usage:
    python scripts/run_extensions.py               # full run
    python scripts/run_extensions.py --quick       # smoke run
    python scripts/run_extensions.py --workers 4   # limit parallelism

Studies (all seeded; the main study of scripts/run_experiments.py is not touched):
    mobility     moving UEs in synthetic urban street canyons (pedestrian 1.4 m/s, vehicle 13.9 m/s,
                 street grid), 100 UEs per profile
    city         static UEs on real UK streets with LiDAR skylines (City of London, Manchester,
                 suburban Didsbury); needs data/city from scripts/fetch_city.py
    city_moving  pedestrians and vehicles on the real streets of the two city-centre areas
    lucb         textbook best-arm identification (LUCB) vs. EPHEMO, 3 environments
    sensitivity  EPHEMO budget B, minimum interval width w_min and planning window T_plan (urban canyon)
    runtime      wall time and memory of one EPHEMO decision step (single process)

Outputs: results/extensions.json, results/extensions_per_ue.csv, results/extensions_summary.md.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import sys
import time
import tracemalloc
import zlib
from concurrent.futures import ProcessPoolExecutor

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

from ephemo6g import (SCENARIOS, LUCBPolicy, WalkerDelta, build_ue_context, make_skyline,  # noqa: E402
                      moving_canyon_skyline, run_policy, street_grid_trajectory)
from ephemo6g import city  # noqa: E402
from run_experiments import (CLASSES, KPIS, LINKS, POLICY_ORDER, SPECS, _tracks, drop_ues,  # noqa: E402
                             mean_ci, paired)

CLASSES = {**CLASSES, "LUCB": LUCBPolicy}
H = {"heading_relative": True}
MOBILITY_POLICIES = [
    ("A3", SPECS["A3"]), ("CHO-T", SPECS["CHO-T"]), ("LCB-CHO", SPECS["LCB-CHO"]),
    ("PLAN", ("PLAN", H)), ("PRED-K", ("PRED-K", H)), ("EPHEMO", ("EPHEMO", H)),
    ("EPHEMO-A", ("EPHEMO", {**H, "adaptive": True, "target_miss": 0.1})),
    # looser target for moving UEs, chosen on development seeds (scripts/explore_calibration.py)
    ("EPHEMO-A (20% target)", ("EPHEMO", {**H, "adaptive": True, "target_miss": 0.2})),
    ("EPHEMO (world-fixed bins)", ("EPHEMO", {})),
]
CITY_POLICIES = [(p, SPECS[p]) for p in POLICY_ORDER]
CITY_DIR = os.path.join(os.path.dirname(__file__), "..", "data", "city")
_CITY: dict = {}


def _city(area, profile):
    """Per-process cache of an area's LiDAR raster and street graph."""
    if (area, None) not in _CITY:
        _CITY[(area, None)] = city.load_area(area, CITY_DIR)
    if (area, profile) not in _CITY:
        _CITY[(area, profile)] = city.load_streets(area, CITY_DIR, profile)
    return _CITY[(area, None)], _CITY[(area, profile)]
MOBILITY_BASELINES = ["A3", "CHO-T", "LCB-CHO", "PLAN", "PRED-K", "EPHEMO (world-fixed bins)"]
LUCB_POLICIES = [("PRED-K", SPECS["PRED-K"]), ("LUCB", ("LUCB", {})), ("EPHEMO", SPECS["EPHEMO"])]
SENS = [("default (B=3, w=10 s, T=60 s)", {})]
SENS += [(f"B={b}", {"budget": b}) for b in (1, 2, 4, 5)]
SENS += [(f"w_min={w:g} s", {"min_width_s": float(w)}) for w in (0, 5, 20)]
SENS += [(f"T_plan={t:g} s", {"plan_window_s": float(t)}) for t in (30, 90, 120)]
SENS_POLICIES = [(lab, ("EPHEMO", kw)) for lab, kw in SENS] + [("PRED-K", SPECS["PRED-K"])]


def make_policy(spec):
    name, kw = spec
    return CLASSES[name](**kw)


def run_task(t):
    """Build one 6G NTN UE (static or moving) and play every requested policy against it."""
    cfg, tracks = _tracks(t["duration"], 300.0, t["track_seed"])
    traj = None
    if t.get("area"):  # real UK city geometry
        raster, graph = _city(t["area"], "pedestrian" if t["profile"] == "static" else t["profile"])
        box = city.core_box(t["area"])
        rng = np.random.default_rng(t["sky_seed"])
        if t["profile"] == "static":
            (e, n), = city.street_points(raster, graph, box, 1, rng)
            sky = city.city_skyline(raster, e, n)
            lat, lon = (float(v) for v in city.bng_to_wgs84(e, n))
        else:
            traj, sky = city.city_moving_ue(raster, graph, box, t["profile"], cfg.n_track_steps, cfg.dt_s, rng)
            lat, lon = float(traj.lat_deg[0]), float(traj.lon_deg[0])
        t = {**t, "lat": lat, "lon": lon}
    elif t["profile"] == "static":
        sky = make_skyline(t["scenario"], np.random.default_rng(t["sky_seed"]))
    else:
        rng = np.random.default_rng(t["sky_seed"])
        traj = street_grid_trajectory(t["lat"], t["lon"], t["profile"], cfg.n_track_steps, cfg.dt_s, rng)
        sky = moving_canyon_skyline(traj, rng, cfg.n_track_steps)
    ctx = build_ue_context(WalkerDelta(), cfg, LINKS["S"], sky, t["lat"], t["lon"], *tracks,
                           seed=t["ctx_seed"], trajectory=traj)
    rows = []
    for label, spec in t["policies"]:
        m = run_policy(ctx, make_policy(spec), seed=t["run_seed"])
        row = {k: float(v) for k, v in m.items() if isinstance(v, (int, float, np.floating, np.integer))}
        row["label"] = label
        rows.append(row)
    if traj is not None:
        turns = int(np.count_nonzero(np.abs((np.diff(traj.heading_deg[: cfg.n_steps]) + 180) % 360 - 180) >= 45))
        dist = traj.speed_m_s * cfg.duration_s
        for r in rows:
            r["turns"], r["distance_km"] = float(turns), dist / 1000.0
    if t.get("area") and traj is None:
        for r in rows:
            r["horizon_median_deg"] = float(np.median(sky.mask_deg))
    meta = {k: t[k] for k in ("study", "group", "scenario", "profile", "ue", "site")}
    return {**meta, "rows": rows}


def build_tasks(args):
    tasks = []
    base = {"duration": args.duration, "track_seed": args.seed}

    def add(study, group, sc, profile, ues, sky_tag, ctx_base, policies):
        for u, (site, lat, lon) in enumerate(ues):
            tasks.append({**base, "study": study, "group": group, "scenario": sc, "profile": profile, "ue": u,
                          "site": site, "lat": lat, "lon": lon,
                          "sky_seed": [args.seed, sky_tag, u, SCENARIOS.index(sc)],
                          "ctx_seed": ctx_base + 10_000 * SCENARIOS.index(sc) + u, "run_seed": 1000 + u,
                          "policies": policies})

    for i, prof in enumerate(("pedestrian", "vehicle")):
        ues = drop_ues(args.mob_ues, np.random.default_rng(args.seed + 41 + i))
        add("mobility", prof, "urban_canyon", prof, ues, 141 + i, 600_000 + 50_000 * i, MOBILITY_POLICIES)
    if args.city:
        for a, area in enumerate(city.AREAS):
            sc = "urban_canyon" if city.AREAS[area]["env"] == "urban" else "suburban"
            for i, prof in enumerate(("static", "pedestrian", "vehicle")):
                if prof != "static" and city.AREAS[area]["env"] != "urban":
                    continue
                study = "city" if prof == "static" else "city_moving"
                group = area if prof == "static" else f"{area} {prof}"
                pols = CITY_POLICIES if prof == "static" else MOBILITY_POLICIES
                for u in range(args.ues):
                    tasks.append({**base, "study": study, "group": group, "scenario": sc, "profile": prof,
                                  "area": area, "ue": u, "site": area, "lat": None, "lon": None,
                                  "sky_seed": [args.seed, 181 + 10 * a + i, u],
                                  "ctx_seed": 1_000_000 + 100_000 * a + 10_000 * i + u, "run_seed": 1000 + u,
                                  "policies": pols})
    ues = drop_ues(args.ues, np.random.default_rng(args.seed + 51))
    for sc in SCENARIOS:
        add("lucb", sc, sc, "static", ues, 151, 700_000, LUCB_POLICIES)
    ues = drop_ues(args.ues, np.random.default_rng(args.seed + 61))
    add("sensitivity", "urban", "urban_canyon", "static", ues, 161, 800_000, SENS_POLICIES)
    return tasks


def runtime_probe(args):
    """Wall time per EPHEMO decision step and peak memory of one step (single process, this machine)."""
    import platform
    from ephemo6g import EphemoPolicy
    cfg, tracks = _tracks(args.duration, 300.0, args.seed)
    out = {"python": platform.python_version(), "machine": platform.processor() or platform.machine()}
    for sc in ("open", "urban_canyon"):
        times, n_cands = [], []
        for u, (_, lat, lon) in enumerate(drop_ues(3, np.random.default_rng(args.seed + 71))):
            sky = make_skyline(sc, np.random.default_rng([args.seed, 171, u]))
            ctx = build_ue_context(WalkerDelta(), cfg, LINKS["S"], sky, lat, lon, *tracks, seed=900_000 + u)
            pol = EphemoPolicy()
            ctx.reset_run(1)
            pol.reset(ctx)
            serving = ctx.reestablish(0)
            ctx.serving = serving
            for k in range(1, min(cfg.n_steps, 1200)):
                if serving < 0 or not ctx.visible[k, serving]:
                    serving = ctx.reestablish(k)
                    ctx.serving = serving
                    pol.notify_serving(k, serving)
                    continue
                t0 = time.perf_counter()
                tgt = pol.step(k, serving)
                times.append(time.perf_counter() - t0)
                n_cands.append(int(ctx.eph_visible[k].sum()))
                if tgt is not None and tgt >= 0:
                    serving = tgt
                    ctx.serving = serving
                    pol.notify_serving(k, serving)
        tracemalloc.start()
        pol.step(k, serving) if serving >= 0 else None
        _, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        h = len(pol.h_steps)
        out[sc] = {"steps": len(times), "mean_ms": 1e3 * float(np.mean(times)),
                   "p99_ms": 1e3 * float(np.percentile(times, 99)),
                   "visible_sats_mean": float(np.mean(n_cands)), "horizon_samples": h,
                   "link_evaluations_per_step": float(h * np.mean(n_cands)),
                   "peak_step_memory_kb": peak / 1024.0, "model_bytes": int(pol.model.memory_bytes)}
    return out


def aggregate(results, args, out_dir):
    flat = []
    for res in results:
        for r in res["rows"]:
            flat.append({**{k: res[k] for k in ("study", "group", "scenario", "profile", "ue", "site")}, **r})
    keys = ["study", "group", "scenario", "profile", "ue", "site", "label", *KPIS, "interval_miss_pct", "final_z",
            "turns", "distance_km", "horizon_median_deg"]
    with open(os.path.join(out_dir, "extensions_per_ue.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=keys, extrasaction="ignore")
        w.writeheader()
        w.writerows(flat)

    def sel(**kw):
        return [r for r in flat if all(r[k] == v for k, v in kw.items())]

    stat_keys = KPIS + ["interval_miss_pct"]
    agg = {"meta": {"ues": args.ues, "mobility_ues": args.mob_ues, "duration_s": args.duration, "seed": args.seed}}
    studies = [s for s in ("mobility", "city", "city_moving", "lucb", "sensitivity") if any(r["study"] == s for r in flat)]
    for study in studies:
        agg[study] = {}
        for g in dict.fromkeys(r["group"] for r in flat if r["study"] == study):
            labels = list(dict.fromkeys(r["label"] for r in sel(study=study, group=g)))
            agg[study][g] = {lab: {k: mean_ci([r.get(k, np.nan) for r in sel(study=study, group=g, label=lab)])
                                   for k in stat_keys} for lab in labels}
            ref = "EPHEMO" if "EPHEMO" in labels else labels[0]
            ep = sorted(sel(study=study, group=g, label=ref), key=lambda r: r["ue"])
            rng = np.random.default_rng([args.seed, zlib.crc32(f"{study}/{g}".encode())])  # per-group bootstrap
            agg[study][g]["_paired_vs_" + ref] = {
                b: {k: paired([r[k] for r in ep], [r[k] for r in sorted(sel(study=study, group=g, label=b),
                                                                         key=lambda r: r["ue"])], rng)
                    for k in ("rlf_per_min", "meas_energy_mj_per_min", "neighbour_meas_per_s",
                              "rel_energy_light_per_min")}
                for b in labels if b != ref}
            if study == "city":
                agg[study][g]["_horizon_median_deg"] = mean_ci([r["horizon_median_deg"] for r in ep])
            if study in ("mobility", "city_moving"):
                agg[study][g]["_track"] = {"turns_mean": float(np.mean([r["turns"] for r in ep])),
                                           "distance_km": float(ep[0]["distance_km"])}
    agg["runtime"] = runtime_probe(args)
    with open(os.path.join(out_dir, "extensions.json"), "w") as fh:
        json.dump(agg, fh, indent=1)
    return agg


def write_md(agg, out_dir):
    L = ["# EPHEMO-6G extension studies (auto-generated by scripts/run_extensions.py)", "",
         f"{agg['meta']['mobility_ues']} UEs per group in the mobility study, {agg['meta']['ues']} in the others; "
         f"{agg['meta']['duration_s']:.0f} s each, S-band handheld, "
         f"seed {agg['meta']['seed']}. Values: mean +/- 95% CI across UEs.", ""]
    show = ["rlf_per_min", "handovers_per_min", "neighbour_meas_per_s", "meas_energy_mj_per_min",
            "rel_energy_light_per_min", "gap_load_pct", "interval_miss_pct"]
    for study in [s for s in ("mobility", "city", "city_moving", "lucb", "sensitivity") if s in agg]:
        for g, d in agg[study].items():
            L += [f"## {study}: {g}", "", "| Policy | " + " | ".join(show) + " |", "|---" * (len(show) + 1) + "|"]
            for lab, v in d.items():
                if lab.startswith("_"):
                    continue
                L.append(f"| {lab} | " + " | ".join(f"{v[k][0]:.3f} +/- {v[k][1]:.3f}" for k in show) + " |")
            for key, pv in d.items():
                if key.startswith("_paired"):
                    L += ["", f"Paired {key[8:]} (EPHEMO minus baseline, bootstrap 95% CI, Wilcoxon p):", ""]
                    for b, ks in pv.items():
                        L.append(f"- {b}: " + "; ".join(
                            f"{k} {x['mean']:+.3f} [{x['ci_lo']:+.3f}, {x['ci_hi']:+.3f}] p={x['p']:.2g}"
                            for k, x in ks.items()))
            if "_track" in d:
                L += ["", f"Track: {d['_track']['distance_km']:.1f} km, {d['_track']['turns_mean']:.1f} turns "
                      "(heading changes of 45 degrees or more) on average."]
            if "_horizon_median_deg" in d:
                L += ["", f"Median skyline elevation (LiDAR): {d['_horizon_median_deg'][0]:.1f} deg on average."]
            L.append("")
    L += ["## Runtime of one EPHEMO decision step (Python reference implementation)", "",
          "```", json.dumps(agg["runtime"], indent=1), "```", ""]
    with open(os.path.join(out_dir, "extensions_summary.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(L))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--quick", action="store_true")
    ap.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) - 2))
    ap.add_argument("--seed", type=int, default=2026)
    ap.add_argument("--no-city", dest="city", action="store_false", help="skip the real-city studies")
    args = ap.parse_args()
    args.ues, args.mob_ues, args.duration = (3, 3, 300.0) if args.quick else (40, 100, 1800.0)
    if args.city and not os.path.exists(os.path.join(CITY_DIR, "manifest.json")):
        sys.exit("data/city is missing: run scripts/fetch_city.py first, or pass --no-city")
    root = os.path.join(os.path.dirname(__file__), "..")
    out_dir = os.path.join(root, "results")
    os.makedirs(out_dir, exist_ok=True)
    tasks = build_tasks(args)
    print(f"{len(tasks)} UE tasks on {args.workers} workers")
    t0 = time.time()
    results = []
    with ProcessPoolExecutor(max_workers=args.workers) as ex:
        for i, r in enumerate(ex.map(run_task, tasks, chunksize=1)):
            results.append(r)
            if (i + 1) % 20 == 0:
                print(f"  {i + 1}/{len(tasks)} done, {time.time() - t0:.0f} s", flush=True)
    agg = aggregate(results, args, out_dir)
    write_md(agg, out_dir)
    print(f"done in {time.time() - t0:.0f} s -> results/extensions.json, extensions_summary.md")


if __name__ == "__main__":
    main()
