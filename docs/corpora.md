# Corpora

A corpus is a pinned collection of models which every engine simulates: the engine core of sbmlsim (sbmlsim-core, through sbmlsim) and roadrunner, COPASI and AMICI (through the executors of this package, on the plans sbmlsim compiles). Every model and engine is one measurement JSON (see [Measurements](measurement.md)) with the agreement with the reference of the corpus and with the engine core, the timings of its phases and its status, and the outcome of every model is committed as the baseline of the engine.

| corpus | version | models | reference |
|---|---|---|---|
| `sbml-testsuite` | the commit of the SBML Test Suite sbmlsim pins, `bbcbc80c4daec79fea301299f981746408a1742b` | the 1789 timecourse cases of the semantic suite | the expected results of a case, `\|c - u\| <= absolute + relative \|c\|` with the tolerances of the case |
| `petab-testsuite` | the commit of the PEtab test suite sbmlsim pins, `d09985e7bb03280b461599a24337137533d931e2` | the cases of the models, `sbml/<id>` of PEtab v2 and `v1/sbml/<id>` of PEtab v1 converted to PEtab v2 | the simulations, the log-likelihood and `chi2` of the solution of a case, within its tolerances |
| `petab-benchmark` | the commit of the benchmark collection sbmlsim pins, `c44d5ede9bf979db5aa8ae4e94fc31fba9776675`, with the log-likelihoods of AMICI v1.2.0 | the problems of the collection, without the ones sbmlsim excludes | the simulations of the collection within 1e-3 absolute and relative, and the log-likelihood of AMICI within 1e-3 absolute and 1e-6 relative |
| `biomodels` | the first 12 hex digits of the SHA-256 of the committed list of entries, `src/sbmlsim_compare/resources/biomodels.json` | the curated entries whose SED-ML has a time course the runner expresses, at their pinned revisions | the engine core |
| `complex-models` | `pkdb_models@<commit>`, the commit of pkdb_models (`PKDB_MODELS_COMMIT`) | the models of `benchmark` and every SBML variant of every project of pkdb_models, simulated by the panels of its web app | the engine core |
| `benchmark` | `1`, the models of `sbmlsim_compare.benchmark.MODELS` | the four packaged models of sbmlsim and the liver of a machine perfusion | the engine core, see [Benchmarks](benchmarks.md) |

## Running a corpus

```bash
# every model of a corpus on every installed engine, in four processes
uv run --no-sync python -m sbmlsim_compare run sbml-testsuite --workers 4 --out results

# some engines and some models, or the smoke set of a pull request
uv run --no-sync python -m sbmlsim_compare run petab-testsuite --engines core roadrunner --models sbml/0001 v1/sbml/0016
uv run --no-sync python -m sbmlsim_compare run petab-benchmark --smoke

# the summary of the measurements, and a check of their outcomes against the baselines
uv run --no-sync python -m sbmlsim_compare report results
uv run --no-sync python -m sbmlsim_compare baseline results --check
uv run --no-sync python -m sbmlsim_compare baseline results --write
```

A run fetches its corpus once into `~/.cache/sbmlsim-compare/<corpus>/<version>` (`XDG_CACHE_HOME` instead of `~/.cache`, or the whole root in `SBMLSIM_COMPARE_CACHE`); the variables `SBMLSIM_COMPARE_SBML_TESTSUITE`, `SBMLSIM_COMPARE_PETAB_TESTSUITE` and `SBMLSIM_COMPARE_PETAB_BENCHMARK` point at a copy elsewhere, e.g. on a machine without a network. The models are run in a pool of processes (`--workers`), each within the time limit of `--timeout` seconds if one is given (a model which does not answer in time is a failed measurement of the outcome `time_limit` and the others of the pool run again in a new one; when a worker ends, e.g. a crash of an engine or the memory of the process, every model of that pool runs again alone, so the one which ends its worker alone is the failed measurement and the others are measured), each model on its engines one after the other, the engine core first, so every other engine is compared with the result of the core in the same process. An engine which is not installed is skipped with a warning. The measurements go into `<out>/<corpus>/<engine>/python/<model id>.json`.

## The SBML Test Suite

Every timecourse case is simulated in its newest level 3 encoding, a case without one converted to level 3 version 2 with libsbml as sbmlsim converts it, from its start to its end in its steps, at absolute and relative tolerances of 1e-12 (tighter than the tolerances the cases compare with), with the selections of its variables. The engine core runs through `sbmlsim.simulator.Simulator`, the other engines through their executors; roadrunner integrates with `variable_step_size=False` and its order of simultaneous events seeded, as sbmlsim 0.59 ran it. A case which passes runs through the repeat check of sbmlsim 0.59: the same simulation again on its loaded model, the simulation after one of half its duration and a steady state against the one of a fresh model must give the first result bitwise, a case of the test tag `RandomEventExecution` within its tolerances in the last two (`repeat` otherwise, with the difference as its message).

