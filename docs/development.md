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
uv run --no-sync python -m sbmlsim_compare run sbml-testsuite --engines core roadrunner   # some engines
uv run --no-sync python -m sbmlsim_compare run biomodels --smoke                          # three entries of BioModels
uv run --no-sync python -m sbmlsim_compare run complex-models --out results               # the models of the benchmark, verified
uv run --no-sync python -m sbmlsim_compare run benchmark --out results                    # the Python benchmark of the engines
uv run --no-sync python -m sbmlsim_compare.benchmark --sweep --measurements results       # the sweep over the output times
uv run --no-sync python -m sbmlsim_compare report results                                 # the summary of the measurements
uv run --no-sync python -m sbmlsim_compare baseline results --check                       # the outcomes against baselines/
uv run --no-sync python -m sbmlsim_compare publish results --out published --run local    # the results of a run, for the dashboard
uv run --no-sync python -m sbmlsim_compare.benchmark --help                               # the options of the benchmark
```

A corpus is downloaded once into `~/.cache/sbmlsim-compare/<corpus>/<version>`.

## What the package holds

The five engines behind one simulator (`sbmlsim_compare.simulator.Simulator`, the entry point `simulate`): the engine core on the Python bindings of sbmlsim-core, roadrunner, COPASI and AMICI with their executors, which moved here from sbmlsim 0.59.0, and OpenCOR through libOpenCOR on the CellML which sbml2cellml converts the SBML of a model to when it loads it. The simulation of every engine (`sbmlsim_compare.simulation`) and its result (`sbmlsim_compare.result`), the runners of the [corpora](corpora.md) with a baseline per engine, the [measurement JSON](measurement.md) every corpus and benchmark writes, the [Python benchmark](benchmarks.md) of the engines on four packaged models and one large model, and the [native benchmarks](native.md), which measure one simulation through Python and through the native API of its engine and check that the paths agree.

## The dependency rule

sbmlsim-core is the only simulation dependency of the package besides the engines it is compared with. The package does not import sbmlsim, sbmlutils or pkpdutils, and it needs no pandas, xarray or pint: the engine core is measured through the Python bindings of sbmlsim-core alone, so a time of the core is a time of the engine and not of a layer above it. What every engine needs of a simulation is in this package: the simulation and its result, the symbols and the tolerances of a model, the plan of a simulation (which the planner of sbmlsim-core compiles, `sbmlsim_compare.simulator.plans`) and the math of a trigger (`sbmlsim_compare.simulator.formula`). The package runs one simulation at a time and has no scans, worker pools of scans, observables or units.

The SBML Test Suite is pinned to the commit `sbmlsim_compare.corpora.sbml_testsuite.SUITE_COMMIT`.
