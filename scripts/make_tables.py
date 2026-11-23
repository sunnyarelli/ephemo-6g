# Copyright (c) 2026 Sunny Arelli
# Author: Sunny Arelli
# SPDX-License-Identifier: Apache-2.0

"""Generate the LaTeX tables and number macros of the EPHEMO-6G papers from results/*.json.

Usage:
    python scripts/make_tables.py

Writes ``paper/generated/*.tex``. Nothing in the papers' tables is typed by hand, so every
6G NTN number in the manuscripts traces back to scripts/run_experiments.py.
"""

from __future__ import annotations

import json
import os

ROOT = os.path.join(os.path.dirname(__file__), "..")
POL = ["A3", "CHO-T", "LCB-CHO", "PLAN", "PRED-K", "EPHEMO", "EPHEMO-A"]
BASE = ["A3", "CHO-T", "LCB-CHO", "PLAN", "PRED-K"]
ENV = {"open": "Open sky", "suburban": "Suburban", "urban_canyon": "Urban canyon"}


def pm(v, nd=2, ci=True):
    m, h = v
    return f"{m:.{nd}f}$\\pm${h:.{nd}f}" if ci else f"{m:.{nd}f}"


def sig(p):
    return "$<$0.001" if p < 1e-3 else f"{p:.3f}"


def main_table(agg, study, caption, label, ues):
    rows = [("RLF+HOF /min", "rlf_per_min", 3), ("HO /min", "handovers_per_min", 2),
            ("Mean SINR [dB]", "mean_sinr_db", 1), ("Nbr meas. /s", "neighbour_meas_per_s", 3),
            ("Energy [mJ/min]", "meas_energy_mj_per_min", 1), ("Gap load [\\%]", "gap_load_pct", 1)]
    L = ["\\begin{table*}[t]", "\\centering", f"\\caption{{{caption}}}", f"\\label{{{label}}}",
         "\\footnotesize", "\\setlength{\\tabcolsep}{2.4pt}",
         "\\begin{tabular}{ll" + "c" * len(POL) + "}", "\\toprule",
         "Env. & KPI & " + " & ".join(POL) + " \\\\", "\\midrule"]
    for sc, name in ENV.items():
        for i, (lab, k, nd) in enumerate(rows):
            vals = [agg[study][sc][p][k] for p in POL]
            cells = []
            for p, v in zip(POL, vals):
                c = f"{v[0]:.{nd}f}" if k in ("ping_pong_pct", "mean_sinr_db", "gap_load_pct", "outage_pct",
                                               "handovers_per_min") else pm(v, nd)
                if p == "EPHEMO" and k in ("neighbour_meas_per_s", "meas_energy_mj_per_min"):
                    c = "\\textbf{" + c + "}"
                cells.append(c)
            env = f"\\multirow{{{len(rows)}}}{{*}}{{\\rotatebox{{90}}{{{name}}}}}" if i == 0 else ""
            L.append(f"{env} & {lab} & " + " & ".join(cells) + " \\\\")
        L.append("\\midrule" if sc != "urban_canyon" else "\\bottomrule")
    L += ["\\end{tabular}", "\\end{table*}"]
    return "\n".join(L)


def paired_table(agg):
    L = ["\\begin{table}[t]", "\\centering",
         "\\caption{Paired difference EPHEMO $-$ baseline, urban canyon, S-band (mean [95\\% bootstrap CI], Wilcoxon $p$)}",
         "\\label{tab:paired}", "\\footnotesize", "\\setlength{\\tabcolsep}{2pt}",
         "\\begin{tabular}{lcc}", "\\toprule", "Baseline & $\\Delta$RLF+HOF /min & $\\Delta$Energy [mJ/min] \\\\", "\\midrule"]
    d = agg["paired"]["main"]["urban_canyon"]
    for b in BASE:
        r, e = d[b]["rlf_per_min"], d[b]["meas_energy_mj_per_min"]
        L.append(f"{b} & {r['mean']:+.3f} [{r['ci_lo']:+.3f}, {r['ci_hi']:+.3f}], {sig(r['p'])} & "
                 f"{e['mean']:+.1f} [{e['ci_lo']:+.1f}, {e['ci_hi']:+.1f}], {sig(e['p'])} \\\\")
    L += ["\\bottomrule", "\\end{tabular}", "\\end{table}"]
    return "\n".join(L)


def ablation_table(agg, n):
    L = ["\\begin{table}[t]", "\\centering", f"\\caption{{Ablation, urban canyon (mean $\\pm$ 95\\% CI, {n} UEs)}}",
         "\\label{tab:ablation}", "\\footnotesize", "\\setlength{\\tabcolsep}{2pt}", "\\begin{tabular}{lccc}",
         "\\toprule", "Variant & RLF+HOF/min & Nbr meas./s & mJ/min \\\\", "\\midrule"]
    short = {"no confidence-bound pruning": "no CB pruning", "PRED-K (fixed top-K schedule)": "PRED-K (fixed top-3)",
             "point prediction (z=0)": "point prediction ($z=0$)"}
    for name, v in agg["ablation"].items():
        L.append(f"{short.get(name, name)} & {pm(v['rlf_per_min'], 3)} & {pm(v['neighbour_meas_per_s'], 3)} & "
                 f"{pm(v['meas_energy_mj_per_min'], 1)} \\\\")
    L += ["\\bottomrule", "\\end{tabular}", "\\end{table}"]
    return "\n".join(L)


def cal_table(agg, n):
    L = ["\\begin{table}[t]", "\\centering", f"\\caption{{Interval miss rate and cost (mean $\\pm$ 95\\% CI, {n} UEs)}}",
         "\\label{tab:cal}", "\\footnotesize", "\\setlength{\\tabcolsep}{2.5pt}", "\\begin{tabular}{llcccc}",
         "\\toprule", "Env. & Policy & Miss [\\%] & $z$ & mJ/min & RLF/min \\\\", "\\midrule"]
    short = {"open": "open", "suburban": "sub.", "urban_canyon": "urban"}
    for sc, d in agg["calibration"].items():
        for p, v in d.items():
            L.append(f"{short.get(sc, sc)} & {p} & {pm(v['interval_miss_pct'], 1)} & {v['final_z'][0]:.2f} & "
                     f"{pm(v['meas_energy_mj_per_min'], 1)} & {pm(v['rlf_per_min'], 3)} \\\\")
    L += ["\\bottomrule", "\\end{tabular}", "\\end{table}"]
    return "\n".join(L)


