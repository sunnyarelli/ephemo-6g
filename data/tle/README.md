# Element sets for the 6G NTN real-constellation study

The study uses CelesTrak element sets downloaded on **2026-10-20 (UTC)**. Simulation time 0
is the latest supplemental epoch in each file pair.

| File | Source (`https://celestrak.org/NORAD/elements/...`) | Role | In this repository? |
|---|---|---|---|
| `starlink_gp.tle` | `gp.php?GROUP=starlink&FORMAT=tle` | public GP (TLE) elements: the UE's ephemeris | yes |
| `oneweb_gp.tle` | `gp.php?GROUP=oneweb&FORMAT=tle` | public GP (TLE) elements: the UE's ephemeris | yes |
| `starlink_sup.tle` | `supplemental/sup-gp.php?FILE=starlink&FORMAT=tle` | supplemental GP derived from SpaceX ephemeris: reference truth | no, download it |
| `oneweb_sup.tle` | `supplemental/sup-gp.php?FILE=oneweb&FORMAT=tle` | supplemental GP derived from OneWeb ephemeris: reference truth | no, download it |

## Data sources and terms
- **Public GP element sets.** These are basic SSA data of the US Space Command (USSPACECOM),
  distributed via [Space-Track.org](https://www.space-track.org) and mirrored by
  [CelesTrak](https://celestrak.org). USSPACECOM gives blanket approval to redistribute basic SSA
  data (TLEs/OMMs) on condition of appropriate citation, which is given here and in the papers.
  Source: USSPACECOM, via Space-Track.org and CelesTrak (T. S. Kelso).
- **Supplemental GP element sets.** CelesTrak derives these from operator ephemeris (SpaceX's
  public ephemeris data; OneWeb data used with OneWeb's permission). No redistribution terms
  are published for them, so they are not included in this repository. Run
  `python scripts/fetch_tle.py` to download them.

## Reproducing the paper's numbers
CelesTrak serves only the current element sets, so a new download gives a newer snapshot than
the paper's. The qualitative results should hold, but the exact numbers will change.
`python scripts/fetch_tle.py --check` tells you whether your files are byte-identical to the
paper's snapshot (SHA-256 checksums are listed in the script). The per-UE results of the
paper's run are in `results/tle_metrics_per_ue.csv`.

## Notes
- The supplemental elements are themselves a fit to operator *predicted* ephemeris, so
  "truth" here means the best public proxy, not precise orbit determination.
- A 6G NTN network would broadcast operator ephemeris in SIB19 (or its 6G successor), which
  is normally more accurate than public TLEs. The measured public-TLE error is therefore a
  pessimistic case for a 6G UE.
- Satellites whose public GP elements were more than 3 days older than t0 are excluded.
- Please respect CelesTrak's usage policy (no more than one download per hour).
