# A3 with s-Measure (main-study UEs, paired with stored EPHEMO and PRED-K runs)

| Env. | Policy | RLF+HOF/min | Energy mJ/min | HO/min | Ping-pong % | Gap load % |
|---|---|---|---|---|---|---|
| open | A3 | 0.000 | 1618.7 | 2.76 | 42.6 | 106.6 |
| open | A3-S4 | 0.000 | 21.0 | 0.47 | 0.0 | 1.4 |
| open | A3-S8 | 0.000 | 37.0 | 0.77 | 2.2 | 2.4 |
| open | A3-S12 | 0.000 | 380.5 | 2.28 | 33.6 | 25.0 |
| open | PRED-K | 0.000 | 28.2 | 0.67 | 0.0 | 1.9 |
| open | EPHEMO | 0.000 | 1.4 | 0.66 | 0.0 | 0.1 |
| suburban | A3 | 0.000 | 1617.9 | 2.78 | 42.8 | 106.5 |
| suburban | A3-S4 | 0.089 | 19.7 | 0.39 | 0.0 | 1.3 |
| suburban | A3-S8 | 0.005 | 33.2 | 0.73 | 1.4 | 2.2 |
| suburban | A3-S12 | 0.000 | 318.2 | 2.18 | 32.8 | 20.9 |
| suburban | PRED-K | 0.000 | 28.0 | 0.65 | 0.0 | 1.9 |
| suburban | EPHEMO | 0.000 | 1.4 | 0.65 | 0.0 | 0.1 |
| urban_canyon | A3 | 0.586 | 1602.6 | 2.36 | 46.2 | 105.5 |
| urban_canyon | A3-S4 | 0.755 | 40.0 | 0.42 | 6.0 | 2.7 |
| urban_canyon | A3-S8 | 0.776 | 79.3 | 0.79 | 13.7 | 5.3 |
| urban_canyon | A3-S12 | 0.640 | 260.1 | 1.64 | 30.7 | 17.1 |
| urban_canyon | PRED-K | 0.069 | 22.0 | 1.08 | 6.1 | 1.5 |
| urban_canyon | EPHEMO | 0.074 | 7.0 | 1.10 | 7.0 | 0.5 |

Paired EPHEMO minus A3-S (mean, 95% bootstrap CI, Wilcoxon p):

- open, A3-S4, rlf_per_min: +0.000 [+0.000, +0.000], p=1
- open, A3-S4, meas_energy_mj_per_min: -19.587 [-20.282, -18.903], p=3.9e-18
- open, A3-S8, rlf_per_min: +0.000 [+0.000, +0.000], p=1
- open, A3-S8, meas_energy_mj_per_min: -35.603 [-36.854, -34.351], p=3.9e-18
- open, A3-S12, rlf_per_min: +0.000 [+0.000, +0.000], p=1
- open, A3-S12, meas_energy_mj_per_min: -379.142 [-399.999, -359.353], p=3.9e-18
- suburban, A3-S4, rlf_per_min: -0.089 [-0.111, -0.068], p=7.8e-14
- suburban, A3-S4, meas_energy_mj_per_min: -18.298 [-19.019, -17.604], p=3.9e-18
- suburban, A3-S8, rlf_per_min: -0.005 [-0.008, -0.002], p=0.00091
- suburban, A3-S8, meas_energy_mj_per_min: -31.784 [-32.943, -30.644], p=3.9e-18
- suburban, A3-S12, rlf_per_min: +0.000 [+0.000, +0.000], p=1
- suburban, A3-S12, meas_energy_mj_per_min: -316.776 [-336.637, -297.728], p=3.9e-18
- urban_canyon, A3-S4, rlf_per_min: -0.682 [-0.738, -0.625], p=3.8e-18
- urban_canyon, A3-S4, meas_energy_mj_per_min: -33.061 [-35.916, -30.503], p=3.9e-18
- urban_canyon, A3-S8, rlf_per_min: -0.702 [-0.756, -0.649], p=3.8e-18
- urban_canyon, A3-S8, meas_energy_mj_per_min: -72.365 [-87.468, -59.800], p=3.9e-18
- urban_canyon, A3-S12, rlf_per_min: -0.567 [-0.631, -0.508], p=3.8e-18
- urban_canyon, A3-S12, meas_energy_mj_per_min: -253.092 [-296.528, -213.498], p=3.9e-18