def sweep_table(agg):
    pols = ["CHO-T", "LCB-CHO", "PLAN", "PRED-K", "EPHEMO"]
    L = ["\\begin{table}[t]", "\\centering", "\\caption{Urban-canyon RLF+HOF /min vs.\\ ephemeris along-track error}",
         "\\label{tab:sweep}", "\\scriptsize", "\\setlength{\\tabcolsep}{1.5pt}", "\\begin{tabular}{l" + "c" * 5 + "}",
         "\\toprule", "$\\sigma_e$ & " + " & ".join(pols) + " \\\\", "\\midrule"]
    for err, v in agg["sweep"].items():
        lab = f"{int(err) / 1000:g}~km"
        L.append(f"{lab} & " + " & ".join(pm(v[p]["rlf_per_min"], 3) for p in pols) + " \\\\")
    L += ["\\bottomrule", "\\end{tabular}", "\\end{table}"]
    return "\n".join(L)


def macros(agg):
    """Number macros used in the text, e.g. \\resUrbanEphemoRlf."""
    out = []

    def mac(name, val):
        out.append(f"\\newcommand{{\\{name}}}{{{val}}}")

    envs = {"open": "Open", "suburban": "Sub", "urban_canyon": "Urban"}
    keys = {"rlf_per_min": ("Rlf", 3), "neighbour_meas_per_s": ("Nbr", 3), "meas_energy_mj_per_min": ("Energy", 1),
            "gap_load_pct": ("GapLoad", 0), "gap_interruption_pct": ("GapInt", 2), "mean_sinr_db": ("Sinr", 1),
            "battery_pct_per_day": ("Battery", 3), "outage_pct": ("Outage", 2), "handovers_per_min": ("Ho", 2),
            "ping_pong_pct": ("Pp", 1)}
    tag = {"A3": "Athree", "CHO-T": "Chot", "LCB-CHO": "Lcb", "PLAN": "Plan", "PRED-K": "Predk",
           "EPHEMO": "Ephemo", "EPHEMO-A": "Ephemoa"}
    for study, s in (("main", "res"), ("ka", "ka")):
        for sc, e in envs.items():
            for p, t in tag.items():
                for k, (kn, nd) in keys.items():
                    mac(f"{s}{e}{t}{kn}", f"{agg[study][sc][p][k][0]:.{nd}f}")
    for study, s in (("main", "res"), ("ka", "ka")):
        for sc, e in envs.items():
            ep = agg[study][sc]["EPHEMO"]
            for b in BASE:
                for k, kn in (("neighbour_meas_per_s", "Nbr"), ("meas_energy_mj_per_min", "Energy"),
                              ("rlf_per_min", "Rlf")):
                    base = agg[study][sc][b][k][0]
                    red = 100.0 * (1 - ep[k][0] / base) if base > 0 else float("nan")
                    mac(f"{s}{e}Red{kn}{tag[b]}", f"{red:.0f}")
    r = agg["residuals"]
    mac("resHoCount", r["handovers"])
    mac("resDelayMed", f"{r['delay_us_median']:.2f}")
    mac("resDelayPnn", f"{r['delay_us_p99']:.2f}")
    mac("resDopMed", f"{r['doppler_hz_median']:.1f}")
    mac("resDopPnn", f"{r['doppler_hz_p99']:.0f}")
    mac("resModelBytes", agg["model_bytes"])
    for fam, d in agg["pareto_dominance"].items():
        t = tag[fam]
        mac(f"par{t}Dom", d["dominated_by_ephemo"])
        mac(f"par{t}Pts", d["points"])
    if "energy_models" in agg:
        for sc, e in envs.items():
            ep, pk = agg["main"][sc]["EPHEMO"], agg["main"][sc]["PRED-K"]
            for k, kn in (("rel_energy_light_per_min", "Light"), ("rel_energy_deep_per_min", "Deep"),
                          ("meas_occasions_per_s", "Occ")):
                mac(f"em{e}Red{kn}", f"{100.0 * (1 - ep[k][0] / pk[k][0]):.0f}")
            for r in ("1", "10"):
                x = agg["energy_models"][sc]["ratio"][r]
                mac(f"em{e}RedRatio{'One' if r == '1' else 'Ten'}",
                    f"{100.0 * (1 - x['EPHEMO'][0] / x['PRED-K'][0]):.0f}")
            mac(f"em{e}PairedLightP", ptxt(agg["energy_models"][sc]["paired_vs_PRED-K"]["rel_energy_light_per_min"]["p"]))
    m = agg["meta"]
    mac("nUes", m["ues"])
    mac("nKaUes", m["ka_ues"])
    mac("nSweepUes", m["sweep_ues"])
    return "\n".join(out)


# --------------------------------------------------------------------------- extension studies

MOVING = ["A3", "CHO-T", "LCB-CHO", "PLAN", "PRED-K", "EPHEMO", "EPHEMO-A", "EPHEMO-A (20% target)",
          "EPHEMO (world-fixed bins)"]
AREA = {"london_city": "City of London", "manchester": "Manchester", "didsbury": "Didsbury (suburban)"}


def moving_table(ext):
    n = ext["meta"].get("mobility_ues", ext["meta"]["ues"])
    mob = ext["mobility"]
    L = ["\\begin{table}[t]", "\\centering",
         f"\\caption{{Moving UEs in urban street canyons ({n} UEs per profile, 30 min each). PLAN, PRED-K and "
         "EPHEMO learn relative to the direction of travel, except the last row.}",
         "\\label{tab:moving}", "\\footnotesize", "\\setlength{\\tabcolsep}{3pt}", "\\begin{fitcol}",
         "\\begin{tabular}{lcccc}", "\\toprule",
         " & \\multicolumn{2}{c}{Pedestrian, 1.4 m/s} & \\multicolumn{2}{c}{Vehicle, 13.9 m/s} \\\\",
         "Policy & RLF+HOF/min & mJ/min & RLF+HOF/min & mJ/min \\\\", "\\midrule"]
    for lab in MOVING:
        cells = []
        for g in ("pedestrian", "vehicle"):
            v = mob[g][lab]
            r, e = f"{v['rlf_per_min'][0]:.3f}", f"{v['meas_energy_mj_per_min'][0]:.1f}"
            if lab == "EPHEMO":
                r, e = "\\textbf{" + r + "}", "\\textbf{" + e + "}"
            cells += [r, e]
        name = {"EPHEMO (world-fixed bins)": "EPHEMO, north-fixed bins",
                "EPHEMO-A (20% target)": "EPHEMO-A, 20\\% target"}.get(lab, lab)
        if lab.startswith("EPHEMO (world"):
            L.append("\\midrule")
        L.append(f"{name} & " + " & ".join(cells) + " \\\\")
    L += ["\\bottomrule", "\\end{tabular}", "\\end{fitcol}", "\\end{table}"]
    return "\n".join(L)


