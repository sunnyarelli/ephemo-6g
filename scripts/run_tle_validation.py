# Copyright (c) 2026 Sunny Arelli
# Author: Sunny Arelli
# SPDX-License-Identifier: Apache-2.0

"""Real-constellation (TLE) validation of EPHEMO-6G for 6G LEO NTN.

Usage:
    python scripts/run_tle_validation.py            # full run (~15 min on 12 cores)
    python scripts/run_tle_validation.py --quick    # smoke run
    python scripts/run_tle_validation.py --figures-only  # redraw from results/tle_validation.json

Replaces the idealised Walker-delta constellation with operational satellites
propagated by SGP4 from CelesTrak element sets in ``data/tle/`` (see its README;
the supplemental sets are downloaded with ``scripts/fetch_tle.py``):

1. **Ephemeris error audit.** Public GP (TLE) elements against operator-derived
   supplemental GP elements at the same instant: radial / along-track /
   cross-track error and its growth with element age.
2. **Mobility study on real geometry.** For each shell, the 7 policies of the
   main study run on real orbits, (a) with the paper's synthetic 300 m
   along-track error and (b) with the *measured* public-TLE error, i.e. the UE
   propagates the public GP elements while the truth follows the supplemental ones.

Outputs: ``results/tle_validation.json``, ``results/tle_metrics_per_ue.csv``,
``figures/fig_tle_error.{png,pdf}`` and ``paper/generated/{tab_tle.tex,macros_tle.tex}``.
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

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..")
sys.path.insert(0, ROOT)
sys.path.insert(0, HERE)

from ephemo6g import SCENARIOS, LinkBudget, SimConfig, build_ue_context, make_skyline, run_policy  # noqa: E402
from ephemo6g.orbit import geodetic_to_ecef  # noqa: E402
from ephemo6g.tle import SHELLS, ephemeris_error, load_tle, paired_shell, regional_subset  # noqa: E402
from run_experiments import (BASELINES, KPIS, POLICY_ORDER, SPECS, by,  # noqa: E402
                             drop_ues, make_policy, mean_ci, paired)

TLE_DIR = os.path.join(ROOT, "data", "tle")
SOURCES = {"starlink_low": "starlink", "starlink_53": "starlink", "oneweb": "oneweb"}
UK_CENTRE = (53.5, -3.0)
ERR_MODES = ("synthetic", "measured")

# --------------------------------------------------------------------------- worker side

_CONST: dict = {}
_TRACKS: dict = {}


def _shell(shell):
    if shell not in _CONST:
        src = SOURCES[shell]
        for kind in ("gp", "sup"):
            if not os.path.exists(os.path.join(TLE_DIR, f"{src}_{kind}.tle")):
                sys.exit(f"data/tle/{src}_{kind}.tle is missing: run python scripts/fetch_tle.py")
        gp = load_tle(os.path.join(TLE_DIR, f"{src}_gp.tle"))
        sup = load_tle(os.path.join(TLE_DIR, f"{src}_sup.tle"))
        _CONST[shell] = paired_shell(gp, sup, SHELLS[shell])
    return _CONST[shell]


def _tracks(shell, mode, duration, seed):
    """True and UE-ephemeris tracks of the satellites that can serve the UK during the run."""
    key = (shell, mode, duration, seed)
    if key not in _TRACKS:
        _TRACKS.clear()
        truth, eph, _ = _shell(shell)
        cfg = SimConfig(duration_s=duration)
        t = cfg.times_s
        idx = regional_subset(truth, geodetic_to_ecef(*UK_CENTRE), t[::20], min_el_deg=-8.0)
        truth, eph = truth.subset(idx), eph.subset(idx)
        true_pos = truth.propagate(t)
        if mode == "measured":
            eph_pos = eph.propagate(t)
        else:
            rng = np.random.default_rng(seed)
            off = rng.standard_normal(truth.n_sats) * cfg.eph_pos_error_m / truth.orbital_speed_m_s
            eph_pos = truth.propagate(t, time_offset_s=off)
        _TRACKS[key] = (cfg, truth, true_pos, eph_pos)
    return _TRACKS[key]


def run_task(t):
    cfg, truth, true_pos, eph_pos = _tracks(t["shell"], t["mode"], t["duration"], t["track_seed"])
    sky = make_skyline(t["scenario"], np.random.default_rng(t["sky_seed"]))
    ctx = build_ue_context(truth, cfg, LinkBudget(), sky, t["lat"], t["lon"], true_pos, eph_pos,
                           seed=t["ctx_seed"])
    rows = []
    for label in POLICY_ORDER:
        m = run_policy(ctx, make_policy(SPECS[label]), seed=t["run_seed"])
        row = {k: float(v) for k, v in m.items() if isinstance(v, (int, float, np.floating, np.integer))}
        row["label"] = label
        rows.append(row)
    vis = ctx.visible[: ctx.T].sum(axis=1)
    return {k: t[k] for k in ("shell", "mode", "scenario", "ue", "site")} | {
        "rows": rows, "n_visible_mean": float(vis.mean()), "n_candidates": int(ctx.n_sats)}


# --------------------------------------------------------------------------- ephemeris audit

def audit():
    out = {}
    for shell in SHELLS:
        truth, eph, info = _shell(shell)
        r, a, c = (x[0] for x in ephemeris_error(truth, eph, 0.0))
        tot = np.sqrt(r ** 2 + a ** 2 + c ** 2)
        ages = info["gp_age_h"]
        pct = lambda v: {f"p{q}": float(np.nanpercentile(np.abs(v), q)) for q in (50, 90, 99)}  # noqa: E731
        bins = [(0, 6), (6, 12), (12, 24), (24, 72)]
        out[shell] = {
            "label": info["label"], "n_sats": info["n_sats"], "n_stale_excluded": info["n_stale_excluded"],
            "mean_altitude_km": info["mean_altitude_km"], "t0_jd": info["t0_jd"],
            "gp_age_h": pct(ages), "total_m": pct(tot), "along_m": pct(a), "radial_m": pct(r), "cross_m": pct(c),
            "along_share_pct": float(100 * np.nanmedian(a ** 2 / tot ** 2)),
            "by_age": [{"lo_h": lo, "hi_h": hi, "n": int(((ages >= lo) & (ages < hi)).sum()),
                        "median_total_m": float(np.nanmedian(tot[(ages >= lo) & (ages < hi)]))
                        if ((ages >= lo) & (ages < hi)).any() else float("nan")} for lo, hi in bins],
            "_raw": (ages, tot, np.abs(a)),
        }
    return out


# --------------------------------------------------------------------------- tasks and aggregation

def build_tasks(args):
    tasks = []
    ues = drop_ues(args.ues, np.random.default_rng(args.seed + 101))
    for shell in args.shells:
        for mode in ERR_MODES:
            for sc in SCENARIOS:
                for u, (site, lat, lon) in enumerate(ues):
                    tasks.append({"shell": shell, "mode": mode, "scenario": sc, "ue": u, "site": site,
                                  "lat": lat, "lon": lon, "duration": args.duration, "track_seed": args.seed,
                                  "sky_seed": [args.seed, 101, u, SCENARIOS.index(sc)],
                                  "ctx_seed": 900_000 + 10_000 * SCENARIOS.index(sc) + u, "run_seed": 1000 + u})
    return tasks


def aggregate(results, args):
    flat = [{**{k: res[k] for k in ("shell", "mode", "scenario", "ue", "site")}, **r}
            for res in results for r in res["rows"]]
    with open(os.path.join(ROOT, "results", "tle_metrics_per_ue.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["shell", "mode", "scenario", "ue", "site", "label", *KPIS],
                           extrasaction="ignore")
        w.writeheader()
        w.writerows(flat)
    rng = np.random.default_rng(args.seed)
    agg = {}
    for shell in args.shells:
        agg[shell] = {}
        for mode in ERR_MODES:
            sel = [r for r in results if r["shell"] == shell and r["mode"] == mode]
            d = {"n_visible_mean": float(np.mean([r["n_visible_mean"] for r in sel])),
                 "n_candidates_mean": float(np.mean([r["n_candidates"] for r in sel]))}
            for sc in SCENARIOS:
                d[sc] = {p: {k: mean_ci([r[k] for r in by(flat, shell=shell, mode=mode, scenario=sc, label=p)])
                             for k in KPIS} for p in POLICY_ORDER}
                ep = sorted(by(flat, shell=shell, mode=mode, scenario=sc, label="EPHEMO"), key=lambda r: r["ue"])
                d[sc]["paired"] = {}
                for b in BASELINES:
                    br = sorted(by(flat, shell=shell, mode=mode, scenario=sc, label=b), key=lambda r: r["ue"])
                    d[sc]["paired"][b] = {k: paired([r[k] for r in ep], [r[k] for r in br], rng)
                                          for k in ("rlf_per_min", "meas_energy_mj_per_min")}
            agg[shell][mode] = d
    return agg


# --------------------------------------------------------------------------- figures, tables, macros

SHELL_TEX = {"starlink_low": "Starlink 360\\,km", "starlink_53": "Starlink 53$^\\circ$/465\\,km",
             "oneweb": "OneWeb 1200\\,km"}
SC_TEX = {"open": "Open", "suburban": "Suburb.", "urban_canyon": "Urban"}


def make_figures(aud, agg, args):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    plt.rcParams.update({"font.size": 8, "axes.spines.top": False, "axes.spines.right": False,
                         "axes.grid": True, "grid.color": "#e3e3e3", "grid.linewidth": 0.6, "axes.axisbelow": True})
    fig_dir = os.path.join(ROOT, "figures")
    shell_col = {"starlink_low": "#2a78d6", "starlink_53": "#eb6834", "oneweb": "#1baf7a"}
    shell_mk = {"starlink_low": "o", "starlink_53": "s", "oneweb": "^"}

    # (a) CDF of the along-track error and (b) median error versus element age.
    fig, ax = plt.subplots(1, 2, figsize=(3.5, 1.9))
    for shell, a in aud.items():
        ages, tot, along = a["_raw"]
        x = np.sort(along[np.isfinite(along)]) / 1e3
        ax[0].plot(x, np.arange(1, x.size + 1) / x.size, color=shell_col[shell], lw=1.5,
                   label=a["label"].replace("°", "$^\\circ$"))
        edges = np.array([0, 4, 8, 12, 16, 20, 24, 36])
        mid, med = [], []
        for lo, hi in zip(edges[:-1], edges[1:]):
            m = (ages >= lo) & (ages < hi)
            if m.sum() >= 5:
                mid.append((lo + hi) / 2)
                med.append(np.nanmedian(tot[m]) / 1e3)
        ax[1].plot(mid, med, color=shell_col[shell], marker=shell_mk[shell], ms=4, lw=1.5)
    for v in (0.3, 20.0):
        ax[0].axvline(v, color="#8a8a8a", lw=0.8, ls="--")
    ax[0].set_xscale("log")
    ax[0].set_xlim(0.01, 500)
    ax[0].set_xlabel("|along-track error| [km]")
    ax[0].set_ylabel("CDF")
    ax[0].text(0.3, 1.02, "300 m", fontsize=6, color="#555555", ha="center", transform=ax[0].get_xaxis_transform())
    ax[0].text(20, 1.02, "20 km", fontsize=6, color="#555555", ha="center", transform=ax[0].get_xaxis_transform())
    ax[1].set_yscale("log")
    ax[1].set_xlabel("TLE age [h]")
    ax[1].set_ylabel("median error [km]")
    fig.legend(*ax[0].get_legend_handles_labels(), loc="lower center", ncol=3, fontsize=6, frameon=False,
               bbox_to_anchor=(0.5, -0.02))
    fig.tight_layout(rect=(0, 0.1, 1, 1))
    for ext in ("png", "pdf"):
        fig.savefig(os.path.join(fig_dir, f"fig_tle_error.{ext}"), dpi=200, bbox_inches="tight")
    plt.close(fig)


def pct_change(a, b):
    return 100.0 * (a - b) / b if b else float("nan")


def write_tex(aud, agg, args):
    gen = os.path.join(ROOT, "paper", "generated")
    os.makedirs(gen, exist_ok=True)
    km = lambda m: f"{m / 1e3:.1f}" if m < 9950 else f"{m / 1e3:.0f}"  # noqa: E731
    lines = ["% Generated by scripts/run_tle_validation.py -- do not edit.",
             "\\begin{tabular}{@{}lrrrrr@{}}", "\\toprule",
             "Shell & Sats & Age [h] & \\multicolumn{3}{c}{Along-track error [km]}\\\\",
             "\\cmidrule(l){4-6} & & median & median & p90 & p99\\\\", "\\midrule"]
    for shell, a in aud.items():
        lines.append(f"{SHELL_TEX[shell]} & {a['n_sats']} & {a['gp_age_h']['p50']:.1f} & "
                     f"{km(a['along_m']['p50'])} & {km(a['along_m']['p90'])} & {km(a['along_m']['p99'])}\\\\")
    lines += ["\\bottomrule", "\\end{tabular}"]
    with open(os.path.join(gen, "tab_tle_error.tex"), "w") as f:
        f.write("\n".join(lines) + "\n")

    rows = ["% Generated by scripts/run_tle_validation.py -- do not edit.",
            "\\begin{tabular}{@{}llrrrrrr@{}}", "\\toprule",
            "Shell & Eph. & Vis. & \\multicolumn{2}{c}{RLF/min} & \\multicolumn{3}{c}{Energy [mJ/min]}\\\\",
            "\\cmidrule(lr){4-5}\\cmidrule(l){6-8} & & & A3 & EPHEMO & A3 & PRED-K & EPHEMO\\\\", "\\midrule"]
    for shell in args.shells:
        for mode in ERR_MODES:
            d = agg[shell][mode]
            u = d["urban_canyon"]
            rows.append(f"{SHELL_TEX[shell] if mode == 'synthetic' else ''} & "
                        f"{'synth.' if mode == 'synthetic' else 'TLE'} & {d['n_visible_mean']:.1f} & "
                        f"{u['A3']['rlf_per_min'][0]:.3f} & {u['EPHEMO']['rlf_per_min'][0]:.3f} & "
                        f"{u['A3']['meas_energy_mj_per_min'][0]:.0f} & {u['PRED-K']['meas_energy_mj_per_min'][0]:.1f} & "
                        f"{u['EPHEMO']['meas_energy_mj_per_min'][0]:.1f}\\\\")
    rows += ["\\bottomrule", "\\end{tabular}"]
    with open(os.path.join(gen, "tab_tle.tex"), "w") as f:
        f.write("\n".join(rows) + "\n")

    # Number macros (letters only in names) for the paper text.
    name = {"starlink_low": "SlLow", "starlink_53": "SlMid", "oneweb": "Ow"}
    mode_n = {"synthetic": "Syn", "measured": "Tle"}
    mac = ["% Generated by scripts/run_tle_validation.py -- do not edit."]

    def m(k, v):
        mac.append(f"\\newcommand{{\\{k}}}{{{v}}}")

    m("tleUes", args.ues)
    m("tleMinutes", f"{args.duration / 60:g}")
    for shell, a in aud.items():
        n = name[shell]
        m(f"tle{n}Sats", a["n_sats"])
        m(f"tle{n}Alt", f"{a['mean_altitude_km']:.0f}")
        m(f"tle{n}AgeMed", f"{a['gp_age_h']['p50']:.0f}")
        m(f"tle{n}AlongMed", km(a["along_m"]["p50"]))
        m(f"tle{n}AlongPninety", km(a["along_m"]["p90"]))
        m(f"tle{n}RadialMed", f"{a['radial_m']['p50']:.0f}")
        m(f"tle{n}CrossMed", f"{a['cross_m']['p50']:.0f}")
        m(f"tle{n}AlongShare", f"{a['along_share_pct']:.1f}")
    for shell in args.shells:
        for mode in ERR_MODES:
            d, n = agg[shell][mode], name[shell] + mode_n[mode]
            m(f"tle{n}Vis", f"{d['n_visible_mean']:.1f}")
            for sc, scn in (("urban_canyon", "Urban"), ("open", "Open"), ("suburban", "Sub")):
                u = d[sc]
                e, pk, a3 = u["EPHEMO"], u["PRED-K"], u["A3"]
                m(f"tle{n}{scn}EphemoRlf", f"{e['rlf_per_min'][0]:.3f}")
                m(f"tle{n}{scn}PredkRlf", f"{pk['rlf_per_min'][0]:.3f}")
                m(f"tle{n}{scn}AthreeRlf", f"{a3['rlf_per_min'][0]:.3f}")
                m(f"tle{n}{scn}RedEnergyPredk",
                  f"{-pct_change(e['meas_energy_mj_per_min'][0], pk['meas_energy_mj_per_min'][0]):.0f}")
                m(f"tle{n}{scn}RedRlfAthree", f"{-pct_change(e['rlf_per_min'][0], a3['rlf_per_min'][0]):.0f}")
                pr = u["paired"]["PRED-K"]["rlf_per_min"]
                m(f"tle{n}{scn}PairedRlfPredk", f"{pr['mean']:+.3f}")
                m(f"tle{n}{scn}PairedRlfPredkCi", f"[{pr['ci_lo']:+.3f}, {pr['ci_hi']:+.3f}]")
                m(f"tle{n}{scn}PairedRlfPredkP", f"{pr['p']:.2g}")
    with open(os.path.join(gen, "macros_tle.tex"), "w") as f:
        f.write("\n".join(mac) + "\n")


def write_md(aud, agg, args):
    L = ["# Real-constellation (TLE) validation", "",
         f"Snapshot: CelesTrak GP and supplemental GP, t0 = JD {next(iter(aud.values()))['t0_jd']:.4f} (UTC). "
         f"{args.ues} UEs per environment, {args.duration / 60:g} min each.", "",
         "## Public-TLE ephemeris error vs. operator-derived elements", "",
         "| Shell | Sats | Alt [km] | Age p50 [h] | Along p50/p90/p99 [km] | Radial p50 [m] | Cross p50 [m] | Along share [%] |",
         "|---|---|---|---|---|---|---|---|"]
    for a in aud.values():
        L.append(f"| {a['label']} | {a['n_sats']} | {a['mean_altitude_km']:.0f} | {a['gp_age_h']['p50']:.1f} | "
                 f"{a['along_m']['p50'] / 1e3:.2f} / {a['along_m']['p90'] / 1e3:.2f} / {a['along_m']['p99'] / 1e3:.2f} | "
                 f"{a['radial_m']['p50']:.0f} | {a['cross_m']['p50']:.0f} | {a['along_share_pct']:.1f} |")
    for shell in args.shells:
        for mode in ERR_MODES:
            d = agg[shell][mode]
            L += ["", f"## {aud[shell]['label']}, {mode} ephemeris error "
                      f"(mean visible satellites {d['n_visible_mean']:.1f})", "",
                  "| Env. | Policy | RLF/min | HO/min | SINR [dB] | Nbr meas/s | Energy [mJ/min] | Gap load [%] |",
                  "|---|---|---|---|---|---|---|---|"]
            for sc in SCENARIOS:
                for p in POLICY_ORDER:
                    v = d[sc][p]
                    L.append(f"| {sc} | {p} | {v['rlf_per_min'][0]:.3f} ± {v['rlf_per_min'][1]:.3f} | "
                             f"{v['handovers_per_min'][0]:.2f} | {v['mean_sinr_db'][0]:.1f} | "
                             f"{v['neighbour_meas_per_s'][0]:.2f} | {v['meas_energy_mj_per_min'][0]:.1f} | "
                             f"{v['gap_load_pct'][0]:.1f} |")
                pr = d[sc]["paired"]["PRED-K"]
                L.append(f"| {sc} | EPHEMO − PRED-K (paired) | {pr['rlf_per_min']['mean']:+.3f} "
                         f"[{pr['rlf_per_min']['ci_lo']:+.3f}, {pr['rlf_per_min']['ci_hi']:+.3f}] p={pr['rlf_per_min']['p']:.2g} | | | | "
                         f"{pr['meas_energy_mj_per_min']['mean']:+.1f} | |")
    with open(os.path.join(ROOT, "results", "tle_summary.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(L) + "\n")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--quick", action="store_true")
    ap.add_argument("--ues", type=int, default=40)
    ap.add_argument("--duration", type=float, default=1800.0)
    ap.add_argument("--seed", type=int, default=2026)
    ap.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) - 2))
    ap.add_argument("--shells", nargs="+", default=list(SHELLS))
    ap.add_argument("--figures-only", action="store_true")
    args = ap.parse_args()
    if args.figures_only:
        with open(os.path.join(ROOT, "results", "tle_validation.json")) as f:
            saved = json.load(f)
        args.ues, args.duration, args.shells = saved["meta"]["ues"], saved["meta"]["duration_s"], saved["meta"]["shells"]
        aud = audit()
        write_tex(aud, saved["mobility"], args)
        make_figures(aud, saved["mobility"], args)
        return
    if args.quick:
        args.ues, args.duration = 2, 120.0
    t0 = time.time()
    aud = audit()
    tasks = build_tasks(args)
    tasks.sort(key=lambda t: (t["shell"], t["mode"]))
    print(f"{len(tasks)} UE runs on {args.workers} workers")
    results = []
    with ProcessPoolExecutor(args.workers) as ex:
        for i, r in enumerate(ex.map(run_task, tasks, chunksize=2)):
            results.append(r)
            if (i + 1) % 20 == 0 or i + 1 == len(tasks):
                print(f"  {i + 1}/{len(tasks)}  {time.time() - t0:.0f}s", flush=True)
    agg = aggregate(results, args)
    out = {"meta": {"ues": args.ues, "duration_s": args.duration, "seed": args.seed, "shells": args.shells},
           "audit": {s: {k: v for k, v in a.items() if k != "_raw"} for s, a in aud.items()}, "mobility": agg}
    with open(os.path.join(ROOT, "results", "tle_validation.json"), "w") as f:
        json.dump(out, f, indent=1)
    write_md(aud, agg, args)
    write_tex(aud, agg, args)
    make_figures(aud, agg, args)
    print(f"done in {time.time() - t0:.0f}s")


if __name__ == "__main__":
    main()
