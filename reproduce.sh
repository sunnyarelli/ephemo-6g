#!/usr/bin/env bash
# Copyright (c) 2026 Sunny Arelli
# SPDX-License-Identifier: Apache-2.0
#
# One-command reproduction of the EPHEMO-6G (6G LEO NTN mobility) results.
#   bash reproduce.sh          quick smoke run of every step (a few minutes)
#   bash reproduce.sh --full   full paper results (several hours; see README for per-step times)
# A full run writes results/ and figures/ in place; a quick run works on a temporary copy, so the stored
# results are never overwritten. Both copy results/ and figures/ to out/ when that folder exists (Docker volume).
set -euo pipefail
cd "$(dirname "$0")"
HERE="$PWD"
MODE="${1:-}"
Q="--quick"
[ "$MODE" = "--full" ] && Q=""
if [ -n "$Q" ]; then
  # quick runs overwrite results/ with smoke-run numbers: work on a temporary copy instead
  WORK="$(mktemp -d)"
  cp -r . "$WORK"
  cd "$WORK"
fi

python -m unittest discover -s tests -t .
python scripts/run_experiments.py $Q
if [ -n "$Q" ]; then
  python scripts/run_extensions.py --quick --no-city
  python scripts/explore_calibration.py --quick
  python scripts/run_reviewer_checks.py --quick
else
  python scripts/fetch_city.py                    # EA LiDAR + OpenStreetMap, checked against data/city/manifest.json
  python scripts/run_extensions.py
  python scripts/explore_calibration.py
  python scripts/fetch_field.py                   # UrbanNav field logs (MIT), checked against data/field/manifest.json
  python scripts/run_field_validation.py
  python scripts/run_reviewer_checks.py
  python scripts/run_smeasure.py                  # A3 with s-Measure, paired with results/metrics_per_ue.csv
  python scripts/run_d2c_check.py                 # link calibrated to measured direct-to-cell SINR
  python scripts/run_svct_check.py                # service-time gating (SVC-T), paired with results/metrics_per_ue.csv
  python scripts/run_svct_extended.py mobility city pareto sweep   # SVC-T on the moving-UE and real-city UEs
  if ls data/tle/*_sup.tle >/dev/null 2>&1; then python scripts/run_svct_extended.py tle; fi
  python scripts/run_obvious_check.py main city    # SVC-U and EPHEMO-S on the main-study and moving real-city UEs
  if ls data/tle/*_sup.tle >/dev/null 2>&1; then python scripts/run_obvious_check.py tle; fi
  if ls data/tle/*_sup.tle >/dev/null 2>&1; then
    python scripts/run_tle_validation.py --workers 4
  else
    echo "Skipping the real-constellation study: data/tle/*_sup.tle (operator-derived, not redistributed) is missing."
    echo "See scripts/fetch_tle.py; a fresh download is a different snapshot from the one in the papers."
  fi
fi
python scripts/make_tables.py
if [ -z "$Q" ] && python -c "import ns" 2>/dev/null; then
  python scripts/run_ns3_check.py --update        # optional: needs pip install ns3
fi
if [ -z "$Q" ]; then python scripts/make_svct_table.py; python scripts/make_obvious_table.py; fi
if [ -f results/ns3_check.json ]; then python scripts/make_ns3_table.py; fi
if [ -d "$HERE/out" ]; then cp -r results figures "$HERE/out/"; fi
echo "done ($PWD)"
