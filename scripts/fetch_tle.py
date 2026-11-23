# Copyright (c) 2026 Sunny Arelli
# Author: Sunny Arelli
# SPDX-License-Identifier: Apache-2.0

"""Download the element sets used by the 6G NTN real-constellation study.

Usage:
    python scripts/fetch_tle.py            # download missing files into data/tle/
    python scripts/fetch_tle.py --force    # replace existing files with the current sets
    python scripts/fetch_tle.py --check    # compare local files with the paper's snapshot

The public GP element sets (USSPACECOM, via Space-Track.org and CelesTrak) are
included in the repository. The supplemental GP element sets are derived by
CelesTrak from operator ephemeris (SpaceX, OneWeb) and are *not* redistributed
here, so they must be downloaded. CelesTrak only serves the current sets, so a
fresh download gives a newer snapshot than the paper's; ``--check`` reports
whether a local file is byte-identical to the one used in the paper.
Please respect CelesTrak's usage policy (do not run this more than once per hour).
"""

from __future__ import annotations

import argparse
import hashlib
import os
import urllib.request

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
TLE_DIR = os.path.join(ROOT, "data", "tle")
BASE = "https://celestrak.org/NORAD/elements/"

FILES = {
    "starlink_gp.tle": "gp.php?GROUP=starlink&FORMAT=tle",
    "oneweb_gp.tle": "gp.php?GROUP=oneweb&FORMAT=tle",
    "starlink_sup.tle": "supplemental/sup-gp.php?FILE=starlink&FORMAT=tle",
    "oneweb_sup.tle": "supplemental/sup-gp.php?FILE=oneweb&FORMAT=tle",
}

#: SHA-256 of the 20 Oct 2026 snapshot used in the papers.
PAPER_SHA256 = {
    "oneweb_gp.tle": "41aefde0bf061667103421bdfb762c998fe622277e764aedcc52ef2d569b6b9c",
    "oneweb_sup.tle": "8dd00cfe2a12280cbc49c10c808f7e925d953e0b0d5d150649c85c70c26d6335",
    "starlink_gp.tle": "419539df8767b90e0275305b155094a77bae9da891d784b2f219fe398a40fd51",
    "starlink_sup.tle": "38d8a9e0fa38e04fc22759d8bb2cde317c265ff827093fa28d068670ee043daf",
}


def sha256(path: str) -> str:
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    os.makedirs(TLE_DIR, exist_ok=True)
    for name, query in FILES.items():
        path = os.path.join(TLE_DIR, name)
        if args.check:
            if not os.path.exists(path):
                print(f"{name}: missing")
            else:
                same = sha256(path) == PAPER_SHA256[name]
                print(f"{name}: {'matches the paper snapshot' if same else 'differs from the paper snapshot'}")
            continue
        if os.path.exists(path) and not args.force:
            print(f"{name}: present")
            continue
        req = urllib.request.Request(BASE + query, headers={"User-Agent": "ephemo-6g/0.3"})
        with urllib.request.urlopen(req, timeout=60) as r, open(path, "wb") as fh:
            fh.write(r.read())
        print(f"{name}: downloaded")


if __name__ == "__main__":
    main()
