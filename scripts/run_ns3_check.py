# Copyright (c) 2026 Sunny Arelli
# Author: Sunny Arelli
# SPDX-License-Identifier: Apache-2.0
"""Independent-channel check: the 3GPP TR 38.811 NTN channel of ns-3 instead of our own.

The constellation, ephemeris error, measurement and energy model and every policy are those of the
main study. Only the true received power changes: the free-space path loss, atmospheric loss,
LoS/NLoS state, clutter loss and shadow fading of every satellite are computed by the ns-3
ThreeGppNTN{Rural,Suburban,Urban,DenseUrban}PropagationLossModel with the matching
ThreeGppNTN*ChannelConditionModel, at their ns-3 default settings. Our satellite EIRP, UE antenna
gain and beam scan loss are kept. In these models the LoS state of a satellite is drawn from an
elevation-dependent probability, independently for each satellite, so blockage has no directional
structure for EPHEMO's residual model to learn.

Variants: "default" keeps each satellite's LoS state for the whole pass (ns-3 default, update
period 0); "update10s" redraws it every 10 s (dense urban only).

Usage: python scripts/run_ns3_check.py [--workers N] [--ues N]   (needs: pip install ns3)
Outputs: results/ns3_check.json
"""
from __future__ import annotations
import argparse, json, os, sys
from concurrent.futures import ProcessPoolExecutor
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE); sys.path.insert(0, os.path.join(HERE, ".."))
import run_experiments as RE  # noqa: E402
from ephemo6g import ServiceTimePolicy, EphemoPolicy, WalkerDelta, build_ue_context, run_policy  # noqa: E402
from ephemo6g.sim import sinr_db  # noqa: E402
from ephemo6g.orbit import EARTH_RADIUS_M  # noqa: E402

KPIS = ["rlf_per_min", "meas_energy_mj_per_min", "handovers_per_min", "ping_pong_pct", "mean_sinr_db",
        "neighbour_meas_per_s"]
# ns-3 scenario -> our scenario used only to seed the (unused) skyline object
SCEN = {"Rural": "open", "Suburban": "suburban", "Urban": "urban_canyon", "DenseUrban": "urban_canyon"}
POLICIES = {
    "A3": lambda: RE.make_policy(RE.SPECS["A3"]),
    "PRED-K": lambda: RE.make_policy(RE.SPECS["PRED-K"]),
    "EPHEMO": lambda: RE.make_policy(RE.SPECS["EPHEMO"]),
    "EPHEMO-A": lambda: RE.make_policy(RE.SPECS["EPHEMO-A"]),
    "SVC-T": lambda: ServiceTimePolicy(),
    "EPHEMO-S": lambda: EphemoPolicy(window_by_service_time=True, neighbour_min_service_s=60.0),
    "EPHEMO-H": lambda: EphemoPolicy(early_trigger="upper", ho_hysteresis_db=3.0),
}


def ns3_rx_offset(ctx, scen, update_s, stream):
    """Per-step, per-satellite received power at 0 dBm transmit power from ns-3 [dB]."""
    from ns import ns
    cond = getattr(ns, f"CreateObject")[getattr(ns, f"ThreeGppNTN{scen}ChannelConditionModel")]()
    pl = getattr(ns, f"CreateObject")[getattr(ns, f"ThreeGppNTN{scen}PropagationLossModel")]()
    pl.SetAttribute("Frequency", ns.DoubleValue(ctx.link.carrier_hz))
    if update_s > 0:
        cond.SetAttribute("UpdatePeriod", ns.TimeValue(ns.Seconds(update_s)))
    pl.SetChannelConditionModel(cond)
    cond.AssignStreams(stream)
    pl.AssignStreams(stream + 50)

    def node_mob():
        n = ns.CreateObject[ns.Node]()
        m = ns.CreateObject[ns.GeocentricConstantPositionMobilityModel]()
        n.AggregateObject(m)
        return n, m

    keep = []
    ue_n, ue = node_mob(); keep.append(ue_n)
    ue.SetGeographicPosition(ns.Vector(ctx.lat_deg, ctx.lon_deg, 0.0))
    # ns-3.44's GeocentricConstantPositionMobilityModel::GetElevationAngle deviates from the spherical
    # geometry for satellites south of the UE. TR 38.811's large-scale models depend only on elevation,
    # distance and frequency, so each satellite is handed to ns-3 at its true elevation and distance,
    # placed due north of the UE, where ns-3's geometry is exact (checked in tests/test_ns3_geometry).
    r_e, h = EARTH_RADIUS_M, WalkerDelta().altitude_m
    sats = []
    for _ in range(ctx.n_sats):
        n, m = node_mob(); keep.append(n); sats.append(m)
    out = np.full(ctx.visible.shape, -np.inf)
    t_now = ns.Simulator.Now().GetSeconds()
    for k in range(ctx.visible.shape[0]):
        ns.Simulator.Stop(ns.Seconds(ctx.dt)); ns.Simulator.Run()
        vis = np.flatnonzero(ctx.visible[k])
        for j in vis:
            el = np.radians(ctx.el[k, j])
            gamma = np.degrees(np.arccos(r_e * np.cos(el) / (r_e + h)) - el)  # Earth-central angle
            sats[j].SetGeographicPosition(ns.Vector(float(ctx.lat_deg + gamma), float(ctx.lon_deg), float(h)))
            out[k, j] = pl.CalcRxPower(0.0, sats[j], ue)
    return out


