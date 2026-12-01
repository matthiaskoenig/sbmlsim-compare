# Published results

Every run of the workflow `corpora` (weekly and on demand) publishes its measurements, so the results of the simulators stay readable after the artifacts of a run expire. The [dashboard](dashboard/) reads them: one static page of the site, which filters the results by corpus, engine, path (`python`, `rust`, `cpp`), model and status, sorts the tables of the agreement and of the timings by any column, shows a model in detail with the time courses of every engine and path overlaid, and draws the history of the runs. The state of a view is its URL (the run, the filters, the sorting, the tab and the model), so a view can be linked.

## What a run publishes

The job `publish` of the workflow downloads the measurement JSON of every job, also of a job whose baselines differ, and writes them with `python -m sbmlsim_compare publish` (`sbmlsim_compare.publish`) into the branch `results` of the repository, which the deployment of the documentation serves under `results/`:

```text
index.json                              every run with its pass counts per dataset, engine and path (compareindex/1)
runs/<UTC date>-<run id>/run.json       the run (comparerun/1)
runs/<...>/summary/<dataset>.json       a row per model, engine and path (comparesummary/1)
runs/<...>/models/<dataset>/<key>.json  a model in detail with its time courses (comparemodel/1)
```

- `run.json` has the exact version of every package of every measurement (a package installed from a repository with its commit, e.g. `0.59.1 (git b31b9a00)`), the engines and paths with their versions, the corpora and their versions, the machines, the commit of sbmlsim-compare, the page of the workflow run, what started it, the size of what it published and its notes: the timings are provisional (measured on the shared runners of GitHub Actions, which are neither idle nor pinned), and a run which records more about its timings (`--timings-note`, e.g. that its machine was loaded) says so on its page.
- A dataset is a corpus of the corpora runners (`sbml-testsuite`, `petab-testsuite`, `petab-benchmark`, `biomodels`, `complex-models`) or of the [native benchmark](native.md) (`native-benchmark`, `native-dosing`, `native-complex-models`, `native-biomodels`), so the Python path of a model in a corpus run and in the native benchmark, which simulate different things, stay apart. A dataset may carry a note, e.g. that BioModels has no baseline of the C++ path yet, whose rows are new in every run until a weekly run writes it.
- The summary of a dataset is a header of columns and a row per measurement: its status, its result, the largest relative and absolute difference and the worst column of every agreement (against the engine core, against the reference of the corpus, and of a native path against the Python path of its engine) with whether it passed, and the median of every phase. The result is the outcome of the corpus, the word of its baseline (`pass`, `differs`, `tolerance`, `not_read`, ...); the native benchmark records none, so a measurement of it is `pass` when every agreement it carries passed and `differs` otherwise.
- The file of a model has every measurement of the model in full but its outputs, and its time courses: the columns of the largest differences first, 12 at most, with the line of every engine and path.

A JSON file of the inputs which cannot be read or parsed, e.g. one a killed job left truncated, is listed with its error in `unreadable` of `run.json` and printed into the summary of the job, so it never vanishes from a run without a trace. Of the measurements of one model, engine and path in a dataset the first is published: the workflow passes the jobs of the core, roadrunner and COPASI first, so a model the core measured in two jobs (the job of AMICI runs the core as well) is published from the job its baseline is checked in.

## The time courses

A corpus run with `--timecourses`, which the workflow passes, records the time course of every simulation in its measurement (the output `timecourse`, see [Measurements](measurement.md)): the time and the columns of the largest differences between the engines first, 12 at most, thinned to the rows which are visibly apart over all of them, with the units the model states for them as sbmlsim reads them (`units`, e.g. `min` for the time and `mmol/litre` for `[Cve_hctz]`); the Python paths of the native benchmark record the units of their outputs alike. The figure of a model names the unit of the time on its axis and the unit of every column in the title of its plot, and a model which states no time unit has the axis `time (unit of the model)`. The thinning is the one of the charts of sbmlsim-core (`sbmlsim_core.chart.thinning.kept_points`, Ramer-Douglas-Peucker): a point is left out when it is within 1e-4 of the span of the axes of its plot of the line through the points kept around it, and the smallest and the largest value of a line and every value which is not finite are kept; a line of fewer than 100 points is kept whole. The native benchmark records the exact output of its simulations; its file of a model shows the simulation `agreement` (atol 1e-12 and rtol 1e-10, where the engines agree).

