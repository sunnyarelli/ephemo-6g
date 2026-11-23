# Real-constellation (TLE) validation

Snapshot: CelesTrak GP and supplemental GP, t0 = JD 2461334.0213 (UTC). 40 UEs per environment, 30 min each.

## Public-TLE ephemeris error vs. operator-derived elements

| Shell | Sats | Alt [km] | Age p50 [h] | Along p50/p90/p99 [km] | Radial p50 [m] | Cross p50 [m] | Along share [%] |
|---|---|---|---|---|---|---|---|
| Starlink 360 km | 713 | 358 | 10.4 | 11.33 / 58.85 / 143.71 | 321 | 157 | 99.8 |
| Starlink 53°/465 km | 4366 | 464 | 9.6 | 3.09 / 12.32 / 93.87 | 146 | 121 | 99.4 |
| OneWeb 1200 km | 648 | 1200 | 9.6 | 0.87 / 1.77 / 5.88 | 29 | 54 | 99.2 |

## Starlink 360 km, synthetic ephemeris error (mean visible satellites 6.0)

| Env. | Policy | RLF/min | HO/min | SINR [dB] | Nbr meas/s | Energy [mJ/min] | Gap load [%] |
|---|---|---|---|---|---|---|---|
| open | A3 | 0.000 ± 0.000 | 1.19 | 15.8 | 9.99 | 429.5 | 27.7 |
| open | CHO-T | 0.000 ± 0.000 | 0.26 | 10.1 | 0.01 | 0.4 | 0.0 |
| open | LCB-CHO | 0.000 ± 0.000 | 0.55 | 12.2 | 0.01 | 0.6 | 0.0 |
| open | PLAN | 0.000 ± 0.000 | 0.30 | 11.0 | 0.01 | 0.4 | 0.0 |
| open | PRED-K | 0.000 ± 0.000 | 0.57 | 15.2 | 0.60 | 26.8 | 1.8 |
| open | EPHEMO | 0.000 ± 0.000 | 0.57 | 15.2 | 0.03 | 1.5 | 0.1 |
| open | EPHEMO-A | 0.000 ± 0.000 | 0.58 | 15.2 | 0.02 | 1.1 | 0.1 |
| open | EPHEMO − PRED-K (paired) | +0.000 [+0.000, +0.000] p=1 | | | | -25.3 | |
| suburban | A3 | 0.043 ± 0.038 | 1.07 | 15.9 | 9.98 | 429.2 | 27.7 |
| suburban | CHO-T | 0.279 ± 0.090 | 0.17 | 12.2 | 0.04 | 1.9 | 0.1 |
| suburban | LCB-CHO | 0.070 ± 0.041 | 0.88 | 13.8 | 0.09 | 4.5 | 0.3 |
| suburban | PLAN | 0.050 ± 0.045 | 0.35 | 12.4 | 0.02 | 0.8 | 0.1 |
| suburban | PRED-K | 0.024 ± 0.047 | 0.60 | 15.3 | 0.50 | 21.8 | 1.4 |
| suburban | EPHEMO | 0.018 ± 0.034 | 0.62 | 15.4 | 0.05 | 2.4 | 0.2 |
| suburban | EPHEMO-A | 0.018 ± 0.033 | 0.65 | 15.4 | 0.08 | 3.7 | 0.3 |
| suburban | EPHEMO − PRED-K (paired) | -0.006 [-0.020, +0.003] p=0.99 | | | | -19.4 | |
| urban_canyon | A3 | 5.544 ± 0.893 | 1.03 | 9.6 | 9.21 | 401.2 | 26.2 |
| urban_canyon | CHO-T | 5.926 ± 0.873 | 0.00 | 8.2 | 0.58 | 31.1 | 2.3 |
| urban_canyon | LCB-CHO | 5.385 ± 0.867 | 1.55 | 8.8 | 1.77 | 82.9 | 5.7 |
| urban_canyon | PLAN | 5.570 ± 0.910 | 0.50 | 8.7 | 0.57 | 30.5 | 2.2 |
| urban_canyon | PRED-K | 5.547 ± 0.909 | 0.54 | 9.1 | 0.63 | 32.8 | 2.4 |
| urban_canyon | EPHEMO | 5.428 ± 0.907 | 1.01 | 9.1 | 0.65 | 33.7 | 2.4 |
| urban_canyon | EPHEMO-A | 5.353 ± 0.909 | 1.55 | 9.1 | 0.89 | 43.9 | 3.1 |
| urban_canyon | EPHEMO − PRED-K (paired) | -0.118 [-0.143, -0.093] p=1e-07 | | | | +0.9 | |

