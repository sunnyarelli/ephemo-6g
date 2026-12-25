# EPHEMO-6G

**EPHEmeris-driven Measurement Orchestration for predictive handover in 6G LEO Non-Terrestrial Networks**

[![ci](https://github.com/sunnyarelli/ephemo-6g/actions/workflows/ci.yml/badge.svg)](https://github.com/sunnyarelli/ephemo-6g/actions/workflows/ci.yml)
Licence: Apache-2.0 · Python ≥ 3.9 · dependencies: numpy (matplotlib for figures, scipy for statistics, sgp4 for real constellations, pillow for real-city LiDAR)

**Paper:** preprint on Zenodo, [doi:10.5281/zenodo.24747632](https://doi.org/10.5281/zenodo.24747632). Submitted to an IEEE journal.
The LaTeX sources are in [`paper/`](paper/README.md).

A 6G NTN phone or IoT device sees about 20 LEO satellites, and **neighbour
measurements** dominate its mobility energy. Ephemeris lets the UE *predict* most of
what it would measure, but a point prediction cannot tell where it is wrong.
EPHEMO-6G makes **prediction uncertainty decide what to measure**:

1. **Dwell-time confidence intervals.** Each candidate's SINR trajectory (including
   inter-satellite interference) is predicted from ephemeris with a standard deviation
   *learned from the UE's own measurement residuals* (dispersion plus an epistemic term).
   This gives a pessimistic and an optimistic useful dwell time.
2. **Confidence-bound measurement pruning.** A neighbour is measured only if its
   optimistic dwell could beat the best pessimistic dwell (LUCB-style); all others are
   left unmeasured. Orchestration runs only inside an uncertainty-driven planning window.
3. **Risk-aware target selection.** Candidates are ranked by verified pessimistic dwell,
   and any candidate that cannot beat staying, even optimistically, is skipped.
4. **Online confidence calibration (EPHEMO-A).** Each neighbour measurement is checked
   against its predicted interval, and the confidence level self-adjusts to a target miss
   rate, so the intervals mean the same thing in open sky and in street canyons.
5. **Embedded footprint.** A 648-bin directional residual model (mean, dispersion and
   count, each uint8) takes 1.9 kB.

6. **RRM energy model.** Neighbour measurements are costed as SMTC windows (intra-frequency)
   or measurement gaps (inter-frequency) in mJ, with gap interruption and gap load, following
   the Rel-17/18 RRC measurement framework. The paper maps EPHEMO onto Rel-17/18 RRC and
   proposes 6G signalling.

Baselines (7 policies): event **A3** (5G NR legacy), Rel-17/18-style time-triggered **CHO-T**,
**LCB-CHO** (uncertainty-aware CHO timing with assumed uncertainty, re-implemented from
Khan, ISETC'26), **PLAN** (PreHO-style planned handover), **PRED-K** (the same predictor
with a fixed top-K schedule), **EPHEMO** and **EPHEMO-A**.

## Results

All numbers are produced by `scripts/run_experiments.py` (seeded, parallel, about 45 min on
12 cores); see [`results/summary.md`](results/summary.md) for full tables with 95% confidence
intervals and paired statistics.

![KPIs](figures/fig_kpis.png)

**Headline results** (S-band handheld, 100 UEs per environment, 30 min each, UEs at 5 UK sites with synthetic skylines):
- Urban canyon: **no significant difference in reliability from a fixed top-K schedule** (paired RLF difference
  +0.005/min, 95% CI [−0.008, +0.016], p = 0.11) with **68% less neighbour-measurement energy**;
  95% less in open sky.
- Against A3 (3 dB, 1 s time-to-trigger): −87% radio-link failures and −99.6% measurement energy. A3 would need 105% of
  the measurement-gap occasions (40 ms MGRP), so it cannot be scheduled.
- Against LCB-CHO: −90% RLF and −80% energy. Against PLAN: −55% RLF for +2.6 mJ/min.
- Pareto: 15 of 16 fixed-schedule settings are dominated by an EPHEMO setting.
- A3 at every offset (1–5 dB) and time-to-trigger (0.5–2 s): with a TTT of 1–2 s EPHEMO has 76–85%
  fewer RLFs than every setting. **A3 with a 0.5 s TTT is more reliable than EPHEMO** (72% fewer RLFs), at
  198× the measurement energy, 2.6–13.7 handovers/min and 37–84% ping-pong, with an
  unschedulable gap pattern. See [`results/reviewer_checks.md`](results/reviewer_checks.md).
- From power-on with an empty model, EPHEMO is as reliable as PRED-K in every window from 2 to 30 min (p ≥ 0.12)
  and already uses 57% less energy over the first 2 min (70% over 30 min).
- Energy model: the saving over PRED-K is unchanged under the 3GPP TR 38.840 relative power
  model with light- or deep-sleep exit costs (66–68% urban, 95% open sky) and for inter/intra
  sample-cost ratios from 1 to 10; EPHEMO also needs 61% fewer measurement occasions in urban canyons.
- Ka-band VSAT-class terminal and ephemeris errors up to 20 km: conclusions unchanged.
- Calibration: a fixed confidence level misses 30% of the time in urban canyons; EPHEMO-A
  brings this to 12% against a 10% target.

**A3 with s-Measure** (`scripts/run_smeasure.py`, same 300 UEs as the main study; see
[`results/smeasure.md`](results/smeasure.md)): s-Measure removes 76–99% of plain A3's measurement
energy, but EPHEMO still uses less energy in every environment (83% less than the cheapest
setting in the urban canyon) with 90% fewer RLFs there (A3 with s-Measure: 0.64–0.78 RLF/min).

**Link budget calibrated to a deployed direct-to-cell service** (`scripts/run_d2c_check.py`,
see [`results/d2c_check.md`](results/d2c_check.md)): crowdsourced measurements of Starlink's
direct-to-cell service show a median SINR of about 0 dB, about 12 dB below the main link budget.
At that level (EIRP chosen on development seeds, 40 fresh UEs per environment) EPHEMO is still
the most reliable predictive policy (84% fewer RLFs than PRED-K in open sky, 15% fewer in the
urban canyon), but it uses more measurement energy than PRED-K (42 vs 6.5 mJ/min in open sky)
and hands over 13 times per minute. The optional low-margin settings (`early_trigger="upper"`,
`ho_hysteresis_db=3`) cut handovers to about 2 per minute at the same reliability; energy stays
higher. **The energy saving needs several dB of link margin above the handover threshold.**

**Service-time gating, the closest prior art** (`scripts/run_svct_check.py`,
`scripts/run_svct_extended.py`, see [`results/svct.md`](results/svct.md)): SVC-T measures neighbours
only while the serving satellite's remaining ephemeris service time is below 60 s, and only those with
at least 60 s left. It is cheaper than EPHEMO everywhere (3.2 vs 7.0 mJ/min in the synthetic urban
canyon, 21–23% less in open sky and suburban) and as reliable as default EPHEMO in the synthetic static
studies, but its reliability has a floor: thresholds from 30 to 120 s all give 0.072–0.076 RLF/min in the
urban canyon. EPHEMO goes below it where prediction errs: 43% (Starlink) and 46% (OneWeb) fewer RLFs on
real constellations with measured ephemeris error, 11–21% fewer for UEs moving through London and
Manchester, 13% fewer for pedestrians on the street grid, and 25% fewer with calibration (EPHEMO-A) in the
synthetic urban canyon, at higher energy. **EPHEMO's advantage over service-time gating is reliability,
not a lower energy floor.**

**Adding uncertainty to service-time gating, and EPHEMO with a service-time window**
(`scripts/run_obvious_check.py`, see [`results/obvious.md`](results/obvious.md)): computing SVC-T's service times
from the learned confidence bounds (SVC-U) makes it worse, not better (2.0–5.4 times its RLF rate in the
synthetic urban canyon, and up to 46% more RLFs for UEs moving in the two cities). EPHEMO with a service-time
window (`EphemoPolicy(window_by_service_time=True, neighbour_min_service_s=60)`, EPHEMO-S) is never less
reliable than SVC-T, uses between 20% less and 9% more energy than it, and has 10–20% fewer RLFs for UEs
moving in London and Manchester and 34% fewer on OneWeb. **With a service-time window, EPHEMO reaches its own
reliability at the energy of service-time gating.**

**Independent channel: ns-3 3GPP TR 38.811 models** (`scripts/run_ns3_check.py`, needs `pip install ns3`;
see [`results/ns3.md`](results/ns3.md)): the ns-3.44 implementation of the TR 38.811 NTN channel replaces our
channel and blockage model (40 fresh UEs per scenario; constellation, energy model and policies unchanged).
EPHEMO is never less reliable than PRED-K in any of the 5 cases. In rural and suburban scenarios it has
0.001-0.004 RLF/min against 0.066-0.072 for PRED-K, at 29-32% of PRED-K's energy. In urban and dense-urban
scenarios, whose blockage is random per satellite and has no directional structure to learn, it uses 1.5-1.7x
PRED-K's energy and hands over often; the hysteresis option (EPHEMO-H) cuts handovers below PRED-K's and has
18-73% fewer RLFs, at 1.6-1.8x the energy. **The reliability result holds on an independent channel; the urban
energy saving needs blockage with directional structure.**

**Real-constellation validation** (`scripts/run_tle_validation.py`, SGP4 on a CelesTrak
snapshot of 20 Oct 2026, see [`data/tle/`](data/tle/README.md) for sources and terms; run
`python scripts/fetch_tle.py` first; 40 UEs per environment):
- The *measured* public-TLE ephemeris error (against operator-derived supplemental elements)
  is 99.2–99.8% along-track, as the simulator assumes. Median along-track error: 0.9 km
  (OneWeb 1200 km), 3.1 km (Starlink 53°/465 km), 11 km (Starlink 360 km).
- With real orbits *and* the measured error, the conclusions hold on the dense shells.
  - Starlink 465 km: EPHEMO 0.025 RLF/min vs. PRED-K 0.033 (paired p = 0.3), 40% less
    energy, 97% fewer RLFs than A3.
  - OneWeb: 0.016 vs. 0.024 (p = 0.14), 64% less energy, 95% fewer RLFs than A3.
- The sparse Starlink 360 km shell (about 6 satellites in view over the UK) is
  coverage-limited in urban canyons. Every policy, A3 included, has 5.4–5.9 RLF/min, and
  EPHEMO saves no energy there. See [`results/tle_summary.md`](results/tle_summary.md).

**Extension studies** (`scripts/run_extensions.py`, 30 min per UE):
- Moving UEs in urban canyons (synthetic street grid, 100 UEs per profile; pedestrian 1.4 m/s,
  vehicle 13.9 m/s). With residual bins referenced to the direction of travel, EPHEMO uses 55%
  less energy than PRED-K for both profiles with lower RLF (0.182 vs. 0.222; 0.166 vs.
  0.209/min, p < 0.001). With north-fixed bins its RLF is 2.2× and 3.9× higher. EPHEMO-A with
  a 20% miss target (chosen on separate development seeds) uses 27–28% less energy than PRED-K
  with 23–24% fewer RLFs.
- Heading error (compass/GNSS course) for moving UEs: 10° raises EPHEMO's RLF by 30% (pedestrian) and 88%
  (vehicle), 20° by 69% and 185%; at the same error EPHEMO still has fewer RLFs than PRED-K (p < 0.001) and uses
  39–43% (10°) or 19–21% (20°) less energy. A heading estimate within about 10° is needed
  (`results/reviewer_checks.md`).
- **Real UK streets with LiDAR skylines** (City of London, Manchester city centre, suburban
  Didsbury; Environment Agency 1 m LiDAR + OpenStreetMap; 40 UEs per row):
  - Static UEs: EPHEMO uses 65%, 54% and 95% less energy than PRED-K; the RLF difference is not
    significant (p = 0.22 and 0.66; no RLF in Didsbury).
  - UEs walking or driving the real streets of the two city centres: blockage changes every few
    metres and every policy, A3 included, has 1.0–3.9 RLF/min. EPHEMO has 13–23% fewer RLFs than
    PRED-K (p < 0.001) but saves little or no energy (from 1% more to 16% less) and makes
    1.4–2.2× as many handovers. A map-aided prior is the open next step.
- Textbook best-arm identification (LUCB) with the same predictor and triggers: EPHEMO uses
  91% less energy in open sky and 28% less in urban canyons at equal RLF; LUCB makes
  47% more handovers there.
- Parameter sensitivity (budget, minimum interval width, planning window): every setting stays
  far below PRED-K's measurement energy; only a budget of one candidate costs reliability.
- One EPHEMO decision step takes about 1 ms on average in Python (1.1 ms in the stored run; every 0.5 s step).
  See [`results/extensions_summary.md`](results/extensions_summary.md).
**Field check on measured satellite signals** (`scripts/run_field_validation.py`; public
[UrbanNav](https://github.com/IPNL-POLYU/UrbanNavDataset) logs, MIT licence: Pixel 4, Huawei P40 Pro
and u-blox F9P driven 8 km through Hong Kong's urban canyons):
- 17–44% of satellites in view above 15° are not tracked and another 25–36% arrive ≥10 dB below
  line of sight; taking every satellite in view as usable (ephemeris only) is wrong for 61–90% of
  decisions.
- EPHEMO's intervals miss 18–44% of the time at z = 1 (the same over-confidence as in the simulated
  canyon); online calibration holds the miss rate at 10.5–11.7% for a 10% target and 20.3–21.3% for 20%, on
  every receiver and run.
- With a 10% target EPHEMO measures 31–65% of satellite decisions and 3–11% of all decisions are wrong.
- Navigation satellites are in medium Earth orbit, so this checks blockage learning, calibration and
  pruning, not LEO handover timing or energy. Full tables: [`results/field_validation.md`](results/field_validation.md).

- Grouped calibration (one confidence multiplier per direction sector or evidence level) did not
  beat a single multiplier on development seeds: [`results/calibration_dev.md`](results/calibration_dev.md)
  (`scripts/explore_calibration.py`).

## Quick start

```bash
pip install -e ".[plots,stats,tle,city]"
python -m unittest discover -s tests -t .
python -m ephemo6g                          # compare the policies on one UE in a few seconds (--help for options)
python -m ephemo6g --ues 10 --csv per_ue.csv  # mean and 95% CI over 10 UEs, per-UE rows saved as CSV
python -m ephemo6g --ues 10 --paired         # each KPI as the difference to the first policy, paired over UEs
python -m ephemo6g --sweep eph-error=0,300,1000 --metric rlf   # one KPI across parameter values
python -m ephemo6g --markdown                # the table as Markdown
python scripts/run_experiments.py --quick   # ~30 s smoke run
python scripts/run_experiments.py           # full paper results (~45 min on 12 cores)
python scripts/run_tle_validation.py --workers 4   # real Starlink/OneWeb orbits (~2.7 h, ~2 GB RAM)
python scripts/fetch_city.py                     # EA LiDAR + OpenStreetMap for the real-city study (~110 MB)
python scripts/run_extensions.py --workers 6     # moving UEs, real cities, LUCB, sensitivity, run time (~1.5 h, ~6 GB RAM)
python scripts/explore_calibration.py            # grouped-calibration study on development seeds
python scripts/fetch_field.py                    # public UrbanNav smartphone/GNSS logs (needs curl; ~70 MB download)
python scripts/run_field_validation.py           # field check of learning, calibration and pruning (seconds)
python scripts/run_reviewer_checks.py --workers 6  # learning from power-on and an A3 parameter sweep (~5 min)
python scripts/run_smeasure.py                    # A3 with s-Measure on the main-study UEs (needs results/metrics_per_ue.csv; ~1 min on 2 cores)
python scripts/run_d2c_check.py                   # link calibrated to measured direct-to-cell SINR (~10 min on 2 cores)
python scripts/run_svct_check.py                  # service-time gating (SVC-T) on the main-study UEs (needs results/metrics_per_ue.csv)
python scripts/run_svct_extended.py --workers 6   # SVC-T on the moving-UE, real-city and real-constellation UEs, threshold sweep
python scripts/make_svct_table.py                 # Table 17 and its number macros
python scripts/run_obvious_check.py --workers 6   # service-time gating with uncertainty (SVC-U) and EPHEMO-S
python scripts/make_obvious_table.py              # Table 18 and its number macros
python scripts/run_ns3_check.py --update          # independent channel: ns-3 TR 38.811 models (pip install ns3; ~40 min on 2 cores)
python scripts/make_ns3_table.py                  # Table 19 and its number macros
python scripts/make_tables.py               # LaTeX tables + number macros for the papers
python scripts/package_papers.py dist       # Overleaf-ready manuscript folders
```

Or in Docker (pinned versions from `requirements-lock.txt`):

```bash
docker build -t ephemo-6g .
docker run --rm -v "$PWD/out:/work/out" ephemo-6g           # quick smoke run of every step
docker run --rm -v "$PWD/out:/work/out" ephemo-6g --full    # full paper results (several hours)
```

```python
import numpy as np
from ephemo6g import *

const, cfg, link = WalkerDelta(), SimConfig(), LinkBudget()
tracks = constellation_tracks(const, cfg, np.random.default_rng(0))
sky = make_skyline("urban_canyon", np.random.default_rng(1))
ctx = build_ue_context(const, cfg, link, sky, 51.51, -0.13, *tracks, seed=2)  # London
for policy in [A3Policy(), CHOTimePolicy(), LCBCHOPolicy(), PlannedHOPolicy(), PredTopKPolicy(), EphemoPolicy()]:
    m = run_policy(ctx, policy)
    print(policy.name, round(m["rlf_per_min"], 2), round(m["meas_energy_mj_per_min"], 1), "mJ/min")
```

## Repository layout

| Path | What it is |
|---|---|
| `ephemo6g/orbit.py` | 6G NTN Walker-delta propagation, look angles, delay, Doppler |
| `ephemo6g/channel.py` | 6G NTN S-band (TR 38.821 Set-1) and Ka-band VSAT link budgets, skyline blockage, shadowing |
| `ephemo6g/rrm.py` | 6G NTN RRM cost: frequency layers, SMTC, measurement gaps, energy in mJ |
| `ephemo6g/residual.py` | on-device directional residual model with measured uncertainty |
| `ephemo6g/policies.py` | A3, CHO-T, LCB-CHO, PLAN, PRED-K, LUCB and EPHEMO / EPHEMO-A policies |
| `ephemo6g/sim.py` | time-stepped 6G NTN mobility simulator, RLF model, KPIs |
| `ephemo6g/mobility.py` | moving 6G NTN UEs: street-grid trajectories, skyline that turns with the street |
| `ephemo6g/tle.py` | real 6G NTN constellations from TLEs (SGP4), measured ephemeris error |
| `ephemo6g/field.py` | 6G NTN field check: replays logged per-satellite C/N0 (NMEA GSV) through EPHEMO's learning, calibration and pruning |
| `ephemo6g/city.py` | real UK city geometry for 6G NTN UEs: British National Grid, LiDAR horizons, OpenStreetMap street walks |
| `data/tle/` | public GP element sets (USSPACECOM via Space-Track/CelesTrak); supplemental sets via `scripts/fetch_tle.py` |
| `scripts/run_experiments.py` | reproduces every result and figure (parallel) |
| `scripts/run_tle_validation.py` | real-constellation validation (ephemeris-error audit + mobility study) |
| `scripts/run_extensions.py` | moving UEs, real-city study, LUCB baseline, parameter sensitivity, run time |
| `scripts/fetch_city.py` | downloads LiDAR and street data per area, checked against `data/city/manifest.json` |
| `scripts/fetch_field.py`, `scripts/run_field_validation.py` | field check on public UrbanNav logs |
| `scripts/explore_calibration.py` | grouped confidence calibration on development seeds |
| `scripts/run_smeasure.py` | event A3 with s-Measure on the main-study UEs, paired with the stored EPHEMO and PRED-K runs |
| `scripts/run_d2c_check.py` | link budget calibrated (on development seeds) to the SINR measured on a deployed direct-to-cell service; low-margin options |
| `scripts/run_svct_check.py`, `scripts/run_svct_extended.py` | service-time gating (SVC-T), the idea of the closest prior art, on the same UEs as every urban study, and a sweep of its threshold |
| `scripts/make_svct_table.py` | Table 17 (`paper/generated/tab_svct.tex`), its macros and `results/svct_summary.json` |
| `scripts/run_ns3_check.py`, `scripts/make_ns3_table.py` | the same policies on the ns-3 implementation of the 3GPP TR 38.811 NTN channel (independent channel check); Table 19 |
| `scripts/run_obvious_check.py`, `scripts/make_obvious_table.py` | service-time gating on learned confidence bounds (SVC-U) and EPHEMO with a service-time window (EPHEMO-S); Table 18 |
| `Dockerfile`, `reproduce.sh` | pinned environment and one-command reproduction (`--full` for the paper results) |
| `scripts/make_tables.py` | generates the papers' tables and number macros from `results/*.json` |
| `paper/` | shared LaTeX sections; `ieee_access/`, `techrxiv/` and `supplement/` drivers |

## Model assumptions (read before reusing the numbers)

Circular orbits on a spherical Earth (600 km, 53°, 36×20 Walker-delta), S-band 2 GHz,
30 MHz, EIRP density 34 dBW/MHz, handheld UE (0 dBi, NF 7 dB); Ka-band sensitivity case
20 GHz, 400 MHz, 4 dBW/MHz, 39.7 dBi, G/T 15.9 dB/K; co-channel inter-satellite
interference via an isolation/reuse factor, deterministic skyline blockage with scenario
NLoS loss (18–25 dB), AR(1) shadowing, Qout = −7 dB, T310 = 1 s. Measurement cost: 3
frequency layers, SMTC 2 ms, MGL 6 ms, MGRP 40 ms, 150 mW while measuring (TR 38.840
relative power model scaled to a handset); energy scales linearly with these constants. The
real-constellation study replaces the orbits with SGP4-propagated TLEs but keeps the same link
budget for every shell. Moving UEs follow a synthetic Manhattan street grid, or the real
streets of the real-city study, whose skylines are ray-traced over LiDAR building heights
(binary line of sight with a fixed NLoS loss; no diffraction, reflection or foliage model). This is a mobility-level
abstraction, not a link-level 3GPP-calibrated simulator. The main link budget gives a median serving
SINR of about 12 dB, about 12 dB above the level measured on today's direct-to-cell service
(`scripts/run_d2c_check.py`); EPHEMO's energy saving does not hold at that lower level. It is meant for comparing policies
under identical conditions. Contributions that bring it closer to TR 38.811/38.821 are welcome.

## Roadmap toward 6G

- [x] SGP4/TLE ingestion for real constellations (v0.3)
- [ ] Earth-fixed multi-beam model and intra-satellite beam switching
- [ ] UE→network dwell-bound reporting for network-configured 6G CHO
- [x] Moving UEs with direction-of-travel-referenced learning (v0.4)
- [x] Real UK city geometry (LiDAR skylines, OpenStreetMap streets), TR 38.840 energy model (v0.5)
- [x] Field check of learning and calibration on logged smartphone measurements (v0.5)
- [x] A3 with s-Measure baseline; link budget calibrated to measured direct-to-cell SINR; optional low-margin handover settings (v0.6)
- [ ] An energy-efficient design for low-margin links (serving SINR within the prediction uncertainty of the handover threshold)
- [ ] Field logs of LEO direct-to-device signals (Rel-17 NTN handsets) when they become available
- [ ] Map-aided prior for unobserved directions (from public 3D city data)
- [ ] Cost-aware pruning that prefers intra-frequency candidates when bounds tie
- [ ] IoT-NTN: prediction-driven DRX/PSM wake-up scheduling
- [ ] C reference implementation of the residual model and pruning rule for embedded modems
- [ ] Integration with OpenAirInterface / srsRAN NTN branches

## Data licences

- Real-city LiDAR: © Environment Agency copyright and/or database right 2026. Licensed under the
  [Open Government Licence v3.0](https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/).
- Streets: © OpenStreetMap contributors, [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/).
- Field logs: UrbanNav, Polytechnic University of Hong Kong, MIT licence (Hsu et al., *NAVIGATION* 70(4), 2023,
  doi:10.33012/navi.602); downloaded by `scripts/fetch_field.py`, not committed.
- Satellite elements: see [`data/tle/README.md`](data/tle/README.md).

An unmodified copy of the downloaded LiDAR, street and UrbanNav files, with their licence notices, is archived on
Zenodo: DOI [to be added]. Copy it into `data/` if a download link has changed.

The LiDAR and street files are downloaded by `scripts/fetch_city.py` and are not committed; their
SHA-256 checksums for the paper's results are in `data/city/manifest.json`.

## Citing

See [`CITATION.cff`](CITATION.cff). Please cite the preprint:

> S. Arelli, "Uncertainty-Driven Measurement Orchestration for Energy-Efficient Predictive Handover
> in 6G LEO Non-Terrestrial Networks," preprint, Zenodo, 2026, doi: [10.5281/zenodo.24747632](https://doi.org/10.5281/zenodo.24747632).

## Related work

EPHEMO's contribution is deciding *which neighbours to measure*, driven by learned
prediction uncertainty. Related, complementary work:

- M. Corici, M. Zaboub, F. Eichhorn, H. Buhr, "Learning the LoS Skyline from LEO Satellite
  Observations for Proactive Handover," arXiv:2608.00125, 2026: blockage (skyline) learning.
- D. C. Chisu, A. W. Klomsdorf (Motorola Mobility), US 12,556,269 B2: obstruction prediction
  from stored terrain maps.
- shaifiqbal/uncertainty-aware-ntn-conditional-handover (ISETC 2026): a lower confidence bound
  on remaining link time, used for CHO *timing*.
- X. He et al., "PreHO: Predictive Handover for LEO Satellite Networks," arXiv:2603.07987, 2026.
- Measurement relaxation and NTN measurement start: s-Measure (TS 38.331), Rel-16 relaxed measurement and
  Rel-17 time/location-based start (TS 38.304); N. D. Tripathi, K. Jeong (Samsung), US 11,979,820 B2: skip NTN
  neighbour searches by time or distance. These decide *when* to measure, not *which* neighbours.
- L. Ji et al. (Qualcomm), US 2024/0388939 A1: ephemeris-predicted SSB offsets decide whether a measurement gap is needed.
- H. Jiang et al., "Learning Cellular Network Connection Quality with Conformal," arXiv:2407.10976, 2024: conformal
  uncertainty maps that guide where to collect crowdsourced measurements (offline).
- 3GPP TR 38.821, TR 38.811, TS 38.331.