CITY_POL = ["A3", "CHO-T", "LCB-CHO", "PLAN", "PRED-K", "EPHEMO", "EPHEMO-A"]


def city_table(ext):
    """Real UK streets with LiDAR skylines: static UEs per area, then moving UEs."""
    n = ext["meta"]["ues"]
    L = ["\\begin{table*}[t]", "\\centering",
         f"\\caption{{Real UK streets with LiDAR skylines ({n} UEs per row, 30 min each): RLF+HOF per minute / "
         "measurement energy in mJ per minute. Static UEs stand at random points of the street network; moving UEs "
         "walk or drive it. Moving rows use direction-of-travel bins.}", "\\label{tab:city}", "\\footnotesize",
         "\\setlength{\\tabcolsep}{2pt}", "\\begin{tabular}{llc" + "c" * len(CITY_POL) + "}", "\\toprule",
         "Area & UE & Horizon & " + " & ".join(CITY_POL) + " \\\\", "\\midrule"]
    rows = [(a, "static", ext["city"][a]) for a in AREA if a in ext.get("city", {})]
    rows += [(a, prof, ext["city_moving"][f"{a} {prof}"]) for a in AREA for prof in ("pedestrian", "vehicle")
             if f"{a} {prof}" in ext.get("city_moving", {})]
    for i, (a, prof, d) in enumerate(rows):
        if i and prof == "pedestrian" and rows[i - 1][1] == "static":
            L.append("\\midrule")
        hz = f"{d['_horizon_median_deg'][0]:.0f}$^\\circ$" if "_horizon_median_deg" in d else "--"
        cells = []
        for p in CITY_POL:
            c = f"{d[p]['rlf_per_min'][0]:.2f}\\,/\\,{d[p]['meas_energy_mj_per_min'][0]:.1f}"
            cells.append("\\textbf{" + c + "}" if p == "EPHEMO" else c)
        L.append(f"{AREA[a]} & {prof} & {hz} & " + " & ".join(cells) + " \\\\")
    L += ["\\bottomrule", "\\end{tabular}", "\\end{table*}"]
    return "\n".join(L)


def energy_table(agg):
    """EPHEMO's measurement-energy saving over PRED-K under different energy models (main study)."""
    L = ["\\begin{table}[t]", "\\centering",
         "\\caption{EPHEMO's measurement-energy saving over PRED-K under different energy models "
         f"(main study, {agg['meta']['ues']} UEs per environment)}}", "\\label{tab:energy}", "\\footnotesize",
         "\\setlength{\\tabcolsep}{3pt}", "\\begin{fitcol}", "\\begin{tabular}{lccc}", "\\toprule",
         "Energy model & Open & Suburban & Urban \\\\", "\\midrule"]

    def red(sc, key=None, ratio=None):
        if ratio is not None:
            e = agg["energy_models"][sc]["ratio"][ratio]
            a, b = e["EPHEMO"][0], e["PRED-K"][0]
        else:
            a, b = agg["main"][sc]["EPHEMO"][key][0], agg["main"][sc]["PRED-K"][key][0]
        return f"{100.0 * (1 - a / b):.0f}\\%"
    rows = [("Absolute (150 mW on-time), $r=3$", dict(key="meas_energy_mj_per_min")),
            ("Equal sample cost, $r=1$", dict(ratio="1")), ("Costly gaps, $r=10$", dict(ratio="10")),
            ("TR 38.840, light-sleep exits", dict(key="rel_energy_light_per_min")),
            ("TR 38.840, deep-sleep exits", dict(key="rel_energy_deep_per_min")),
            ("Measurement occasions", dict(key="meas_occasions_per_s"))]
    for lab, kw in rows:
        L.append(f"{lab} & " + " & ".join(red(sc, **kw) for sc in ENV) + " \\\\")
    L += ["\\bottomrule", "\\end{tabular}", "\\end{fitcol}", "\\end{table}"]
    return "\n".join(L)


def lucb_table(ext):
    n = ext["meta"]["ues"]
    L = ["\\begin{table}[t]", "\\centering",
         f"\\caption{{Textbook best-arm identification (LUCB) vs.\\ EPHEMO, same predictor and triggers ({n} UEs per "
         "environment)}", "\\label{tab:lucb}", "\\footnotesize", "\\setlength{\\tabcolsep}{3pt}", "\\begin{fitcol}",
         "\\begin{tabular}{llccc}", "\\toprule", "Env. & Policy & RLF+HOF/min & HO/min & mJ/min \\\\", "\\midrule"]
    for sc, name in ENV.items():
        for i, lab in enumerate(("PRED-K", "LUCB", "EPHEMO")):
            v = ext["lucb"][sc][lab]
            e = f"{v['meas_energy_mj_per_min'][0]:.1f}"
            e = "\\textbf{" + e + "}" if lab == "EPHEMO" else e
            env = f"\\multirow{{3}}{{*}}{{{name}}}" if i == 0 else ""
            L.append(f"{env} & {lab} & {v['rlf_per_min'][0]:.3f} & {v['handovers_per_min'][0]:.2f} & {e} \\\\")
        L.append("\\midrule" if sc != "urban_canyon" else "\\bottomrule")
    L += ["\\end{tabular}", "\\end{fitcol}", "\\end{table}"]
    return "\n".join(L)


def sens_table(ext):
    n = ext["meta"]["ues"]
    d = ext["sensitivity"]["urban"]
    L = ["\\begin{table}[t]", "\\centering",
         f"\\caption{{Parameter sensitivity of EPHEMO, urban canyon ({n} UEs, one parameter changed at a time "
         "from the default $B=3$, $w_{\\min}=10$~s, $T_{\\mathrm{plan}}=60$~s)}",
         "\\label{tab:sens}", "\\footnotesize", "\\setlength{\\tabcolsep}{3pt}", "\\begin{fitcol}",
         "\\begin{tabular}{lccc}",
         "\\toprule", "Setting & RLF+HOF/min & Nbr meas./s & mJ/min \\\\", "\\midrule"]
    for lab, v in d.items():
        if lab.startswith("_"):
            continue
        name = (lab.replace("w_min", "$w_{\\min}$").replace("T_plan", "$T_{\\mathrm{plan}}$")
                .replace("B=", "$B$=").replace("default ($B$=3, w=10 s, T=60 s)", "Default"))
        if lab == "PRED-K":
            L.append("\\midrule")
        L.append(f"{name} & {pm(v['rlf_per_min'], 3)} & {pm(v['neighbour_meas_per_s'], 3)} & "
                 f"{pm(v['meas_energy_mj_per_min'], 1)} \\\\")
    L += ["\\bottomrule", "\\end{tabular}", "\\end{fitcol}", "\\end{table}"]
    return "\n".join(L)


