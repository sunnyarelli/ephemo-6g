# Copyright (c) 2026 Sunny Arelli
# Author: Sunny Arelli
# SPDX-License-Identifier: Apache-2.0

"""Reproduce every number and figure of the EPHEMO-6G papers (6G LEO NTN mobility).

Usage:
    python scripts/run_experiments.py               # full run (~30 min on 12 cores)
    python scripts/run_experiments.py --quick       # smoke run for CI
    python scripts/run_experiments.py --workers 4   # limit parallelism

Studies (all seeded, all reproducible):
    main         S-band handheld, 3 environments x 100 UEs x 30 min, 7 policies
    ka           Ka-band VSAT-class terminal, 3 environments x 40 UEs (link-budget sensitivity)
    sweep        ephemeris along-track error 100 m .. 20 km (urban canyon)
    ablation     EPHEMO components (urban canyon)
    pareto       measurement cost vs. reliability for every fixed schedule (urban canyon)
    calibration  interval miss rate, fixed z vs. online calibration (3 environments)

Outputs go to ``results/`` (CSV, JSON, Markdown summary) and ``figures/`` (PNG + PDF).
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from ephemo6g import (KA_BAND_VSAT, SCENARIOS, A3Policy, CHOTimePolicy, EphemoPolicy, LCBCHOPolicy,  # noqa: E402
                      LinkBudget, PlannedHOPolicy, PredTopKPolicy, SimConfig, WalkerDelta, build_ue_context,
                      constellation_tracks, make_skyline, run_policy)

# UK sites (lat, lon) -- UEs are dropped within +-0.3 deg of each.
SITES = {"London": (51.51, -0.13), "Manchester": (53.48, -2.24), "Edinburgh": (55.95, -3.19),
         "Cardiff": (51.48, -3.18), "Belfast": (54.60, -5.93)}

POLICY_ORDER = ["A3", "CHO-T", "LCB-CHO", "PLAN", "PRED-K", "EPHEMO", "EPHEMO-A"]
BASELINES = ["A3", "CHO-T", "LCB-CHO", "PLAN", "PRED-K"]
# Validated categorical slots 1-7 (fixed order, never cycled); markers give a second encoding.
COLORS = {"A3": "#2a78d6", "CHO-T": "#eb6834", "PRED-K": "#1baf7a", "EPHEMO": "#eda100",
          "EPHEMO-A": "#e87ba4", "LCB-CHO": "#008300", "PLAN": "#6250d6"}
MARKERS = {"A3": "o", "CHO-T": "v", "LCB-CHO": "D", "PLAN": "P", "PRED-K": "s", "EPHEMO": "*", "EPHEMO-A": "^"}
HATCH = {"A3": "", "CHO-T": "", "LCB-CHO": "//", "PLAN": "\\\\", "PRED-K": "", "EPHEMO": "", "EPHEMO-A": ".."}

SPECS = {
    "A3": ("A3", {}), "CHO-T": ("CHO-T", {}), "LCB-CHO": ("LCB-CHO", {}), "PLAN": ("PLAN", {}),
    "PRED-K": ("PRED-K", {}), "EPHEMO": ("EPHEMO", {}),
    "EPHEMO-A": ("EPHEMO", {"adaptive": True, "target_miss": 0.1}),
}
CLASSES = {"A3": A3Policy, "CHO-T": CHOTimePolicy, "LCB-CHO": LCBCHOPolicy, "PLAN": PlannedHOPolicy,
           "PRED-K": PredTopKPolicy, "EPHEMO": EphemoPolicy}
LINKS = {"S": LinkBudget(), "Ka": KA_BAND_VSAT}

KPIS = ["rlf_per_min", "outage_pct", "handovers_per_min", "ping_pong_pct", "mean_sinr_db",
        "measurements_per_s", "neighbour_meas_per_s", "intra_meas_per_s", "inter_meas_per_s",
        "meas_energy_mj_per_min", "gap_interruption_pct", "gap_load_pct", "battery_pct_per_day",
        "meas_occasions_per_s", "rel_energy_light_per_min", "rel_energy_deep_per_min"]
KPI_LABELS = {"rlf_per_min": "RLF + HO failures / min", "outage_pct": "Outage [% of time]",
              "handovers_per_min": "Handovers / min", "ping_pong_pct": "Ping-pong [% of HOs]",
              "mean_sinr_db": "Mean serving SINR [dB]", "measurements_per_s": "All measurements / s",
              "neighbour_meas_per_s": "Neighbour measurements / s",
              "intra_meas_per_s": "Intra-freq. nbr meas. / s", "inter_meas_per_s": "Inter-freq. nbr meas. / s",
              "meas_energy_mj_per_min": "Nbr meas. energy [mJ/min]",
              "gap_interruption_pct": "Gap interruption [% time]", "gap_load_pct": "Gap load [% of MGRP]",
              "battery_pct_per_day": "Battery [%/day]", "meas_occasions_per_s": "Meas. occasions / s",
              "rel_energy_light_per_min": "TR 38.840 energy, light sleep [unit s/min]",
              "rel_energy_deep_per_min": "TR 38.840 energy, deep sleep [unit s/min]"}


# --------------------------------------------------------------------------- worker side

_TRACKS: dict = {}


def _tracks(duration, eph_err, seed):
    key = (duration, eph_err, seed)
    if key not in _TRACKS:
        if len(_TRACKS) >= 2:
            _TRACKS.pop(next(iter(_TRACKS)))
        cfg = SimConfig(duration_s=duration, eph_pos_error_m=eph_err)
        _TRACKS[key] = (cfg, constellation_tracks(WalkerDelta(), cfg, np.random.default_rng(seed)))
    return _TRACKS[key]


def make_policy(spec):
    name, kw = spec
    return CLASSES[name](**kw)


def run_task(t):
    """Build one UE's 6G NTN environment and play every requested policy against it."""
    cfg, tracks = _tracks(t["duration"], t["eph_err"], t["track_seed"])
    sky = make_skyline(t["scenario"], np.random.default_rng(t["sky_seed"]))
    ctx = build_ue_context(WalkerDelta(), cfg, LINKS[t["link"]], sky, t["lat"], t["lon"], *tracks,
                           seed=t["ctx_seed"])
    rows = []
    for label, spec in t["policies"]:
        pol = make_policy(spec)
        m = run_policy(ctx, pol, seed=t["run_seed"])
        row = {k: v for k, v in m.items() if isinstance(v, (int, float, str, np.floating, np.integer))}
        row = {k: (float(v) if not isinstance(v, str) else v) for k, v in row.items()}
        row["label"] = label
        if t.get("keep_sinr"):
            row["served_sinr"] = m["served_sinr"][::4].astype(np.float32)
        if t.get("keep_residuals") and label == "EPHEMO":
            res = [ctx.delay_doppler_error(k, tgt) for k, _, tgt in m["ho_events"]]
            row["delay_us"] = [d * 1e6 for d, _ in res]
            row["doppler_hz"] = [f for _, f in res]
        if t.get("keep_model") and label == "EPHEMO":
            row["model"] = (pol.model.mean_array_db(), pol.model.std_array_db(), sky.mask_deg,
                            pol.model.memory_bytes)
        rows.append(row)
    meta = {k: t[k] for k in ("study", "group", "scenario", "ue", "site", "link", "eph_err")}
    return {**meta, "rows": rows}


