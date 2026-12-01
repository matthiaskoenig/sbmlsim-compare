# Records before the switch

sbmlsim, pkpdsim and pkdb_models moved from libroadrunner to the engine core of sbmlsim-core. Every result they computed on libroadrunner which has no frozen record of its own was recorded in `records/before-switch/<package>` while libroadrunner was still installed, with the same computation on the engine core in the same environment beside it (the reference of the core, `core`); the README of that directory describes the records, how they were recorded and their rules. These records are never recorded again: after the switch, the same computations on the core (the current results) are held to the rule of their record, and a value beyond its rule is a finding to be explained, never a new record.

## The evaluator

`sbmlsim_compare.records.evaluate(manifest, current)` applies to every record the rule its entry of the manifest states by its text (`sbmlsim_compare.records.texts`, which a test compares with every manifest):

| rule | records | the value of the core now lies |
|---|---|---|
| results (`RESULT_RULE`) | the batteries, the scales, the parameters, the models, the panels, the dumps of `verify`, the equilibrations, the sensitivity tables and the credibility assessments | while the installed sbmlsim-core is the one of the record: the same double as the recorded reference of the core (glibc), within 1e-7 relative elsewhere; otherwise within max(2 x the recorded difference of roadrunner and the core, 2.7e-7 x the largest magnitude of its quantity in roadrunner, the absolute tolerance of the record) of roadrunner |
| tests (`TEST_RULE`) | the tests of the three packages | within the tolerance its comparison states as captured (`pytest.approx`, the assertions of numpy, `math.isclose`), with the absolute tolerance of the simulator of the test as its floor; an exact comparison exactly to the expected value of its comparison now, which is the recorded one unless the test computes it (where the rule text says the recorded value); a re-baselined expectation keeps the recorded value of roadrunner as its reference |
| traces (`TRACE_RULE`) | the calls of roadrunner of the tissue models of pkdb_models | the native rule against the recorded core while the core and its settings are the recorded ones; otherwise within max(2 x the recorded difference of the core and the tight reference, 2.7e-7 x the largest magnitude of the quantity over the trace, the floor of the value) of the tight reference; the known failures and the calls without a reference of the core as the rule says |

A finding names the package, the record, where the value is, the value of the core now and its reference at the worst element, the bound there and the term of the bound which set it (`2 x recorded difference`, `2.7e-7 x largest magnitude`, `absolute tolerance of the record`, `native rule`, `tolerance of the test`, `10 x relative tolerance x largest magnitude`), with the number of elements beyond it; a value which is no number is `exact`, a value the current result lacks is `missing`.

The details of each rule, how the quantity, the magnitude and the floor of a value are found in a record and what is not compared (the descriptions of a run, the retired `cross_simulator` check of a battery), are the docstrings of `sbmlsim_compare.records.results`, `tests` and `traces` (see the [API reference](api/records.md)).

## The command line

```bash
# the current results sbmlsim-compare computes itself, held to their rules
uv run --no-sync python -m sbmlsim_compare records check sbmlsim
uv run --no-sync python -m sbmlsim_compare records check pkdb_models --json findings.json

# the current results of a run of a package, a JSON of the documents by record or a directory
uv run --no-sync python -m sbmlsim_compare records check pkpdsim --current current/pkpdsim

# write the current results sbmlsim-compare computes into a directory
uv run --no-sync python -m sbmlsim_compare records produce sbmlsim --out current/sbmlsim
```

`records check` prints the number of findings of every record it evaluates and every finding, and exits with 1 when there is one.

## The current results

A current result is the document of the same computation on the core now in the format of its record, `{"provenance": ..., "data": ...}`, whose provenance names the version of sbmlsim-core it ran with (`versions`, which decides whether the native rule applies). The value of the core stands where the record has its reference of the core (`core`), and a result which the record has without one (the status of a check, its largest deviation, a list of states, a table) in its own place. A directory of current results has a document at the name of every record it gives (`battery.json`, `tests/simulator-1.json`, a trace as `tpm/<script>.json` or as its pieces in `tpm/<script>/`).

sbmlsim-compare computes these itself (`sbmlsim_compare.records.produce`):

| package | record | computation |
|---|---|---|
| sbmlsim | `battery.json` | the credibility battery of its toy packages, the fit of the toy credibility package adopted as its tests adopt it, and the simulations of every case of the battery at the recorded rows; the toy packages are the `tests` of the source of the installed sbmlsim at its commit (`SBMLSIM_COMPARE_SBMLSIM` a checkout instead) |
| sbmlsim | `models.json` | `load_model` of the packaged models and of the variants of the toy project (the values as loaded, the states, the default selections) and the absolute tolerance of every state of a `Simulator` with its default settings |
| sbmlsim | `panels.json` | the absolute tolerance of every state of every model of the panel bundles of `examples/panels` of the source of the installed sbmlsim (`build_bundle`) |
| sbmlsim | `verify.json` | `python -m sbmlsim.run verify dump` of the toy packages on the core |
| sbmlsim | `parameters.json` | `parameters_from_sbml` of the packaged models and of the variants of the toy project |
| sbmlsim | `scales.json` | `typical_scales` of the packaged models in the simulations of the record and of the test model of the tests of sbmlsim, with a simulator of the core |
| pkdb_models | `parameters.json.gz` | `parameters_from_sbml` of the model of every model package, the files of the record at the commit of pkdb_models it names |

The other records are the results of runs of their package after the switch:

- the tests of a package, in the format the capture plugin of the recording writes (`scripts/recording/capture.py`), with the absolute tolerance of the simulator of a test as `absolute_tolerance` of the test where the test gives one (`sbmlsim_compare.records.tests.CURRENT_FORMAT`);
- the traces of the tissue models, the calls of a script in their order, each with the result of the core now (`core`, or `core_error`) and its settings when they are made or change (`core_settings`), the format of the mirrors of `scripts/recording/trace.py` (`sbmlsim_compare.records.traces.CURRENT_FORMAT`);
- every other record of results in its own format, as above.

## The reference of the core of the spt scripts

The traces of the spt scripts of pkdb_models have no reference of the core in their frozen record (the core compiled no draw of distrib then). `records/core-reference/pkdb_models` adds one next to it, which leaves the frozen record as it is: the same calls with the core at the tolerances the scripts run at since the switch (`core`) and at rtol 1e-12 (`tight`), under the rule of the traces, recorded by `scripts/record_core_reference_pkdb_models.py` (see its README). `records check pkdb_models --records records/core-reference --current DIR` holds a later run of the scripts to it, core with core.
