# Copyright (c) 2026 Sunny Arelli
# Author: Sunny Arelli
# SPDX-License-Identifier: Apache-2.0

"""Real constellations from Two-Line Elements (TLE) for 6G NTN validation.

Part of EPHEMO-6G. The main study uses an idealised Walker-delta constellation
(:mod:`ephemo6g.orbit`). This module replaces it with *operational* satellites
propagated by SGP4 from public CelesTrak element sets, so the 6G NTN results
can be checked against real orbital planes, phasing gaps, eccentricity, J2
and drag, and against a *measured* ephemeris error instead of a synthetic one:

* **truth**: CelesTrak *supplemental* GP elements, fitted to the operator's own
  ephemeris (closest public proxy of the true orbit);
* **UE ephemeris**: the standard public GP (TLE) elements, of real age, which
  play the role of the aged ephemeris a 6G NTN UE propagates between updates.

:class:`TLEConstellation` exposes the same ``propagate`` interface as
:class:`ephemo6g.orbit.WalkerDelta`, so the simulator runs unchanged.
TEME is rotated to Earth-fixed coordinates with GMST (polar motion and
UT1-UTC ignored: metre-level, far below the errors studied here).
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .orbit import EARTH_MU, EARTH_ROT_RAD_S

try:  # optional dependency: pip install "ephemo-6g[tle]"
    from sgp4.api import Satrec, SatrecArray
except ImportError:  # pragma: no cover
    Satrec = SatrecArray = None

WGS72_RADIUS_M = 6378.135e3
SECONDS_PER_DAY = 86400.0


def _require_sgp4():
    if Satrec is None:
        raise ImportError("TLE validation needs the 'sgp4' package: pip install sgp4")


def _tle_checksum_ok(line: str) -> bool:
    """Column 69: sum of the digits in columns 1-68, plus 1 for each '-', modulo 10."""
    if len(line) < 69 or not line[68].isdigit():
        return False
    total = sum(int(c) if c.isdigit() else c == "-" for c in line[:68])
    return total % 10 == int(line[68])


def load_tle(path: str) -> dict:
    """Read a 2-line or 3-line TLE file into ``{norad_id: (name, Satrec)}``.

    A record is a line 1 directly followed by a line 2 for the same satellite, both with a
    valid checksum, optionally preceded by a name line. Anything else (a record cut off at
    the end of the file, a stray line, a corrupted digit) is skipped, and the reader picks
    up again at the next valid record instead of misreading every record after it.
    """
    _require_sgp4()
    with open(path, encoding="ascii", errors="replace") as f:
        lines = [ln.rstrip() for ln in f if ln.strip()]
    out = {}
    name = ""
    i = 0
    while i < len(lines):
        l1 = lines[i]
        l2 = lines[i + 1] if i + 1 < len(lines) else ""
        if (l1.startswith("1 ") and l2.startswith("2 ") and l1[2:7] == l2[2:7]
                and _tle_checksum_ok(l1) and _tle_checksum_ok(l2)):
            try:
                sat = Satrec.twoline2rv(l1, l2)
            except ValueError:
                sat = None
            if sat is not None:
                out[sat.satnum] = (name, sat)
            name = ""
            i += 2
            continue
        name = "" if l1.startswith(("1 ", "2 ")) else l1.strip()
        i += 1
    return out


def epoch_jd(sat) -> float:
    return sat.jdsatepoch + sat.jdsatepochF


def mean_altitude_m(sat) -> float:
    """Mean altitude above the WGS-72 equatorial radius from the Kozai mean motion."""
    n = sat.no_kozai / 60.0  # rad/s
    return (EARTH_MU / n ** 2) ** (1.0 / 3.0) - WGS72_RADIUS_M


def gmst_rad(jd_ut1: np.ndarray) -> np.ndarray:
    """Greenwich mean sidereal time (IAU-82, as used with SGP4/TEME)."""
    t = (jd_ut1 - 2451545.0) / 36525.0
    g = (-6.2e-6 * t ** 3 + 0.093104 * t ** 2 + (876600.0 * 3600 + 8640184.812866) * t + 67310.54841)
    return np.radians((g % 86400.0) / 240.0) % (2 * np.pi)


@dataclass
class TLEConstellation:
    """Operational 6G NTN satellite layer propagated by SGP4 from TLEs.

    ``t0_jd`` is the UTC Julian date of simulation time 0.
    """

    sats: list
    t0_jd: float
    label: str = "TLE"

    @property
    def n_sats(self) -> int:
        return len(self.sats)

    @property
    def altitude_m(self) -> float:
        return float(np.mean([mean_altitude_m(s) for s in self.sats]))

    @property
    def orbital_speed_m_s(self) -> float:
        r = WGS72_RADIUS_M + self.altitude_m
        return float(np.sqrt(EARTH_MU / r))

    def subset(self, idx) -> "TLEConstellation":
        return TLEConstellation([self.sats[i] for i in idx], self.t0_jd, self.label)

    def propagate_teme(self, t_s):
        """TEME position and velocity [m, m/s], each ``(T, N, 3)``."""
        _require_sgp4()
        t = np.atleast_1d(np.asarray(t_s, dtype=float))
        jd = np.full(t.shape, np.floor(self.t0_jd))
        fr = (self.t0_jd - jd) + t / SECONDS_PER_DAY
        err, r, v = SatrecArray(self.sats).sgp4(jd, fr)
        r = np.where(err[..., None] == 0, r, np.nan)
        v = np.where(err[..., None] == 0, v, np.nan)
        return np.transpose(r, (1, 0, 2)) * 1e3, np.transpose(v, (1, 0, 2)) * 1e3

    def propagate(self, t_s, time_offset_s=None, with_velocity: bool = False):
        """Earth-fixed positions (and velocities) at ``t_s``; same contract as WalkerDelta.

        ``time_offset_s`` shifts each satellite along its own real orbit (synthetic
        ephemeris error on top of a real constellation).
        """
        t = np.atleast_1d(np.asarray(t_s, dtype=float))
        if time_offset_s is None:
            r, v = self.propagate_teme(t)
        else:
            off = np.asarray(time_offset_s, dtype=float)
            r = np.empty((t.size, self.n_sats, 3))
            v = np.empty_like(r)
            for j, s in enumerate(self.sats):
                rj, vj = TLEConstellation([s], self.t0_jd).propagate_teme(t + off[j])
                r[:, j], v[:, j] = rj[:, 0], vj[:, 0]
        # GMST at t0 plus sidereal rotation (avoids JD round-off at sub-millisecond steps).
        theta = (gmst_rad(np.array([self.t0_jd]))[0] + EARTH_ROT_RAD_S * t)[:, None]
        c, s = np.cos(theta), np.sin(theta)
        x = c * r[..., 0] + s * r[..., 1]
        y = -s * r[..., 0] + c * r[..., 1]
        pos = np.stack([x, y, r[..., 2]], axis=-1)
        if not with_velocity:
            return pos
        vx = c * v[..., 0] + s * v[..., 1] + EARTH_ROT_RAD_S * y
        vy = -s * v[..., 0] + c * v[..., 1] - EARTH_ROT_RAD_S * x
        return pos, np.stack([vx, vy, v[..., 2]], axis=-1)


@dataclass(frozen=True)
class ShellFilter:
    """Selects one orbital shell of a real constellation for a 6G NTN study."""

    label: str
    min_alt_km: float
    max_alt_km: float
    min_inc_deg: float = 0.0
    max_inc_deg: float = 180.0
    max_gp_age_days: float = 3.0  # an operator would not broadcast older ephemeris


#: Shells used in the paper. Starlink's ~360 km shell is its lowest operational
#: layer; the 53 deg ~460 km shell is its densest; OneWeb is a 1200 km polar layer.
SHELLS = {
    "starlink_low": ShellFilter("Starlink 360 km", 330, 390),
    "starlink_53": ShellFilter("Starlink 53°/465 km", 440, 490, 52.5, 53.5),
    "oneweb": ShellFilter("OneWeb 1200 km", 1150, 1250),
}


def paired_shell(gp: dict, sup: dict, shell: ShellFilter, t0_jd: float | None = None):
    """Truth (supplemental GP) and UE-ephemeris (public GP) constellations for one shell.

    Returns ``(truth, ephemeris, info)``; both constellations list the same
    satellites in the same order. ``t0_jd`` defaults to the latest supplemental epoch.
    """
    ids = sorted(set(gp) & set(sup))
    if t0_jd is None:
        t0_jd = max(epoch_jd(sup[i][1]) for i in ids)
    keep, n_stale = [], 0
    for i in ids:
        s = sup[i][1]
        alt = mean_altitude_m(s) / 1e3
        inc = np.degrees(s.inclo)
        if not (shell.min_alt_km <= alt <= shell.max_alt_km and shell.min_inc_deg <= inc <= shell.max_inc_deg):
            continue
        if t0_jd - epoch_jd(gp[i][1]) > shell.max_gp_age_days:
            n_stale += 1
            continue
        keep.append(i)
    truth = TLEConstellation([sup[i][1] for i in keep], t0_jd, shell.label)
    eph = TLEConstellation([gp[i][1] for i in keep], t0_jd, shell.label)
    ages_h = np.array([(t0_jd - epoch_jd(gp[i][1])) * 24.0 for i in keep])
    info = {"label": shell.label, "n_sats": len(keep), "n_stale_excluded": n_stale,
            "norad_ids": keep, "gp_age_h": ages_h, "t0_jd": t0_jd,
            "mean_altitude_km": truth.altitude_m / 1e3}
    return truth, eph, info


def ephemeris_error(truth: TLEConstellation, eph: TLEConstellation, t_s=0.0):
    """Radial / along-track / cross-track error [m] of ``eph`` against ``truth``, ``(T, N)`` each."""
    rt, vt = truth.propagate_teme(t_s)
    re, _ = eph.propagate_teme(t_s)
    d = re - rt
    u_r = rt / np.linalg.norm(rt, axis=-1, keepdims=True)
    h = np.cross(rt, vt)
    u_c = h / np.linalg.norm(h, axis=-1, keepdims=True)
    u_a = np.cross(u_c, u_r)
    return np.sum(d * u_r, -1), np.sum(d * u_a, -1), np.sum(d * u_c, -1)


def regional_subset(const: TLEConstellation, ue_ecef: np.ndarray, t_s, min_el_deg: float = -5.0):
    """Indices of satellites that rise above ``min_el_deg`` at ``ue_ecef`` during ``t_s``.

    Used to keep only satellites relevant to a study region (e.g. the UK) so that
    a dense real 6G NTN constellation stays tractable.
    """
    from .orbit import look_angles

    el, _, _ = look_angles(ue_ecef, const.propagate(t_s))
    return np.flatnonzero(np.nanmax(el, axis=0) >= min_el_deg)
