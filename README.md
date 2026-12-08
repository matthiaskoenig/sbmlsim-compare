# sbmlsim-compare

Comparison of SBML simulators in their numerical results and in the speed of their integration, which the [dashboard](https://matthiaskoenig.github.io/sbmlsim-compare/dashboard/) shows first: the engine of [sbmlsim-core](https://github.com/matthiaskoenig/sbmlsim-core), through [sbmlsim](https://github.com/matthiaskoenig/sbmlsim), against libroadrunner, COPASI, AMICI and OpenCOR. The package has the engines with their executors (roadrunner, COPASI and AMICI moved from sbmlsim 0.59.0, OpenCOR through libOpenCOR on the CellML which sbml2cellml converts the SBML of a model to when it loads it) and the python scan path, moved from sbmlsim 0.59.0, the entry points `simulate` and `run`, `DataSetsComparison`, the runners of the corpora (the SBML Test Suite, the PEtab test suite and the PEtab benchmark collection, pinned to the commits sbmlsim pins, the curated entries of BioModels with a SED-ML time course, pinned in a committed list, and the complex models, the models of the benchmark and a committed set of the released models of pkdb_models) with a baseline per engine, the measurement JSON every corpus and benchmark writes, the Python benchmark of the engines on four packaged models and one large model, the agreement reports of the model packages, which their releases cite, the evaluator of the records before the switch, and the native benchmarks, which measure one simulation through Python, the Rust crates of sbmlsim-core and the C++ API of libroadrunner and check that the three paths agree. The workflows `corpora` and `benchmark` publish the results of every run to the branch `results`, which the dashboard of the documentation reads.

roadrunner, COPASI, AMICI and OpenCOR run the plans which sbmlsim compiles, so every engine simulates exactly what sbmlsim specifies and a difference between two engines points at their integrators. The package builds on the stable names of sbmlsim only, listed in [`sbmlsim_api.txt`](sbmlsim_api.txt) and checked against the stable API of sbmlsim ([`sbmlsim_stable_api.txt`](sbmlsim_stable_api.txt)).

sbmlsim without engines is the branch `feat/engine-removal` of sbmlsim until its release 0.61.0: `pyproject.toml` takes it as a git source pinned to a commit (`tool.uv.sources`), and a run of the corpora follows the head of the branch. When sbmlsim 0.61.0 is released, the source goes, the requirement becomes `sbmlsim>=0.61.0` and a run follows `develop`. The SBML Test Suite is pinned to the commit of `sbmlsim.testsuite.cases.SUITE_COMMIT` of sbmlsim, copied into `sbmlsim_compare.corpora.sbml_testsuite.SUITE_COMMIT` (the constant is no stable name of sbmlsim); the PEtab corpora take the commits of sbmlsim's own runners.

The results which sbmlsim, pkpdsim and pkdb_models computed on libroadrunner before their switch to the engine core, and which have no frozen record of their own, are recorded in [`records/before-switch`](records/before-switch/README.md), with the scripts which recorded them (`scripts/record_sbmlsim.py`, `scripts/record_pkpdsim.py`, `scripts/record_pkdb_models.py`); the results of the engines of sbmlsim 0.59.0 which the moved engines are compared with are in `tests/data/sbmlsim_0_59` (`scripts/record_equivalence.py`).

The documentation is at [matthiaskoenig.github.io/sbmlsim-compare](https://matthiaskoenig.github.io/sbmlsim-compare): the [installation](https://matthiaskoenig.github.io/sbmlsim-compare/installation/), with the release of libroadrunner it runs on, [the engines](https://matthiaskoenig.github.io/sbmlsim-compare/engines/), [the corpora](https://matthiaskoenig.github.io/sbmlsim-compare/corpora/), the agreement reports of the model packages (`agreement/<package>/`, with their data in `agreement/<package>/agreement.json`), [the records before the switch](https://matthiaskoenig.github.io/sbmlsim-compare/records/), [the measurement JSON](https://matthiaskoenig.github.io/sbmlsim-compare/measurement/), the [benchmarks](https://matthiaskoenig.github.io/sbmlsim-compare/benchmarks/), the [native benchmarks](https://matthiaskoenig.github.io/sbmlsim-compare/native/), [runs on an HPC cluster](https://matthiaskoenig.github.io/sbmlsim-compare/hpc/), the [dashboard](https://matthiaskoenig.github.io/sbmlsim-compare/dashboard/) of the results of the runs and [how they are published](https://matthiaskoenig.github.io/sbmlsim-compare/published-results/).

## The corpora

```bash
uv run --no-sync python -m sbmlsim_compare run sbml-testsuite --workers 4 --out results   # every case on every installed engine
uv run --no-sync python -m sbmlsim_compare run petab-testsuite --engines core roadrunner  # some engines
uv run --no-sync python -m sbmlsim_compare run petab-benchmark --smoke                    # the smoke set of a pull request
uv run --no-sync python -m sbmlsim_compare run benchmark --workers 8 --out results       # the Python benchmark of the engines
uv run --no-sync python -m sbmlsim_compare report results                                # the summary of the measurements
uv run --no-sync python -m sbmlsim_compare baseline results --check                      # the outcomes against baselines/
uv run --no-sync python -m sbmlsim_compare run biomodels --smoke                          # three entries of BioModels
uv run --no-sync python -m sbmlsim_compare agreement pkdb_models results                 # the agreement report of a package
uv run --no-sync python -m sbmlsim_compare records check sbmlsim                         # the records before the switch
uv run --no-sync python -m sbmlsim_compare publish results --out published --run local   # the results of a run, for the dashboard
```

A corpus is downloaded once into `~/.cache/sbmlsim-compare/<corpus>/<version>`. A pull request runs the smoke set on the engine core, roadrunner, COPASI and OpenCOR (AMICI in its own job on a push to `develop`); the workflow `corpora` runs every corpus on every engine on demand on freshly resolved versions and uploads the measurement JSON.

## Development

```bash
uv sync --extra dev                    # the environment of uv.lock, with COPASI and OpenCOR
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