`publish` thins the line of every engine and path once more on the axes of its plot, i.e. over the span of all the lines of that column, and stores its points as integers in steps of a power of ten of at most 1e-5 of the span of their axis (a tenth of the tolerance of the thinning), each the difference to the one before it, with the low end and the step of every axis. The dashboard draws them as one `figure/1` spec with the figure renderer of sbmlsim-core (`plot.wasm` with its interaction layer `figure.mjs`, of the npm package `sbmlsim-core` at the version of `uv.lock`, vendored in `docs/dashboard/vendor/sbmlsim-core` by `scripts/dashboard_assets.py`): a plot per column, a colour per engine and a line per path (`python` solid, `rust` dashed, `cpp` dotted), the engine core widest and every later engine narrower, so lines which lie on each other stay visible. A legend entry hides or shows its engine and path in every plot, a click on a line selects it and the point under the pointer is read out. The history draws every engine with a marker of its own, decreasing in size, and lists every series at every run in a table below it, so engines at the same count are told apart; the overview counts the corpus runs and the native benchmark apart. The values a figure shows are for the eye; the differences are the ones of the tables, computed on every point of the simulations.

## Size and retention

A full run of BioModels on the core, roadrunner and COPASI (957 entries, 2871 measurements) published 26.5 MB, of which 0.5 MB is its summary and the rest the files of its models (3.9 MB as a gzip archive); its measurements with their time courses are 164 MB. AMICI adds a third to the files of the models, about 35 MB for the corpus run of BioModels on all four engines, and the native benchmark publishes a dataset of its own, 1.2 times the size of the corpus run on the three entries of the fixture, so a run of both publishes about 75 MB for BioModels.

The branch `results` holds the models of the latest 8 runs and the summaries of every run: `publish` removes the models of an older run (the `models` of its entry in `index.json` is false, and the dashboard says so), and the job commits the branch as a single commit which replaces the one before it (pushed with a lease on it), so the repository keeps no history of published data and its size stays bounded.

## Continuous integration

The job `docs` of a pull request builds the site, checks the vendored renderer against npm (`scripts/dashboard_assets.py --check`) and tests the dashboard on a copy of the site whose results are a committed fixture (`tests/data/published`, two runs of the smoke sets of the corpora on the four engines and of the native benchmark on its benchmark, its dosed simulations and three entries of BioModels through all four paths, written by `scripts/dashboard_fixture.py`): the unit tests of its data (`node --test --test-force-exit`) and the browser tests in the Chrome of the runner at 1440 px and 390 px, light and dark, which check that the page never scrolls sideways, that no text on a phone is smaller than 11 px, that no control moves while the data loads, that the filters and the sorting are kept in the URL and that the figure of a model draws every engine and path, whose legend entries are buttons of the keyboard. The fixture is test data and never deployed; on `develop` the deployment serves the branch `results`.

```bash
uv run --no-sync zensical build --clean
cp -r tests/data/published site/results                     # the fixture, for a preview
python -m http.server --directory site                      # http://localhost:8000/dashboard/
node --test --test-force-exit 'tests/dashboard/*.test.mjs'  # the unit and browser tests (Chrome on the path)
uv run --no-sync python scripts/dashboard_assets.py         # vendor the renderer after a move of sbmlsim-core
```

The weekly job `publish` needs `contents: write` for the branch `results`, which its token gets through the checkout of the branch (never on a command line), and the job `pages` deploys the site again with the documentation workflow (`pages: write`).
