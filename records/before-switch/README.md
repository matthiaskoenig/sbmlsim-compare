# Records of libroadrunner before the switch to the engine core

sbmlsim, pkpdsim and pkdb_models move from libroadrunner to the engine core of sbmlsim-core. Every result they compute on libroadrunner and which has no frozen record of its own was recorded here with libroadrunner, while it was still installed, with the settings of the integrator it ran with and, next to it, the same computation on the engine core in the same environment (the reference of the core, `core`), so a record states the measured agreement of the two integrators at its own settings. These records are never recorded again.

## The rule after the switch

The manifest of every record states its rule (`rule`).

- A record which is no test: the result of the engine core after the switch equals the reference of the core of the record within the native rule of sbmlsim (the same double where the C library is glibc, 1e-7 relative elsewhere) as long as sbmlsim-core is unchanged; otherwise every value lies within max(2 x the recorded difference of roadrunner and the core of that value, 2.7e-7 x the largest magnitude of its quantity in roadrunner) of the value of roadrunner. The second bound is the criterion of `docs/benchmarks.md` of sbmlsim, the agreement of the engines at atol 1e-12 and rtol 1e-10 on the packaged models.
- A record of the tests: the actual value of a test on the engine core lies within the tolerance the test compares it with, as captured (`rel` and `abs` of `pytest.approx`, `rtol` and `atol` of numpy by keyword or by position, `rel_tol` and `abs_tol` of `math.isclose`), and equals the recorded value exactly for an exact comparison; a re-baselined expectation keeps the recorded value of roadrunner as its reference.
- The traces of the tissue models of pkdb_models have no reference of the core yet (see their record below); their rule says how they are held until it is taken.

A value beyond its rule is a finding to be explained, never a new record.

## Layout

One directory per package, each with a `manifest.json` that lists every record with what it holds (`what`), which helper or result of the package it guards (`guards`), how a result after the switch is compared with it (`after`), its rule (`rule`), the relative tolerance of `--check`, the seconds the part took, its size and its SHA-256. Every record file is `{"provenance": ..., "data": ...}`: the provenance names the package, the part, the script and its command, the commit of the package, the versions of the environment (the package, sbmlsim, sbmlsim-core, libroadrunner, COPASI, sbmlutils, pkpdutils, numpy, python and the platform) and the seconds.

