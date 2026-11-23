# Copyright (c) 2026 Sunny Arelli
# Author: Sunny Arelli
# SPDX-License-Identifier: Apache-2.0
"""Straightforward combinations of service-time gating with uncertainty, and a service-time window for
EPHEMO, on the stored UEs of the main study (open sky, suburban, urban canyon), the real-constellation and the moving real-city
studies. Results are paired with the stored per-UE rows of those studies.

Policies:
  SVC-U-pess  service-time gating on learned pessimistic dwells (serving and neighbours)
  SVC-U-opt   pessimistic dwell for the serving satellite, optimistic dwell for neighbours
  EPHEMO-S    EPHEMO with its planning window opened by ephemeris service time and neighbours with
              under 60 s of service time skipped

Usage: python scripts/run_obvious_check.py [main|tle|city ...] [--workers N] [--ues N]
Outputs: results/obvious_check.json (merged across calls).
"""
from __future__ import annotations
import argparse, json, os, sys
from concurrent.futures import ProcessPoolExecutor
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE); sys.path.insert(0, os.path.join(HERE, ".."))
import run_experiments as RE  # noqa: E402
from ephemo6g import ServiceTimePolicy, EphemoPolicy  # noqa: E402

KPIS = ["rlf_per_min", "meas_energy_mj_per_min", "handovers_per_min", "ping_pong_pct"]


def policies(heading=False):
    kw = {"heading_relative": True} if heading else {}
    return {"SVC-U-pess": lambda: ServiceTimePolicy(bounds="pess", **kw),
            "SVC-U-opt": lambda: ServiceTimePolicy(bounds="opt", **kw),
            "EPHEMO-S": lambda: EphemoPolicy(window_by_service_time=True, neighbour_min_service_s=60.0, **kw)}


def _run_all(ctx, seed, heading=False):
    from ephemo6g import run_policy
    return {lab: {k: float(m[k]) for k in KPIS}
            for lab, f in policies(heading).items() for m in [run_policy(ctx, f(), seed=seed)]}


def run_main(t):
    cfg, tr = RE._tracks(t["duration"], t["eph_err"], t["track_seed"])
    sky = RE.make_skyline(t["scenario"], np.random.default_rng(t["sky_seed"]))
    ctx = RE.build_ue_context(RE.WalkerDelta(), cfg, RE.LINKS[t["link"]], sky, t["lat"], t["lon"], *tr, seed=t["ctx_seed"])
    return {"study": "main", "group": t["scenario"], "ue": t["ue"], "rows": _run_all(ctx, t["run_seed"])}


def run_tle(t):
    import run_tle_validation as TV
    from ephemo6g import LinkBudget, build_ue_context, make_skyline
    cfg, truth, true_pos, eph_pos = TV._tracks(t["shell"], t["mode"], t["duration"], t["track_seed"])
    sky = make_skyline(t["scenario"], np.random.default_rng(t["sky_seed"]))
    ctx = build_ue_context(truth, cfg, LinkBudget(), sky, t["lat"], t["lon"], true_pos, eph_pos, seed=t["ctx_seed"])
    return {"study": "tle", "group": t["shell"], "ue": t["ue"], "rows": _run_all(ctx, t["run_seed"])}


def run_city(t):
    import run_extensions as RX
    RX.CLASSES["SVCU"] = ServiceTimePolicy
    RX.CLASSES["EPH"] = EphemoPolicy
    t = {**t, "policies": [("SVC-U-pess", ("SVCU", {"bounds": "pess", "heading_relative": True})),
                           ("SVC-U-opt", ("SVCU", {"bounds": "opt", "heading_relative": True})),
                           ("EPHEMO-S", ("EPH", {"window_by_service_time": True, "neighbour_min_service_s": 60.0,
                                                 "heading_relative": True}))]}
    res = RX.run_task(t)
    return {"study": "city_moving", "group": res["group"], "ue": res["ue"],
            "rows": {r["label"]: {k: r[k] for k in KPIS} for r in res["rows"]}}


def run(t):
    return {"main": run_main, "tle": run_tle, "city": run_city}[t["_kind"]](t)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("studies", nargs="*", default=["main", "tle", "city"])
    ap.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) - 1))
    ap.add_argument("--ues", type=int, default=None, help="limit UEs per group (smoke test)")
    a = ap.parse_args()
    tasks = []
    if "main" in a.studies:
        for t in RE.build_tasks(argparse.Namespace(ues=100, ka_ues=40, sweep_ues=40, duration=1800.0, seed=2026)):
            if t["study"] == "main":
                tasks.append({**t, "_kind": "main"})
    if "tle" in a.studies:
        import run_tle_validation as TV
        for t in TV.build_tasks(argparse.Namespace(ues=40, shells=["starlink_53", "oneweb"], duration=1800.0, seed=2026)):
            if t["mode"] == "measured" and t["scenario"] == "urban_canyon":
                tasks.append({**t, "_kind": "tle"})
    if "city" in a.studies:
        import run_extensions as RX
        cargs = argparse.Namespace(ues=40, ka_ues=40, sweep_ues=40, mob_ues=100, duration=1800.0, seed=2026, city=True)
        for t in RX.build_tasks(cargs):
            if t["study"] == "city_moving":
                tasks.append({**t, "_kind": "city"})
    if a.ues is not None:
        seen = {}
        tasks = [t for t in tasks if seen.setdefault((t["_kind"], t.get("scenario"), t.get("shell"), t.get("group")), []).append(1) or
                 len(seen[(t["_kind"], t.get("scenario"), t.get("shell"), t.get("group"))]) <= a.ues]
    with ProcessPoolExecutor(a.workers) as ex:
        res = list(ex.map(run, tasks, chunksize=1))
    path = os.path.join(HERE, "..", "results", "obvious_check.json")
    old = json.load(open(path)) if os.path.exists(path) else []
    drop = {"main": "main", "tle": "tle", "city": "city_moving"}
    keep = [r for r in old if r["study"] not in {drop[s] for s in a.studies}]
    json.dump(keep + res, open(path, "w"))
    print(len(res), "tasks")


if __name__ == "__main__":
    main()
