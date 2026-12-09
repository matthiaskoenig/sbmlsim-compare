# Development

The environment is [uv](https://docs.astral.sh/uv/) and the versions of the committed `uv.lock`.

```bash
uv sync --extra dev                    # the environment of uv.lock, with COPASI and OpenCOR
uv sync --extra dev --extra amici      # with the engine AMICI, built from source
uv run pre-commit install
```

## The checks

```bash
uv run pytest                          # every test, in parallel
uv run pytest --skip-slow              # without the long end-to-end runs, as a pull request runs them
uv run ruff check && uv run ruff format
uv run ty check
uv run zensical build --clean          # the documentation into site/
node --test tests/dashboard/*.test.mjs # the dashboard
```

`develop` is the default branch and takes every change through a pull request. A pull request runs the smoke set of the corpora on the engine core, roadrunner, COPASI and OpenCOR (AMICI in its own job on a push to `develop`); the workflow `corpora` runs every corpus on every engine on demand on freshly resolved versions and uploads the measurement JSON, and `benchmark` measures the speed on the benchmark machine. Both publish their runs to the branch `results`, which the [dashboard](dashboard/) reads, see [Published results](published-results.md).

## The commands

```bash
uv run --no-sync python -m sbmlsim_compare run sbml-testsuite --workers 4 --out results   # every case on every installed engine
uv run --no-sync python -m sbmlsim_compare run petab-testsuite --engines core roadrunner  # some engines
uv run --no-sync python -m sbmlsim_compare run petab-benchmark --smoke                    # the smoke set of a pull request
uv run --no-sync python -m sbmlsim_compare run biomodels --smoke                          # three entries of BioModels
uv run --no-sync python -m sbmlsim_compare run benchmark --workers 8 --out results        # the Python benchmark of the engines
uv run --no-sync python -m sbmlsim_compare.benchmark --sweep --measurements results       # the sweep over the output times
uv run --no-sync python -m sbmlsim_compare report results                                 # the summary of the measurements
uv run --no-sync python -m sbmlsim_compare baseline results --check                       # the outcomes against baselines/
uv run --no-sync python -m sbmlsim_compare agreement pkdb_models results                  # the agreement report of a package
uv run --no-sync python -m sbmlsim_compare records check sbmlsim                          # the records before the switch
uv run --no-sync python -m sbmlsim_compare publish results --out published --run local    # the results of a run, for the dashboard
uv run --no-sync python -m sbmlsim_compare.benchmark --help                               # the options of the benchmark
```

A corpus is downloaded once into `~/.cache/sbmlsim-compare/<corpus>/<version>`.

## What the package holds

The engines with their executors (roadrunner, COPASI and AMICI moved from sbmlsim 0.59.0, OpenCOR through libOpenCOR on the CellML which sbml2cellml converts the SBML of a model to when it loads it) and the Python scan path, the entry points `simulate` and `run`, `DataSetsComparison`, the runners of the [corpora](corpora.md) with a baseline per engine, the [measurement JSON](measurement.md) every corpus and benchmark writes, the [Python benchmark](benchmarks.md) of the engines on four packaged models and one large model, the agreement reports of the model packages, which their releases cite, the evaluator of the [records before the switch](records.md), and the [native benchmarks](native.md), which measure one simulation through Python and through the native API of its engine and check that the paths agree.

## The names of sbmlsim it builds on

The package builds on the stable names of sbmlsim only, listed in [`sbmlsim_api.txt`](https://github.com/matthiaskoenig/sbmlsim-compare/blob/develop/sbmlsim_api.txt) and checked against the stable API of sbmlsim ([`sbmlsim_stable_api.txt`](https://github.com/matthiaskoenig/sbmlsim-compare/blob/develop/sbmlsim_stable_api.txt)), see [The public API of sbmlsim](public-api.md).

```bash
uv run python -m tests.test_sbmlsim_api   # write sbmlsim_api.txt after a change of the imports of sbmlsim
```

The SBML Test Suite is pinned to the commit of `sbmlsim.testsuite.cases.SUITE_COMMIT` of sbmlsim, copied into `sbmlsim_compare.corpora.sbml_testsuite.SUITE_COMMIT` (the constant is no stable name of sbmlsim); the PEtab corpora take the commits of sbmlsim's own runners.