def caldev_table(cd):
    """Grouped calibration on development seeds (scripts/explore_calibration.py)."""
    g3 = ("pedestrian", "vehicle", "static urban canyon")
    L = ["\\begin{table}[t]", "\\centering",
         f"\\caption{{Grouped confidence calibration, development seed ({cd['meta']['ues']} UEs per column, 30 min "
         "each): achieved miss rate [\\%] / measurement energy [mJ/min]. Grouped rows target 10\\%; "
         "``fast'' uses a 4$\\times$ larger step.}", "\\label{tab:caldev}", "\\footnotesize",
         "\\setlength{\\tabcolsep}{3pt}", "\\begin{fitcol}", "\\begin{tabular}{lccc}", "\\toprule",
         "Calibration & Pedestrian & Vehicle & Static canyon \\\\", "\\midrule"]
    labels = list(cd["groups"][g3[0]])
    for i, lab in enumerate(labels):
        if lab == "PRED-K":
            continue
        if i and cd["groups"][g3[0]][lab]["grouped"] and not cd["groups"][g3[0]][labels[i - 1]]["grouped"]:
            L.append("\\midrule")
        cells = []
        for g in g3:
            v = cd["groups"][g][lab]
            cells.append(f"{v['miss_pct']:.0f} / {v['energy_mj_per_min']:.1f}")
        name = lab.replace("%", "\\%").replace("z = 1", "$z=1$").replace("single z", "single $z$")
        L.append(f"{name} & " + " & ".join(cells) + " \\\\")
    L += ["\\midrule", "PRED-K & " + " & ".join(f"-- / {cd['groups'][g]['PRED-K']['energy_mj_per_min']:.1f}"
                                                for g in g3) + " \\\\",
          "\\bottomrule", "\\end{tabular}", "\\end{fitcol}", "\\end{table}"]
    return "\n".join(L)


def caldev_macros(cd):
    out = []
    gaps = [v["gap_mj_per_min"] for d in cd["groups"].values() for v in d.values()
            if v["grouped"] and v["gap_mj_per_min"] is not None]
    miss = [v["miss_pct"] for d in cd["groups"].values() for v in d.values() if v["grouped"]]
    single = [d["single z, 10%"]["miss_pct"] for d in cd["groups"].values()]
    out.append(f"\\newcommand{{\\caldevGapMin}}{{{min(gaps):+.1f}}}")
    out.append(f"\\newcommand{{\\caldevGapMax}}{{{max(gaps):+.1f}}}")
    out.append(f"\\newcommand{{\\caldevGroupedMissMin}}{{{min(miss):.0f}}}")
    out.append(f"\\newcommand{{\\caldevSingleMissMax}}{{{max(single):.0f}}}")
    out.append(f"\\newcommand{{\\nCaldevUes}}{{{cd['meta']['ues']}}}")
    return "\n".join(out)


def field_table(fv):
    """Field check on measured satellite signals (scripts/run_field_validation.py)."""
    L = ["\\begin{table}[t]", "\\centering",
         "\\caption{Field check on measured C/N0 (UrbanNav, Hong Kong urban canyons). Blocked: satellites in view "
         "that were not tracked or arrived $\\ge$10~dB below line of sight. Miss: interval miss rate. Wrong: "
         "usable/not-usable decisions taken without measurement and contradicted by the log.}",
         "\\label{tab:field}", "\\footnotesize", "\\setlength{\\tabcolsep}{2.2pt}", "\\begin{fitcol}",
         "\\begin{tabular}{llccccccc}", "\\toprule",
         " & & & \\multicolumn{3}{c}{Miss [\\%]} & \\multicolumn{2}{c}{Wrong [\\%]} & Meas. [\\%] \\\\",
         "Run & Receiver & Blocked [\\%] & $z{=}1$ & A, 10\\% & A, 20\\% & Eph.\\ only & A, 10\\% & A, 10\\% \\\\",
         "\\midrule"]
    prev = None
    for key, r in fv["results"].items():
        run, rx = key.split(" | ")
        if prev and run != prev:
            L.append("\\midrule")
        b, pol = r["blockage"], r["policies"]
        blocked = b["untracked_pct"] + b["attenuated_pct"]
        cells = [f"{blocked:.0f}", f"{pol['EPHEMO']['interval_miss_pct']:.0f}",
                 f"{pol['EPHEMO-A, 10% target']['interval_miss_pct']:.1f}",
                 f"{pol['EPHEMO-A, 20% target']['interval_miss_pct']:.1f}",
                 f"{pol['Ephemeris only']['wrong_pct_of_all']:.0f}",
                 f"{pol['EPHEMO-A, 10% target']['wrong_pct_of_all']:.1f}",
                 f"{pol['EPHEMO-A, 10% target']['measured_pct']:.0f}"]
        name = run.replace("-Urban-1", "") if run != prev else ""
        L.append(f"{name} & {rx.replace(' (phone)', '')} & " + " & ".join(cells) + " \\\\")
        prev = run
    L += ["\\bottomrule", "\\end{tabular}", "\\end{fitcol}", "\\end{table}"]
    return "\n".join(L)