# --------------------------------------------------------------------------- task construction

def drop_ues(n, rng):
    names = list(SITES)
    out = []
    for i in range(n):
        site = names[i % len(names)]
        lat, lon = SITES[site]
        out.append((site, lat + rng.uniform(-0.3, 0.3), lon + rng.uniform(-0.3, 0.3)))
    return out


def build_tasks(args):
    tasks = []
    base = {"duration": args.duration, "eph_err": 300.0, "track_seed": args.seed, "link": "S"}

    def add(study, group, sc, ues, sky_tag, ctx_base, policies, **extra):
        for u, (site, lat, lon) in enumerate(ues):
            t = {**base, "study": study, "group": group, "scenario": sc, "ue": u, "site": site,
                 "lat": lat, "lon": lon, "sky_seed": [args.seed, sky_tag, u, SCENARIOS.index(sc)],
                 "ctx_seed": ctx_base + 10_000 * SCENARIOS.index(sc) + u, "run_seed": 1000 + u,
                 "policies": policies}
            t.update(extra)
            if study == "main" and u == 0:
                t["keep_model"] = sc == "urban_canyon"
            tasks.append(t)

    main_pols = [(p, SPECS[p]) for p in POLICY_ORDER]
    ues = drop_ues(args.ues, np.random.default_rng(args.seed))
    for sc in SCENARIOS:
        add("main", "S", sc, ues, 1, 0, main_pols, keep_sinr=True, keep_residuals=True)

    ka_ues = drop_ues(args.ka_ues, np.random.default_rng(args.seed + 3))
    for sc in SCENARIOS:
        add("ka", "Ka", sc, ka_ues, 3, 100_000, main_pols, link="Ka")

    sweep_pols = [(p, SPECS[p]) for p in ["CHO-T", "LCB-CHO", "PLAN", "PRED-K", "EPHEMO"]]
    sweep_ues = drop_ues(args.sweep_ues, np.random.default_rng(args.seed + 7))
    for err in [100.0, 1000.0, 5000.0, 20000.0]:
        add("sweep", err, "urban_canyon", sweep_ues, 99, 200_000, sweep_pols, eph_err=err)

    variants = [
        ("EPHEMO (full)", ("EPHEMO", {})),
        ("point prediction (z=0)", ("EPHEMO", {"z": 0.0})),
        ("no confidence-bound pruning", ("EPHEMO", {"pruning": False})),
        ("no planning window", ("EPHEMO", {"planning_window": False})),
        ("no residual learning", ("EPHEMO", {"learning": False})),
        ("no column prior", ("EPHEMO", {"model_kwargs": {"column_prior": False}})),
        ("PRED-K (fixed top-K schedule)", ("PRED-K", {})),
    ]
    abl_ues = drop_ues(args.sweep_ues, np.random.default_rng(args.seed + 13))
    add("ablation", "urban", "urban_canyon", abl_ues, 77, 300_000, variants)

    par = []
    for k in [1, 2, 3, 5]:
        for period in [2.5, 5.0, 10.0, 20.0]:
            par.append((f"PRED-K|K={k}, T={period:g}s", ("PRED-K", {"top_k": k, "explore_period_s": period})))
    for z in [0.5, 1.0, 1.5, 2.0, 3.0]:
        par.append((f"EPHEMO|z={z:g}", ("EPHEMO", {"z": z})))
    for a in [0.05, 0.1, 0.2, 0.3]:
        par.append((f"EPHEMO-A|alpha={a:g}", ("EPHEMO", {"adaptive": True, "target_miss": a})))
    par += [("LCB-CHO|default", SPECS["LCB-CHO"]), ("PLAN|default", SPECS["PLAN"])]
    par_ues = drop_ues(args.sweep_ues, np.random.default_rng(args.seed + 21))
    add("pareto", "urban", "urban_canyon", par_ues, 55, 400_000, par)

    cal_ues = drop_ues(args.sweep_ues, np.random.default_rng(args.seed + 33))
    for sc in SCENARIOS:
        add("calibration", sc, sc, cal_ues, 66, 500_000, [("EPHEMO", SPECS["EPHEMO"]),
                                                          ("EPHEMO-A", SPECS["EPHEMO-A"])])
    # Group tasks that share ephemeris tracks so each worker builds them as rarely as possible.
    tasks.sort(key=lambda t: (t["eph_err"] != 300.0, t["eph_err"]))
    return tasks


