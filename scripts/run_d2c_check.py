# Copyright (c) 2026 Sunny Arelli
# Author: Sunny Arelli
# SPDX-License-Identifier: Apache-2.0

"""Link budget calibrated to measured direct-to-cell signal levels.

Usage:
    python scripts/run_d2c_check.py [--workers N]

Crowdsourced measurements of a deployed LEO direct-to-cell service (Starlink/T-Mobile, PCS band,
2x5 MHz; Garcia-Cabeza et al., IEEE Commun. Mag. 2026) report a median downlink SINR of about
0 dB, roughly 12 dB below the TR 38.821 Set-1 link budget of the main study. This script
1. calibrates the EIRP density of a 1.99 GHz / 5 MHz link so that the pooled median served SINR
   over the three environments is 0 dB, on development seeds only (seed 9090), and
2. repeats the main comparison on fresh UEs (seed 2026 + 41) with that link.
Outputs: results/d2c_check.json, results/d2c_check.md, paper/generated/tab_d2c.tex, macros_d2c.tex.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, ".."))

import run_experiments as R  # noqa: E402
from ephemo6g import A3Policy, LinkBudget  # noqa: E402

TARGET_MEDIAN_SINR_DB = 0.0
DEV_SEED, TEST_SEED = 9090, 2026 + 41
POLS = ["A3", "PLAN", "PRED-K", "EPHEMO", "EPHEMO-A", "EPHEMO-H"]
# EPHEMO-H: EPHEMO with the low-SINR handover options (early trigger on the optimistic bound,
# 3 dB hysteresis), chosen on the development seeds among several variants.
EPHEMO_H = {"early_trigger": "upper", "ho_hysteresis_db": 3.0}
KPIS = ["rlf_per_min", "meas_energy_mj_per_min", "handovers_per_min", "mean_sinr_db", "outage_pct"]


def link(eirp):
    return replace(LinkBudget(), carrier_hz=1.99e9, bandwidth_hz=5e6, eirp_density_dbw_per_mhz=eirp)


def tasks(n, seed, eirp, policies, keep_sinr=False):
    out = []
    ues = R.drop_ues(n, np.random.default_rng(seed))
    for sc in R.SCENARIOS:
        for u, (site, lat, lon) in enumerate(ues):
            out.append({"duration": 1800.0, "eph_err": 300.0, "track_seed": seed, "scenario": sc, "ue": u,
                        "lat": lat, "lon": lon, "sky_seed": [seed, 41, u, R.SCENARIOS.index(sc)],
                        "ctx_seed": 700_000 + 10_000 * R.SCENARIOS.index(sc) + u, "run_seed": 1000 + u,
                        "eirp": eirp, "policies": policies, "keep_sinr": keep_sinr})
    return out


def run(t):
    cfg, tracks = R._tracks(t["duration"], t["eph_err"], t["track_seed"])
    sky = R.make_skyline(t["scenario"], np.random.default_rng(t["sky_seed"]))
    ctx = R.build_ue_context(R.WalkerDelta(), cfg, link(t["eirp"]), sky, t["lat"], t["lon"], *tracks,
                             seed=t["ctx_seed"])
    rows = {}
    for lab in t["policies"]:
        if lab == "A3":
            pol = A3Policy()
        elif lab == "EPHEMO-H":
            pol = R.EphemoPolicy(**EPHEMO_H)
        else:
            pol = R.make_policy(R.SPECS[lab])
        m = R.run_policy(ctx, pol, seed=t["run_seed"])
        rows[lab] = {k: float(m[k]) for k in KPIS}
        if t["keep_sinr"]:
            rows[lab]["served"] = m["served_sinr"][::4].astype(np.float32)
    return t["scenario"], t["ue"], rows


def median_sinr(ex, eirp, n):
    res = list(ex.map(run, tasks(n, DEV_SEED, eirp, ["PRED-K"], keep_sinr=True), chunksize=2))
    return float(np.median(np.concatenate([r[2]["PRED-K"]["served"] for r in res])))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) - 1))
    ap.add_argument("--ues", type=int, default=40)
    ap.add_argument("--dev-ues", type=int, default=10)
    a = ap.parse_args()
    t0 = time.time()
    with ProcessPoolExecutor(a.workers) as ex:
        # 1. calibration on development seeds: bisection on the EIRP density
        lo, hi = 0.0, 34.0
        m_lo, m_hi = median_sinr(ex, lo, a.dev_ues), median_sinr(ex, hi, a.dev_ues)
        trace = [(lo, m_lo), (hi, m_hi)]
        for _ in range(7):
            mid = 0.5 * (lo + hi)
            m = median_sinr(ex, mid, a.dev_ues)
            trace.append((mid, m))
            if m < TARGET_MEDIAN_SINR_DB:
                lo = mid
            else:
                hi = mid
        eirp = round(0.5 * (lo + hi), 2)
        # 2. evaluation on fresh UEs
        res = list(ex.map(run, tasks(a.ues, TEST_SEED, eirp, POLS, keep_sinr=True), chunksize=2))
    out = {"meta": {"eirp_dbw_per_mhz": eirp, "carrier_hz": 1.99e9, "bandwidth_hz": 5e6,
                    "target_median_sinr_db": TARGET_MEDIAN_SINR_DB, "calibration_trace": trace,
                    "dev_seed": DEV_SEED, "test_seed": TEST_SEED, "ues": a.ues, "wall_s": round(time.time() - t0)}}
    allserved = np.concatenate([r[2]["PRED-K"]["served"] for r in res])
    out["meta"]["test_median_sinr_db"] = float(np.median(allserved))
    out["meta"]["test_sinr_p10_p90_db"] = [float(np.percentile(allserved, 10)), float(np.percentile(allserved, 90))]
    rng = np.random.default_rng(TEST_SEED)
    for sc in R.SCENARIOS:
        rs = sorted([r for r in res if r[0] == sc], key=lambda r: r[1])
        d = {lab: {k: float(np.mean([r[2][lab][k] for r in rs])) for k in KPIS} for lab in POLS}
        for ref in ("PRED-K", "A3", "PLAN", "EPHEMO-H"):
            for k in ("rlf_per_min", "meas_energy_mj_per_min", "handovers_per_min"):
                diff = np.array([r[2]["EPHEMO"][k] - r[2][ref][k] for r in rs])
                bs = rng.choice(diff, size=(5000, diff.size)).mean(axis=1)
                from scipy.stats import wilcoxon
                p = 1.0 if np.allclose(diff, 0) else float(wilcoxon(diff, zero_method="pratt").pvalue)
                d[f"paired_{ref}_{k}"] = {"mean": float(diff.mean()), "ci_lo": float(np.percentile(bs, 2.5)),
                                          "ci_hi": float(np.percentile(bs, 97.5)), "p": p}
        out[sc] = d
    rd = os.path.join(HERE, "..", "results")
    json.dump(out, open(os.path.join(rd, "d2c_check.json"), "w"), indent=1)
    write_outputs(out)
    print(open(os.path.join(rd, "d2c_check.md")).read())
    print(f"done in {time.time() - t0:.0f} s")


def write_outputs(out):
    m = out["meta"]
    names = {"open": "Open sky", "suburban": "Suburban", "urban_canyon": "Urban canyon"}
    L = [f"# Link budget calibrated to measured direct-to-cell SINR", "",
         f"EIRP density {m['eirp_dbw_per_mhz']} dBW/MHz at 1.99 GHz, 5 MHz (calibrated on dev seed {m['dev_seed']}).",
         f"Test median served SINR {m['test_median_sinr_db']:.1f} dB (10-90%: {m['test_sinr_p10_p90_db'][0]:.1f} to "
         f"{m['test_sinr_p10_p90_db'][1]:.1f} dB), {m['ues']} fresh UEs per environment.", "",
         "| Env. | Policy | RLF+HOF/min | Energy mJ/min | HO/min | Mean SINR dB |", "|---|---|---|---|---|---|"]
    for sc in R.SCENARIOS:
        for lab in POLS:
            v = out[sc][lab]
            L.append(f"| {sc} | {lab} | {v['rlf_per_min']:.3f} | {v['meas_energy_mj_per_min']:.1f} | "
                     f"{v['handovers_per_min']:.2f} | {v['mean_sinr_db']:.1f} |")
    L += ["", "Paired EPHEMO minus reference (mean [95% CI], Wilcoxon p):", ""]
    for sc in R.SCENARIOS:
        for ref in ("PRED-K", "A3", "PLAN"):
            for k in ("rlf_per_min", "meas_energy_mj_per_min"):
                q = out[sc][f"paired_{ref}_{k}"]
                L.append(f"- {sc} vs {ref}, {k}: {q['mean']:+.3f} [{q['ci_lo']:+.3f}, {q['ci_hi']:+.3f}], p={q['p']:.2g}")
    rd = os.path.join(HERE, "..", "results")
    open(os.path.join(rd, "d2c_check.md"), "w").write("\n".join(L) + "\n")
    T = ["% Auto-generated by scripts/run_d2c_check.py -- do not edit.", "\\begin{table}[t]", "\\centering",
         "\\caption{Link budget calibrated to the median SINR measured on a deployed direct-to-cell service "
         f"({m['eirp_dbw_per_mhz']:.1f}~dBW/MHz, 1.99~GHz, 5~MHz; {m['ues']} fresh UEs per environment): "
         "RLF+HOF per minute / measurement energy in mJ per minute}", "\\label{tab:d2c}", "\\footnotesize",
         "\\setlength{\\tabcolsep}{2.5pt}", "\\begin{fitcol}", "\\begin{tabular}{l" + "c" * len(POLS) + "}",
         "\\toprule", "Env. & " + " & ".join(POLS) + " \\\\", "\\midrule"]
    for sc in R.SCENARIOS:
        cells = []
        for lab in POLS:
            v = out[sc][lab]
            e = v["meas_energy_mj_per_min"]
            c = f"{v['rlf_per_min']:.2f}\\,/\\,{e:.0f}" if e >= 10 else f"{v['rlf_per_min']:.2f}\\,/\\,{e:.1f}"
            cells.append("\\textbf{" + c + "}" if lab == "EPHEMO" else c)
        T.append(f"{names[sc]} & " + " & ".join(cells) + " \\\\")
    T += ["\\bottomrule", "\\end{tabular}", "\\end{fitcol}", "\\end{table}"]
    gd = os.path.join(HERE, "..", "paper", "generated")
    open(os.path.join(gd, "tab_d2c.tex"), "w").write("\n".join(T) + "\n")
    u = out["urban_canyon"]
    red = lambda a, b: f"{100 * (1 - a / b):.0f}" if b > 0 else "0"  # noqa: E731
    M = {"dcEirp": f"{m['eirp_dbw_per_mhz']:.1f}", "dcMedSinr": f"{m['test_median_sinr_db']:.1f}",
         "dcSinrLo": f"{m['test_sinr_p10_p90_db'][0]:.1f}", "dcSinrHi": f"{m['test_sinr_p10_p90_db'][1]:.1f}",
         "dcUes": str(m["ues"]),
         "dcUrbanRlfEphemo": f"{u['EPHEMO']['rlf_per_min']:.2f}", "dcUrbanRlfPredk": f"{u['PRED-K']['rlf_per_min']:.2f}",
         "dcUrbanRlfAthree": f"{u['A3']['rlf_per_min']:.2f}",
         "dcUrbanRedEnergyPredk": red(u["EPHEMO"]["meas_energy_mj_per_min"], u["PRED-K"]["meas_energy_mj_per_min"]),
         "dcUrbanPairedRlfPredkP": f"{u['paired_PRED-K_rlf_per_min']['p']:.2g}",
         "dcOpenRedEnergyPredk": red(out["open"]["EPHEMO"]["meas_energy_mj_per_min"],
                                     out["open"]["PRED-K"]["meas_energy_mj_per_min"])}
    o = out["open"]
    for pre, d in (("dcOpen", o), ("dcUrban", u)):
        for lab, tag in (("EPHEMO", "Ephemo"), ("PRED-K", "Predk"), ("EPHEMO-H", "H"), ("PLAN", "Plan")):
            M[f"{pre}Energy{tag}"] = f"{d[lab]['meas_energy_mj_per_min']:.0f}" if d[lab]['meas_energy_mj_per_min'] >= 10 \
                else f"{d[lab]['meas_energy_mj_per_min']:.1f}"
            M[f"{pre}Ho{tag}"] = f"{d[lab]['handovers_per_min']:.1f}"
            M[f"{pre}Rlf{tag}"] = f"{d[lab]['rlf_per_min']:.2f}"
    M["dcOpenRedRlfPredk"] = red(o["EPHEMO"]["rlf_per_min"], o["PRED-K"]["rlf_per_min"])
    M["dcUrbanRedRlfPredkPct"] = red(u["EPHEMO"]["rlf_per_min"], u["PRED-K"]["rlf_per_min"])
    M["dcEnergyFactorOpen"] = f"{o['EPHEMO']['meas_energy_mj_per_min'] / o['PRED-K']['meas_energy_mj_per_min']:.1f}"
    open(os.path.join(gd, "macros_d2c.tex"), "w").write(
        "% Auto-generated by scripts/run_d2c_check.py -- do not edit.\n" +
        "".join(f"\\newcommand{{\\{k}}}{{{v}}}\n" for k, v in M.items()))


if __name__ == "__main__":
    main()