def field_macros(fv):
    out = []

    def mac(name, val):
        out.append(f"\\newcommand{{\\{name}}}{{{val}}}")

    res = list(fv["results"].values())

    def rng(f, nd=0):
        v = [f(r) for r in res]
        return f"{min(v):.{nd}f}", f"{max(v):.{nd}f}"
    pol = lambda r, p, k: r["policies"][p][k]  # noqa: E731
    for name, f, nd in [
        ("Untracked", lambda r: r["blockage"]["untracked_pct"], 0),
        ("Attenuated", lambda r: r["blockage"]["attenuated_pct"], 0),
        ("AttenMed", lambda r: r["blockage"]["attenuated_median_db"], 0),
        ("MissFixed", lambda r: pol(r, "EPHEMO", "interval_miss_pct"), 0),
        ("MissTen", lambda r: pol(r, "EPHEMO-A, 10% target", "interval_miss_pct"), 1),
        ("MissTwenty", lambda r: pol(r, "EPHEMO-A, 20% target", "interval_miss_pct"), 1),
        ("WrongEph", lambda r: pol(r, "Ephemeris only", "wrong_pct_of_all"), 0),
        ("WrongFixed", lambda r: pol(r, "EPHEMO", "wrong_pct_of_all"), 0),
        ("WrongTen", lambda r: pol(r, "EPHEMO-A, 10% target", "wrong_pct_of_all"), 0),
        ("MeasTen", lambda r: pol(r, "EPHEMO-A, 10% target", "measured_pct"), 0),
        ("WrongTwenty", lambda r: pol(r, "EPHEMO-A, 20% target", "wrong_pct_of_all"), 0),
        ("MeasTwenty", lambda r: pol(r, "EPHEMO-A, 20% target", "measured_pct"), 0),
    ]:
        lo, hi = rng(f, nd)
        mac(f"fld{name}Min", lo)
        mac(f"fld{name}Max", hi)
    runs = fv["meta"]["runs"]
    mac("fldMinutes", f"{sum(r['duration_s'] for r in runs.values()) / 60:.0f}")
    mac("fldKm", f"{sum(r['distance_km'] for r in runs.values()):.1f}")
    mac("fldSatEpochs", f"{sum(r['blockage']['sat_epochs'] for r in res):,}".replace(",", "{,}"))
    return "\n".join(out)


def coldstart_table(rc):
    """KPIs from power-on with an empty residual model (scripts/run_reviewer_checks.py)."""
    n = rc["meta"]["cold_ues"]
    L = ["\\begin{table}[t]", "\\centering",
         f"\\caption{{Learning from power-on, urban canyon ({n} UEs): KPIs averaged over the first minutes after "
         "power-on with an empty residual model. Paired: EPHEMO $-$ PRED-K, RLF+HOF/min.}", "\\label{tab:coldstart}",
         "\\footnotesize", "\\setlength{\\tabcolsep}{2.5pt}", "\\begin{fitcol}", "\\begin{tabular}{lccccc}",
         "\\toprule", " & \\multicolumn{2}{c}{RLF+HOF/min} & \\multicolumn{2}{c}{mJ/min} & \\\\",
         "Window & PRED-K & EPHEMO & PRED-K & EPHEMO & Paired ($p$) \\\\", "\\midrule"]
    for g, d in rc["coldstart"].items():
        pk, ep = d["PRED-K"], d["EPHEMO"]
        pv = d["_paired_vs_EPHEMO"]["PRED-K"]["rlf_per_min"]
        L.append(f"{g} & {pk['rlf_per_min'][0]:.3f} & {ep['rlf_per_min'][0]:.3f} & "
                 f"{pk['meas_energy_mj_per_min'][0]:.1f} & {ep['meas_energy_mj_per_min'][0]:.1f} & "
                 f"{pv['mean']:+.3f} ({pv['p']:.2f}) \\\\")
    L += ["\\bottomrule", "\\end{tabular}", "\\end{fitcol}", "\\end{table}"]
    return "\n".join(L)


def a3_table(rc):
    """Event-A3 offset / time-to-trigger sweep against EPHEMO (scripts/run_reviewer_checks.py)."""
    d = rc["a3sweep"]["urban"]
    n = rc["meta"]["a3_ues"]
    L = ["\\begin{table}[t]", "\\centering",
         f"\\caption{{Event A3 with every offset and time-to-trigger (TTT), urban canyon ({n} UEs, 30 min each): "
         "range over offsets of 1, 2, 3 and 5~dB.}", "\\label{tab:a3sweep}", "\\footnotesize",
         "\\setlength{\\tabcolsep}{2.5pt}", "\\begin{fitcol}", "\\begin{tabular}{lcccc}", "\\toprule",
         "Policy & RLF+HOF/min & HO/min & Ping-pong [\\%] & mJ/min \\\\", "\\midrule"]

    def rng(labs, k, nd):
        v = [d[lab][k][0] for lab in labs]
        lo, hi = min(v), max(v)
        return f"{lo:.{nd}f}" if f"{lo:.{nd}f}" == f"{hi:.{nd}f}" else f"{lo:.{nd}f}--{hi:.{nd}f}"
    for ttt in ("0.5", "1", "2"):
        labs = [lab for lab in d if lab.startswith("A3 ") and lab.endswith(f"/ {ttt} s")]
        L.append(f"A3, TTT {ttt}~s & {rng(labs, 'rlf_per_min', 3)} & {rng(labs, 'handovers_per_min', 1)} & "
                 f"{rng(labs, 'ping_pong_pct', 0)} & {rng(labs, 'meas_energy_mj_per_min', 0)} \\\\")
    for lab in ("PRED-K", "EPHEMO"):
        v = d[lab]
        c = (f"{v['rlf_per_min'][0]:.3f} & {v['handovers_per_min'][0]:.1f} & {v['ping_pong_pct'][0]:.0f} & "
             f"{v['meas_energy_mj_per_min'][0]:.1f}")
        L.append(f"{lab} & {c} \\\\")
    L += ["\\bottomrule", "\\end{tabular}", "\\end{fitcol}", "\\end{table}"]
    return "\n".join(L)