# --------------------------------------------------------------------------- statistics

def mean_ci(x):
    x = np.asarray(x, float)
    x = x[np.isfinite(x)]
    if x.size == 0:
        return float("nan"), float("nan")
    half = 1.96 * x.std(ddof=1) / np.sqrt(x.size) if x.size > 1 else 0.0
    return float(x.mean()), float(half)


def paired(a, b, rng, n_boot=5000):
    """Mean of a - b with a paired bootstrap 95% CI and a Wilcoxon signed-rank p-value."""
    d = np.asarray(a, float) - np.asarray(b, float)
    d = d[np.isfinite(d)]
    idx = rng.integers(0, d.size, size=(n_boot, d.size))
    boots = d[idx].mean(axis=1)
    lo, hi = np.percentile(boots, [2.5, 97.5])
    try:
        from scipy.stats import wilcoxon
        p = float(wilcoxon(d, zero_method="zsplit").pvalue) if np.any(d != 0) else 1.0
    except ImportError:  # scipy is optional; the bootstrap CI is always reported
        p = float("nan")
    return {"mean": float(d.mean()), "ci_lo": float(lo), "ci_hi": float(hi), "p": p}


def by(rows, **sel):
    return [r for r in rows if all(r[k] == v for k, v in sel.items())]


# --------------------------------------------------------------------------- aggregation