The outcome of a case is the one of sbmlsim's runner: `pass`, `tolerance` (simulated, outside the tolerances of the case), `not_read` (the engine does not load the model), `simulation_error`, `missing_variable`, `repeat` (a second simulation differs) and `not_converted` (libsbml cannot convert the case to level 3).

## The PEtab suites

A problem is simulated at the nominal values of its parameter table. The engine core reads, simulates and evaluates it in sbmlsim-core (`sbmlsim.fit.petab_v2.core`), as sbmlsim's own runners of the two suites do. roadrunner, COPASI and AMICI refuse a problem with the extension `sbmlsim` (its settings, versioned parameters and weights, which only the core reads) or whose measurements at a change read the state before it (`unsupported`), and simulate the experiments sbmlsim reads from the problem (`PetabReader`: a `Simulation` per experiment, the models with the parameters of the parameter table, the estimated ones at their nominal values) at the times of the measurements, and the observable and noise formulas of every measurement are evaluated on their results, a measurement at the time of a change on the state after it; their log-likelihood and `chi2` are the ones of the noise distributions of PEtab v2 over those values. The outcome is `pass`, `tolerance`, `error` (the problem cannot be read or simulated) or `conversion` (it could not be converted to PEtab v2).

These runners use names of sbmlsim outside its stable API, the modules of `sbmlsim.fit.petab_v2`, which sbmlsim's own runners of the suites are made of; `tests/test_sbmlsim_api.py` names them, so a change of them is visible.

## BioModels

The entries are the manually curated entries of BioModels, pinned in a committed list, `src/sbmlsim_compare/resources/biomodels.json`, which `python -m sbmlsim_compare select biomodels` writes from the REST API of BioModels: per entry its latest revision, the SBML and the SED-ML with their SHA-256, its status and, for a usable entry, its simulation. A refresh of the list is a reviewed diff of that file, and the version of the corpus is the first 12 hex digits of the SHA-256 of its entries, so a new list is a new directory of the cache. No entry is dropped silently:

- `usable`: its SED-ML has a task of a `uniformTimeCourse` on the SBML of the entry, the first in the order of the file, with the start (`initialTime`), the output start, the end, the steps (`numberOfSteps`, or `numberOfPoints` of level 1 version 1 to 3, which are steps as well), the values its model changes (a `changeAttribute` of the value of a parameter, the size of a compartment or the initial amount or concentration of a species) and the variables of the data generators of the task as selections, a species as its concentration `[S]` unless it has only substance units;
- `no_simulation`: it has no SED-ML;
- `not_expressible`: its SED-ML has no such task, with the reason, e.g. a `steadyState` simulation, another model than the SBML of the entry or a change which is no value;
- `no_sbml`: its main file is no SBML, e.g. a COMBINE archive.

The SBML and the SED-ML of an entry are downloaded at their revision into the cache when a run first needs them, so the smoke set downloads three entries; a file whose SHA-256 is not the pinned one stops the run (select the entries again). Every engine simulates the time course at absolute tolerance 1e-12 and relative tolerance 1e-10, the settings of the benchmark at which the engines agree, and is compared with the engine core: no reference values exist (the curated entries ship the figures of their curation, `curation_image.png` and PDFs, and a FROG report of a constraint-based model, but no time course in a form a runner reads; a sample of every 40th entry has none). The outcome of an entry is `pass` (the core simulates it, another engine within the criterion of the core, the scaled measure of the benchmark: max_rel <= 2.7e-7 and max_abs <= 1e-12), `differs` (beyond it), `no_reference` (the core does not simulate it), `not_read` or `simulation_error`. The variable `SBMLSIM_COMPARE_BIOMODELS` points at a directory of the entries instead.

## The complex models

The models of the benchmark (`benchmark/<name>`: the four packaged models of sbmlsim, HCTZ among them, and the liver of a machine perfusion) with the simulation the benchmark times, and every SBML variant of every project of pkdb_models (`pkdb_models/<project>/<variant file>/<panel>`), the physiologically based models whose releases cite this corpus as the verification of their code (see the agreement reports). pkdb_models is a git source pinned by commit (`sbmlsim_compare.corpora.complex_models.PKDB_MODELS_COMMIT`), whose model files are checked out sparsely into the cache when a run first needs them; the repository is private, so the clone needs the credentials of git or a token in `SBMLSIM_COMPARE_GITHUB_TOKEN`. `SBMLSIM_COMPARE_PKDB_MODELS_COMMIT` names another commit or a branch (the weekly run follows `develop`), `SBMLSIM_COMPARE_PKDB_MODELS` a checkout instead.