def rc_macros(rc):
    out = []

    def mac(name, val):
        out.append(f"\\newcommand{{\\{name}}}{{{val}}}")

    word = {"2 min": "Two", "5 min": "Five", "10 min": "Ten", "30 min": "Thirty"}
    ps = []
    for g, d in rc["coldstart"].items():
        w = word[g]
        pk, ep, ea = d["PRED-K"], d["EPHEMO"], d["EPHEMO-A"]
        mac(f"cs{w}Save", f"{100 * (1 - ep['meas_energy_mj_per_min'][0] / pk['meas_energy_mj_per_min'][0]):.0f}")
        mac(f"cs{w}EnergyEphemo", f"{ep['meas_energy_mj_per_min'][0]:.1f}")
        mac(f"cs{w}EnergyPredk", f"{pk['meas_energy_mj_per_min'][0]:.1f}")
        mac(f"cs{w}RlfEphemo", f"{ep['rlf_per_min'][0]:.3f}")
        mac(f"cs{w}RlfPredk", f"{pk['rlf_per_min'][0]:.3f}")
        mac(f"cs{w}Miss", f"{ep['interval_miss_pct'][0]:.0f}")
        mac(f"cs{w}MissA", f"{ea['interval_miss_pct'][0]:.0f}")
        ps.append(d["_paired_vs_EPHEMO"]["PRED-K"]["rlf_per_min"]["p"])
    mac("csPMin", f"{min(ps):.2f}")
    mac("nColdUes", rc["meta"]["cold_ues"])
    d = rc["a3sweep"]["urban"]
    ep = d["EPHEMO"]
    fast = [lab for lab in d if lab.startswith("A3 ") and lab.endswith("/ 0.5 s")]
    slow = [lab for lab in d if lab.startswith("A3 ") and not lab.endswith("/ 0.5 s")]
    best = d["_best_a3"]
    mac("nAthreeUes", rc["meta"]["a3_ues"])
    mac("aThreeEphemoRlf", f"{ep['rlf_per_min'][0]:.3f}")
    mac("aThreeEphemoEnergy", f"{ep['meas_energy_mj_per_min'][0]:.1f}")
    mac("aThreeEphemoHo", f"{ep['handovers_per_min'][0]:.1f}")
    mac("aThreeFastRlf", f"{max(d[x]['rlf_per_min'][0] for x in fast):.2f}")
    mac("aThreeFastRedRlf", f"{100 * (1 - max(d[x]['rlf_per_min'][0] for x in fast) / ep['rlf_per_min'][0]):.0f}")
    mac("aThreeFastHoMin", f"{min(d[x]['handovers_per_min'][0] for x in fast):.1f}")
    mac("aThreeFastHoMax", f"{max(d[x]['handovers_per_min'][0] for x in fast):.1f}")
    mac("aThreeFastPpMin", f"{min(d[x]['ping_pong_pct'][0] for x in fast):.0f}")
    mac("aThreeFastPpMax", f"{max(d[x]['ping_pong_pct'][0] for x in fast):.0f}")
    mac("aThreeEnergyFactor", f"{min(d[x]['meas_energy_mj_per_min'][0] for x in fast + slow) / ep['meas_energy_mj_per_min'][0]:.0f}")
    pv = d["_paired_vs_EPHEMO"][best]["rlf_per_min"]
    mac("aThreeBestPaired", f"{pv['mean']:+.3f}")
    mac("aThreeBestPairedLo", f"{pv['ci_lo']:+.3f}")
    mac("aThreeBestPairedHi", f"{pv['ci_hi']:+.3f}")
    mac("aThreeBestPairedP", ptxt(pv["p"]))
    mac("aThreeSlowRedMin", f"{100 * (1 - ep['rlf_per_min'][0] / min(d[x]['rlf_per_min'][0] for x in slow)):.0f}")
    mac("aThreeSlowRedMax", f"{100 * (1 - ep['rlf_per_min'][0] / max(d[x]['rlf_per_min'][0] for x in slow)):.0f}")
    return "\n".join(out)


def heading_table(rc):
    """Moving UEs with an erroneous heading estimate (scripts/run_reviewer_checks.py)."""
    n = rc["meta"]["heading_ues"]
    L = ["\\begin{table}[t]", "\\centering",
         f"\\caption{{Heading error of moving UEs (synthetic street grid, {n} UEs per profile, 30 min each): "
         "RLF+HOF per minute / measurement energy in mJ per minute. The error is AR(1) with a 10~s "
         "correlation time.}", "\\label{tab:heading}", "\\footnotesize", "\\setlength{\\tabcolsep}{3pt}",
         "\\begin{fitcol}", "\\begin{tabular}{lcc}", "\\toprule", "Policy & Pedestrian & Vehicle \\\\", "\\midrule"]
    h = rc["heading"]
    labs = [f"{p}, {e} deg error" for p in ("PRED-K", "EPHEMO") for e in ("0", "10", "20")] + ["EPHEMO, north-fixed bins"]
    for lab in labs:
        name = lab.replace(" deg error", "$^\\circ$ error").replace("EPHEMO, north-fixed bins", "EPHEMO, north-fixed, no error")
        cells = [f"{h[g][lab]['rlf_per_min'][0]:.3f}\\,/\\,{h[g][lab]['meas_energy_mj_per_min'][0]:.1f}"
                 for g in ("pedestrian", "vehicle")]
        if lab == "EPHEMO, 0 deg error":
            L.append("\\midrule")
        if lab == "EPHEMO, north-fixed bins":
            L.append("\\midrule")
        L.append(f"{name} & " + " & ".join(cells) + " \\\\")
    L += ["\\bottomrule", "\\end{tabular}", "\\end{fitcol}", "\\end{table}"]
    return "\n".join(L)


def heading_macros(rc):
    out = []

    def mac(name, val):
        out.append(f"\\newcommand{{\\{name}}}{{{val}}}")

    h = rc["heading"]
    word = {"0": "Zero", "10": "Ten", "20": "Twenty"}
    for g, G in (("pedestrian", "Ped"), ("vehicle", "Veh")):
        d = h[g]
        e0 = d["EPHEMO, 0 deg error"]
        for e in ("10", "20"):
            ee = d[f"EPHEMO, {e} deg error"]
            mac(f"hd{G}{word[e]}RlfUp", f"{100 * (ee['rlf_per_min'][0] / e0['rlf_per_min'][0] - 1):.0f}")
            mac(f"hd{G}{word[e]}EnergyUp", f"{100 * (ee['meas_energy_mj_per_min'][0] / e0['meas_energy_mj_per_min'][0] - 1):.0f}")
        for e in ("0", "10", "20"):
            ee, pk = d[f"EPHEMO, {e} deg error"], d[f"PRED-K, {e} deg error"]
            mac(f"hd{G}{word[e]}SaveVsPredk",
                f"{100 * (1 - ee['meas_energy_mj_per_min'][0] / pk['meas_energy_mj_per_min'][0]):.0f}")
            mac(f"hd{G}{word[e]}RlfEphemo", f"{ee['rlf_per_min'][0]:.2f}")
            mac(f"hd{G}{word[e]}RlfPredk", f"{pk['rlf_per_min'][0]:.2f}")
            if "_paired_same_error" in d:
                mac(f"hd{G}{word[e]}PairedRlfP", ptxt(d["_paired_same_error"][e]["rlf_per_min"]["p"]))
                mac(f"hd{G}{word[e]}PairedRlf", f"{d['_paired_same_error'][e]['rlf_per_min']['mean']:+.3f}")
        mac(f"hd{G}NorthRlf", f"{d['EPHEMO, north-fixed bins']['rlf_per_min'][0]:.2f}")
    mac("nHeadingUes", rc["meta"]["heading_ues"])
    return "\n".join(out)


