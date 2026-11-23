# Copyright (c) 2026 Sunny Arelli
# Author: Sunny Arelli
# SPDX-License-Identifier: Apache-2.0

"""Real UK city geometry for 6G NTN UEs: LiDAR skylines and street networks.

Part of EPHEMO-6G. Replaces the synthetic skylines of :mod:`ephemo6g.channel`
and :mod:`ephemo6g.mobility` with measured ones:

* building and terrain heights from the Environment Agency 1 m LiDAR composite
  (last-return DSM and DTM, Open Government Licence), fetched for a few UK
  areas by ``scripts/fetch_city.py``;
* the UE's horizon in every 1-degree azimuth bin, ray-traced over the DSM from
  1.5 m above the ground (:func:`horizon_mask`), after removing objects narrower
  than 3 m such as lamp posts and signs (:func:`remove_small_objects`);
* real streets from OpenStreetMap (ODbL), as a graph on which pedestrians and
  vehicles walk or drive (:func:`street_walk`).

Coordinates are British National Grid (EPSG:27700) metres. The conversion to
and from WGS84 (:func:`wgs84_to_bng`, :func:`bng_to_wgs84`) uses the Ordnance
Survey transverse Mercator formulas with the 7-parameter Helmert transform,
which is accurate to a few metres -- far below what satellite geometry needs.
Skyline azimuths are true azimuths (grid convergence is corrected).
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass

import numpy as np

from .channel import Skyline
from .mobility import MovingSkyline, PROFILES, Trajectory

#: Study areas: centre (WGS84), environment and NLoS loss (same values as the synthetic environments).
AREAS = {
    "london_city": {"lat": 51.5134, "lon": -0.0890, "env": "urban", "nlos_loss_db": 25.0,
                    "label": "City of London"},
    "manchester": {"lat": 53.4808, "lon": -2.2374, "env": "urban", "nlos_loss_db": 25.0,
                   "label": "Manchester city centre"},
    "didsbury": {"lat": 53.4167, "lon": -2.2310, "env": "suburban", "nlos_loss_db": 18.0,
                 "label": "Didsbury, Manchester (suburban)"},
}
AREA_HALF_M = 1000   # raster covers centre +- 1 km
CORE_HALF_M = 540    # UEs stay within centre +- 540 m, so every ray (450 m) stays on the raster
RAY_M = 450.0
UE_HEIGHT_M = 1.5

# OSM highway classes usable by each mobility profile
PED_WAYS = {"primary", "secondary", "tertiary", "residential", "unclassified", "living_street", "pedestrian",
            "service", "footway", "primary_link", "secondary_link", "tertiary_link"}
VEH_WAYS = {"primary", "secondary", "tertiary", "residential", "unclassified", "living_street",
            "primary_link", "secondary_link", "tertiary_link"}

# ----------------------------------------------------------------------------- coordinates

_AIRY = (6377563.396, 6356256.909)
_WGS84 = (6378137.000, 6356752.3142)
_F0, _LAT0, _LON0, _E0, _N0 = 0.9996012717, np.radians(49.0), np.radians(-2.0), 400000.0, -100000.0
# WGS84 -> OSGB36 Helmert (Ordnance Survey): tx, ty, tz [m], scale [ppm], rx, ry, rz [arcsec]
_HELMERT = (-446.448, 125.157, -542.060, 20.4894, -0.1502, -0.2470, -0.8421)


def _to_cart(lat, lon, ell):
    a, b = ell
    e2 = 1 - b * b / (a * a)
    nu = a / np.sqrt(1 - e2 * np.sin(lat) ** 2)
    return np.array([nu * np.cos(lat) * np.cos(lon), nu * np.cos(lat) * np.sin(lon), (1 - e2) * nu * np.sin(lat)])


def _from_cart(xyz, ell):
    a, b = ell
    e2 = 1 - b * b / (a * a)
    x, y, z = xyz
    p = np.hypot(x, y)
    lat = np.arctan2(z, p * (1 - e2))
    for _ in range(10):
        nu = a / np.sqrt(1 - e2 * np.sin(lat) ** 2)
        lat = np.arctan2(z + e2 * nu * np.sin(lat), p)
    return lat, np.arctan2(y, x)


def _helmert(xyz, sign):
    tx, ty, tz, s, rx, ry, rz = (sign * v for v in _HELMERT)
    r = np.radians(np.array([rx, ry, rz]) / 3600.0)
    s = 1 + s * 1e-6
    x, y, z = xyz
    return np.array([tx + s * x - r[2] * y + r[1] * z,
                     ty + r[2] * x + s * y - r[0] * z,
                     tz - r[1] * x + r[0] * y + s * z])


def _meridional(phi):
    a, b = _AIRY
    n = (a - b) / (a + b)
    d, s = phi - _LAT0, phi + _LAT0
    return b * _F0 * ((1 + n + 1.25 * n ** 2 + 1.25 * n ** 3) * d
                      - (3 * n + 3 * n ** 2 + 21 / 8 * n ** 3) * np.sin(d) * np.cos(s)
                      + (15 / 8 * n ** 2 + 15 / 8 * n ** 3) * np.sin(2 * d) * np.cos(2 * s)
                      - 35 / 24 * n ** 3 * np.sin(3 * d) * np.cos(3 * s))


def osgb36_to_bng(lat, lon):
    """Transverse Mercator projection of OSGB36 latitude/longitude [rad] to easting, northing [m]."""
    a, b = _AIRY
    e2 = 1 - b * b / (a * a)
    sl, cl, tl = np.sin(lat), np.cos(lat), np.tan(lat)
    nu = a * _F0 / np.sqrt(1 - e2 * sl ** 2)
    rho = a * _F0 * (1 - e2) / (1 - e2 * sl ** 2) ** 1.5
    eta2 = nu / rho - 1
    m = _meridional(lat)
    dl = lon - _LON0
    i = m + _N0
    ii = nu / 2 * sl * cl
    iii = nu / 24 * sl * cl ** 3 * (5 - tl ** 2 + 9 * eta2)
    iiia = nu / 720 * sl * cl ** 5 * (61 - 58 * tl ** 2 + tl ** 4)
    iv = nu * cl
    v = nu / 6 * cl ** 3 * (nu / rho - tl ** 2)
    vi = nu / 120 * cl ** 5 * (5 - 18 * tl ** 2 + tl ** 4 + 14 * eta2 - 58 * tl ** 2 * eta2)
    n = i + ii * dl ** 2 + iii * dl ** 4 + iiia * dl ** 6
    e = _E0 + iv * dl + v * dl ** 3 + vi * dl ** 5
    return e, n


def bng_to_osgb36(e, n):
    """Inverse of :func:`osgb36_to_bng`: OSGB36 latitude, longitude [rad]."""
    a, b = _AIRY
    e2 = 1 - b * b / (a * a)
    lat = _LAT0
    m = 0.0
    for _ in range(20):
        lat = (n - _N0 - m) / (a * _F0) + lat
        m = _meridional(lat)
        if np.all(np.abs(n - _N0 - m) < 1e-5):
            break
    sl, cl, tl = np.sin(lat), np.cos(lat), np.tan(lat)
    nu = a * _F0 / np.sqrt(1 - e2 * sl ** 2)
    rho = a * _F0 * (1 - e2) / (1 - e2 * sl ** 2) ** 1.5
    eta2 = nu / rho - 1
    vii = tl / (2 * rho * nu)
    viii = tl / (24 * rho * nu ** 3) * (5 + 3 * tl ** 2 + eta2 - 9 * tl ** 2 * eta2)
    ix = tl / (720 * rho * nu ** 5) * (61 + 90 * tl ** 2 + 45 * tl ** 4)
    x = 1 / (cl * nu)
    xi = 1 / (cl * 6 * nu ** 3) * (nu / rho + 2 * tl ** 2)
    xii = 1 / (cl * 120 * nu ** 5) * (5 + 28 * tl ** 2 + 24 * tl ** 4)
    xiia = 1 / (cl * 5040 * nu ** 7) * (61 + 662 * tl ** 2 + 1320 * tl ** 4 + 720 * tl ** 6)
    de = e - _E0
    lat_out = lat - vii * de ** 2 + viii * de ** 4 - ix * de ** 6
    lon_out = _LON0 + x * de - xi * de ** 3 + xii * de ** 5 - xiia * de ** 7
    return lat_out, lon_out


def wgs84_to_bng(lat_deg, lon_deg):
    """WGS84 latitude/longitude [deg] to British National Grid easting, northing [m]."""
    xyz = _helmert(_to_cart(np.radians(lat_deg), np.radians(lon_deg), _WGS84), +1)
    lat, lon = _from_cart(xyz, _AIRY)
    return osgb36_to_bng(lat, lon)


def bng_to_wgs84(e, n):
    """British National Grid easting, northing [m] to WGS84 latitude/longitude [deg]."""
    lat, lon = bng_to_osgb36(np.asarray(e, float), np.asarray(n, float))
    xyz = _helmert(_to_cart(lat, lon, _AIRY), -1)
    lat, lon = _from_cart(xyz, _WGS84)
    return np.degrees(lat), np.degrees(lon)


def grid_bearing_of_true_north(e, n) -> float:
    """Grid bearing [deg] of true north at (e, n): true azimuth = grid azimuth - this value."""
    lat, lon = bng_to_wgs84(e, n)
    e2, n2 = wgs84_to_bng(lat + 1e-3, lon)
    return float(np.degrees(np.arctan2(e2 - e, n2 - n)))

# ----------------------------------------------------------------------------- rasters and skylines


@dataclass
class CityRaster:
    """1 m DSM and DTM of one area; row 0 is the northern edge."""

    name: str
    dsm: np.ndarray
    dtm: np.ndarray
    e_min: float
    n_max: float
    nlos_loss_db: float
    env: str

    def rc(self, e, n):
        return (np.floor(self.n_max - np.asarray(n)).astype(int), np.floor(np.asarray(e) - self.e_min).astype(int))

    def ground(self, e, n):
        r, c = self.rc(e, n)
        return self.dtm[r, c]

    def ndsm(self, e, n):
        r, c = self.rc(e, n)
        return self.dsm[r, c] - self.dtm[r, c]


def area_box(name: str):
    """Integer-metre BNG box (e_min, n_min, e_max, n_max) of an area."""
    e, n = wgs84_to_bng(AREAS[name]["lat"], AREAS[name]["lon"])
    e, n = int(round(float(e))), int(round(float(n)))
    return e - AREA_HALF_M, n - AREA_HALF_M, e + AREA_HALF_M, n + AREA_HALF_M


def _read_tif(path):
    from PIL import Image  # Pillow (optional dependency "city") reads the EA service's float32 GeoTIFFs
    a = np.array(Image.open(path), dtype=np.float32)
    a[~np.isfinite(a) | (a < -1e3)] = np.nan
    return a


def _filter3(a, reduce):
    """3 x 3 minimum or maximum filter (edge pixels repeated)."""
    p = np.pad(a, 1, mode="edge")
    h, w = a.shape
    pair = np.minimum if reduce is np.min else np.maximum
    out = p[0:h, 0:w].copy()
    for i in range(3):  # running reduction: two raster copies instead of nine
        for j in range(3):
            pair(out, p[i:i + h, j:j + w], out=out)
    return out


def remove_small_objects(dsm):
    """Grey-scale opening with a 3 m x 3 m window.

    Removes surface objects narrower than about 3 m (lamp posts, signs, small
    trees, LiDAR noise) whose footprint in a 1 m raster would otherwise act as
    a wall right next to the UE; buildings are kept.
    """
    return _filter3(_filter3(dsm, np.min), np.max)


def load_area(name: str, data_dir: str) -> CityRaster:
    """Load an area fetched by ``scripts/fetch_city.py``.

    DSM gaps fall back to the DTM, and objects narrower than 3 m are removed
    from the DSM (:func:`remove_small_objects`).
    """
    d = os.path.join(data_dir, name)
    dsm, dtm = _read_tif(os.path.join(d, "dsm.tif")), _read_tif(os.path.join(d, "dtm.tif"))
    dtm = np.where(np.isfinite(dtm), dtm, np.nanmedian(dtm))
    dsm = remove_small_objects(np.where(np.isfinite(dsm), dsm, dtm))
    e_min, _, _, n_max = area_box(name)
    return CityRaster(name, dsm, dtm, float(e_min), float(n_max), AREAS[name]["nlos_loss_db"], AREAS[name]["env"])


_STEPS = np.arange(1.0, RAY_M + 0.5, 1.0)


def horizon_mask(city: CityRaster, e: float, n: float, north_grid_bearing: float) -> np.ndarray:
    """Horizon elevation [deg] in each 1-degree true-azimuth bin, seen 1.5 m above the ground at (e, n).

    One ray per bin (through its centre), sampled every metre out to 450 m on
    the DSM; the bin's horizon is the largest elevation angle to any surface
    point. The mask is never below 0 degrees.
    """
    az_grid = np.radians(np.arange(360) + 0.5 + north_grid_bearing)
    ee = e + np.outer(np.sin(az_grid), _STEPS)
    nn = n + np.outer(np.cos(az_grid), _STEPS)
    r, c = city.rc(ee, nn)
    h = city.dsm[r, c] - (city.ground(e, n) + UE_HEIGHT_M)
    return np.maximum(np.degrees(np.arctan(h / _STEPS).max(axis=1)), 0.0)


def city_skyline(city: CityRaster, e: float, n: float) -> Skyline:
    """Static UE skyline from the LiDAR DSM (shadowing as in the synthetic environments)."""
    mask = horizon_mask(city, e, n, grid_bearing_of_true_north(e, n))
    return Skyline(f"{city.name}_lidar", mask, nlos_loss_db=city.nlos_loss_db)

# ----------------------------------------------------------------------------- streets


@dataclass
class StreetGraph:
    """Undirected street graph in BNG metres (from OpenStreetMap ways)."""

    xy: np.ndarray                 # (n_nodes, 2) easting, northing
    adj: list                      # adjacency lists of node indices

    def in_core(self, i, box):
        e, n = self.xy[i]
        return box[0] <= e <= box[2] and box[1] <= n <= box[3]


def _usable(tags: dict, classes: set) -> bool:
    if tags.get("highway") not in classes:
        return False
    if tags.get("area") == "yes" or tags.get("access") in ("private", "no"):
        return False
    for k in ("bridge", "tunnel", "covered", "indoor"):
        if tags.get(k, "no") not in ("no", "0"):
            return False
    return tags.get("layer", "0") in ("0", "")


def load_streets(name: str, data_dir: str, profile: str) -> StreetGraph:
    """Street graph of an area for a mobility profile (``pedestrian`` or ``vehicle``).

    Bridges, tunnels, covered and indoor ways are left out, because the DSM
    shows a deck or roof above them rather than the sky the UE would see.
    """
    with open(os.path.join(data_dir, name, "streets.json"), encoding="utf-8") as fh:
        osm = json.load(fh)
    classes = PED_WAYS if profile == "pedestrian" else VEH_WAYS
    index, xy, adj = {}, [], []
    for el in osm["elements"]:
        if el.get("type") != "way" or not _usable(el.get("tags", {}), classes):
            continue
        prev = None
        for nid, g in zip(el["nodes"], el["geometry"]):
            if nid not in index:
                e, n = wgs84_to_bng(g["lat"], g["lon"])
                index[nid] = len(xy)
                xy.append((float(e), float(n)))
                adj.append([])
            i = index[nid]
            if prev is not None and prev != i and i not in adj[prev]:
                adj[prev].append(i)
                adj[i].append(prev)
            prev = i
    return StreetGraph(np.array(xy), adj)


def core_box(name: str):
    e_min, n_min, e_max, n_max = area_box(name)
    m = AREA_HALF_M - CORE_HALF_M
    return e_min + m, n_min + m, e_max - m, n_max - m


def _open_sky_ok(city: CityRaster, e, n) -> bool:
    """Street point not under a roof, arcade or dense canopy (DSM within 2 m of the ground)."""
    return bool(city.ndsm(e, n) <= 2.0)


def street_points(city: CityRaster, graph: StreetGraph, box, n_points: int, rng: np.random.Generator):
    """Random static UE positions on street centrelines inside ``box`` (length-weighted)."""
    segs = [(i, j) for i in range(len(graph.adj)) for j in graph.adj[i] if i < j
            and graph.in_core(i, box) and graph.in_core(j, box)]
    a = graph.xy[[s[0] for s in segs]]
    b = graph.xy[[s[1] for s in segs]]
    length = np.linalg.norm(b - a, axis=1)
    p = length / length.sum()
    out = []
    while len(out) < n_points:
        s = rng.choice(len(segs), p=p)
        u = rng.uniform()
        e, n = a[s] + u * (b[s] - a[s])
        if _open_sky_ok(city, e, n):
            out.append((float(e), float(n)))
    return out


def street_walk(city: CityRaster, graph: StreetGraph, box, profile: str, n_steps: int, dt_s: float,
                rng: np.random.Generator):
    """Walk or drive the real street graph inside ``box`` at the profile's speed.

    Starts at a random junction; at every node it takes a random next street
    other than the one it came from (a U-turn only at dead ends or at the edge
    of ``box``). Returns BNG positions and true headings per step and the
    index of the street segment (``block``) at each step.
    """
    speed = PROFILES[profile][0]
    inside = [i for i in range(len(graph.adj)) if graph.adj[i] and graph.in_core(i, box)]
    junctions = [i for i in inside if len(graph.adj[i]) >= 3] or inside
    cur = int(rng.choice(junctions))
    prev = -1
    e = np.empty(n_steps)
    n = np.empty(n_steps)
    hdg = np.empty(n_steps)
    blk = np.empty(n_steps, dtype=int)
    pos = 0.0
    step = speed * dt_s
    conv = grid_bearing_of_true_north(*graph.xy[cur])

    def next_seg(cur, prev):
        opts = [j for j in graph.adj[cur] if j != prev and graph.in_core(j, box)]
        if not opts:
            opts = [j for j in graph.adj[cur] if graph.in_core(j, box)] or graph.adj[cur]
        return int(rng.choice(opts))

    nxt = next_seg(cur, prev)
    seg, block = (cur, nxt), 0
    for k in range(n_steps):
        a, b = graph.xy[seg[0]], graph.xy[seg[1]]
        length = float(np.linalg.norm(b - a))
        while pos >= length:  # move on to the next street segment
            pos -= length
            prev, cur = seg
            seg = (cur, next_seg(cur, prev))
            block += 1
            a, b = graph.xy[seg[0]], graph.xy[seg[1]]
            length = float(np.linalg.norm(b - a))
        u = pos / length if length > 0 else 0.0
        e[k], n[k] = a + u * (b - a)
        hdg[k] = (np.degrees(np.arctan2(b[0] - a[0], b[1] - a[1])) - conv) % 360
        blk[k] = block
        pos += step
    return e, n, hdg, blk


def city_moving_ue(city: CityRaster, graph: StreetGraph, box, profile: str, n_track: int, dt_s: float,
                   rng: np.random.Generator, recompute_m: float = 2.0):
    """Trajectory and LiDAR skyline of a UE walking or driving the real streets.

    The horizon is re-traced whenever the UE has moved ``recompute_m`` metres
    (every step for a vehicle). Steps beyond the trajectory reuse its end.
    """
    e, n, hdg, blk = street_walk(city, graph, box, profile, n_track, dt_s, rng)
    conv = grid_bearing_of_true_north(*graph.xy[0])
    mask = np.empty((n_track, 360))
    last = None
    for k in range(n_track):
        if last is None or np.hypot(e[k] - e[last], n[k] - n[last]) >= recompute_m:
            mask[k] = horizon_mask(city, e[k], n[k], conv)
            last = k
        else:
            mask[k] = mask[last]
    lat, lon = bng_to_wgs84(e, n)
    traj = Trajectory(np.asarray(lat), np.asarray(lon), hdg, blk, PROFILES[profile][0])
    sky = MovingSkyline(f"{city.name}_lidar_moving", mask, nlos_loss_db=city.nlos_loss_db)
    return traj, sky
