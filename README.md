# sbmlsim-compare

Comparison and benchmarking of SBML simulators: the engine of [sbmlsim-core](https://github.com/matthiaskoenig/sbmlsim-core), through [sbmlsim](https://github.com/matthiaskoenig/sbmlsim), against libroadrunner, COPASI and AMICI. The package has the three engines with their executors and the python scan path, moved from sbmlsim 0.59.0, the entry points `simulate` and `run`, `DataSetsComparison`, the runners of the corpora (the SBML Test Suite, the PEtab test suite and the PEtab benchmark collection, pinned to the commits sbmlsim pins) with a baseline per engine, the measurement JSON every corpus and benchmark writes, and the Python benchmark of the engines on four packaged models and one large model. Planned: the BioModels and complex-model corpora, native benchmarks (Rust, C++) next to the Python ones, and a dashboard of the results.

roadrunner, COPASI and AMICI run the plans which sbmlsim compiles, so every engine simulates exactly what sbmlsim specifies and a difference between two engines points at their integrators. The package builds on the stable names of sbmlsim only, listed in [`sbmlsim_api.txt`](sbmlsim_api.txt) and checked against the stable API of sbmlsim ([`sbmlsim_stable_api.txt`](sbmlsim_stable_api.txt)).

sbmlsim without engines is the branch `feat/engine-removal` of sbmlsim until its release 0.60.0: `pyproject.toml` takes it as a git source pinned to a commit (`tool.uv.sources`), and the weekly run of the corpora follows the head of the branch. When sbmlsim 0.60.0 is released, the source goes, the requirement becomes `sbmlsim>=0.60.0` and the weekly run follows `develop`. The SBML Test Suite is pinned to the commit of `sbmlsim.testsuite.cases.SUITE_COMMIT` of sbmlsim, copied into `sbmlsim_compare.corpora.sbml_testsuite.SUITE_COMMIT` (the constant is no stable name of sbmlsim); the PEtab corpora take the commits of sbmlsim's own runners.

The results which sbmlsim, pkpdsim and pkdb_models computed on libroadrunner before their switch to the engine core, and which have no frozen record of their own, are recorded in [`records/before-switch`](records/before-switch/README.md), with the scripts which recorded them (`scripts/record_sbmlsim.py`, `scripts/record_pkpdsim.py`, `scripts/record_pkdb_models.py`); the results of the engines of sbmlsim 0.59.0 which the moved engines are compared with are in `tests/data/sbmlsim_0_59` (`scripts/record_equivalence.py`).

The documentation is at [matthiaskoenig.github.io/sbmlsim-compare](https://matthiaskoenig.github.io/sbmlsim-compare): the [installation](https://matthiaskoenig.github.io/sbmlsim-compare/installation/), with the builds of libroadrunner it runs on, [the engines](https://matthiaskoenig.github.io/sbmlsim-compare/engines/), [the corpora](https://matthiaskoenig.github.io/sbmlsim-compare/corpora/), [the measurement JSON](https://matthiaskoenig.github.io/sbmlsim-compare/measurement/) and the [benchmarks](https://matthiaskoenig.github.io/sbmlsim-compare/benchmarks/).

## The corpora

```bash
uv run --no-sync python -m sbmlsim_compare run sbml-testsuite --workers 4 --out results   # every case on every installed engine
uv run --no-sync python -m sbmlsim_compare run petab-testsuite --engines core roadrunner  # some engines
uv run --no-sync python -m sbmlsim_compare run petab-benchmark --smoke                    # the smoke set of a pull request
uv run --no-sync python -m sbmlsim_compare run benchmark --workers 8 --out results       # the Python benchmark of the engines
uv run --no-sync python -m sbmlsim_compare report results                                # the summary of the measurements
uv run --no-sync python -m sbmlsim_compare baseline results --check                      # the outcomes against baselines/
```

A corpus is downloaded once into `~/.cache/sbmlsim-compare/<corpus>/<version>`. A pull request runs the smoke set on the engine core, roadrunner and COPASI (AMICI in its own job on a push to `develop`); the workflow `corpora` runs every corpus on every engine weekly and on demand on freshly resolved versions and uploads the measurement JSON.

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
uv run python -m sbmlsim_compare.benchmark --help      # the benchmark of the engines, its options
```

`develop` is the default branch and takes every change through a pull request.