def ptxt(p):
    """A p-value as inline math: $p<0.001$ or $p=0.062$."""
    return "$p<0.001$" if p < 1e-3 else f"$p={p:.2g}$"


def ext_macros(ext):
    out = []

    def mac(name, val):
        out.append(f"\\newcommand{{\\{name}}}{{{val}}}")

    def red(a, b):
        return f"{100.0 * (1 - a / b):.0f}"

    mac("nExtUes", ext["meta"]["ues"])
    mac("nMobUes", ext["meta"].get("mobility_ues", ext["meta"]["ues"]))
    tag = {"pedestrian": "Ped", "vehicle": "Veh"}
    for g, t in tag.items():
        d = ext["mobility"][g]
        ep = d["EPHEMO"]
        for lab, lt in (("A3", "Athree"), ("CHO-T", "Chot"), ("LCB-CHO", "Lcb"), ("PLAN", "Plan"), ("PRED-K", "Predk"),
                        ("EPHEMO (world-fixed bins)", "World"), ("EPHEMO-A", "Ephemoa")):
            mac(f"mov{t}RedRlf{lt}", red(ep["rlf_per_min"][0], d[lab]["rlf_per_min"][0]))
            mac(f"mov{t}RedEnergy{lt}", red(ep["meas_energy_mj_per_min"][0], d[lab]["meas_energy_mj_per_min"][0]))
            mac(f"mov{t}Rlf{lt}", f"{d[lab]['rlf_per_min'][0]:.3f}")
            mac(f"mov{t}Energy{lt}", f"{d[lab]['meas_energy_mj_per_min'][0]:.1f}")
        mac(f"mov{t}RlfEphemo", f"{ep['rlf_per_min'][0]:.3f}")
        mac(f"mov{t}EnergyEphemo", f"{ep['meas_energy_mj_per_min'][0]:.1f}")
        mac(f"mov{t}MissEphemo", f"{ep['interval_miss_pct'][0]:.0f}")
        mac(f"mov{t}MissEphemoa", f"{d['EPHEMO-A']['interval_miss_pct'][0]:.0f}")
        if "EPHEMO-A (20% target)" in d:
            a2, pk = d["EPHEMO-A (20% target)"], d["PRED-K"]
            mac(f"mov{t}MissEphemoaTwenty", f"{a2['interval_miss_pct'][0]:.0f}")
            mac(f"mov{t}EnergyEphemoaTwenty", f"{a2['meas_energy_mj_per_min'][0]:.1f}")
            mac(f"mov{t}RlfEphemoaTwenty", f"{a2['rlf_per_min'][0]:.3f}")
            mac(f"mov{t}RedEnergyTwentyPredk", red(a2["meas_energy_mj_per_min"][0], pk["meas_energy_mj_per_min"][0]))
            mac(f"mov{t}RedRlfTwentyPredk", red(a2["rlf_per_min"][0], pk["rlf_per_min"][0]))
        pv = d["_paired_vs_EPHEMO"]["PRED-K"]["rlf_per_min"]
        mac(f"mov{t}PairedRlfPredk", f"{pv['mean']:+.3f}")
        mac(f"mov{t}PairedRlfPredkLo", f"{pv['ci_lo']:+.3f}")
        mac(f"mov{t}PairedRlfPredkHi", f"{pv['ci_hi']:+.3f}")
        mac(f"mov{t}PairedRlfPredkP", ptxt(pv["p"]))
        mac(f"mov{t}Km", f"{d['_track']['distance_km']:.1f}")
        mac(f"mov{t}Turns", f"{d['_track']['turns_mean']:.0f}")
        w = d["EPHEMO (world-fixed bins)"]["rlf_per_min"][0] / ep["rlf_per_min"][0]
        mac(f"mov{t}WorldRlfFactor", f"{w:.1f}")
    for sc, t in (("open", "Open"), ("suburban", "Sub"), ("urban_canyon", "Urban")):
        d = ext["lucb"][sc]
        ep, lu = d["EPHEMO"], d["LUCB"]
        mac(f"lucb{t}RedEnergy", red(ep["meas_energy_mj_per_min"][0], lu["meas_energy_mj_per_min"][0]))
        mac(f"lucb{t}EnergyFactor", f"{lu['meas_energy_mj_per_min'][0] / ep['meas_energy_mj_per_min'][0]:.0f}")
        mac(f"lucb{t}HoMore", f"{100.0 * (lu['handovers_per_min'][0] / ep['handovers_per_min'][0] - 1):.0f}")
        mac(f"lucb{t}RedEnergyPredk", red(lu["meas_energy_mj_per_min"][0], d["PRED-K"]["meas_energy_mj_per_min"][0]))
        pv = d["_paired_vs_EPHEMO"]["LUCB"]
        mac(f"lucb{t}PairedRlf", f"{pv['rlf_per_min']['mean']:+.3f}")
        mac(f"lucb{t}PairedRlfP", ptxt(pv["rlf_per_min"]["p"]))
        mac(f"lucb{t}PairedEnergyP", ptxt(pv["meas_energy_mj_per_min"]["p"]))
    sd = {k: v for k, v in ext["sensitivity"]["urban"].items() if not k.startswith("_") and k != "PRED-K"}
    rl = [v["rlf_per_min"][0] for v in sd.values()]
    en = [v["meas_energy_mj_per_min"][0] for v in sd.values()]
    mac("sensRlfMin", f"{min(rl):.3f}")
    mac("sensRlfMax", f"{max(rl):.3f}")
    mac("sensEnergyMin", f"{min(en):.1f}")
    mac("sensEnergyMax", f"{max(en):.1f}")
    pv = ext["sensitivity"]["urban"]["_paired_vs_default (B=3, w=10 s, T=60 s)"]["B=1"]["rlf_per_min"]
    mac("sensBoneRlfUp", f"{-pv['mean']:.3f}")
    mac("sensBoneRlfP", ptxt(pv["p"]))
    mac("sensPredkEnergy", f"{ext['sensitivity']['urban']['PRED-K']['meas_energy_mj_per_min'][0]:.1f}")
    mac("sensPredkRlf", f"{ext['sensitivity']['urban']['PRED-K']['rlf_per_min'][0]:.3f}")
    atag = {"london_city": "Lon", "manchester": "Man", "didsbury": "Did"}
    for a, t in atag.items():
        groups = [(f"city{t}", ext.get("city", {}).get(a))]
        groups += [(f"city{t}{'Ped' if p == 'pedestrian' else 'Veh'}", ext.get("city_moving", {}).get(f"{a} {p}"))
                   for p in ("pedestrian", "vehicle")]
        for pre, d in groups:
            if not d:
                continue
            ep, pk = d["EPHEMO"], d["PRED-K"]
            mac(f"{pre}RedEnergyPredk", red(ep["meas_energy_mj_per_min"][0], pk["meas_energy_mj_per_min"][0]))
            mac(f"{pre}RlfEphemo", f"{ep['rlf_per_min'][0]:.2f}")
            mac(f"{pre}RlfPredk", f"{pk['rlf_per_min'][0]:.2f}")
            mac(f"{pre}EnergyEphemo", f"{ep['meas_energy_mj_per_min'][0]:.1f}")
            mac(f"{pre}EnergyPredk", f"{pk['meas_energy_mj_per_min'][0]:.1f}")
            if pk["rlf_per_min"][0] > 0:  # no RLF at all in the suburban area
                mac(f"{pre}RedRlfPredk", red(ep["rlf_per_min"][0], pk["rlf_per_min"][0]))
            mac(f"{pre}HoEphemo", f"{ep['handovers_per_min'][0]:.1f}")
            mac(f"{pre}HoPredk", f"{pk['handovers_per_min'][0]:.1f}")
            mac(f"{pre}PpEphemo", f"{ep['ping_pong_pct'][0]:.0f}")
            mac(f"{pre}PpPredk", f"{pk['ping_pong_pct'][0]:.0f}")
            pv = d["_paired_vs_EPHEMO"]["PRED-K"]
            mac(f"{pre}PairedRlf", f"{pv['rlf_per_min']['mean']:+.3f}")
            mac(f"{pre}PairedRlfLo", f"{pv['rlf_per_min']['ci_lo']:+.3f}")
            mac(f"{pre}PairedRlfHi", f"{pv['rlf_per_min']['ci_hi']:+.3f}")
            mac(f"{pre}PairedRlfP", ptxt(pv["rlf_per_min"]["p"]))
            mac(f"{pre}PairedEnergyP", ptxt(pv["meas_energy_mj_per_min"]["p"]))
            if "_horizon_median_deg" in d:
                mac(f"{pre}Horizon", f"{d['_horizon_median_deg'][0]:.0f}")
            if "_track" in d:
                mac(f"{pre}Turns", f"{d['_track']['turns_mean']:.0f}")
            if "EPHEMO (world-fixed bins)" in d:
                w = d["EPHEMO (world-fixed bins)"]["rlf_per_min"][0] / ep["rlf_per_min"][0]
                mac(f"{pre}WorldRlfFactor", f"{w:.1f}")
    rt = ext["runtime"]
    ms = [rt[sc]["mean_ms"] for sc in ("open", "urban_canyon")]
    pp = [rt[sc]["p99_ms"] for sc in ("open", "urban_canyon")]
    mac("rtMeanMs", f"{max(ms):.1f}")
    mac("rtPnnMs", f"{max(pp):.1f}")
    mac("rtLinkEvals", f"{rt['urban_canyon']['link_evaluations_per_step']:.0f}")
    mac("rtVisSats", f"{rt['urban_canyon']['visible_sats_mean']:.0f}")
    mac("rtPeakKb", f"{max(rt[sc]['peak_step_memory_kb'] for sc in ('open', 'urban_canyon')):.0f}")
    mac("rtPython", rt["python"])
    return "\n".join(out)


