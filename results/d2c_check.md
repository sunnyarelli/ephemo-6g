# Link budget calibrated to measured direct-to-cell SINR

EIRP density 18.46 dBW/MHz at 1.99 GHz, 5 MHz (calibrated on dev seed 9090).
Test median served SINR -0.0 dB (10-90%: -3.5 to 2.9 dB), 40 fresh UEs per environment.

| Env. | Policy | RLF+HOF/min | Energy mJ/min | HO/min | Mean SINR dB |
|---|---|---|---|---|---|
| open | A3 | 0.011 | 1618.6 | 2.74 | 0.4 |
| open | PLAN | 0.128 | 4.2 | 1.56 | -0.1 |
| open | PRED-K | 0.128 | 6.5 | 1.41 | -0.1 |
| open | EPHEMO | 0.021 | 42.2 | 13.18 | 0.3 |
| open | EPHEMO-A | 0.019 | 43.7 | 13.37 | 0.3 |
| open | EPHEMO-H | 0.019 | 35.0 | 2.28 | 0.3 |
| suburban | A3 | 0.014 | 1618.1 | 2.85 | 0.4 |
| suburban | PLAN | 0.126 | 4.1 | 1.49 | -0.1 |
| suburban | PRED-K | 0.128 | 6.5 | 1.35 | -0.1 |
| suburban | EPHEMO | 0.013 | 41.9 | 12.88 | 0.3 |
| suburban | EPHEMO-A | 0.010 | 45.3 | 14.07 | 0.3 |
| suburban | EPHEMO-H | 0.013 | 34.3 | 2.28 | 0.3 |
| urban_canyon | A3 | 1.888 | 1577.1 | 1.74 | -0.5 |
| urban_canyon | PLAN | 1.838 | 32.1 | 1.32 | -0.7 |
| urban_canyon | PRED-K | 1.851 | 34.3 | 1.21 | -0.7 |
| urban_canyon | EPHEMO | 1.569 | 45.4 | 7.38 | -0.5 |
| urban_canyon | EPHEMO-A | 1.504 | 49.8 | 8.31 | -0.4 |
| urban_canyon | EPHEMO-H | 1.577 | 43.8 | 1.71 | -0.5 |

Paired EPHEMO minus reference (mean [95% CI], Wilcoxon p):

- open vs PRED-K, rlf_per_min: -0.107 [-0.166, -0.054], p=4.6e-05
- open vs PRED-K, meas_energy_mj_per_min: +35.752 [+33.295, +38.373], p=1.8e-12
- open vs A3, rlf_per_min: +0.010 [-0.002, +0.023], p=0.6
- open vs A3, meas_energy_mj_per_min: -1576.433 [-1606.536, -1544.292], p=1.8e-12
- open vs PLAN, rlf_per_min: -0.107 [-0.168, -0.053], p=1.7e-05
- open vs PLAN, meas_energy_mj_per_min: +38.053 [+35.578, +40.493], p=1.8e-12
- suburban vs PRED-K, rlf_per_min: -0.115 [-0.186, -0.053], p=1.7e-05
- suburban vs PRED-K, meas_energy_mj_per_min: +35.369 [+32.406, +38.283], p=1.8e-12
- suburban vs A3, rlf_per_min: -0.002 [-0.007, +0.004], p=0.43
- suburban vs A3, meas_energy_mj_per_min: -1576.267 [-1607.683, -1543.461], p=1.8e-12
- suburban vs PLAN, rlf_per_min: -0.113 [-0.183, -0.052], p=4.5e-05
- suburban vs PLAN, meas_energy_mj_per_min: +37.810 [+34.968, +40.663], p=3.6e-08
- urban_canyon vs PRED-K, rlf_per_min: -0.282 [-0.343, -0.222], p=4.5e-08
- urban_canyon vs PRED-K, meas_energy_mj_per_min: +11.157 [+8.706, +13.432], p=9.7e-10
- urban_canyon vs A3, rlf_per_min: -0.319 [-0.385, -0.252], p=1.7e-07
- urban_canyon vs A3, meas_energy_mj_per_min: -1531.700 [-1582.155, -1475.834], p=1.8e-12
- urban_canyon vs PLAN, rlf_per_min: -0.269 [-0.337, -0.207], p=6.5e-08
- urban_canyon vs PLAN, meas_energy_mj_per_min: +13.277 [+10.379, +15.955], p=9.7e-10
