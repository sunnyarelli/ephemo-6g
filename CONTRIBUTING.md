# Contributing to EPHEMO-6G

Contributions toward realistic 6G NTN mobility research are welcome: new policies,
channel-model fidelity (3GPP TR 38.811/38.821), real constellations (SGP4/TLE),
embedded C ports of the residual model, and stack integrations (OpenAirInterface, srsRAN).

1. Open an issue describing the change, especially if it alters published results.
2. Keep dependencies minimal (numpy only for the core package).
3. Add a `unittest` test; run `python -m unittest discover -s tests -t .`.
4. If results change, re-run `python scripts/run_experiments.py` and commit
   `results/` and `figures/` together with the code so numbers stay reproducible.

By contributing you agree that your contribution is licensed under Apache-2.0.
