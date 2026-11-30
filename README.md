# sbmlsim-compare

Comparison and benchmarking of SBML simulators: the engine of [sbmlsim-core](https://github.com/matthiaskoenig/sbmlsim-core), through [sbmlsim](https://github.com/matthiaskoenig/sbmlsim), against libroadrunner, COPASI and AMICI. Today the package has the three engines with their executors and the python scan path, moved from sbmlsim 0.59.0, the entry points `simulate` and `run`, `DataSetsComparison` and the benchmark of the engines on four packaged models and one large model (`scripts/engine_benchmark.py`). Planned: runners of the corpora (the SBML Test Suite, BioModels, the PEtab suites, complex models), native benchmarks (Rust, C++) next to the python ones, and a dashboard of the results.

roadrunner, COPASI and AMICI run the plans which sbmlsim compiles, so every engine simulates exactly what sbmlsim specifies and a difference between two engines points at their integrators. The package builds on public names of sbmlsim only, listed in [`sbmlsim_api.txt`](sbmlsim_api.txt).

The results which sbmlsim, pkpdsim and pkdb_models computed on libroadrunner before their switch to the engine core, and which have no frozen record of their own, are recorded in [`records/before-switch`](records/before-switch/README.md), with the scripts which recorded them (`scripts/record_sbmlsim.py`, `scripts/record_pkpdsim.py`, `scripts/record_pkdb_models.py`).

The documentation is at [matthiaskoenig.github.io/sbmlsim-compare](https://matthiaskoenig.github.io/sbmlsim-compare): the [installation](https://matthiaskoenig.github.io/sbmlsim-compare/installation/), with the builds of libroadrunner it runs on, [the engines](https://matthiaskoenig.github.io/sbmlsim-compare/engines/) and the [benchmarks](https://matthiaskoenig.github.io/sbmlsim-compare/benchmarks/).

## Development

```bash
uv sync --extra dev                    # the environment of uv.lock
uv sync --extra dev --extra amici      # with the engine AMICI, built from source
uv run pre-commit install

uv run pytest                          # every test, in parallel
uv run pytest --skip-slow              # without the long end-to-end runs, as a pull request runs them
uv run ruff check && uv run ruff format
uv run ty check
uv run zensical build --clean          # the documentation into site/

uv run python -m tests.test_sbmlsim_api                # write sbmlsim_api.txt after a change of the imports of sbmlsim
uv run python scripts/engine_benchmark.py --help       # the benchmark of the engines
```

`develop` is the default branch and takes every change through a pull request.