def run(t):
    scen, update_s = t["ns3"], t["update_s"]
    cfg, tracks = RE._tracks(t["duration"], t["eph_err"], t["track_seed"])
    true_pos, eph_pos = tracks
    sky = RE.make_skyline(SCEN[scen], np.random.default_rng(t["sky_seed"]))
    ctx = build_ue_context(WalkerDelta(), cfg, RE.LINKS["S"], sky, t["lat"], t["lon"], true_pos, eph_pos,
                           seed=t["ctx_seed"])
    rel = ns3_rx_offset(ctx, scen, update_s, stream=1000 + 7 * t["ue"] + 97 * list(SCEN).index(scen))
    link = ctx.link
    head = link.eirp_dbw + link.ue_antenna_gain_dbi - link.scan_loss_db(ctx.el, WalkerDelta().altitude_m)
    rx = np.where(ctx.visible, head + rel, -np.inf)
    ctx.rx_dbw = rx
    ctx.sinr = sinr_db(rx, ctx.visible, link)
    med = float(np.median(ctx.sinr[ctx.visible]))
    rows = {}
    for lab, f in POLICIES.items():
        m = run_policy(ctx, f(), seed=t["run_seed"])
        rows[lab] = {k: float(m[k]) for k in KPIS}
    return {"scenario": scen, "update_s": update_s, "ue": t["ue"], "median_sinr_all_db": med, "rows": rows}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) - 1))
    ap.add_argument("--ues", type=int, default=40)
    ap.add_argument("--scen", nargs="*", default=["Rural", "Suburban", "Urban", "DenseUrban"])
    ap.add_argument("--update", action="store_true", help="also run the 10 s condition-update variant (dense urban)")
    ap.add_argument("--duration", type=float, default=1800.0)
    a = ap.parse_args()
    ues = RE.drop_ues(a.ues, np.random.default_rng(2026 + 41))
    tasks = []
    for i, scen in enumerate(a.scen):
        for u, (site, lat, lon) in enumerate(ues):
            tasks.append({"ns3": scen, "update_s": 0.0, "ue": u, "lat": lat, "lon": lon, "duration": a.duration,
                          "eph_err": 300.0, "track_seed": 2026, "sky_seed": [2026, 41, u, i],
                          "ctx_seed": 900_000 + 10_000 * i + u, "run_seed": 1000 + u})
    if a.update:
        for u, (site, lat, lon) in enumerate(ues):
            tasks.append({"ns3": "DenseUrban", "update_s": 10.0, "ue": u, "lat": lat, "lon": lon,
                          "duration": a.duration, "eph_err": 300.0, "track_seed": 2026,
                          "sky_seed": [2026, 41, u, 3], "ctx_seed": 900_000 + 30_000 + u, "run_seed": 1000 + u})
    with ProcessPoolExecutor(a.workers, max_tasks_per_child=1) as ex:
        res = list(ex.map(run, tasks))
    path = os.path.join(HERE, "..", "results", "ns3_check.json")
    old = json.load(open(path)) if os.path.exists(path) else []
    done = {(r["scenario"], r["update_s"]) for r in res}
    keep = [r for r in old if (r["scenario"], r["update_s"]) not in done]
    json.dump(keep + res, open(path, "w"))
    print(len(res), "tasks")


if __name__ == "__main__":
    main()
