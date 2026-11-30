# Examples

The examples are modules of the package `examples` at the root of the repository and no part of `sbmlsim_compare`; run them from the root, e.g. `python -m examples.comparison.diff_example`. An example writes into the current working directory and never opens a window. `tests/examples/test_example_scripts.py` runs every one of them.

| Example | What it shows |
|---|---|
| `examples/comparison/` | comparison of simulation results between simulators. `diff_example.py` compares roadrunner with [JWS Online](https://jjj.bio.vu.nl) on the repressilator with `sbmlsim_compare.comparison.diff`; `example_comparison.py` runs the conditions of a PEtab condition table with roadrunner, COPASI and AMICI (`simulate_engine.py`, the engines `copasi` and `amici` of sbmlsim-compare, the extras of the same names, an engine without its extra is skipped) and compares the results with `DataSetsComparison`; `icg_amici_simulation.py` compares AMICI with roadrunner on the ICG models with a dose (the extra `amici`) |