The numbers are the doubles of the run, written by `repr`, so a record read back is the run to the bit (`NaN` and the infinities are the tokens of python's `json`). An array is `{"__ndarray__": ..., "dtype": ...}`; an array of more than 20000 elements keeps its shape, dtype, SHA-256, extremes and every `stride`-th element (`__summary__`). A large record is gzip compressed JSON (`.json.gz`, no time stamp). No file is larger than the 2000 kB of the pre-commit hook.

`tests/test_records.py` checks that the records are complete and are the files of their manifests; it runs no simulation.

## How they were recorded

Each package has its script, run in the environment of a checkout of that package (`uv run --no-sync` from the checkout, so the locked versions of the checkout are the ones recorded); the scripts import the helpers of `scripts/recording`:

| Package | Script | Checkout | Environment |
|---|---|---|---|
| sbmlsim | `scripts/record_sbmlsim.py` | the tag 0.59.0 (721f32dc), the last release with libroadrunner | sbmlsim 0.59.0, sbmlsim-core 0.49.0, libroadrunner 2.12.0.dev714, python-copasi 4.48.311, sbmlutils 0.19.1, numpy 2.5.4 |
| pkpdsim | `scripts/record_pkpdsim.py` | the tag 0.49.0 (26ebefa) | pkpdsim 0.49.0, sbmlsim 0.59.0, sbmlsim-core 0.49.0, libroadrunner 2.12.0.dev714, no COPASI |
| pkdb_models | `scripts/record_pkdb_models.py` | `develop` at 7739c09c | pkdb-models 0.12.0 at that commit, pkpdsim 0.48.0, sbmlsim 0.58.0, sbmlsim-core 0.46.0, libroadrunner 2.12.0.dev724, no COPASI |

The commit of the records of pkdb_models is marked `-dirty`: the scripts of the tissue models write their figures and `tpm/iri/models/output/iri_liver.tsv` into the checkout when they run, which changes no source. All of them on python 3.14.10 on Linux x86_64 (glibc 2.39), the provenance of every record names the exact versions.

```bash
cd ~/git/sbmlsim && uv run --no-sync python ~/git/sbmlsim-compare/scripts/record_sbmlsim.py --repository .
cd ~/git/pkpdsim && uv run --no-sync python ~/git/sbmlsim-compare/scripts/record_pkpdsim.py --repository .
cd ~/git/pkdb_models && uv run --no-sync python ~/git/sbmlsim-compare/scripts/record_pkdb_models.py --repository .
```

Recording took about 4 to 10 minutes for the tests of sbmlsim, 18 to 22 minutes for the tests of pkpdsim, 8 to 14 minutes for the tests of pkdb_models and 2 to 5 minutes for its slow ones, 6 to 10 minutes for the 8 credibility assessments of pkdb_models and seconds to a minute for every other part (6 workers or 8, on a machine shared with other jobs); the manifests have the seconds of every part.

`--parts` records some of the parts, `--check` runs the parts again and compares them with the records (every value the same double, roadrunner is deterministic on one machine), `--select` runs only some tests in a part of the tests.

## The records

### The tests (`<package>/tests/<directory>.json.gz`, `pkdb_models/tests_slow/<directory>.json.gz`)

The tests of a package run with the pytest plugin `scripts/recording/capture.py`, which counts the calls of libroadrunner of every test (`RoadRunner.__init__`, `simulate`, `oneStep`, `steadyState`, `getValue`, `__getitem__`) and records every comparison the code of a test makes with `pytest.approx`, `numpy.testing.assert_allclose`, `assert_array_almost_equal`, `assert_almost_equal`, `assert_array_equal`, `assert_equal`, `numpy.allclose`, `numpy.isclose`, `numpy.array_equal` or `math.isclose`: the file, the line and its source text, the actual and the expected value, the tolerances by keyword (`options`) and by position (`positional`) and whether it held. A record keeps every test which compares a value or calls roadrunner, with its outcome, its calls and its values, and the ids of the other tests (a module which skips itself at its import has no ids). The values of every test are kept, not only of the ones which call roadrunner themselves, since a test can compare a result of roadrunner which an earlier test of the same process computed and a cache kept (the growing states of an equilibration, a compiled flat model), and which test of a worker computes it first depends on the scheduling of pytest-xdist; the calls tell which tests called roadrunner in this run. The tests run with `PYTHONHASHSEED=0`, so the iteration of a set, and with it the order of the comparisons and of the sums of a test, is the same in every run. A record is cut into pieces by the directories of the tests (`tests/simulator-1.json.gz`, ...), each below the limit of the size of a file; `--check` joins them. A plain comparison (`assert x < 1e-6`) is no value of the record; the test keeps its bound. A few tests compare values which differ from run to run by design, a design, a fit or a random pattern drawn without a seed (e.g. `tests/simulation/sampling/test_designs.py::test_the_seed_of_the_record_reproduces_the_design` of sbmlsim, `tests/models/test_tpm_spt.py::test_the_random_pattern_draws_in_zero_one` of pkdb_models), and the tests of COPASI below; `--check` reports them, they are no result to compare.

After the switch the same test runs on the engine core and its actual values are held to the rule of the tests above.

- sbmlsim: the default selection of its `pyproject.toml` (the SBML Test Suite, the PEtab suites and the benchmarks are deselected and have frozen records of their own). The tests of the engines roadrunner, COPASI and AMICI are part of it; they moved to sbmlsim-compare, whose equivalence tests compare them. The values of the tests of COPASI which call roadrunner as well are recorded, but COPASI is not bitwise reproducible across loads of a model (copasi/basico#77), so `--check` finds them in their last digits.
- pkpdsim: every test, the slow ones included.
- pkdb_models: the default selection (without `slow`), and in `tests_slow/` the slow tests which compare values; the slow tests which run every experiment and start every fit compare no value and run on the engine core, the assessment of the credibility is the record `credibility/<model>`.

### sbmlsim

| Record | What | Replaced by |
|---|---|---|
| `battery.json` | the credibility battery of `tests/credibility_toy` (with its adopted fit, fitted as `tests/credibility/conftest.py` fits it) and of `tests/project_toy`: every check with its status, cases and largest deviation, `cross_simulator` as it ran (COPASI, and the engine core for the toy project), the sections of the hook, the settings of the battery, and per variant the simulations of roadrunner at `O0` on the grid of the battery (thinned to at most 241 rows) with the same case on the engine core next to each (`core`) | the battery on the engine core, `cross_simulator` retired |
| `scales.json` | `typical_scales` of the four packaged models (the simulations of `scripts/engine_benchmark.py` in the steps of the integrator) and of the test model of `tests/simulator/test_scales.py`, with a simulator of roadrunner and one of the default engine, the engine core (both with the states of roadrunner), and the settings of both | `typical_scales` on the engine core |
| `parameters.json` | the tables of `parameters_from_sbml` (default, every parameter, without the derived ones) of the packaged models and the variants of the toy project, each value with the value of the model as loaded in the engine core (`core`) | `parameters_from_sbml` from the SBML and the references of the core |
| `models.json` | `load_model(path, Engine.ROADRUNNER)` of the packaged models and the toy variants: the values as loaded of every parameter, compartment and species (amount and concentration), the states, the default selections, the absolute tolerances of the states with the default settings (`settings`), and the same of `load_model(path, Engine.CORE)` (`core`, the tolerances of every state of its request); the values of `Project.load_roadrunner` of the toy variants with the values of the core | `load_model` and `Project.load_model` on the engine core |
| `panels.json` | the settings and the absolute tolerance of every state of every model of the panel bundles of `examples/panels/hctz.py` and `examples/panels/hctz_variants.py` (`sbmlsim.serve.export.build_bundle`, the tolerances of `RoadrunnerSBMLModel.tolerances`), the settings of the project, and the tolerance of every state of the engine core with the same settings (`core`) | the tolerances of the core in the export |
| `verify.json` | the dumps of `python -m sbmlsim.run verify dump --engine roadrunner` of the toy project and the toy credibility package: the results of every task in the steps of the integrator, the ranges of the mappings and the engine and settings of the integrator (`simulator`), and the dump of the same with `--engine core` (`core`); a dump is rebuilt from it for `verify compare` | `verify` on the engine core |

### pkpdsim

| Record | What | Replaced by |
|---|---|---|
| `battery.json.gz` | the battery with the PK battery hook (`PK_BATTERY`) on the sound drug model of `tests/test_credibility_battery.py`, the toy model and the toy credibility package: every check with its numbers, the fates of the doses, the settings of the battery and per build the simulations of roadrunner on the grid of the battery with the same case on the engine core next to each (`core`); `cross_simulator` is not applicable (the hook compares with AMICI, which is not installed) | the battery on the engine core |
| `sensitivity.json` | the TSV tables of the sensitivity runner of `tests/pkpdsim_sexes`: the parameter table (values of `parameters_from_sbml`), the local analysis and the Latin hypercube of 8 points per sex, the settings of the simulator of the model, and the values of the parameters of the variants as loaded in the engine core (`core`) | the runner after the switch |
| `equilibration.json.gz` | the builds of the fixture `builds` of `tests/pbpk/test_equilibration.py` (a homeostasis, the homeostasis with an accumulating sink, male and female, an oscillator without a steady state, the endogenous reference), built again: per build the accumulating states, the growing states in the condition (`HOMEO__f` 0.5, the error of the oscillator), the drug-free zeros and the equilibrated simulation of a dose in the condition (`_dosed` of the tests, the sink reset), every variable at the start (the equilibrated state) and at the end, on roadrunner and on the engine core, with the settings of the steady state and of both simulators | the equilibration on the steady state of the core |

The kidney validity, the individual values and the stationary initial values are recorded through their tests (`tests/pbpk/test_kidney_validity.py`, `test_stationary.py` and the others in `tests/`). The preload of the forkserver (`preload_in_forkserver` of `PBPKSimulationExperiment`, which parses and compiles the flat model of every build of an experiment before the workers fork) has no result of its own, it fills the caches the equilibration reads, so the equilibration covers it.

### pkdb_models

| Record | What | Replaced by |
|---|---|---|
| `credibility/<model>.json.gz` | the credibility assessment of each of the 8 models which declare their contexts of use (apixaban, creatinine, gdeobdtpa, glimepiride, hctz, inulin, lenvatinib, torasemide): `credibility.json` of `pkpdsim.cli.credibility_command` without its provenance (the verdicts, the verification, the battery, the uncertainty and the predictive checks), the verdicts `tests/models/test_credibility.py` expects, the settings of the battery, and the simulations of roadrunner of the battery of every build on the grid, thinned to at most 11 rows, with the same case on the engine core next to each (`core`) | the assessment on the engine core; the adopted credibility records are assessed again on the core in the next release of each model package |
| `tpm/<script>.json.gz` | the calls of roadrunner of the 11 scripts of `pkdb_models/tpm` which `tpm/common/simulation.py` drives, run as `python -m` with the random generator of roadrunner seeded with 42 (`scripts/recording/trace.py`): every `simulate` (its arguments and columns, at most 61 rows of a result, the last row only after the 25th call of a script) and `oneStep` with the name and every setting of the integrator it ran with (`integrator`, when they changed), `getValue`, `steadyState`, `getReducedJacobian` and the inputs `setValue`, `Integrator.setValue` and the resets, in their order. Four scripts reach the 25th call, so only the end state of their later simulations is kept: `fat.simulations.fat_liver` (88 calls of `simulate`), `iri.simulations.simulate_model` (3856), `spt.simulations.spt_liver_perfusion` (443) and `spt.simulations.spt_liver_zonation_patterns` (280). No reference of the core: the scripts drive roadrunner by its state, which the core runs only with the stepper of sbmlsim-core 0.49.0, not in this environment (sbmlsim-core 0.46.0); it is taken when these records are taken again on sbmlsim 0.59 | the scripts on the stepper of sbmlsim-core |
| `parameters.json.gz` | the table of `parameters_from_sbml` of the model of every model package, the input of its sensitivity analysis, each value with the value of the model as loaded in the engine core (`core`) | `parameters_from_sbml` from the SBML and the references of the core |
| `equilibration.json.gz` | the groups of the sensitivity analysis of HCTZ (control and three stages of renal impairment), the one model which equilibrates its simulations, equilibrated by `equilibrated_simulation` with the urine reset of its experiments and simulated with roadrunner: every variable at the start (the equilibrated state) and at the end, the plasma concentration and the selections of the extremes on a thinned grid, and the observables of the analysis (PK parameters and extremes), with the settings of the project, and the same on the engine core (`core`) | the equilibration on the steady state of the core |

The equilibration of HCTZ runs first of the parts of a process and simulates on the core before roadrunner: in this environment (sbmlsim 0.58, sbmlsim-core 0.46) a run of roadrunner of the HCTZ model defines its units, e.g. `mmHg` as `(133.32239*newton)/m^2`, in the unit registry of the process, which the core then refuses as a unit of the host that it defines as `millimeter_Hg`; the run of the core with the observables fails after a run of roadrunner. The records of pkdb_models are taken again on sbmlsim 0.59, where this is to be checked.

The `oneStep` chain of `tpm/fat/simulations/iri_droplets_liver.py` is not recorded here: it is the oracle of the stepper of sbmlsim-core, `testdata/stepper/droplets_iri_liver_onestep.json` of sbmlsim-core, written by its `scripts/stepper_oracle.py` from the environment of pkdb_models, with the tolerance rules of its tests.

## Covered by frozen records of their own

These results have frozen records which the switch is checked against, so they are not recorded here:

- sbmlsim: the fixtures of `tests/data` (the plans of python in `plans`, the oracle fixtures of the scans in `scan_fixtures` and `scan_regression.json`, `fit_fixtures`, `sampling_fixtures`, the credibility records of pkpdsim 0.17 to 0.19 in `credibility`, the baselines `petab_baseline.json`, `benchmark_baseline.json` and `sciml_baseline.json`), the baseline of the SBML Test Suite (`tests/data/testsuite_baseline.json`, its cases on roadrunner and on the core), the outputs and images of the documentation (`docs/images/outputs`), the tables and figures of `docs/benchmarks.md`, and the equivalence tests of sbmlsim-compare, which compare roadrunner, COPASI and AMICI of this repository with sbmlsim 0.59.0.
- pkpdsim: the stored files of its tests (`tests/data`: the credibility records of earlier releases, the data of PK-DB and the release fixtures).
- pkdb_models: the outputs of the factories committed in the package (the SBML of every model, its antimony and its web app with the tolerances of its panels), which a rebuild compares (`Project.changed_outputs`); the adopted fit records (`models/output/fits`), which are fitted in the engine core already.

## Not recorded

- The slow tests of pkdb_models which run every experiment (`test_experiments_run`) and start every fit (`test_fits_start`): they compare no value, and the experiments and fits run on the engine core already.
- Comparisons in tests outside of the listed functions (`assert a < b`, exact equality of floats with `==`), whose bounds stay in the tests.
- The draws of a random distribution of a model (the random zonation pattern of the tissue models): the core draws from its own generator, so only the other patterns of `tpm/spt.simulations.spt_liver_zonation_patterns` compare.
- The deprecated scripts of `pkdb_models/tpm/deprecated`.

## The checks

Every part was run again with `--check` on the same machine. The parts which are no tests (the batteries, the scales, the parameters, the models, the panels, the dumps of `verify`, the sensitivity tables, the equilibrations, the credibility assessments and the traces of the tissue models), with their references of the core, are the same doubles. The tests of sbmlsim were checked in full, those of pkpdsim and pkdb_models on a selection of the files with the most values (`--select`: 426 tests of pkpdsim, 364 of pkdb_models) and the slow tests of pkdb_models in full; every value of roadrunner is the same double, the only differences are the tests named above (COPASI and the draws without a seed).

The references of the core show the agreement at the settings of each record: on the batteries of sbmlsim (rtol 1e-10, atol 1e-16) the core is within 7e-14 of the largest magnitude of a quantity, on the PK battery of pkpdsim within 1.1e-9. On the batteries of the models of pkdb_models the difference is of the size of the quantity only where the quantity stays below the absolute tolerance of the battery, e.g. a dose depot of 1e-22 after its dose, where both integrators give rounding noise; the rule compares such a value with its own recorded difference.