def aggregate(results, args, out_dir):
    flat = []
    for res in results:
        for r in res["rows"]:
            flat.append({**{k: res[k] for k in ("study", "group", "scenario", "ue", "site", "link", "eph_err")},
                         **{k: v for k, v in r.items() if k not in ("served_sinr", "delay_us", "doppler_hz", "model")}})
    with open(os.path.join(out_dir, "metrics_per_ue.csv"), "w", newline="") as f:
        keys = ["study", "group", "scenario", "ue", "site", "link", "eph_err", "label", *KPIS,
                "interval_miss_pct", "final_z"]
        w = csv.DictWriter(f, fieldnames=keys, extrasaction="ignore")
        w.writeheader()
        w.writerows(flat)

    agg = {"meta": {"ues": args.ues, "ka_ues": args.ka_ues, "sweep_ues": args.sweep_ues,
                    "duration_s": args.duration, "seed": args.seed}}
    for study in ("main", "ka"):
        agg[study] = {sc: {p: {k: mean_ci([r.get(k, np.nan) for r in by(flat, study=study, scenario=sc, label=p)])
                               for k in KPIS + ["interval_miss_pct", "final_z"]}
                           for p in POLICY_ORDER} for sc in SCENARIOS}

    rng = np.random.default_rng(args.seed)
    agg["paired"] = {}
    for study in ("main", "ka"):
        agg["paired"][study] = {}
        for sc in SCENARIOS:
            ep = sorted(by(flat, study=study, scenario=sc, label="EPHEMO"), key=lambda r: r["ue"])
            agg["paired"][study][sc] = {}
            for b in BASELINES:
                br = sorted(by(flat, study=study, scenario=sc, label=b), key=lambda r: r["ue"])
                agg["paired"][study][sc][b] = {
                    k: paired([r[k] for r in ep], [r[k] for r in br], rng)
                    for k in ("rlf_per_min", "outage_pct", "neighbour_meas_per_s", "meas_energy_mj_per_min",
                              "mean_sinr_db")}

    agg["sweep"] = {}
    for err in sorted({r["eph_err"] for r in flat if r["study"] == "sweep"}):
        agg["sweep"][str(int(err))] = {p: {k: mean_ci([r[k] for r in by(flat, study="sweep", eph_err=err, label=p)])
                                           for k in ("rlf_per_min", "neighbour_meas_per_s")}
                                       for p in ["CHO-T", "LCB-CHO", "PLAN", "PRED-K", "EPHEMO"]}

    abl_keys = ["rlf_per_min", "outage_pct", "handovers_per_min", "mean_sinr_db", "neighbour_meas_per_s",
                "meas_energy_mj_per_min"]
    labels = list(dict.fromkeys(r["label"] for r in flat if r["study"] == "ablation"))
    agg["ablation"] = {v: {k: mean_ci([r[k] for r in by(flat, study="ablation", label=v)]) for k in abl_keys}
                       for v in labels}

    par = {}
    for r in flat:
        if r["study"] != "pareto":
            continue
        fam, name = r["label"].split("|")
        par.setdefault(fam, {}).setdefault(name, []).append(r)
    agg["pareto"] = {fam: {name: {k: mean_ci([r[k] for r in rs])
                                  for k in ("neighbour_meas_per_s", "rlf_per_min", "outage_pct",
                                            "meas_energy_mj_per_min")}
                           for name, rs in d.items()} for fam, d in par.items()}
    ep = [(v["neighbour_meas_per_s"][0], v["rlf_per_min"][0]) for v in agg["pareto"]["EPHEMO"].values()]

    def dominated(r):
        m1, f1 = r["neighbour_meas_per_s"][0], r["rlf_per_min"][0]
        return any(m2 <= m1 and f2 <= f1 and (m2 < m1 or f2 < f1) for m2, f2 in ep)

    agg["pareto_dominance"] = {fam: {"points": len(agg["pareto"][fam]),
                                     "dominated_by_ephemo": int(sum(dominated(r) for r in agg["pareto"][fam].values()))}
                               for fam in ("PRED-K", "LCB-CHO", "PLAN")}

    agg["calibration"] = {sc: {p: {k: mean_ci([r[k] for r in by(flat, study="calibration", scenario=sc, label=p)])
                                   for k in ("interval_miss_pct", "final_z", "neighbour_meas_per_s", "rlf_per_min",
                                             "meas_energy_mj_per_min")}
                               for p in ("EPHEMO", "EPHEMO-A")} for sc in SCENARIOS}

    # Second energy model (TR 38.840 relative power with sleep exits), separate RNG so that the
    # bootstrap draws of every result above are unchanged.
    rng_e = np.random.default_rng(args.seed + 1)
    ekeys = ("meas_energy_mj_per_min", "meas_occasions_per_s", "rel_energy_light_per_min", "rel_energy_deep_per_min")
    agg["energy_models"] = {}
    for sc in SCENARIOS:
        ep = sorted(by(flat, study="main", scenario=sc, label="EPHEMO"), key=lambda r: r["ue"])
        pk = sorted(by(flat, study="main", scenario=sc, label="PRED-K"), key=lambda r: r["ue"])
        agg["energy_models"][sc] = {
            "paired_vs_PRED-K": {k: paired([r[k] for r in ep], [r[k] for r in pk], rng_e) for k in ekeys},
            # energy if an inter-frequency sample costs r times an intra-frequency one (absolute model: r = 3)
            "ratio": {str(r): {p: mean_ci([x["intra_meas_per_s"] + r * x["inter_meas_per_s"]
                                           for x in by(flat, study="main", scenario=sc, label=p)])
                               for p in POLICY_ORDER} for r in (1, 3, 10)}}

    delay, doppler, sinr, model = [], [], {}, None
    for res in results:
        if res["study"] != "main":
            continue
        for r in res["rows"]:
            delay += r.get("delay_us", [])
            doppler += r.get("doppler_hz", [])
            if "served_sinr" in r:
                sinr.setdefault((res["scenario"], r["label"]), []).append(r["served_sinr"])
            if "model" in r and model is None:
                model = r["model"]
    d, f = np.asarray(delay), np.asarray(doppler)
    agg["residuals"] = {"handovers": int(d.size),
                        "delay_us_median": float(np.median(d)) if d.size else float("nan"),
                        "delay_us_p99": float(np.percentile(d, 99)) if d.size else float("nan"),
                        "doppler_hz_median": float(np.median(f)) if f.size else float("nan"),
                        "doppler_hz_p99": float(np.percentile(f, 99)) if f.size else float("nan")}
    agg["model_bytes"] = int(model[3]) if model else 0
    with open(os.path.join(out_dir, "aggregate.json"), "w") as fh:
        json.dump(agg, fh, indent=1)
    figdata = {"delay_us": d, "doppler_hz": f}
    for (sc, p), arrs in sinr.items():
        if sc == "urban_canyon":
            figdata[f"sinr|{p}"] = np.concatenate(arrs)
    if model is not None:
        figdata.update(model_mean=model[0], model_std=model[1], model_mask=model[2], model_bytes=model[3])
    np.savez_compressed(os.path.join(out_dir, "figdata.npz"), **figdata)
    return agg, sinr, model, (d, f)


