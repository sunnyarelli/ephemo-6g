# Copyright (c) 2026 Sunny Arelli
# Author: Sunny Arelli
# SPDX-License-Identifier: Apache-2.0

"""Fetch the public UrbanNav field logs used for the 6G NTN field check (one download per file).

Usage:
    python scripts/fetch_field.py           # download and extract into data/field/urbannav/
    python scripts/fetch_field.py --force   # download again

UrbanNav (Hsu et al., NAVIGATION 70(4), 2023, doi:10.33012/navi.602; Polytechnic
University of Hong Kong) is a public dataset of GNSS receivers driven through
Hong Kong's urban canyons, released under the MIT licence. We use the NMEA logs
of two smartphones (Google Pixel 4, Huawei P40 Pro) and a u-blox ZED-F9P
receiver, and the SPAN-CPT ground truth (heading), of the Medium-Urban-1 and
Deep-Urban-1 runs. Only these files are extracted; the data are not committed to
this repository. SHA-256 checksums of the files used for the paper are kept in
data/field/manifest.json, and the script warns if a download differs.
"""

from __future__ import annotations

import argparse
import hashlib
import http.client
import io
import json
import os
import shutil
import subprocess
import time
import urllib.request
import zipfile

AGENT = "ephemo-6g/0.5 (6G NTN research script)"
RUNS = {
    "Medium-Urban-1": ("https://www.dropbox.com/sh/2haoy68xekg95zl/AAAkcN4FwhFxkPY1lXsxbJrxa?dl=1",
                       "https://www.dropbox.com/s/twsvwftucoytfpc/UrbanNav_TST_GT_raw.txt?dl=1"),
    "Deep-Urban-1": ("https://www.dropbox.com/sh/7ox7718bzcjqtlf/AABH_Kjm65gHQ09K3antBRdua?dl=1",
                     "https://www.dropbox.com/s/ej2mkue2w3r36s2/UrbanNav_whampoa_raw.txt?dl=1"),
}
RECEIVERS = ("google.pixel4", "huawei.p40pro", "ublox.f9p")


def get(url, tries=25):
    """Download ``url`` with curl if available, else with urllib (retrying short downloads).

    Dropbox's on-the-fly folder ZIPs often end early when fetched with urllib, but
    not with curl; a truncated ZIP is rejected by :mod:`zipfile` in any case.
    """
    if shutil.which("curl"):
        for _ in range(3):
            r = subprocess.run(["curl", "-sfL", "-A", AGENT, url], capture_output=True)
            if r.returncode == 0 and r.stdout:
                return r.stdout
            time.sleep(5)
    buf = bytearray()
    total = None
    for i in range(tries):
        headers = {"User-Agent": AGENT}
        if buf:
            headers["Range"] = f"bytes={len(buf)}-"
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=600) as r:
                if buf and r.status != 206:  # server ignored the range: start again
                    buf = bytearray()
                if total is None and r.headers.get("Content-Length"):
                    total = len(buf) + int(r.headers["Content-Length"])
                while True:
                    chunk = r.read(1 << 20)
                    if not chunk:
                        break
                    buf += chunk
            if total is None or len(buf) >= total:
                return bytes(buf)
        except (OSError, http.client.IncompleteRead) as exc:
            print(f"  retry {i + 1} after {len(buf)} bytes: {type(exc).__name__}", flush=True)
        time.sleep(3)
    raise RuntimeError(f"download failed after {tries} attempts: {url}")


def sha256(path):
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()
    root = os.path.join(os.path.dirname(__file__), "..", "data", "field")
    out = os.path.join(root, "urbannav")
    os.makedirs(out, exist_ok=True)
    man_path = os.path.join(root, "manifest.json")
    manifest = {}
    if os.path.exists(man_path):
        with open(man_path) as f:
            manifest = json.load(f)
    for run, (zip_url, gt_url) in RUNS.items():
        wanted = [f"UrbanNav-HK-{run}.{rx}.nmea" for rx in RECEIVERS]
        gt = os.path.join(out, f"UrbanNav-HK-{run}.truth.txt")
        if args.force or not all(os.path.exists(os.path.join(out, w)) for w in wanted):
            print(f"{run}: GNSS logs ...", flush=True)
            with zipfile.ZipFile(io.BytesIO(get(zip_url))) as z:
                names = {os.path.basename(i.filename): i for i in z.infolist()}
                for w in wanted:
                    with open(os.path.join(out, w), "wb") as fh:  # fixed local names only
                        fh.write(z.read(names[w]))
        if args.force or not os.path.exists(gt):
            print(f"{run}: ground truth ...", flush=True)
            with open(gt, "wb") as fh:
                fh.write(get(gt_url))
            time.sleep(2)
        for f in wanted + [os.path.basename(gt)]:
            h = sha256(os.path.join(out, f))
            ref = manifest.get(f)
            if ref is None:
                manifest[f] = {"sha256": h, "fetched": time.strftime("%Y-%m-%d")}
            elif ref["sha256"] != h:
                print(f"WARNING {f}: differs from the file used for the stored results (fetched {ref['fetched']}).")
    with open(man_path, "w") as fh:
        json.dump(manifest, fh, indent=1)
    print("done ->", os.path.normpath(out))


if __name__ == "__main__":
    main()