## Starlink 360 km, measured ephemeris error (mean visible satellites 6.0)

| Env. | Policy | RLF/min | HO/min | SINR [dB] | Nbr meas/s | Energy [mJ/min] | Gap load [%] |
|---|---|---|---|---|---|---|---|
| open | A3 | 0.000 ± 0.000 | 1.19 | 15.8 | 9.99 | 429.5 | 27.7 |
| open | CHO-T | 0.000 ± 0.000 | 0.26 | 10.2 | 0.01 | 0.4 | 0.0 |
| open | LCB-CHO | 0.000 ± 0.000 | 0.55 | 12.2 | 0.01 | 0.6 | 0.0 |
| open | PLAN | 0.022 ± 0.005 | 0.27 | 10.9 | 0.01 | 0.5 | 0.0 |
| open | PRED-K | 0.000 ± 0.000 | 0.57 | 15.1 | 0.60 | 26.8 | 1.8 |
| open | EPHEMO | 0.000 ± 0.000 | 0.57 | 15.2 | 0.03 | 1.5 | 0.1 |
| open | EPHEMO-A | 0.000 ± 0.000 | 0.57 | 15.2 | 0.02 | 1.1 | 0.1 |
| open | EPHEMO − PRED-K (paired) | +0.000 [+0.000, +0.000] p=1 | | | | -25.3 | |
| suburban | A3 | 0.043 ± 0.038 | 1.07 | 15.9 | 9.98 | 429.2 | 27.7 |
| suburban | CHO-T | 0.277 ± 0.090 | 0.17 | 12.2 | 0.04 | 1.9 | 0.1 |
| suburban | LCB-CHO | 0.068 ± 0.041 | 0.87 | 13.8 | 0.09 | 4.4 | 0.3 |
| suburban | PLAN | 0.067 ± 0.049 | 0.34 | 12.3 | 0.02 | 0.8 | 0.1 |
| suburban | PRED-K | 0.025 ± 0.049 | 0.60 | 15.3 | 0.50 | 21.7 | 1.4 |
| suburban | EPHEMO | 0.022 ± 0.041 | 0.62 | 15.3 | 0.05 | 2.5 | 0.2 |
| suburban | EPHEMO-A | 0.019 ± 0.036 | 0.64 | 15.3 | 0.08 | 3.8 | 0.3 |
| suburban | EPHEMO − PRED-K (paired) | -0.003 [-0.012, +0.003] p=0.99 | | | | -19.3 | |
| urban_canyon | A3 | 5.544 ± 0.893 | 1.03 | 9.6 | 9.21 | 401.2 | 26.2 |
| urban_canyon | CHO-T | 5.923 ± 0.874 | 0.01 | 8.2 | 0.58 | 31.1 | 2.3 |
| urban_canyon | LCB-CHO | 5.389 ± 0.867 | 1.53 | 8.9 | 1.76 | 82.4 | 5.6 |
| urban_canyon | PLAN | 5.605 ± 0.903 | 0.47 | 8.7 | 0.58 | 30.8 | 2.3 |
| urban_canyon | PRED-K | 5.588 ± 0.893 | 0.51 | 9.0 | 0.63 | 33.1 | 2.4 |
| urban_canyon | EPHEMO | 5.496 ± 0.914 | 0.97 | 9.0 | 0.66 | 34.3 | 2.5 |
| urban_canyon | EPHEMO-A | 5.370 ± 0.906 | 1.50 | 9.1 | 0.90 | 44.5 | 3.1 |
| urban_canyon | EPHEMO − PRED-K (paired) | -0.092 [-0.128, -0.056] p=3.3e-05 | | | | +1.2 | |

## Starlink 53°/465 km, synthetic ephemeris error (mean visible satellites 91.8)