# --------------------------------------------------------------------------- report

def fmt(mh, nd=2):
    m, h = mh
    return f"{m:.{nd}f} +/- {h:.{nd}f}"


def write_summary_md(agg, out_dir):
    meta = agg["meta"]
    L = ["# EPHEMO-6G results (auto-generated by scripts/run_experiments.py)", "",
         f"Main: {meta['ues']} UEs per environment, {meta['duration_s']:.0f} s each, S-band handheld "
         f"(TR 38.821 Set-1); Ka-band study: {meta['ka_ues']} UEs; other studies: {meta['sweep_ues']} UEs. "
         f"Seed {meta['seed']}. Values: mean +/- 95% CI across UEs.", ""]
    show = ["rlf_per_min", "outage_pct", "handovers_per_min", "ping_pong_pct", "mean_sinr_db",
            "neighbour_meas_per_s", "inter_meas_per_s", "meas_energy_mj_per_min", "gap_interruption_pct",
            "gap_load_pct", "battery_pct_per_day"]
    for study, title in (("main", "S-band handheld"), ("ka", "Ka-band VSAT-class terminal")):
        for sc in SCENARIOS:
            L += [f"## {title}: {sc}", "", "| Policy | " + " | ".join(KPI_LABELS[k] for k in show) + " |",
                  "|---" * (len(show) + 1) + "|"]
            for p in POLICY_ORDER:
                nd = {k: 3 if k in ("rlf_per_min", "neighbour_meas_per_s", "inter_meas_per_s", "battery_pct_per_day")
                      else 2 for k in show}
                L.append(f"| {p} | " + " | ".join(fmt(agg[study][sc][p][k], nd[k]) for k in show) + " |")
            L.append("")
    L += ["## Paired comparison EPHEMO - baseline (same UEs; bootstrap 95% CI; Wilcoxon p)", ""]
    for study in ("main", "ka"):
        for sc in SCENARIOS:
            L += [f"### {study} / {sc}", "", "| Baseline | dRLF/min [CI] p | dNbr meas/s [CI] p | dEnergy mJ/min [CI] p |",
                  "|---|---|---|---|"]
            for b in BASELINES:
                cells = []
                for k in ("rlf_per_min", "neighbour_meas_per_s", "meas_energy_mj_per_min"):
                    s = agg["paired"][study][sc][b][k]
                    cells.append(f"{s['mean']:+.3f} [{s['ci_lo']:+.3f}, {s['ci_hi']:+.3f}] p={s['p']:.1e}")
                L.append(f"| {b} | " + " | ".join(cells) + " |")
            L.append("")
    r = agg["residuals"]
    L += ["## Ephemeris pre-compensation residuals at EPHEMO handovers (main study)", "",
          f"- handovers analysed: {r['handovers']}",
          f"- one-way delay error: median {r['delay_us_median']:.3f} us, 99th pct {r['delay_us_p99']:.3f} us",
          f"- Doppler error (2 GHz): median {r['doppler_hz_median']:.2f} Hz, 99th pct {r['doppler_hz_p99']:.2f} Hz", "",
          "## Ephemeris-error sweep (urban canyon)", "",
          "| along-track error [m] | " + " | ".join(f"{p} RLF/min" for p in agg["sweep"]["100"]) + " |",
          "|---" * (len(agg["sweep"]["100"]) + 1) + "|"]
    for err, v in agg["sweep"].items():
        L.append(f"| {err} | " + " | ".join(fmt(v[p]["rlf_per_min"], 3) for p in v) + " |")
    ks = ["rlf_per_min", "outage_pct", "handovers_per_min", "mean_sinr_db", "neighbour_meas_per_s",
          "meas_energy_mj_per_min"]
    L += ["", "## Ablation (urban canyon)", "", "| Variant | " + " | ".join(KPI_LABELS[k] for k in ks) + " |",
          "|---" * (len(ks) + 1) + "|"]
    for name, d in agg["ablation"].items():
        L.append(f"| {name} | " + " | ".join(fmt(d[k], 3) for k in ks) + " |")
    L += ["", "## Pareto study (urban canyon)", ""]
    for fam, d in agg["pareto_dominance"].items():
        L.append(f"- {fam}: {d['dominated_by_ephemo']} of {d['points']} settings dominated by an EPHEMO setting")
    L += ["", "| Family | Setting | Nbr meas / s | RLF + HOF / min | Outage [%] | Energy mJ/min |", "|---|---|---|---|---|---|"]
    for fam, d in agg["pareto"].items():
        for name, v in d.items():
            L.append(f"| {fam} | {name} | " + " | ".join(fmt(v[k], 3) for k in
                     ("neighbour_meas_per_s", "rlf_per_min", "outage_pct", "meas_energy_mj_per_min")) + " |")
    L += ["", "## Interval calibration (EPHEMO-A target miss 10%)", "",
          "| Environment | Policy | Miss [%] | final z | Nbr meas / s | RLF / min | Energy mJ/min |",
          "|---|---|---|---|---|---|---|"]
    for sc, d in agg["calibration"].items():
        for p, v in d.items():
            L.append(f"| {sc} | {p} | " + " | ".join(fmt(v[k], 3) for k in
                     ("interval_miss_pct", "final_z", "neighbour_meas_per_s", "rlf_per_min",
                      "meas_energy_mj_per_min")) + " |")
    L += ["", "## Energy models (main study, S-band handheld)", "",
          "Absolute model: 150 mW receiver on-time per sample. TR 38.840: relative power with one sleep exit "
          "per measurement occasion. Ratio r: energy proportional to intra + r x inter samples.", "",
          "| Environment | Policy | Occasions / s | Absolute [mJ/min] | TR 38.840 light [unit s/min] "
          "| TR 38.840 deep [unit s/min] | r=1 | r=10 |", "|---|---|---|---|---|---|---|---|"]
    for sc in SCENARIOS:
        for p in POLICY_ORDER:
            v = agg["main"][sc][p]
            L.append(f"| {sc} | {p} | {fmt(v['meas_occasions_per_s'], 3)} | {fmt(v['meas_energy_mj_per_min'])} | "
                     f"{fmt(v['rel_energy_light_per_min'])} | {fmt(v['rel_energy_deep_per_min'])} | "
                     f"{fmt(agg['energy_models'][sc]['ratio']['1'][p], 3)} | "
                     f"{fmt(agg['energy_models'][sc]['ratio']['10'][p], 3)} |")
    L += ["", "Paired EPHEMO - PRED-K (bootstrap 95% CI, Wilcoxon p):", ""]
    for sc in SCENARIOS:
        for k, x in agg["energy_models"][sc]["paired_vs_PRED-K"].items():
            L.append(f"- {sc} {k}: {x['mean']:+.3f} [{x['ci_lo']:+.3f}, {x['ci_hi']:+.3f}] p={x['p']:.1e}")
    L += ["", f"Residual-model memory footprint on the UE: {agg['model_bytes']} bytes.", ""]
    with open(os.path.join(out_dir, "summary.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(L))


# --------------------------------------------------------------------------- figures

def make_figures(agg, sinr, model, resid, fig_dir):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    plt.rcParams.update({"font.size": 8, "axes.spines.top": False, "axes.spines.right": False,
                         "axes.grid": True, "grid.color": "#e5e5e5", "grid.linewidth": 0.6,
                         "axes.axisbelow": True, "legend.frameon": False, "hatch.linewidth": 0.6})

    def save(fig, name):
        fig.tight_layout()
        for ext in ("png", "pdf"):
            fig.savefig(os.path.join(fig_dir, f"{name}.{ext}"), dpi=200)
        plt.close(fig)

    def bars(axes, study, kpis, log=()):
        x = np.arange(len(SCENARIOS))
        w = 0.8 / len(POLICY_ORDER)
        for ax, k in zip(axes, kpis):
            for i, p in enumerate(POLICY_ORDER):
                m = [agg[study][sc][p][k][0] for sc in SCENARIOS]
                e = [agg[study][sc][p][k][1] for sc in SCENARIOS]
                ax.bar(x + (i - (len(POLICY_ORDER) - 1) / 2) * w, m, w * 0.88, yerr=e, color=COLORS[p],
                       hatch=HATCH[p], edgecolor="white", linewidth=0, label=p,
                       error_kw={"elinewidth": 0.7, "capsize": 1.2})
            ax.set_xticks(x)
            ax.set_xticklabels(["open", "suburb.", "urban"])
            ax.set_title(KPI_LABELS[k], fontsize=8)
            if k in log:
                ax.set_yscale("log")

    fig, axes = plt.subplots(1, 4, figsize=(7.16, 2.05))
    bars(axes, "main", ["rlf_per_min", "outage_pct", "neighbour_meas_per_s", "meas_energy_mj_per_min"],
         log=("neighbour_meas_per_s", "meas_energy_mj_per_min"))
    h, l = axes[0].get_legend_handles_labels()
    fig.legend(h, l, loc="upper center", ncol=7, fontsize=7, bbox_to_anchor=(0.5, 1.02))
    fig.tight_layout(rect=(0, 0, 1, 0.9))
    for ext in ("png", "pdf"):
        fig.savefig(os.path.join(fig_dir, f"fig_kpis.{ext}"), dpi=200)
    plt.close(fig)

    fig, axes = plt.subplots(1, 2, figsize=(3.5, 2.3))
    bars(axes, "ka", ["rlf_per_min", "meas_energy_mj_per_min"], log=("meas_energy_mj_per_min",))
    h, l = axes[0].get_legend_handles_labels()
    fig.legend(h, l, loc="upper center", ncol=4, fontsize=6, bbox_to_anchor=(0.5, 1.02),
               handlelength=1.2, columnspacing=0.8)
    fig.tight_layout(rect=(0, 0, 1, 0.8))
    for ext in ("png", "pdf"):
        fig.savefig(os.path.join(fig_dir, f"fig_ka.{ext}"), dpi=200)
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(3.5, 2.5))
    for p in (POLICY_ORDER if sinr else []):
        s = np.sort(np.concatenate(sinr[("urban_canyon", p)]))
        s = s[np.isfinite(s)]
        ax.plot(s, np.linspace(0, 1, s.size), lw=1.6, color=COLORS[p], label=p,
                marker=MARKERS[p], markevery=max(1, s.size // 6), ms=4)
    ax.set_xlabel("Serving SINR [dB] (urban canyon)")
    ax.set_ylabel("CDF")
    ax.set_xlim(-15, 25)
    ax.legend(fontsize=6.5, ncol=2)
    if sinr:
        save(fig, "fig_sinr_cdf")
    else:
        plt.close(fig)

    if model is not None:
        mean, std, mask, _ = model
        fig, axes = plt.subplots(1, 2, figsize=(7.16, 2.3), sharey=True)
        for ax, (img, cmap, label) in zip(axes, [(mean.T, "Blues", "learned residual mean [dB]"),
                                                 (std.T, "Greys", "predictive std [dB]")]):
            mesh = ax.imshow(img, origin="lower", aspect="auto", cmap=cmap, extent=[0, 360, 0, 90],
                             vmin=0, vmax=max(12.0, float(img.max())))
            ax.plot(np.arange(360), mask, color="#eb6834", lw=1.2, label="true skyline")
            ax.set_xlabel("Azimuth [deg]")
            ax.set_ylim(0, 90)
            fig.colorbar(mesh, ax=ax, label=label)
        axes[0].set_ylabel("Elevation [deg]")
        axes[0].legend(fontsize=7, loc="upper right")
        save(fig, "fig_residual_model")

    fig, ax = plt.subplots(figsize=(3.5, 2.5))
    errs = [int(e) for e in agg["sweep"]]
    for p in ["CHO-T", "LCB-CHO", "PLAN", "PRED-K", "EPHEMO"]:
        m = [agg["sweep"][str(e)][p]["rlf_per_min"][0] for e in errs]
        h = [agg["sweep"][str(e)][p]["rlf_per_min"][1] for e in errs]
        ax.errorbar(errs, m, yerr=h, lw=1.6, marker=MARKERS[p], ms=5, color=COLORS[p], label=p, capsize=2)
    ax.set_xscale("log")
    ax.set_xlabel("Ephemeris along-track error, 1-sigma [m]")
    ax.set_ylabel("RLF + HO failures / min")
    ax.legend(fontsize=6.5, ncol=2)
    save(fig, "fig_eph_sweep")

    fig, ax = plt.subplots(figsize=(3.5, 3.1))
    fam_style = {"PRED-K": ("o", COLORS["PRED-K"], "", "PRED-K (16 settings)"),
                 "EPHEMO": ("*", COLORS["EPHEMO"], "-", "EPHEMO (z sweep)"),
                 "EPHEMO-A": ("^", COLORS["EPHEMO-A"], "--", "EPHEMO-A (target sweep)"),
                 "LCB-CHO": ("D", COLORS["LCB-CHO"], "", "LCB-CHO"), "PLAN": ("P", COLORS["PLAN"], "", "PLAN")}
    y_top = 0.2
    for fam, (mk, col, ls, lab) in fam_style.items():
        pts = sorted((r["neighbour_meas_per_s"][0], r["rlf_per_min"][0]) for r in agg["pareto"][fam].values())
        xs, ys = zip(*pts)
        if max(ys) > y_top:  # off-scale baseline: draw at the top edge and print its value
            ax.plot(xs, [y_top * 0.97] * len(xs), marker=mk, ms=6, color=col, ls="", label=lab, clip_on=False)
            ax.annotate(f"{lab}: {ys[0]:.2f}/min\n(off scale)", (xs[0], y_top * 0.97), xytext=(0, -8),
                        textcoords="offset points", ha="center", va="top", fontsize=6.5, color="#333")
            continue
        ax.plot(xs, ys, marker=mk, ms=6 if mk != "*" else 9, color=col, ls=ls, lw=1.6, label=lab)
    ax.set_ylim(0, y_top)
    ax.set_xscale("log")
    ax.set_xlabel("Neighbour measurements / s (urban canyon)")
    ax.set_ylabel("RLF + HO failures / min")
    ax.legend(fontsize=6.5, loc="upper center", ncol=2, bbox_to_anchor=(0.5, -0.22))
    save(fig, "fig_pareto")

    # Paired differences EPHEMO - baseline in RLF (forest plot, S-band main study).
    fig, axes = plt.subplots(1, 2, figsize=(7.16, 2.15))
    for ax, k, lab in zip(axes, ["rlf_per_min", "meas_energy_mj_per_min"],
                          ["EPHEMO - baseline: RLF + HOF / min", "Nbr meas. energy, EPHEMO vs. baseline [%]"]):
        yt, yl = [], []
        y = 0
        for sc in SCENARIOS:
            for b in BASELINES:
                s = dict(agg["paired"]["main"][sc][b][k])
                if k == "meas_energy_mj_per_min":  # relative to the baseline's mean energy
                    ref = agg["main"][sc][b][k][0] / 100.0
                    s = {q: s[q] / ref for q in ("mean", "ci_lo", "ci_hi")}
                ax.errorbar([s["mean"]], [y], xerr=[[s["mean"] - s["ci_lo"]], [s["ci_hi"] - s["mean"]]],
                            fmt=MARKERS[b], color=COLORS[b], ms=4.5, capsize=2, lw=1.2)
                yt.append(y)
                yl.append(f"{sc.split('_')[0]} / {b}")
                y -= 1
            y -= 0.6
        ax.axvline(0, color="#888", lw=0.8)
        ax.set_yticks(yt)
        ax.set_yticklabels(yl, fontsize=6.5)
        ax.set_xlabel(lab)
    save(fig, "fig_paired")

    d, f = np.sort(resid[0]), np.sort(resid[1])
    if d.size:
        fig, axes = plt.subplots(1, 2, figsize=(3.5, 2.0))
        axes[0].plot(d, np.linspace(0, 1, d.size), lw=1.6, color=COLORS["EPHEMO"])
        axes[0].set_xlabel("One-way delay error [us]")
        axes[0].set_ylabel("CDF")
        axes[1].plot(f, np.linspace(0, 1, f.size), lw=1.6, color=COLORS["EPHEMO"])
        axes[1].set_xlabel("Doppler error [Hz]")
        save(fig, "fig_residuals")


# --------------------------------------------------------------------------- main

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--ues", type=int, default=100, help="UEs per environment (main study)")
    ap.add_argument("--ka-ues", type=int, default=40)
    ap.add_argument("--sweep-ues", type=int, default=40)
    ap.add_argument("--duration", type=float, default=1800.0)
    ap.add_argument("--seed", type=int, default=2026)
    ap.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) - 2))
    ap.add_argument("--quick", action="store_true", help="tiny run for CI")
    ap.add_argument("--figures-only", action="store_true",
                    help="redraw figures from results/aggregate.json (+ figdata.npz) without simulating")
    args = ap.parse_args()
    if args.quick:
        args.ues, args.ka_ues, args.sweep_ues, args.duration = 3, 2, 2, 300.0

    root = os.path.join(os.path.dirname(__file__), "..")
    out_dir, fig_dir = os.path.join(root, "results"), os.path.join(root, "figures")
    os.makedirs(out_dir, exist_ok=True)
    os.makedirs(fig_dir, exist_ok=True)

    if args.figures_only:
        with open(os.path.join(out_dir, "aggregate.json")) as fh:
            agg = json.load(fh)
        fd_path = os.path.join(out_dir, "figdata.npz")
        sinr, model, resid = None, None, (np.array([]), np.array([]))
        if os.path.exists(fd_path):
            fd = np.load(fd_path)
            sinr = {("urban_canyon", k.split("|")[1]): [fd[k]] for k in fd.files if k.startswith("sinr|")}
            model = (fd["model_mean"], fd["model_std"], fd["model_mask"], int(fd["model_bytes"]))
            resid = (fd["delay_us"], fd["doppler_hz"])
        make_figures(agg, sinr, model, resid, fig_dir)
        print("figures redrawn")
        return

    t0 = time.time()
    tasks = build_tasks(args)
    print(f"{len(tasks)} UE tasks on {args.workers} workers ...", flush=True)
    results = []
    if args.workers > 1:
        with ProcessPoolExecutor(max_workers=args.workers) as ex:
            for i, r in enumerate(ex.map(run_task, tasks, chunksize=1)):
                results.append(r)
                if (i + 1) % 50 == 0:
                    print(f"  {i + 1}/{len(tasks)} ({time.time() - t0:.0f} s)", flush=True)
    else:
        results = [run_task(t) for t in tasks]
    agg, sinr, model, resid = aggregate(results, args, out_dir)
    write_summary_md(agg, out_dir)
    make_figures(agg, sinr, model, resid, fig_dir)
    print(f"Done in {time.time() - t0:.0f} s -> results/summary.md, results/aggregate.json, figures/")


if __name__ == "__main__":
    main()
