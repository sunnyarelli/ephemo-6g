# Copyright (c) 2026 Sunny Arelli
# Author: Sunny Arelli
# SPDX-License-Identifier: Apache-2.0
"""Service-time baseline (SVC-T) at several thresholds on the stored test UEs of the moving-UE and
real-city studies (scripts/run_extensions.py), the urban Pareto study and the ephemeris-error sweep
(scripts/run_experiments.py). Results are paired with the stored per-UE rows of those studies.

Usage: python scripts/run_svct_extended.py [mobility|city|tle|pareto|sweep ...] [--workers N]
Outputs: results/svct_extended.json (merged across calls).
"""
from __future__ import annotations
import argparse, json, os, sys
from concurrent.futures import ProcessPoolExecutor
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE); sys.path.insert(0, os.path.join(HERE, ".."))
import run_experiments as RE  # noqa: E402
import run_extensions as RX  # noqa: E402
from ephemo6g import ServiceTimePolicy  # noqa: E402

KPIS = ["rlf_per_min", "meas_energy_mj_per_min", "handovers_per_min", "ping_pong_pct"]
THRESH = [30.0, 60.0, 90.0, 120.0]


def run_tle(t):
    import run_tle_validation as TV
    from ephemo6g import LinkBudget, build_ue_context, make_skyline, run_policy
    cfg, truth, true_pos, eph_pos = TV._tracks(t["shell"], t["mode"], t["duration"], t["track_seed"])
    sky = make_skyline(t["scenario"], np.random.default_rng(t["sky_seed"]))
    ctx = build_ue_context(truth, cfg, LinkBudget(), sky, t["lat"], t["lon"], true_pos, eph_pos, seed=t["ctx_seed"])
    m = run_policy(ctx, ServiceTimePolicy(), seed=t["run_seed"])
    return {"study": "tle", "group": f"{t['shell']}/{t['mode']}", "scenario": t["scenario"], "ue": t["ue"],
            "rows": {"SVC-T|T=60s": {k: float(m[k]) for k in KPIS}}}


def run(t):
    if t.get("study") == "tle":
        return run_tle(t)
    pols = [(f"SVC-T|T={th:g}s", ("SVCT", {"serving_threshold_s": th, **t["kw"]})) for th in t["thresholds"]]
    t = {**t, "policies": pols}
    RX.CLASSES["SVCT"] = ServiceTimePolicy
    RE.CLASSES["SVCT"] = ServiceTimePolicy
    if t["study"] in ("mobility", "city", "city_moving"):
        res = RX.run_task(t)
    else:
        res = RE.run_task(t)
    return {k: res[k] for k in ("study", "group", "scenario", "ue")} | {
        "rows": {r["label"]: {k: r[k] for k in KPIS} for r in res["rows"]}}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("studies", nargs="*", default=["mobility", "pareto", "sweep"])
    ap.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) - 1))
    a = ap.parse_args()
    args = argparse.Namespace(ues=40, ka_ues=40, sweep_ues=40, mob_ues=100, duration=1800.0, seed=2026, city=False)
    tasks = []
    if "mobility" in a.studies:
        for t in RX.build_tasks(args):
            if t["study"] == "mobility":
                tasks.append({**t, "thresholds": THRESH, "kw": {"heading_relative": True}})
    if "city" in a.studies:
        cargs = argparse.Namespace(**{**vars(args), "city": True})
        for t in RX.build_tasks(cargs):
            if t["study"] in ("city", "city_moving"):
                kw = {"heading_relative": True} if t["study"] == "city_moving" else {}
                tasks.append({**t, "thresholds": [60.0], "kw": kw})
    if "tle" in a.studies:
        import run_tle_validation as TV
        targs = argparse.Namespace(ues=40, shells=["starlink_low", "starlink_53", "oneweb"], duration=1800.0, seed=2026)
        for t in TV.build_tasks(targs):
            if t["mode"] == "measured" and t["scenario"] == "urban_canyon":
                tasks.append({**t, "study": "tle"})
    if "pareto" in a.studies or "sweep" in a.studies:
        for t in RE.build_tasks(argparse.Namespace(ues=100, ka_ues=40, sweep_ues=40, duration=1800.0, seed=2026)):
            if t["study"] in a.studies:
                tasks.append({**t, "thresholds": THRESH if t["study"] == "pareto" else [60.0], "kw": {},
                              "keep_sinr": False, "keep_residuals": False, "keep_model": False})
    with ProcessPoolExecutor(a.workers) as ex:
        res = list(ex.map(run, tasks, chunksize=2))
    path = os.path.join(HERE, "..", "results", "svct_extended.json")
    old = json.load(open(path)) if os.path.exists(path) else []
    drop = set(a.studies) | ({"city_moving"} if "city" in a.studies else set())
    keep = [r for r in old if r["study"] not in drop]
    json.dump(keep + res, open(path, "w"))
    print(len(res), "tasks")


if __name__ == "__main__":
    main()