| Env. | Policy | RLF/min | HO/min | SINR [dB] | Nbr meas/s | Energy [mJ/min] | Gap load [%] |
|---|---|---|---|---|---|---|---|
| open | A3 | 0.000 ± 0.000 | 5.45 | 10.3 | 181.72 | 7650.5 | 486.6 |
| open | CHO-T | 0.192 ± 0.035 | 0.07 | 2.8 | 0.36 | 19.3 | 1.4 |
| open | LCB-CHO | 0.000 ± 0.000 | 0.52 | 5.1 | 0.06 | 3.0 | 0.2 |
| open | PLAN | 0.000 ± 0.000 | 0.48 | 5.7 | 0.06 | 2.9 | 0.2 |
| open | PRED-K | 0.000 ± 0.000 | 1.05 | 8.2 | 0.67 | 28.8 | 1.9 |
| open | EPHEMO | 0.000 ± 0.000 | 1.05 | 8.3 | 0.34 | 14.7 | 0.9 |
| open | EPHEMO-A | 0.000 ± 0.000 | 1.03 | 8.3 | 0.12 | 5.7 | 0.4 |
| open | EPHEMO − PRED-K (paired) | +0.000 [+0.000, +0.000] p=1 | | | | -14.1 | |
| suburban | A3 | 0.001 ± 0.002 | 5.38 | 10.8 | 181.72 | 7647.9 | 486.3 |
| suburban | CHO-T | 0.333 ± 0.058 | 0.05 | 4.2 | 0.58 | 31.1 | 2.3 |
| suburban | LCB-CHO | 0.016 ± 0.012 | 0.52 | 5.8 | 0.09 | 4.5 | 0.3 |
| suburban | PLAN | 0.004 ± 0.003 | 0.48 | 6.4 | 0.06 | 3.3 | 0.2 |
| suburban | PRED-K | 0.000 ± 0.000 | 0.97 | 8.4 | 0.67 | 28.6 | 1.8 |
| suburban | EPHEMO | 0.000 ± 0.000 | 1.01 | 8.7 | 0.28 | 12.2 | 0.8 |
| suburban | EPHEMO-A | 0.000 ± 0.000 | 1.02 | 8.7 | 0.18 | 8.0 | 0.5 |
| suburban | EPHEMO − PRED-K (paired) | +0.000 [+0.000, +0.000] p=1 | | | | -16.4 | |
| urban_canyon | A3 | 0.757 ± 0.222 | 5.03 | 13.0 | 179.55 | 7575.1 | 482.6 |
| urban_canyon | CHO-T | 1.721 ± 0.225 | 0.00 | 9.8 | 2.65 | 143.0 | 10.6 |
| urban_canyon | LCB-CHO | 0.977 ± 0.147 | 0.72 | 9.6 | 1.67 | 88.2 | 6.5 |
| urban_canyon | PLAN | 0.121 ± 0.025 | 0.94 | 8.4 | 0.26 | 13.7 | 1.0 |
| urban_canyon | PRED-K | 0.022 ± 0.009 | 1.23 | 9.9 | 0.70 | 30.1 | 1.9 |
| urban_canyon | EPHEMO | 0.019 ± 0.010 | 1.20 | 10.4 | 0.39 | 17.0 | 1.1 |
| urban_canyon | EPHEMO-A | 0.017 ± 0.012 | 1.46 | 10.7 | 0.52 | 22.9 | 1.5 |
| urban_canyon | EPHEMO − PRED-K (paired) | -0.003 [-0.013, +0.008] p=0.91 | | | | -13.1 | |

## Starlink 53°/465 km, measured ephemeris error (mean visible satellites 91.8)

