# Copyright (c) 2026 Sunny Arelli
# Author: Sunny Arelli
# SPDX-License-Identifier: Apache-2.0

"""Fetch real UK city geometry for the 6G NTN real-city study (one download per file).

Usage:
    python scripts/fetch_city.py            # all areas in ephemo6g.city.AREAS
    python scripts/fetch_city.py --force    # download again even if the files exist

For each area (2 km x 2 km) it downloads into data/city/<area>/:
    dsm.tif       Environment Agency LiDAR composite, last-return DSM, 1 m (WCS, EPSG:27700)
    dtm.tif       Environment Agency LiDAR composite, DTM, 1 m
    streets.json  OpenStreetMap highway ways with geometry (Overpass API)
and checks every file against the SHA-256 recorded in data/city/manifest.json
(written by the first fetch), warning when the (regularly updated) source data
differ from those used for the stored results.

Licences: LiDAR (c) Environment Agency copyright and/or database right, Open
Government Licence v3.0. Street data (c) OpenStreetMap contributors, ODbL 1.0.
The data files are not committed to the repository (see .gitignore).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from ephemo6g.city import AREAS, area_box, bng_to_wgs84  # noqa: E402

WCS = "https://environment.data.gov.uk/spatialdata/{svc}/wcs"
COVERAGES = {
    "dsm": ("lidar-composite-digital-surface-model-last-return-dsm-1m",
            "9ba4d5ac-d596-445a-9056-dae3ddec0178__Lidar_Composite_Elevation_LZ_DSM_1m"),
    "dtm": ("lidar-composite-digital-terrain-model-dtm-1m",
            "13787b9a-26a4-4775-8523-806d13af58fc__Lidar_Composite_Elevation_DTM_1m"),
}
OVERPASS = "https://overpass-api.de/api/interpreter"
AGENT = "ephemo-6g/0.5 (6G NTN research script)"


def get(url, data=None):
    req = urllib.request.Request(url, data=data, headers={"User-Agent": AGENT})
    with urllib.request.urlopen(req, timeout=300) as r:
        return r.read()


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()
    root = os.path.join(os.path.dirname(__file__), "..", "data", "city")
    man_path = os.path.join(root, "manifest.json")
    manifest = {}
    if os.path.exists(man_path):
        with open(man_path) as f:
            manifest = json.load(f)
    for name in AREAS:
        d = os.path.join(root, name)
        os.makedirs(d, exist_ok=True)
        e0, n0, e1, n1 = area_box(name)
        files = {}
        for kind, (svc, cov) in COVERAGES.items():
            path = os.path.join(d, f"{kind}.tif")
            if args.force or not os.path.exists(path):
                q = urllib.parse.urlencode([("service", "WCS"), ("version", "2.0.1"), ("request", "GetCoverage"),
                                            ("coverageId", cov), ("format", "image/tiff"),
                                            ("subset", f"E({e0},{e1})"), ("subset", f"N({n0},{n1})")])
                print(f"{name}: {kind} ...", flush=True)
                blob = get(WCS.format(svc=svc) + "?" + q)
                if not blob.startswith((b"II*", b"MM\x00*")):
                    raise RuntimeError(f"{name} {kind}: service did not return a GeoTIFF: {blob[:200]!r}")
                with open(path, "wb") as fh:
                    fh.write(blob)
            files[f"{kind}.tif"] = sha256(path)
        path = os.path.join(d, "streets.json")
        if args.force or not os.path.exists(path):
            lats, lons = bng_to_wgs84([e0, e1, e0, e1], [n0, n0, n1, n1])
            bbox = f"{min(lats):.6f},{min(lons):.6f},{max(lats):.6f},{max(lons):.6f}"
            query = f'[out:json][timeout:120];way["highway"]({bbox});out geom;'
            print(f"{name}: streets ...", flush=True)
            blob = get(OVERPASS, urllib.parse.urlencode({"data": query}).encode())
            json.loads(blob)  # must be valid JSON
            with open(path, "wb") as fh:
                fh.write(blob)
            time.sleep(5)  # be gentle with the public Overpass instance
        files["streets.json"] = sha256(path)
        ref = manifest.get(name)
        if ref is None:  # first fetch: record what the study uses
            manifest[name] = {"bng_box": [e0, n0, e1, n1], "sha256": files, "fetched": time.strftime("%Y-%m-%d")}
        else:
            for f, h in files.items():
                if ref["sha256"].get(f) != h:
                    print(f"WARNING {name}/{f}: differs from the file used for the stored results "
                          f"(fetched {ref['fetched']}); the source data are updated over time, so results may differ.")
    with open(man_path, "w") as fh:
        json.dump(manifest, fh, indent=1)
    print("done ->", os.path.normpath(root))


if __name__ == "__main__":
    main()
