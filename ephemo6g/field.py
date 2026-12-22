# Copyright (c) 2026 Sunny Arelli
# Author: Sunny Arelli
# SPDX-License-Identifier: Apache-2.0

"""Field check of EPHEMO's learning on measured satellite signals (6G NTN component test).

Part of EPHEMO-6G. A 6G NTN UE predicts each satellite's link quality from
ephemeris geometry and learns, per look direction, how much its own surroundings
attenuate it (:class:`ephemo6g.residual.ResidualModel`). This module replays
*measured* per-satellite carrier-to-noise ratios (C/N0) logged by real receivers
-- smartphones and a vehicle receiver driving through dense urban canyons -- through
the same residual model, confidence-interval test, online calibration and pruning
decision, so that these components are checked on field data rather than on the
simulator's channel.

Input is NMEA 0183 ``GSV`` sentences, which list for every satellite the receiver
expects in view (from its own broadcast ephemeris) the elevation, azimuth and
C/N0; a satellite listed without C/N0 is in view but not tracked, i.e. blocked.
Navigation satellites are in medium Earth orbit and cross the sky in hours, not
minutes, so this tests blockage learning, interval calibration and pruning
decisions, not handover timing or LEO pass dynamics.

The decision analysed is the one EPHEMO's pruning rule makes: is the satellite
usable (excess loss below ``usable_db`` relative to the line-of-sight envelope)?
If the whole confidence interval of the predicted excess loss lies on one side of
that threshold the satellite is *not measured*; otherwise it is measured, which
updates the model and, for EPHEMO-A, the confidence multiplier.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass

import numpy as np

from .residual import ResidualModel

TALKERS = {"GP": "G", "GL": "R", "GA": "E", "GB": "C", "BD": "C", "GQ": "J", "QZ": "J"}


@dataclass
class GsvLog:
    """Per-epoch satellites of one receiver: time [unix s] and arrays per satellite-epoch."""

    t: np.ndarray        # (n_epochs,)
    epoch: np.ndarray    # (n,) epoch index of each row
    sat: np.ndarray      # (n,) satellite id, e.g. "G14"
    el: np.ndarray       # (n,) elevation [deg]
    az: np.ndarray       # (n,) azimuth [deg, true]
    cn0: np.ndarray      # (n,) C/N0 [dB-Hz], NaN when in view but not tracked


def _utc_seconds(hhmmss: str) -> float:
    return int(hhmmss[0:2]) * 3600 + int(hhmmss[2:4]) * 60 + float(hhmmss[4:])


def _checksum_ok(body: str, tail: str) -> bool:
    """NMEA checksum: XOR of the characters between '$' and '*', as two hex digits."""
    try:
        expected = int(tail[:2], 16)
    except ValueError:
        return False
    x = 0
    for c in body[1:]:
        x ^= ord(c)
    return len(tail) >= 2 and x == expected


def parse_gsv(lines, day_start_unix: float | None = None) -> GsvLog:
    """Parse NMEA GSV sentences (first signal of each constellation only).

    Epochs are taken from a trailing Unix-millisecond stamp after the checksum
    (Android loggers) or, if absent, from the preceding RMC/GGA/ZDA time, to which
    ``day_start_unix`` (midnight UTC of the log's date) is added.

    Sentences with a wrong or missing checksum, and sentences whose fields do not parse
    (line noise, a line cut off at the end of the log, binary receiver output mixed in),
    are skipped rather than stopping the whole log.
    """
    data: dict = defaultdict(dict)
    cur = None
    for line in lines:
        line = line.strip()
        if not line.startswith("$") or "*" not in line:
            continue
        body, _, tail = line.partition("*")
        if not _checksum_ok(body, tail):
            continue
        stamp = tail.split(",")[1] if "," in tail else ""
        f = body.split(",")
        talker, typ = f[0][1:3], f[0][3:]
        if typ in ("RMC", "GGA", "ZDA") and not stamp and len(f) > 1 and f[1]:
            try:
                cur = _utc_seconds(f[1]) + (day_start_unix or 0.0)
            except ValueError:
                continue
        if typ != "GSV" or talker not in TALKERS:
            continue
        try:
            key = round(int(stamp) / 1000.0) if stamp else cur
        except ValueError:
            continue
        if key is None:
            continue
        fields = f[4:]
        sig = fields[-1] if len(fields) % 4 == 1 else "1"
        if sig not in ("1", "0"):  # "0": u-blox list of satellites in view but not tracked
            continue
        parsed = []
        try:
            for i in range(0, len(fields) - 3, 4):
                prn, el, az, cn = fields[i:i + 4]
                if not prn or not el or not az:
                    continue
                parsed.append((TALKERS[talker] + prn, float(el), float(az),
                               float(cn) if cn and sig == "1" else np.nan))
        except ValueError:
            continue                    # keep none of a sentence that is partly unreadable
        for sid, el, az, cn in parsed:
            if sig == "0" and sid in data[key]:
                continue
            data[key][sid] = (el, az, cn)
    keys = sorted(data)
    rows = [(k, s, *v) for k, key in enumerate(keys) for s, v in data[key].items()]
    if not rows:
        raise ValueError("no GSV data")
    ep, sat, el, az, cn = zip(*rows)
    return GsvLog(np.array(keys, float), np.array(ep), np.array(sat), np.array(el), np.array(az), np.array(cn))


def los_envelope(log: GsvLog, q: float = 90.0, min_el: float = 10.0, bin_deg: float = 5.0):
    """Line-of-sight C/N0 envelope versus elevation: the ``q``-th percentile of tracked C/N0 per bin.

    Returns a function el -> C/N0 [dB-Hz]. It plays the role of the geometric
    (ephemeris-only) prediction; fit it on a different run from the one replayed.
    """
    ok = np.isfinite(log.cn0) & (log.el >= min_el)
    edges = np.arange(min_el, 90.0 + bin_deg, bin_deg)
    centres, vals = [], []
    for lo, hi in zip(edges[:-1], edges[1:]):
        m = ok & (log.el >= lo) & (log.el < hi)
        if m.sum() >= 30:
            centres.append(0.5 * (lo + hi))
            vals.append(np.percentile(log.cn0[m], q))
    centres, vals = np.array(centres), np.maximum.accumulate(np.array(vals))  # non-decreasing in elevation
    return lambda el: np.interp(el, centres, vals)


def heading_at(t_truth, heading_truth):
    """Heading [deg] at arbitrary times by nearest-sample lookup (unwrapped interpolation)."""
    unwrapped = np.rad2deg(np.unwrap(np.deg2rad(heading_truth)))
    return lambda t: np.interp(t, t_truth, unwrapped) % 360.0


@dataclass
class ReplayConfig:
    period_s: float = 5.0          # decision period (EPHEMO epoch)
    min_el: float = 15.0           # elevation mask [deg]
    usable_db: float = 6.0         # usable if excess loss over the LOS envelope is below this
    heading_relative: bool = True  # look-direction bins relative to the direction of travel
    z: float = 1.0
    adaptive: bool = False
    target_miss: float = 0.1
    z_step: float = 0.05
    z_min: float = 0.25
    z_max: float = 3.0
    learn: bool = True             # False: ephemeris only -- every satellite in view is taken as usable


def replay(log: GsvLog, envelope, heading, cfg: ReplayConfig, track_floor_db: float) -> dict:
    """Replay one receiver log through EPHEMO's residual model, interval test, calibration and pruning.

    ``track_floor_db`` is the C/N0 below which the receiver stops tracking; an
    untracked satellite's excess loss is at least ``envelope - track_floor``.
    """
    model = ResidualModel()
    z = cfg.z
    n_dec = n_meas = n_miss = n_wrong_pruned = n_pruned = 0
    keep = np.flatnonzero(np.diff(np.floor(log.t / cfg.period_s), prepend=-1) > 0)  # first epoch of each period
    for k in keep:
        rows = np.flatnonzero((log.epoch == k) & (log.el >= cfg.min_el))
        if not rows.size:
            continue
        hd = heading(log.t[k]) if cfg.heading_relative else 0.0
        az = (log.az[rows] - hd) % 360.0
        cells = model.cell_index(az, log.el[rows])
        geo = envelope(log.el[rows])
        cn0 = log.cn0[rows]
        tracked = np.isfinite(cn0)
        loss = np.where(tracked, geo - cn0, geo - track_floor_db)  # excess loss (lower bound if untracked)
        if cfg.learn:
            mu, sd = model.mean_db(cells), model.std_db(cells)
            lo, hi = mu - z * sd, mu + z * sd
        else:
            mu = lo = hi = np.zeros(rows.size)
        usable_true = tracked & (loss < cfg.usable_db)
        sure_ok, sure_bad = hi < cfg.usable_db, lo >= cfg.usable_db
        pruned = sure_ok | sure_bad
        wrong = (sure_ok & ~usable_true) | (sure_bad & usable_true)
        n_dec += rows.size
        n_pruned += int(pruned.sum())
        n_wrong_pruned += int(wrong.sum())
        for j in np.flatnonzero(~pruned):  # measured: interval check, learning, calibration
            n_meas += 1
            missed = (loss[j] < lo[j] or loss[j] > hi[j]) if tracked[j] else (hi[j] < loss[j])
            n_miss += int(missed)
            if cfg.learn:
                model.update(int(cells[j]), float(loss[j]))
            if cfg.adaptive:
                z = float(np.clip(z + cfg.z_step * (float(missed) - cfg.target_miss), cfg.z_min, cfg.z_max))
    return {
        "decisions": n_dec,
        "measured_pct": 100.0 * n_meas / max(n_dec, 1),
        "pruned_wrong_pct": 100.0 * n_wrong_pruned / max(n_pruned, 1),
        "wrong_pct_of_all": 100.0 * n_wrong_pruned / max(n_dec, 1),
        "interval_miss_pct": 100.0 * n_miss / max(n_meas, 1),
        "final_z": z,
    }


def blockage_stats(log: GsvLog, envelope, min_el: float = 15.0, nlos_db: float = 10.0) -> dict:
    """How often satellites in view are blocked, and by how much, relative to the LOS envelope."""
    m = log.el >= min_el
    cn0, geo = log.cn0[m], envelope(log.el[m])
    tracked = np.isfinite(cn0)
    loss = geo[tracked] - cn0[tracked]
    nlos = loss >= nlos_db
    return {
        "sat_epochs": int(m.sum()),
        "untracked_pct": 100.0 * float(np.mean(~tracked)),
        "attenuated_pct": 100.0 * float(np.mean(nlos)) * float(np.mean(tracked)),
        "attenuated_median_db": float(np.median(loss[nlos])) if nlos.any() else float("nan"),
        "los_median_db": float(np.median(loss[~nlos])) if (~nlos).any() else float("nan"),
        "track_floor_db": float(np.percentile(cn0[tracked], 1)),
    }