| Env. | Policy | RLF/min | HO/min | SINR [dB] | Nbr meas/s | Energy [mJ/min] | Gap load [%] |
|---|---|---|---|---|---|---|---|
| open | A3 | 0.000 ± 0.000 | 5.45 | 10.3 | 181.72 | 7650.5 | 486.6 |
| open | CHO-T | 0.186 ± 0.035 | 0.08 | 2.8 | 0.35 | 18.8 | 1.4 |
| open | LCB-CHO | 0.000 ± 0.000 | 0.52 | 5.1 | 0.06 | 3.0 | 0.2 |
| open | PLAN | 0.000 ± 0.000 | 0.48 | 5.7 | 0.06 | 2.9 | 0.2 |
| open | PRED-K | 0.000 ± 0.000 | 1.05 | 8.2 | 0.67 | 28.6 | 1.8 |
| open | EPHEMO | 0.000 ± 0.000 | 1.03 | 8.3 | 0.34 | 14.3 | 0.9 |
| open | EPHEMO-A | 0.000 ± 0.000 | 1.01 | 8.3 | 0.12 | 5.6 | 0.4 |
| open | EPHEMO − PRED-K (paired) | +0.000 [+0.000, +0.000] p=1 | | | | -14.3 | |
| suburban | A3 | 0.001 ± 0.002 | 5.38 | 10.8 | 181.72 | 7647.9 | 486.3 |
| suburban | CHO-T | 0.330 ± 0.060 | 0.05 | 4.2 | 0.58 | 31.0 | 2.3 |
| suburban | LCB-CHO | 0.017 ± 0.012 | 0.53 | 5.7 | 0.09 | 4.5 | 0.3 |
| suburban | PLAN | 0.002 ± 0.002 | 0.49 | 6.4 | 0.06 | 3.1 | 0.2 |
| suburban | PRED-K | 0.000 ± 0.000 | 0.96 | 8.4 | 0.67 | 28.5 | 1.8 |
| suburban | EPHEMO | 0.000 ± 0.000 | 1.02 | 8.7 | 0.28 | 12.0 | 0.8 |
| suburban | EPHEMO-A | 0.000 ± 0.000 | 1.00 | 8.7 | 0.18 | 8.0 | 0.5 |
| suburban | EPHEMO − PRED-K (paired) | +0.000 [+0.000, +0.000] p=1 | | | | -16.5 | |
| urban_canyon | A3 | 0.757 ± 0.222 | 5.03 | 13.0 | 179.55 | 7575.1 | 482.6 |
| urban_canyon | CHO-T | 1.721 ± 0.225 | 0.00 | 9.8 | 2.65 | 143.0 | 10.6 |
| urban_canyon | LCB-CHO | 0.986 ± 0.140 | 0.72 | 9.7 | 1.67 | 88.7 | 6.5 |
| urban_canyon | PLAN | 0.155 ± 0.029 | 0.96 | 8.5 | 0.32 | 16.7 | 1.2 |
| urban_canyon | PRED-K | 0.033 ± 0.010 | 1.26 | 9.8 | 0.72 | 31.1 | 2.0 |
| urban_canyon | EPHEMO | 0.025 ± 0.009 | 1.26 | 10.4 | 0.42 | 18.6 | 1.2 |
| urban_canyon | EPHEMO-A | 0.021 ± 0.010 | 1.48 | 10.7 | 0.55 | 23.9 | 1.6 |
| urban_canyon | EPHEMO − PRED-K (paired) | -0.007 [-0.020, +0.005] p=0.3 | | | | -12.5 | |

## OneWeb 1200 km, synthetic ephemeris error (mean visible satellites 30.7)

| Env. | Policy | RLF/min | HO/min | SINR [dB] | Nbr meas/s | Energy [mJ/min] | Gap load [%] |
|---|---|---|---|---|---|---|---|
| open | A3 | 0.000 ± 0.000 | 3.12 | 9.1 | 59.37 | 2502.8 | 159.3 |
| open | CHO-T | 0.004 ± 0.003 | 0.07 | 3.8 | 0.02 | 1.2 | 0.1 |
| open | LCB-CHO | 0.000 ± 0.000 | 0.47 | 4.4 | 0.03 | 1.4 | 0.1 |
| open | PLAN | 0.000 ± 0.000 | 0.20 | 5.9 | 0.02 | 1.2 | 0.1 |
| open | PRED-K | 0.000 ± 0.000 | 0.39 | 8.0 | 0.63 | 24.7 | 1.5 |
| open | EPHEMO | 0.000 ± 0.000 | 0.40 | 8.1 | 0.25 | 10.7 | 0.7 |
| open | EPHEMO-A | 0.000 ± 0.000 | 0.39 | 8.1 | 0.05 | 2.3 | 0.2 |
| open | EPHEMO − PRED-K (paired) | +0.000 [+0.000, +0.000] p=1 | | | | -14.0 | |
| suburban | A3 | 0.000 ± 0.000 | 3.06 | 9.3 | 59.37 | 2501.5 | 159.2 |
| suburban | CHO-T | 0.089 ± 0.032 | 0.05 | 4.7 | 0.07 | 3.6 | 0.3 |
| suburban | LCB-CHO | 0.006 ± 0.004 | 0.47 | 4.7 | 0.04 | 1.8 | 0.1 |
| suburban | PLAN | 0.003 ± 0.004 | 0.23 | 6.4 | 0.02 | 1.3 | 0.1 |
| suburban | PRED-K | 0.000 ± 0.000 | 0.40 | 8.2 | 0.63 | 24.9 | 1.5 |
| suburban | EPHEMO | 0.000 ± 0.000 | 0.40 | 8.3 | 0.23 | 10.1 | 0.7 |
| suburban | EPHEMO-A | 0.000 ± 0.000 | 0.40 | 8.2 | 0.08 | 3.7 | 0.3 |
| suburban | EPHEMO − PRED-K (paired) | +0.000 [+0.000, +0.000] p=1 | | | | -14.8 | |
| urban_canyon | A3 | 0.341 ± 0.054 | 1.97 | 9.9 | 59.05 | 2488.3 | 158.4 |
| urban_canyon | CHO-T | 0.542 ± 0.057 | 0.00 | 7.8 | 0.29 | 15.9 | 1.2 |
| urban_canyon | LCB-CHO | 0.298 ± 0.049 | 0.32 | 6.4 | 0.39 | 18.3 | 1.2 |
| urban_canyon | PLAN | 0.087 ± 0.019 | 0.44 | 8.2 | 0.08 | 3.9 | 0.3 |
| urban_canyon | PRED-K | 0.024 ± 0.009 | 0.61 | 9.1 | 0.60 | 24.9 | 1.6 |
| urban_canyon | EPHEMO | 0.013 ± 0.006 | 0.61 | 9.2 | 0.20 | 9.0 | 0.6 |
| urban_canyon | EPHEMO-A | 0.013 ± 0.007 | 0.74 | 9.1 | 0.55 | 23.1 | 1.5 |
| urban_canyon | EPHEMO − PRED-K (paired) | -0.012 [-0.021, -0.003] p=0.037 | | | | -15.9 | |