The variants of a project are the SBML files its factory compiled for its web app (`wasm/<stem>/model.json` beside `<stem>.xml`). Their simulations are read from the bundle of the web app of the project (`<name>_app.html`, the contract `panelbundle/1` sbmlsim writes with the factory): the recipe of the run of every panel, its end and points in the time unit of the model, the values before the initialization, the knobs at their defaults with the factors of their units, a derived target its formula of the knobs, and the dosing protocols, the doses after the first at `k x interval` before the duration and the end; that is the simulation the web app shows when it opens. The panels of a variant which share a run are one simulation, named by the first of them, compared on the curves of all of them; a variant which no panel shows is simulated by the default panel of sbmlsim's web app. The tolerances, the criterion and the outcomes are the ones of BioModels. The Python benchmark measures the variants by its own method: `sbmlsim_compare.corpora.complex_models.catalogue(models)` gives them as models of the benchmark, the first simulation of a variant scanned over the first value it sets before the initialization, for `benchmark.measure(catalogue=...)` and `benchmark.measurements(result, catalogue, corpus, version, root)`.

## The baselines

`baselines/<corpus>/<engine>.json` is the outcome of every model of a corpus on an engine, with the version of the corpus, the number of models and of the ones which pass. `baseline --check` exits with 1 when an outcome of a run differs from its baseline, with `--full` also when the run lacks a model of the baseline, `baseline --write` writes the baselines of a run (a run of a part of a corpus keeps the other outcomes), and `--engines` checks or writes the baselines of some engines only. A model whose outcome changes from run to run without a change of anything is listed by hand in `unstable` of its baseline, with the outcomes it was seen with and the reason, which a check accepts: the cases 00285 and 01627 of COPASI on the SBML Test Suite (COPASI is not reproducible across loads of a model).

The models which pass, per corpus and engine, with the other outcomes:

| corpus | core | roadrunner | copasi | amici |
|---|---|---|---|---|
| `sbml-testsuite` | 1754 of 1789 (not_converted 2, not_read 33) | 1576 of 1789 (not_converted 2, not_read 206, simulation_error 5) | 1352 of 1789 (not_converted 2, not_read 371, repeat 6, simulation_error 36, tolerance 22) | 1106 of 1789 (not_converted 2, not_read 668, simulation_error 1, tolerance 12) |
| `petab-testsuite` | 51 of 51 | 51 of 51 | 51 of 51 | 51 of 51 |
| `petab-benchmark` | 28 of 34 (tolerance 6) | 28 of 34 (tolerance 6) | 27 of 34 (error 1, tolerance 6) | 27 of 34 (error 1, tolerance 6) |

The outcomes of the engine core are the ones of sbmlsim's own baselines on all three corpora (`tests/test_committed_baselines.py`): 1754 of 1789 cases of the SBML Test Suite, every case of the PEtab test suite and 28 of 34 problems of the collection, whose 6 others differ from the simulations or the log-likelihood the collection states for reasons sbmlsim's baseline records. roadrunner passes the 1576 cases of the SBML Test Suite it passed in sbmlsim 0.59 (206 not read, 5 failed integrations). The 33 cases the core does not read have a fast reaction, the 2 not converted are cases libsbml does not convert to level 3. Of the problems of the collection, `Isensee_JCB2018` fails in COPASI (LSODA stops) and `Lang_PLOSComputBiol2024` in AMICI (too much work).

## Continuous integration

A pull request runs the smoke set (`--smoke`: five cases of the SBML Test Suite, two cases of the PEtab test suite, three entries of BioModels and the models `demo` and `hctz` of the benchmark from the complex models, which need no clone of the private pkdb_models) on the engine core, roadrunner and COPASI and checks it against the baselines; the job of AMICI runs it on AMICI on a push to `develop`. The weekly run of the complex models clones pkdb_models with the secret `PKDB_MODELS_TOKEN`, follows the head of its `develop` and compares the outcomes of the models the baselines have (`baseline --check --any-version`), and its artifact carries the agreement report of pkdb_models at that head. The workflow `corpora` runs the full corpora on every engine weekly and on demand (`workflow_dispatch`), each model within half an hour, checks every model against the baselines (`--full`) and fails on a difference, on the newest versions of every package: the lock is resolved fresh (`uv lock --upgrade`) and sbmlsim follows the head of its branch, so a change of any engine shows up as a change between two runs. The measurement JSON of a run is uploaded as an artifact, and every measurement records the exact versions it ran with.