def main():
    with open(os.path.join(ROOT, "results", "aggregate.json")) as f:
        agg = json.load(f)
    gen = os.path.join(ROOT, "paper", "generated")
    os.makedirs(gen, exist_ok=True)
    n, nk, ns = agg["meta"]["ues"], agg["meta"]["ka_ues"], agg["meta"]["sweep_ues"]
    files = {
        "tab_main.tex": main_table(agg, "main", f"S-band handheld results (mean $\\pm$ 95\\% CI over {n} UEs per "
                                   "environment, 30 min each). Bold: EPHEMO measurement cost.", "tab:main", n),
        "tab_ka.tex": main_table(agg, "ka", f"Ka-band VSAT-class terminal, sensitivity study ({nk} UEs per environment)",
                                 "tab:ka", nk),
        "tab_paired.tex": paired_table(agg),
        "tab_ablation.tex": ablation_table(agg, ns),
        "tab_cal.tex": cal_table(agg, ns),
        "tab_sweep.tex": sweep_table(agg),
        "macros.tex": macros(agg),
    }
    ext_path = os.path.join(ROOT, "results", "extensions.json")
    if os.path.exists(ext_path):  # written by scripts/run_extensions.py
        with open(ext_path) as f:
            ext = json.load(f)
        files.update({"tab_moving.tex": moving_table(ext), "tab_lucb.tex": lucb_table(ext),
                      "tab_sens.tex": sens_table(ext), "macros_ext.tex": ext_macros(ext)})
        if "city" in ext:
            files["tab_city.tex"] = city_table(ext)
    if "energy_models" in agg:
        files["tab_energy.tex"] = energy_table(agg)
    cd_path = os.path.join(ROOT, "results", "calibration_dev.json")
    if os.path.exists(cd_path):  # written by scripts/explore_calibration.py
        with open(cd_path) as f:
            cd = json.load(f)
        files.update({"tab_caldev.tex": caldev_table(cd), "macros_caldev.tex": caldev_macros(cd)})
    fv_path = os.path.join(ROOT, "results", "field_validation.json")
    if os.path.exists(fv_path):  # written by scripts/run_field_validation.py
        with open(fv_path) as f:
            fv = json.load(f)
        files.update({"tab_field.tex": field_table(fv), "macros_field.tex": field_macros(fv)})
    rc_path = os.path.join(ROOT, "results", "reviewer_checks.json")
    if os.path.exists(rc_path):  # written by scripts/run_reviewer_checks.py
        with open(rc_path) as f:
            rc = json.load(f)
        files.update({"tab_coldstart.tex": coldstart_table(rc), "tab_a3sweep.tex": a3_table(rc),
                      "macros_rc.tex": rc_macros(rc) + ("\n" + heading_macros(rc) if "heading" in rc else "")})
        if "heading" in rc:
            files["tab_heading.tex"] = heading_table(rc)
    for name, text in files.items():
        with open(os.path.join(gen, name), "w", encoding="utf-8") as f:
            f.write("% Auto-generated by scripts/make_tables.py from results/*.json -- do not edit.\n" + text + "\n")
    print("wrote", ", ".join(files))


if __name__ == "__main__":
    main()