## OneWeb 1200 km, measured ephemeris error (mean visible satellites 30.7)

| Env. | Policy | RLF/min | HO/min | SINR [dB] | Nbr meas/s | Energy [mJ/min] | Gap load [%] |
|---|---|---|---|---|---|---|---|
| open | A3 | 0.000 ± 0.000 | 3.12 | 9.1 | 59.37 | 2502.8 | 159.3 |
| open | CHO-T | 0.004 ± 0.003 | 0.07 | 3.8 | 0.02 | 1.2 | 0.1 |
| open | LCB-CHO | 0.000 ± 0.000 | 0.47 | 4.4 | 0.03 | 1.4 | 0.1 |
| open | PLAN | 0.000 ± 0.000 | 0.20 | 5.9 | 0.02 | 1.2 | 0.1 |
| open | PRED-K | 0.000 ± 0.000 | 0.39 | 8.0 | 0.63 | 24.7 | 1.5 |
| open | EPHEMO | 0.000 ± 0.000 | 0.39 | 8.1 | 0.24 | 10.3 | 0.7 |
| open | EPHEMO-A | 0.000 ± 0.000 | 0.39 | 8.1 | 0.05 | 2.3 | 0.2 |
| open | EPHEMO − PRED-K (paired) | +0.000 [+0.000, +0.000] p=1 | | | | -14.3 | |
| suburban | A3 | 0.000 ± 0.000 | 3.06 | 9.3 | 59.37 | 2501.5 | 159.2 |
| suburban | CHO-T | 0.089 ± 0.032 | 0.05 | 4.7 | 0.07 | 3.6 | 0.3 |
| suburban | LCB-CHO | 0.006 ± 0.004 | 0.47 | 4.7 | 0.04 | 1.8 | 0.1 |
| suburban | PLAN | 0.003 ± 0.004 | 0.23 | 6.4 | 0.02 | 1.3 | 0.1 |
| suburban | PRED-K | 0.000 ± 0.000 | 0.40 | 8.2 | 0.63 | 24.8 | 1.5 |
| suburban | EPHEMO | 0.000 ± 0.000 | 0.40 | 8.2 | 0.23 | 9.9 | 0.6 |
| suburban | EPHEMO-A | 0.000 ± 0.000 | 0.40 | 8.2 | 0.08 | 3.7 | 0.3 |
| suburban | EPHEMO − PRED-K (paired) | +0.000 [+0.000, +0.000] p=1 | | | | -14.9 | |
| urban_canyon | A3 | 0.341 ± 0.054 | 1.97 | 9.9 | 59.05 | 2488.3 | 158.4 |
| urban_canyon | CHO-T | 0.542 ± 0.057 | 0.00 | 7.8 | 0.29 | 15.9 | 1.2 |
| urban_canyon | LCB-CHO | 0.300 ± 0.047 | 0.32 | 6.4 | 0.40 | 18.1 | 1.2 |
| urban_canyon | PLAN | 0.099 ± 0.021 | 0.42 | 8.2 | 0.08 | 4.2 | 0.3 |
| urban_canyon | PRED-K | 0.024 ± 0.008 | 0.61 | 9.2 | 0.60 | 24.9 | 1.6 |
| urban_canyon | EPHEMO | 0.016 ± 0.008 | 0.61 | 9.2 | 0.20 | 8.9 | 0.6 |
| urban_canyon | EPHEMO-A | 0.013 ± 0.007 | 0.73 | 9.1 | 0.56 | 23.3 | 1.5 |
| urban_canyon | EPHEMO − PRED-K (paired) | -0.008 [-0.018, +0.002] p=0.14 | | | | -16.0 | |
