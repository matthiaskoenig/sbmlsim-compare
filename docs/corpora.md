# Corpora

A corpus is a pinned collection of models which every engine simulates: the engine core of sbmlsim (sbmlsim-core, through sbmlsim) and roadrunner, COPASI and AMICI (through the executors of this package, on the plans sbmlsim compiles). Every model and engine is one measurement JSON (see [Measurements](measurement.md)) with the agreement with the reference of the corpus and with the engine core, the timings of its phases and its status, and the outcome of every model is committed as the baseline of the engine.

| corpus | version | models | reference |
|---|---|---|---|
| `sbml-testsuite` | the commit of the SBML Test Suite sbmlsim pins, `bbcbc80c4daec79fea301299f981746408a1742b` | the 1789 timecourse cases of the semantic suite | the expected results of a case, `\|c - u\| <= absolute + relative \|c\|` with the tolerances of the case |
| `petab-testsuite` | the commit of the PEtab test suite sbmlsim pins, `d09985e7bb03280b461599a24337137533d931e2` | the cases of the models, `sbml/<id>` of PEtab v2 and `v1/sbml/<id>` of PEtab v1 converted to PEtab v2 | the simulations, the log-likelihood and `chi2` of the solution of a case, within its tolerances |
| `petab-benchmark` | the commit of the benchmark collection sbmlsim pins, `c44d5ede9bf979db5aa8ae4e94fc31fba9776675`, with the log-likelihoods of AMICI v1.2.0 | the problems of the collection, without the ones sbmlsim excludes | the simulations of the collection within 1e-3 absolute and relative, and the log-likelihood of AMICI within 1e-3 absolute and 1e-6 relative |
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

A run fetches its corpus once into `~/.cache/sbmlsim-compare/<corpus>/<version>` (`XDG_CACHE_HOME` instead of `~/.cache`, or the whole root in `SBMLSIM_COMPARE_CACHE`); the variables `SBMLSIM_COMPARE_SBML_TESTSUITE`, `SBMLSIM_COMPARE_PETAB_TESTSUITE` and `SBMLSIM_COMPARE_PETAB_BENCHMARK` point at a copy elsewhere, e.g. on a machine without a network. The models are run in a pool of processes (`--workers`), each model on its engines one after the other, the engine core first, so every other engine is compared with the result of the core in the same process. An engine which is not installed is skipped with a warning. The measurements go into `<out>/<corpus>/<engine>/python/<model id>.json`.

## The SBML Test Suite

Every timecourse case is simulated in its newest level 3 encoding, a case without one converted to level 3 version 2 with libsbml as sbmlsim converts it, from its start to its end in its steps, at absolute and relative tolerances of 1e-12 (tighter than the tolerances the cases compare with), with the selections of its variables. The engine core runs through `sbmlsim.simulator.Simulator`, the other engines through their executors; roadrunner integrates with `variable_step_size=False` and its order of simultaneous events seeded, as sbmlsim 0.59 ran it. A case which passes is simulated twice more on its loaded model, which must give the first result bitwise.

The outcome of a case is the one of sbmlsim's runner: `pass`, `tolerance` (simulated, outside the tolerances of the case), `not_read` (the engine does not load the model), `simulation_error`, `missing_variable`, `repeat` (a second simulation differs) and `not_converted` (libsbml cannot convert the case to level 3).

## The PEtab suites

A problem is simulated at the nominal values of its parameter table. The engine core reads, simulates and evaluates it in sbmlsim-core (`sbmlsim.fit.petab_v2.core`), as sbmlsim's own runners of the two suites do. roadrunner, COPASI and AMICI simulate the experiments sbmlsim reads from the problem (`PetabReader`: a `Simulation` per experiment, the models with the parameters of the parameter table, the estimated ones at their nominal values) at the times of the measurements, and the observable and noise formulas of every measurement are evaluated on their results, a measurement at the time of a change on the state after it; their log-likelihood and `chi2` are the ones of the noise distributions of PEtab v2 over those values. The outcome is `pass`, `tolerance`, `error` (the problem cannot be read or simulated) or `conversion` (it could not be converted to PEtab v2).

These runners use names of sbmlsim outside its stable API, the modules of `sbmlsim.fit.petab_v2`, which sbmlsim's own runners of the suites are made of; `tests/test_sbmlsim_api.py` names them, so a change of them is visible.

## The baselines

`baselines/<corpus>/<engine>.json` is the outcome of every model of a corpus on an engine, with the version of the corpus, the number of models and of the ones which pass. `baseline --check` exits with 1 when an outcome of a run differs from its baseline, `baseline --write` writes the baselines of a run (a run of a part of a corpus keeps the other outcomes).

<!-- the counts of the baselines, written from them -->

| corpus | core | roadrunner | copasi | amici |
|---|---|---|---|---|
| `sbml-testsuite` | | | | |
| `petab-testsuite` | | | | |
| `petab-benchmark` | | | | |

The outcomes of the engine core on the SBML Test Suite are the ones of sbmlsim's own baseline (`tests/test_committed_baselines.py`).

## Continuous integration

A pull request runs the smoke set (`--smoke`: five cases of the SBML Test Suite and two cases of the PEtab test suite) on the engine core, roadrunner and COPASI and checks it against the baselines; the job of AMICI runs it on AMICI on a push to `develop`. The workflow `corpora` runs the full corpora on every engine weekly and on demand (`workflow_dispatch`), on the newest versions of every package: the lock is resolved fresh (`uv lock --upgrade`) and sbmlsim follows the head of its branch, so a change of any engine shows up as a change between two runs. The measurement JSON of a run is uploaded as an artifact, and every measurement records the exact versions it ran with.
