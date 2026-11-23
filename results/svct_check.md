# Check against a prior-art-style baseline (19 Nov 2026, exploratory, not yet in the papers)

**SVC-T** (`ServiceTimePolicy`): neighbours are measured only while the serving satellite's remaining
ephemeris service time is below 60 s, and only neighbours with at least 60 s of remaining service time
(the idea of LG US 11,863,291 B2). Same predictor, triggers and verification as PRED-K. Thresholds were
set once, a priori, and not tuned. Main-study UEs (100 per environment), paired with the stored runs
(`scripts/run_svct_check.py`).

| Env. | Policy | RLF+HOF/min | Energy mJ/min | HO/min |
|---|---|---|---|---|
| Open sky | PRED-K | 0.000 | 28.2 | 0.67 |
| Open sky | SVC-T | 0.000 | 1.09 | 0.67 |
| Open sky | EPHEMO | 0.000 | 1.38 | 0.67 |
| Suburban | PRED-K | 0.000 | 28.0 | 0.65 |
| Suburban | SVC-T | 0.000 | 1.08 | 0.65 |
| Suburban | EPHEMO | 0.000 | 1.40 | 0.65 |
| Urban canyon | PRED-K | 0.069 | 22.0 | 1.08 |
| Urban canyon | SVC-T | 0.077 | 3.21 | 1.10 |
| Urban canyon | EPHEMO | 0.074 | 6.98 | 1.10 |
| Urban canyon | EPHEMO-A | 0.058 | 13.9 | 1.22 |

Paired EPHEMO minus SVC-T, urban canyon: RLF -0.003/min (95% CI [-0.012, +0.006], p = 0.38);
energy +3.8 mJ/min ([+3.4, +4.2], p = 6e-18).

**Finding:** the prior-art-style rule is as reliable as EPHEMO in the main study and needs 21-54% less
measurement energy. EPHEMO's advantage over this baseline is not shown by the main study. Whether EPHEMO
is better in the harder studies (moving UEs, real cities, ephemeris error, sparse shells) is untested.

**Low-margin fallback** (`EphemoPolicy(low_margin_db=6)`, development seeds 9090, 10 UEs per environment):
at the measured direct-to-cell SINR it falls back to the fixed schedule about 95-100% of the time, with
PRED-K's energy (7.0 vs 7.3 mJ/min open sky) and PRED-K's reliability; in the default link budget it never
activates, so default results are unchanged.

## Extended check (19 Nov 2026, test UEs of the stored studies; `scripts/run_svct_extended.py`, `results/svct_extended.json`, `results/svct_main.json`)

**Tuning the service-time threshold does not buy reliability.** Urban Pareto UEs (40): SVC-T with a serving
threshold of 30/60/90/120 s gives 0.074/0.073/0.072/0.076 RLF/min at 3.1-3.7 mJ/min. The EPHEMO family reaches
lower RLF at higher energy: z = 1: 0.062 at 6.6; z = 1.5: 0.055 at 11.6; EPHEMO-A (alpha = 0.1): 0.057 at 13.6
(paired vs SVC-T 60 s: -0.017/min, 95% CI [-0.033, -0.003], p = 0.03). EPHEMO with z = 0.5 (0.079 at 4.3) is
dominated by SVC-T.

**Main study, urban canyon (100 UEs):** EPHEMO-A has 25% fewer RLFs than SVC-T (0.058 vs 0.077/min, paired
-0.019, CI [-0.029, -0.010], p = 4e-5) at 13.9 vs 3.2 mJ/min (still 37% below PRED-K). Default EPHEMO (z = 1)
does not differ from SVC-T in RLF (p = 0.38) and costs 3.8 mJ/min more.

**Moving UEs (street grid, 100 per profile):** pedestrians: EPHEMO 0.182 vs SVC-T 0.210 RLF/min (13% fewer,
p = 0.001) at 10.5 vs 6.0 mJ/min; vehicles: 0.166 vs 0.180 (p = 0.2) at 10.7 vs 5.9. Larger SVC-T thresholds
do not close the gap (0.207-0.213 pedestrian).

**Ephemeris error 100 m to 20 km (urban, 40 UEs):** SVC-T 0.066-0.127 RLF/min at 3.1-4.1 mJ/min; EPHEMO
0.064-0.108 at 7.2-8.5; no RLF difference is significant (p >= 0.26).

**Not yet tested against SVC-T:** real UK city geometry (static and moving), real constellations (SGP4),
heading error, power-on.

**Interpretation.** Gating by ephemeris service time (prior art) is the cheapest way to skip measurements
and is already as reliable as default EPHEMO in static and synthetic studies. Its reliability has a floor that
measuring more does not lower. EPHEMO's calibrated uncertainty reaches below that floor: 25% fewer RLFs in the
urban canyon (EPHEMO-A) and 13% for pedestrians, at extra energy that is still well below a fixed schedule.
